# tuned

Install [TuneD](https://tuned-project.org/), manage custom profiles and select one profile per
host group.

- **Custom profiles as data**: each profile is `{summary, include, sections}`. `include` names a
  parent profile, which can be a stock profile from `/usr/lib/tuned` or another custom one. The
  profile holds only its own deltas, and TuneD merges it over the parent (the child's options win).
- **Per-group selection**: an ordered `tuned_group_profiles` list maps inventory groups to
  profiles, and the first group a host is in wins. A host var `tuned_profile` pins a single host.
  An ordered list is used instead of a per-group `tuned_profile`: with group_vars, the winner for
  a host in several groups (e.g. a hyperconverged node in `compute` and `storage`) would depend on
  group name order.
- **Safe reapply**: the profile is applied only when the selection or mode differs from the host,
  or a profile in its include chain changed. `tuned-adm profile` also sets manual selection
  mode, so `tuned-adm recommend` can't swap the profile later.
- **Validation before any change**: profile names, structure, include targets, include cycles,
  name clashes with stock profiles, the selected profile, and the `bootloader` plugin (rejected
  unless `tuned_allow_bootloader`).
- **Pruning**: profiles this role wrote earlier carry a marker comment. When they are no longer
  declared they are removed, but never the profile in use. Hand-made profiles are never touched.
- **tuned-main.conf**: sets only the options you declare.
- **Verification**: runs `tuned-adm verify` after applying. It reports by default; set
  `tuned_verify_fail` to fail the run on a mismatch.

Check mode (`--check`) shows the pending changes. A host whose TuneD package is not installed yet
stops after the package task in check mode.

## Requirements

- ansible-core 2.18 or newer (tested with 2.18 and 2.20).
- TuneD 2.15 or newer. Custom profiles go to `/etc/tuned/<name>/` before 2.23 and to
  `/etc/tuned/profiles/<name>/` from 2.23 on (detected from the installed package).

## Role variables

| Variable | Default | Description |
|---|---|---|
| `tuned_install` | `true` | Install `tuned_packages` and detect the profile directory from the package version. |
| `tuned_packages` | `[tuned]` | Packages; the first is the TuneD package. |
| `tuned_package_state` | `present` | `present` or `latest`. |
| `tuned_manage_service` | `true` | Enable/start the service and restart it when tuned-main.conf changes. |
| `tuned_profiles` | `{}` | `{name: {summary, include, sections: {plugin: {option: value}}}}`. |
| `tuned_profiles_overrides` | `{}` | Same shape, merged recursively (per-environment deltas). |
| `tuned_profile` | `""` | Profile for this host (host var); wins over `tuned_group_profiles`. |
| `tuned_group_profiles` | `[]` | Ordered `[{group, profile}]`; the first group the host is in wins. |
| `tuned_default_profile` | `""` | Profile for unmatched hosts; `""` leaves their active profile alone. |
| `tuned_main_conf` | `{}` | tuned-main.conf options; booleans are written as `0`/`1`. |
| `tuned_prune` | `true` | Remove undeclared profiles that carry `tuned_marker`. |
| `tuned_marker` | `Managed by Ansible (role tuned)` | Comment written into managed `tuned.conf` files. |
| `tuned_allow_bootloader` | `false` | Allow the `bootloader` plugin (kernel command line). |
| `tuned_verify` / `tuned_verify_fail` / `tuned_verify_ignore_missing` | `true` / `false` / `true` | `tuned-adm verify [--ignore-missing]` after applying; fail on mismatch only if asked. |
| `tuned_profiles_dir` | `""` | Custom profile directory; `""` = detect. Required with `tuned_install: false`. |
| `tuned_system_profile_dirs` | `[/usr/lib/tuned, /usr/lib/tuned/profiles]` | Stock profile directories. |
| `tuned_main_conf_path` | `/etc/tuned/tuned-main.conf` | |
| `tuned_adm_cli` | `tuned-adm` | Command, split on whitespace. |

Profile values: `true`/`false` are written as `true`/`false`, and everything else as given.
Section names are TuneD plugin names (`sysctl`, `vm`, `cpu`, `disk`, `net`, `sysfs`,
`scheduler`, `variables`, ...); see tuned.conf(5) and `/usr/lib/tuned/*/tuned.conf`.

## Things to know

- **sysctl precedence**: with `reapply_sysctl = 1` (the default), TuneD re-applies
  `/etc/sysctl.d` and `/etc/sysctl.conf` after its own `[sysctl]` values, so system files win.
  Change a sysctl at the source that already owns it (another tool or package) rather than in a
  profile. `tuned-adm verify` then reports the overridden values as mismatches.
- **Kernel command line**: the `bootloader` plugin needs `/etc/grub.d/00_tuned`. It is rejected by
  default so it can't fight with whatever owns the kernel command line.
- **Dynamic tuning**: TuneD 2.22 and newer default to `dynamic_tuning = 0`. Older packages (Ubuntu
  jammy 2.15, noble 2.21) ship `1`. Set it in `tuned_main_conf` for consistent static tuning.
- **Upgrading across TuneD 2.23** moves the custom profile directory. Profiles left in the old
  location are not pruned automatically.

## Example playbook

```yaml
- hosts: baremetal
  become: true
  gather_facts: false
  roles:
    - role: piricloud.toolbox.tuned
      vars:
        tuned_profiles:
          site-base:
            summary: Site baseline
            include: throughput-performance
          site-compute:
            include: site-base
            sections:
              sysctl: {vm.swappiness: 10}
              cpu: {governor: performance}
        tuned_group_profiles:
          - {group: compute, profile: site-compute}
        # group_names never contains "all": use tuned_default_profile for the rest.
        tuned_default_profile: site-base
        tuned_main_conf:
          dynamic_tuning: false
```

## Testing

Molecule scenarios run against a fake `tuned-adm` (`molecule/resources/fake-tuned-adm`) and a
fake file tree, so no root, container or TuneD install is needed:

- `default`: render, prune, tuned-main.conf, group selection, idempotence.
- `reapply`: reapply only when the selected profile's chain changes; check mode applies nothing;
  host pin.
- `validation`: every invalid input fails before any change.

```bash
pip install ansible-core molecule ansible-lint yamllint
molecule test --all
ansible-lint
```

Run molecule from the role directory, and never set `MOLECULE_EPHEMERAL_DIRECTORY` to an empty
value. Molecule then uses the role directory as its scratch directory, and its cleanup deletes
the role's files.

## References

- TuneD profile format, `include=`: tuned.conf(5),
  <https://github.com/redhat-performance/tuned/blob/v2.21.0/man/tuned.conf.5>
- `reapply_sysctl`, `dynamic_tuning`: tuned-main.conf(5),
  <https://github.com/redhat-performance/tuned/blob/v2.21.0/man/tuned-main.conf.5> and
  <https://github.com/redhat-performance/tuned/blob/v2.21.0/tuned-main.conf>
- `tuned-adm active|profile|profile_mode|verify`: tuned-adm(8),
  <https://github.com/redhat-performance/tuned/blob/v2.21.0/man/tuned-adm.8>
- TuneD 2.22 (dynamic tuning off by default) and 2.23 (user profiles in `/etc/tuned/profiles`)
  release notes: <https://github.com/redhat-performance/tuned/releases>
- Bootloader plugin requirements (`/etc/grub.d/00_tuned`):
  <https://github.com/redhat-performance/tuned/blob/v2.21.0/tuned/plugins/plugin_bootloader.py>

## License

Apache-2.0
