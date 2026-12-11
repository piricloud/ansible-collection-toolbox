import json
import os

import pytest

import hygiene_scan
from hygiene_scan import (docker_prune, docker_report, entry_size, is_allowed, purge,
                          quarantine, run_dir, scan)

DAY = 86400
NOW = 1_800_000_000.0

ALLOW = {'shell': {'paths': ['*/home/*'], 'names': ['.bashrc', '.ssh']},
         'tmp': {'paths': ['*/tmp'], 'names': ['systemd-private-*']}}


def make(path, age_days, content=b'x', directory=False):
    if directory:
        path.mkdir(parents=True)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    stamp = NOW - age_days * DAY
    os.utime(path, (stamp, stamp), follow_symlinks=False)
    return path


def paths_of(strays):
    return [s['path'] for s in strays]


def test_is_allowed_matches_path_glob_and_name_pattern():
    assert is_allowed('/x/home/ubuntu', '.bashrc', ALLOW)
    assert is_allowed('/x/tmp', 'systemd-private-abc', ALLOW)
    assert not is_allowed('/x/tmp', '.bashrc', ALLOW)
    assert not is_allowed('/x/home/ubuntu', '.BASHRC', ALLOW)


def test_scan_reports_only_strays_old_enough(tmp_path):
    home = tmp_path / 'home' / 'ubuntu'
    make(home / '.bashrc', 5)
    make(home / 'notes.txt', 5)
    make(home / 'fresh.txt', 0)
    strays = scan({str(tmp_path / 'home' / '*'): {'min_age_days': 1}}, ALLOW, NOW, [])
    assert paths_of(strays) == [str(home / 'notes.txt')]
    stray = strays[0]
    assert stray['type'] == 'file'
    assert stray['size_bytes'] == 1
    assert stray['size_partial'] is False
    assert stray['age_days'] == 5
    assert stray['mtime'].endswith('Z')
    assert stray['owner']


def test_scan_odd_names(tmp_path):
    names = ['NXM_NX_TUN_ID[],output:4,output:9', 'a b', 'x\ny']
    for name in names:
        make(tmp_path / 'tmp' / name, 10)
    strays = scan({str(tmp_path / 'tmp'): {'min_age_days': 7}}, ALLOW, NOW, [])
    assert paths_of(strays) == sorted(str(tmp_path / 'tmp' / n) for n in names)


def test_scan_symlink_not_followed(tmp_path):
    big = make(tmp_path / 'big', 10, directory=True)
    make(big / 'data', 10, content=b'y' * 4096)
    link = tmp_path / 'tmp' / 'link'
    link.parent.mkdir()
    link.symlink_to(big)
    os.utime(link, (NOW - 10 * DAY,) * 2, follow_symlinks=False)
    strays = scan({str(tmp_path / 'tmp'): {'min_age_days': 7}}, ALLOW, NOW, [])
    assert strays[0]['type'] == 'link'
    assert strays[0]['size_bytes'] == os.lstat(link).st_size


def test_scan_excludes_and_missing_globs(tmp_path):
    quarantine = make(tmp_path / 'tmp' / 'q', 10, directory=True)
    make(tmp_path / 'tmp' / 'old.sh', 10)
    strays = scan({str(tmp_path / 'tmp'): {'min_age_days': 7}}, ALLOW, NOW, [str(quarantine)])
    assert paths_of(strays) == [str(tmp_path / 'tmp' / 'old.sh')]
    assert scan({str(tmp_path / 'nonexistent' / '*'): {'min_age_days': 1}}, ALLOW, NOW, []) == []


