import os

import pytest

import hygiene_scan
from hygiene_scan import entry_size, is_allowed, purge, quarantine, run_dir, scan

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
