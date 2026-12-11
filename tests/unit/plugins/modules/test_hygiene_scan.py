import os

import pytest

import hygiene_scan
from hygiene_scan import entry_size, is_allowed, scan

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