def test_scan_vanished_entry_skipped(tmp_path, monkeypatch):
    gone = make(tmp_path / 'tmp' / 'gone', 10)
    make(tmp_path / 'tmp' / 'kept', 10)
    real_lstat = os.lstat

    def lstat(path, *args, **kwargs):
        if str(path) == str(gone):
            raise FileNotFoundError(path)
        return real_lstat(path, *args, **kwargs)

    monkeypatch.setattr(hygiene_scan.os, 'lstat', lstat)
    strays = scan({str(tmp_path / 'tmp'): {'min_age_days': 7}}, ALLOW, NOW, [])
    assert paths_of(strays) == [str(tmp_path / 'tmp' / 'kept')]


@pytest.mark.skipif(os.geteuid() == 0, reason='root reads everything')
def test_entry_size_partial_on_permission_error(tmp_path):
    top = make(tmp_path / 'top', 0, directory=True)
    make(top / 'file', 0, content=b'z' * 100)
    locked = make(top / 'locked', 0, directory=True)
    make(locked / 'hidden', 0)
    locked.chmod(0)
    try:
        size, partial = entry_size(str(top))
    finally:
        locked.chmod(0o755)
    assert size >= 100
    assert partial is True


def test_entry_size_cap(tmp_path):
    top = make(tmp_path / 'top', 0, directory=True)
    for index in range(20):
        make(top / str(index), 0)
    assert entry_size(str(top), cap=5)[1] is True
    assert entry_size(str(top))[1] is False


def stray(path):
    return {'path': str(path)}


def test_quarantine_moves_to_original_path_layout(tmp_path):
    source = make(tmp_path / 'tmp' / 'a.txt', 10)
    source.chmod(0o640)
    target = str(tmp_path / 'q' / 'run')
    moved, skipped = quarantine([stray(source)], target, False)
    dest = tmp_path / 'q' / 'run' / str(source).lstrip('/')
    assert moved == [{'path': str(source), 'dest': str(dest)}]
    assert skipped == []
    assert not source.exists()
    assert dest.read_bytes() == b'x'
    assert oct(dest.stat().st_mode & 0o777) == '0o640'
    assert dest.stat().st_mtime == NOW - 10 * DAY


def test_quarantine_odd_names_and_dirs(tmp_path):
    odd = make(tmp_path / 'home' / 'NXM_OF_VLAN_TCI[],load:0x285-', 10)
    tree = make(tmp_path / 'home' / 'probe', 10, directory=True)
    make(tree / 'after' / 'ip.txt', 10)
    target = tmp_path / 'q' / 'run'
    moved, skipped = quarantine([stray(odd), stray(tree)], str(target), False)
    assert len(moved) == 2 and skipped == []
    assert (target / str(odd).lstrip('/')).is_file()
    assert (target / str(tree).lstrip('/') / 'after' / 'ip.txt').is_file()


def test_quarantine_check_mode_changes_nothing(tmp_path):
    source = make(tmp_path / 'tmp' / 'a.txt', 10)
    target = tmp_path / 'q' / 'run'
    moved, skipped = quarantine([stray(source)], str(target), True)
    assert [m['path'] for m in moved] == [str(source)]
    assert source.exists()
    assert not (tmp_path / 'q').exists()


def test_quarantine_vanished_entry_is_skipped(tmp_path):
    source = make(tmp_path / 'tmp' / 'a.txt', 10)
    source.unlink()
    moved, skipped = quarantine([stray(source)], str(tmp_path / 'q' / 'run'), False)
    assert moved == []
    assert skipped[0]['path'] == str(source)
    assert skipped[0]['reason']


def test_quarantine_skips_mount_points(tmp_path, monkeypatch):
    source = make(tmp_path / 'tmp' / 'mnt', 10, directory=True)
    monkeypatch.setattr(hygiene_scan.os.path, 'ismount', lambda p: p == str(source))
    moved, skipped = quarantine([stray(source)], str(tmp_path / 'q' / 'run'), False)
    assert moved == [] and skipped[0]['reason'] == 'mount point'
    assert source.exists()


def test_run_dir_unique_in_same_second(tmp_path):
    first = run_dir(str(tmp_path / 'q'), NOW, False)
    second = run_dir(str(tmp_path / 'q'), NOW, False)
    assert first != second
    assert second == first + '-1'
    assert oct(os.stat(first).st_mode & 0o777) == '0o700'


