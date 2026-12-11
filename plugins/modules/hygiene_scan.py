#!/usr/bin/python
# Copyright: Piri Cloud
# Apache License 2.0 (see LICENSE)

DOCUMENTATION = r"""
module: hygiene_scan
short_description: Report stray files and Docker leftovers, and optionally quarantine the files
description:
  - Lists the top-level entries of the given directories that no allowlist block allows and that
    are at least the directory's minimum age old. Symlinks are not followed and file contents are
    never read.
  - With O(quarantine), moves those entries to a timestamped run directory under O(quarantine_dir),
    keeping their original absolute path, and deletes run directories older than O(purge_days).
  - Reports dangling Docker images and exited containers, and can prune dangling images.
  - Supports check mode; then nothing is moved, deleted or pruned.
version_added: 0.2.0
author: Piri Cloud
options:
  paths:
    description:
      - Directories to scan (glob patterns) mapped to C({min_age_days: N}). Entries younger than
        N days (by mtime) are skipped.
    type: dict
    required: true
  allow:
    description:
      - Allowlist blocks, name mapped to C({paths: [glob, ...], names: [pattern, ...]}). An entry is
        allowed when a block's C(paths) matches its directory and a C(names) pattern matches its name
        (fnmatch, case-sensitive).
    type: dict
    required: true
  quarantine:
    description: Move stray entries to O(quarantine_dir) and purge old run directories.
    type: bool
    default: false
  quarantine_dir:
    description: Where quarantine run directories are created. Never scanned.
    type: path
    default: /var/lib/piri-hygiene/quarantine
  purge_days:
    description: With O(quarantine), delete run directories older than this. C(0) keeps them.
    type: int
    default: 30
  docker:
    description: Report dangling images and exited containers when the docker CLI exists.
    type: bool
    default: true
  docker_prune:
    description: Run C(docker image prune -f) (dangling images only). Containers are never removed.
    type: bool
    default: false
"""

EXAMPLES = r"""
- name: Report stray files in home directories and /tmp
  piricloud.toolbox.hygiene_scan:
    paths:
      /root: {min_age_days: 1}
      /home/*: {min_age_days: 1}
      /tmp: {min_age_days: 7}
    allow:
      shell:
        paths: [/root, /home/*]
        names: [.bashrc, .profile, .ssh]
      tmp-system:
        paths: [/tmp]
        names: [systemd-private-*]
"""

RETURN = r"""
strays:
  description: Entries not allowed, sorted by path.
  returned: always
  type: list
  elements: dict
  contains:
    path: {description: Absolute path., type: str}
    type: {description: "C(file), C(dir), C(link) or C(other).", type: str}
    owner: {description: Owner name, or uid when unknown., type: str}
    size_bytes: {description: Size (directories summed without following links)., type: int}
    size_partial: {description: True when the size walk was cut short., type: bool}
    mtime: {description: Modification time, ISO 8601 UTC., type: str}
    age_days: {description: Whole days since mtime., type: int}
quarantined:
  description: Entries moved (or, in check mode, that would be moved).
  returned: always
  type: list
  elements: dict
skipped:
  description: Entries that could not be moved, with the reason.
  returned: always
  type: list
  elements: dict
purged:
  description: Quarantine run directories deleted (or that would be).
  returned: always
  type: list
  elements: str
docker:
  description: Docker findings.
  returned: always
  type: dict
"""

import datetime
import errno
import fnmatch
import glob
import os
import pwd
import re
import shutil
import stat
import subprocess
import time

from ansible.module_utils.basic import AnsibleModule


def is_allowed(directory, name, allow):
    for block in allow.values():
        if any(fnmatch.fnmatch(directory, p) for p in block.get('paths', [])) and \
                any(fnmatch.fnmatchcase(name, n) for n in block.get('names', [])):
            return True
    return False


