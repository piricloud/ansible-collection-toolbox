# auto_upgrades

Decide in code whether a host installs updates on its own, and make sure needrestart never
restarts services behind your back.

Why: on Ubuntu 24.04 needrestart's apt hook runs in "Ubuntu mode" (`apt-pinvoke -m u`) and
restarts every service with outdated libraries after an apt or unattended-upgrades run
(LP #2055437). Hosts upgraded from 22.04 keep the old conffiles and only list; fresh installs
restart. For Kolla (`kolla-*-container.service`) and cephadm (`ceph-<fsid>@*.service`) units this
means restarting OpenStack and Ceph daemons on many hosts at once, with no security gain (the
daemons use the libraries inside their images).

- **needrestart** (`conf.d` drop-in, the package's `needrestart.conf` is not edited):
  - explicit `$nrconf{restart}` (`l` = list only by default; `a` is rejected). An explicit value
    switches off Ubuntu mode (LP #2068543, fixed in 3.6-7ubuntu4.1).
  - `auto_upgrades_needrestart_never_restart`: units never restarted, even with `needrestart -r a`.
  - `auto_upgrades_needrestart_never_restart_containers`: containers never restarted (default all).
- **unattended-upgrades**:
  - `auto_upgrades_unattended` switches the periodic run on or off: an `apt.conf.d` file sorting
    after Ubuntu's `20auto-upgrades` sets `APT::Periodic::Unattended-Upgrade`, and
    `apt-daily-upgrade.timer` is enabled/started or disabled/stopped (not masked).
  - Allowed origins and the package blacklist replace the distro lists (`#clear`).
  - `Automatic-Reboot` is always `false` and can't be overridden.
  - The settings file is written in both states, so a manual `unattended-upgrade` run follows it too.
- **Report** (read-only, also in check mode): running vs newest installed kernel, microcode,
  `/run/reboot-required`, services/containers needrestart would restart, pending (security)
  updates, timer state. `needrestart -b -r l` never restarts anything.
- **Verification** (after applying): asks `apt-config dump` and evaluates `needrestart.conf` (with
  `conf.d`) the way needrestart does, so a file sorting later that overrides ours is caught.

Nothing is restarted or rebooted by the role.

## Requirements

- Ubuntu 22.04 or 24.04 (apt, needrestart, unattended-upgrades, update-notifier-common for the
  pending-update count).
- Ansible 2.18+, become.

## Role variables

See `defaults/main.yml` and `meta/argument_specs.yml`. The main ones:

| Variable | Default | Purpose |
|---|---|---|
| `auto_upgrades_unattended` | `false` | Periodic unattended-upgrades run |
| `auto_upgrades_allowed_origins` | security, ESM infra security | Origins it may install from |
| `auto_upgrades_package_blacklist` | `[]` | Packages never upgraded unattended (regexes) |
| `auto_upgrades_unattended_options` | `{}` | Other `Unattended-Upgrade::` options |
| `auto_upgrades_needrestart_restart` | `l` | `l` or `i` |
| `auto_upgrades_needrestart_never_restart` | `[]` | Units never restarted (Perl regexes) |
| `auto_upgrades_report` / `auto_upgrades_verify` | `true` | Report / post-apply check |

## Example

```yaml
- hosts: all
  become: true
  roles:
    - role: piricloud.toolbox.auto_upgrades
      vars:
        auto_upgrades_package_blacklist: ["^docker", "^containerd", "^ceph", "^linux-"]
        auto_upgrades_needrestart_never_restart:
          - '^containerd\.service$'
          - '^docker\.(service|socket)$'
          - '^kolla-.*\.service$'
          - '^ceph-[0-9a-f-]+@.*\.service$'
```

## Testing

```bash
cd roles/auto_upgrades
molecule test -s default      # renders into a fake root, idempotence, evaluates needrestart.conf with perl
molecule test -s validation   # invalid input is rejected before anything is written
ansible-lint
```

Don't set or clear `MOLECULE_*` environment variables when running the tests: with an empty
`MOLECULE_EPHEMERAL_DIRECTORY` molecule uses the current directory as its scratch directory and
deletes it at the end of the run.

## References

- [LP #2055437](https://bugs.launchpad.net/ubuntu/+source/needrestart/+bug/2055437) – needrestart restarts services by default in unattended-upgrades (Ubuntu mode)
- [LP #2068543](https://bugs.launchpad.net/ubuntu/+source/needrestart/+bug/2068543) – explicit `$nrconf{restart}` disables Ubuntu mode
- [LP #2084571](https://bugs.launchpad.net/ubuntu/+source/needrestart/+bug/2084571) – containers are not restarted from apt; systemd units are
- `apt.conf(5)` (`#clear`), unattended-upgrades `README.md` (Package-Blacklist regexes), `needrestart(1)` batch mode
