# hygiene

Report files that people and tools leave behind on hosts, and Docker leftovers, and optionally
move the files aside.

- **What counts as a stray**: a top-level entry of a scanned directory (`hygiene_paths`, globs
  such as `/home/*`) that no allowlist block (`hygiene_allow`) allows and that is at least the
  directory's `min_age_days` old. Fresh entries are skipped, so work in progress is not reported.
- **Allowlist blocks**: `{name: {paths: [globs], names: [patterns]}}`. An entry is allowed when a
  block's `paths` matches its directory and one of its `names` matches the entry (fnmatch,
  case-sensitive).
- **Read-only by default**: only names, type, owner, size and age are read. File contents are never
  read and symlinks are never followed.
- **Quarantine** (`hygiene_quarantine: true`): strays move to
  `<hygiene_quarantine_dir>/<UTC timestamp>/<original path>`, keeping owner, mode and mtime. Mount
  points are skipped. Run directories older than `hygiene_purge_days` are deleted in the same run.
- **Docker**: dangling images and exited containers are reported. `hygiene_docker_prune: true`
  runs `docker image prune -f` (dangling images only). Containers are never removed.

Every host with findings prints its lines; a fleet summary follows. Check mode (`--check`) shows
what quarantine, purge and prune would do without changing anything.

## Requirements

- Ubuntu 22.04 or 24.04, Python 3 on the host (standard library only).
- ansible-core 2.18 or newer, become.

## Role Variables

| Variable | Default | Description |
|---|---|---|
| `hygiene_paths` | `{}` | Directories to scan (globs) → `{min_age_days: N}`. |
| `hygiene_allow` | `{}` | Allowlist blocks → `{paths: [...], names: [...]}`. |
| `hygiene_quarantine` | `false` | Move strays aside and purge old runs. |
| `hygiene_quarantine_dir` | `/var/lib/piri-hygiene/quarantine` | Quarantine root (never scanned). |
| `hygiene_purge_days` | `30` | Delete run directories older than this; `0` keeps them. |
| `hygiene_docker` | `true` | Report dangling images and exited containers. |
| `hygiene_docker_prune` | `false` | Prune dangling images. |

The collection's `hygiene` playbook fills `hygiene_paths` and `hygiene_allow` from the Piri
baseline and the `_common`/`_region`/`_host` layers.

## Dependencies

None.

## Example Playbook

```yaml
- hosts: baremetal
  become: true
  gather_facts: false
  roles:
    - role: piricloud.toolbox.hygiene
      vars:
        hygiene_paths:
          /root: {min_age_days: 1}
          /tmp: {min_age_days: 7}
        hygiene_allow:
          shell: {paths: [/root], names: [.bashrc, .profile, .ssh]}
          tmp-system: {paths: [/tmp], names: [systemd-private-*]}
```

## Notes

### Restore

```bash
sudo mv /var/lib/piri-hygiene/quarantine/<run>/<original path> <original path>
```

## Testing

The scenarios run against a fake file tree and a fake `docker`, so no containers are needed.

```bash
tests/molecule.sh hygiene [<scenario>]
```

| Scenario | Covers |
|---|---|
| `default` | report in check mode, quarantine, idempotence; a second scan finds nothing |

## License

Apache-2.0