def entry_size(path, cap=10000):
    try:
        info = os.lstat(path)
    except OSError:
        return 0, True
    total = info.st_size
    if not stat.S_ISDIR(info.st_mode):
        return total, False
    seen = 0
    partial = False
    stack = [path]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    seen += 1
                    if seen > cap:
                        return total, True
                    try:
                        child = entry.stat(follow_symlinks=False)
                    except OSError:
                        partial = True
                        continue
                    total += child.st_size
                    if stat.S_ISDIR(child.st_mode):
                        stack.append(entry.path)
        except OSError:
            partial = True
    return total, partial


def _kind(mode):
    if stat.S_ISLNK(mode):
        return 'link'
    if stat.S_ISDIR(mode):
        return 'dir'
    if stat.S_ISREG(mode):
        return 'file'
    return 'other'


def _owner(uid):
    try:
        return pwd.getpwuid(uid).pw_name
    except KeyError:
        return str(uid)


def scan(paths, allow, now, exclude):
    excluded = {os.path.normpath(p) for p in exclude}
    strays = []
    for pattern, settings in paths.items():
        min_age = int(settings.get('min_age_days', 0))
        for directory in sorted(glob.glob(pattern)):
            if not os.path.isdir(directory) or os.path.islink(directory):
                continue
            try:
                names = os.listdir(directory)
            except OSError:
                continue
            for name in names:
                path = os.path.join(directory, name)
                if os.path.normpath(path) in excluded or is_allowed(directory, name, allow):
                    continue
                try:
                    info = os.lstat(path)
                except OSError:
                    continue
                age = int((now - info.st_mtime) // 86400)
                if age < min_age:
                    continue
                size, partial = entry_size(path)
                strays.append({
                    'path': path,
                    'type': _kind(info.st_mode),
                    'owner': _owner(info.st_uid),
                    'size_bytes': size,
                    'size_partial': partial,
                    'mtime': datetime.datetime.fromtimestamp(info.st_mtime, datetime.timezone.utc)
                    .strftime('%Y-%m-%dT%H:%M:%SZ'),
                    'age_days': age,
                })
    return sorted(strays, key=lambda s: s['path'])


def run_dir(quarantine_dir, now, check):
    stamp = datetime.datetime.fromtimestamp(now, datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    path = os.path.join(quarantine_dir, stamp)
    suffix = 0
    while os.path.lexists(path):
        suffix += 1
        path = os.path.join(quarantine_dir, '%s-%d' % (stamp, suffix))
    if not check:
        os.makedirs(quarantine_dir, mode=0o700, exist_ok=True)
        os.mkdir(path, 0o700)
    return path


def _lchown_like(src, dst):
    info = os.lstat(src)
    os.chown(dst, info.st_uid, info.st_gid, follow_symlinks=False)


def _move(src, dst):
    """Rename, or copy (keeping owner, mode and times) and remove across filesystems."""
    try:
        os.rename(src, dst)
        return
    except OSError as error:
        if error.errno != errno.EXDEV:
            raise
    if os.path.isdir(src) and not os.path.islink(src):
        shutil.copytree(src, dst, symlinks=True)
        for root, dirs, files in os.walk(src):
            for name in [''] + dirs + files:
                path = os.path.join(root, name) if name else root
                _lchown_like(path, os.path.normpath(os.path.join(dst, os.path.relpath(path, src))))
        shutil.rmtree(src)
    else:
        shutil.copy2(src, dst, follow_symlinks=False)
        _lchown_like(src, dst)
        os.unlink(src)


def quarantine(strays, target, check):
    moved, skipped = [], []
    for item in strays:
        path = item['path']
        dest = os.path.join(target, path.lstrip('/'))
        if not os.path.lexists(path):
            skipped.append({'path': path, 'reason': 'no longer exists'})
            continue
        if os.path.ismount(path):
            skipped.append({'path': path, 'reason': 'mount point'})
            continue
        if not check:
            try:
                os.makedirs(os.path.dirname(dest), mode=0o700, exist_ok=True)
                _move(path, dest)
            except OSError as error:
                skipped.append({'path': path, 'reason': str(error)})
                continue
        moved.append({'path': path, 'dest': dest})
    return moved, skipped


def purge(quarantine_dir, days, now, check):
    if days <= 0 or not os.path.isdir(quarantine_dir):
        return []
    purged = []
    for name in sorted(os.listdir(quarantine_dir)):
        path = os.path.join(quarantine_dir, name)
        try:
            info = os.lstat(path)
        except OSError:
            continue
        if stat.S_ISDIR(info.st_mode) and now - info.st_mtime > days * 86400:
            if not check:
                shutil.rmtree(path)
            purged.append(path)
    return purged


_UNITS = {'B': 1, 'kB': 1000, 'KB': 1000, 'MB': 1000 ** 2, 'GB': 1000 ** 3, 'TB': 1000 ** 4}


def _size(text):
    match = re.fullmatch(r'([0-9.]+)\s*([kKMGT]?B)', text.strip())
    return int(round(float(match.group(1)) * _UNITS[match.group(2)])) if match else 0


def _docker(cli, *args):
    return subprocess.run([cli] + list(args), capture_output=True, text=True, check=False)


def docker_report(cli):
    report = {'available': False, 'dangling_images': 0, 'dangling_bytes': 0, 'exited_containers': []}
    if cli is None:
        return report
    images = _docker(cli, 'images', '-f', 'dangling=true', '--format', '{{.ID}} {{.Size}}')
    containers = _docker(cli, 'ps', '-a', '-f', 'status=exited', '-f', 'status=created',
                         '--format', '{{.Names}}\t{{.Image}}\t{{.Status}}')
    for result in (images, containers):
        if result.returncode != 0:
            report['error'] = result.stderr.strip()
            return report
    sizes = {}
    for line in images.stdout.splitlines():
        if line.strip():
            image_id, _, size = line.partition(' ')
            sizes[image_id] = _size(size)
    report.update(available=True, dangling_images=len(sizes), dangling_bytes=sum(sizes.values()))
    for line in containers.stdout.splitlines():
        if line.strip():
            name, image, status = (line.split('\t') + ['', ''])[:3]
            report['exited_containers'].append({'name': name, 'image': image, 'status': status})
    return report


def docker_prune(cli, check):
    if check:
        return ''
    result = _docker(cli, 'image', 'prune', '-f')
    match = re.search(r'Total reclaimed space:\s*(\S+)', result.stdout)
    return match.group(1) if match else ''


def main():
    module = AnsibleModule(
        argument_spec={
            'paths': {'type': 'dict', 'required': True},
            'allow': {'type': 'dict', 'required': True},
            'quarantine': {'type': 'bool', 'default': False},
            'quarantine_dir': {'type': 'path', 'default': '/var/lib/piri-hygiene/quarantine'},
            'purge_days': {'type': 'int', 'default': 30},
            'docker': {'type': 'bool', 'default': True},
            'docker_prune': {'type': 'bool', 'default': False},
        },
        supports_check_mode=True,
    )
    params = module.params
    check = module.check_mode
    now = time.time()

    strays = scan(params['paths'], params['allow'], now, [params['quarantine_dir']])
    moved, skipped, purged = [], [], []
    if params['quarantine']:
        if strays:
            target = run_dir(params['quarantine_dir'], now, check)
            moved, skipped = quarantine(strays, target, check)
        purged = purge(params['quarantine_dir'], params['purge_days'], now, check)

    docker = docker_report(module.get_bin_path('docker') if params['docker'] else None)
    if params['docker_prune'] and docker['available'] and docker['dangling_images']:
        docker['reclaimed'] = docker_prune(module.get_bin_path('docker'), check)
        docker['pruned'] = True

    module.exit_json(changed=bool(moved or purged or docker.get('pruned')), strays=strays,
                     quarantined=moved, skipped=skipped, purged=purged, docker=docker)


if __name__ == '__main__':
    main()