def test_run_dir_check_mode_creates_nothing(tmp_path):
    path = run_dir(str(tmp_path / 'q'), NOW, True)
    assert path.endswith('Z') and not (tmp_path / 'q').exists()


def test_purge_only_old_run_dirs(tmp_path):
    base = tmp_path / 'q'
    old = make(base / '20260101T000000Z', 40, directory=True)
    new = make(base / '20260201T000000Z', 5, directory=True)
    assert purge(str(base), 0, NOW, False) == []
    assert purge(str(base), 30, NOW, True) == [str(old)] and old.exists()
    assert purge(str(base), 30, NOW, False) == [str(old)]
    assert not old.exists() and new.exists()
    assert purge(str(tmp_path / 'missing'), 30, NOW, False) == []


FAKE_DOCKER = """#!/bin/sh
echo "$@" >> "$FAKE_DOCKER_LOG"
case "$1" in
  images) printf 'abc 1.5GB\nabc 1.5GB\ndef 300MB\n' ;;
  ps) printf 'old\timg:1\tExited (0) 3 days ago\n' ;;
  image) printf 'Deleted Images:\nTotal reclaimed space: 1.8GB\n' ;;
esac
"""


@pytest.fixture
def fake_docker(tmp_path, monkeypatch):
    cli = tmp_path / 'bin' / 'docker'
    cli.parent.mkdir()
    cli.write_text(FAKE_DOCKER)
    cli.chmod(0o755)
    log = tmp_path / 'docker.log'
    log.write_text('')
    monkeypatch.setenv('FAKE_DOCKER_LOG', str(log))
    monkeypatch.setenv('PATH', '%s:%s' % (cli.parent, os.environ['PATH']))
    return str(cli), log


def test_docker_report_parses_fake_cli(fake_docker):
    report = docker_report(fake_docker[0])
    assert report == {'available': True, 'dangling_images': 2, 'dangling_bytes': 1_800_000_000,
                      'exited_containers': [{'name': 'old', 'image': 'img:1',
                                             'status': 'Exited (0) 3 days ago'}]}


def test_docker_report_without_cli():
    assert docker_report(None) == {'available': False, 'dangling_images': 0,
                                   'dangling_bytes': 0, 'exited_containers': []}


def test_docker_report_failing_cli_is_not_fatal(tmp_path):
    cli = tmp_path / 'docker'
    cli.write_text('#!/bin/sh\necho "Cannot connect to the Docker daemon" >&2\nexit 1\n')
    cli.chmod(0o755)
    report = docker_report(str(cli))
    assert report['available'] is False
    assert 'Cannot connect' in report['error']


def test_docker_prune_check_mode_runs_nothing(fake_docker):
    cli, log = fake_docker
    assert docker_prune(cli, True) == ''
    assert log.read_text() == ''
    assert docker_prune(cli, False) == '1.8GB'
    assert log.read_text() == 'image prune -f\n'


class Exit(Exception):
    pass


def run_main(monkeypatch, args, check):
    from ansible.module_utils import basic
    result = {}

    def exit_json(self, **kwargs):
        result.update(kwargs)
        raise Exit()

    def fail_json(self, **kwargs):
        result.update(kwargs, failed=True)
        raise Exit()

    monkeypatch.setattr(hygiene_scan.time, 'time', lambda: NOW)
    monkeypatch.setattr(basic.AnsibleModule, 'exit_json', exit_json)
    monkeypatch.setattr(basic.AnsibleModule, 'fail_json', fail_json)
    module_args = dict(args, _ansible_check_mode=check)
    try:
        from ansible.module_utils.testing import patch_module_args
    except ImportError:
        monkeypatch.setattr(basic, '_ANSIBLE_ARGS',
                            json.dumps({'ANSIBLE_MODULE_ARGS': module_args}).encode())
        with pytest.raises(Exit):
            hygiene_scan.main()
    else:
        with patch_module_args(module_args), pytest.raises(Exit):
            hygiene_scan.main()
    return result


def test_main_check_mode_end_to_end(tmp_path, monkeypatch, fake_docker):
    source = make(tmp_path / 'tmp' / 'old.sh', 10)
    args = {'paths': {str(tmp_path / 'tmp'): {'min_age_days': 7}}, 'allow': ALLOW,
            'quarantine': True, 'quarantine_dir': str(tmp_path / 'tmp' / 'q'),
            'docker_prune': True}
    result = run_main(monkeypatch, args, True)
    assert result['changed'] is True
    assert [s['path'] for s in result['strays']] == [str(source)]
    assert [m['path'] for m in result['quarantined']] == [str(source)]
    assert source.exists() and not (tmp_path / 'tmp' / 'q').exists()
    assert result['docker']['dangling_images'] == 2
    assert fake_docker[1].read_text().count('prune') == 0


def test_main_quarantine_run_then_clean(tmp_path, monkeypatch, fake_docker):
    source = make(tmp_path / 'tmp' / 'old.sh', 10)
    quarantine_dir = tmp_path / 'tmp' / 'q'
    args = {'paths': {str(tmp_path / 'tmp'): {'min_age_days': 7}}, 'allow': ALLOW,
            'quarantine': True, 'quarantine_dir': str(quarantine_dir), 'docker': False}
    first = run_main(monkeypatch, args, False)
    assert first['changed'] is True and not source.exists()
    assert first['docker'] == {'available': False, 'dangling_images': 0,
                               'dangling_bytes': 0, 'exited_containers': []}
    second = run_main(monkeypatch, args, False)
    assert second['changed'] is False and second['strays'] == []


def test_main_report_only_is_unchanged(tmp_path, monkeypatch, fake_docker):
    make(tmp_path / 'tmp' / 'old.sh', 10)
    args = {'paths': {str(tmp_path / 'tmp'): {'min_age_days': 7}}, 'allow': ALLOW}
    result = run_main(monkeypatch, args, False)
    assert result['changed'] is False
    assert len(result['strays']) == 1 and result['quarantined'] == []


def test_quarantine_across_filesystems_keeps_owner_and_times(tmp_path, monkeypatch):
    import errno
    tree = make(tmp_path / 'home' / 'tree', 10, directory=True)
    inner = make(tree / 'sub' / 'f', 10)
    (tree / 'link').symlink_to('sub/f')
    single = make(tmp_path / 'home' / 'single', 10)
    real_rename = os.rename

    def rename(src, dst, *args, **kwargs):
        if str(src).startswith(str(tmp_path / 'home')):
            raise OSError(errno.EXDEV, 'Invalid cross-device link')
        return real_rename(src, dst, *args, **kwargs)

    chowned = []
    monkeypatch.setattr(hygiene_scan.os, 'rename', rename)
    monkeypatch.setattr(hygiene_scan.os, 'chown',
                        lambda path, uid, gid, **kw: chowned.append((str(path), uid, gid)))
    target = tmp_path / 'q' / 'run'
    moved, skipped = quarantine([stray(tree), stray(single)], str(target), False)
    assert skipped == [] and len(moved) == 2
    dest_tree = target / str(tree).lstrip('/')
    assert (dest_tree / 'sub' / 'f').read_bytes() == b'x'
    assert os.readlink(dest_tree / 'link') == 'sub/f'
    assert (dest_tree / 'sub' / 'f').stat().st_mtime == NOW - 10 * DAY
    assert not tree.exists() and not single.exists()
    owned = {path for path, uid, gid in chowned if uid == os.getuid()}
    for path in (dest_tree, dest_tree / 'sub', dest_tree / 'sub' / 'f', dest_tree / 'link',
                 target / str(single).lstrip('/')):
        assert str(path) in owned
