# Playbooks

Each playbook runs one role with the Piri Cloud baseline (`vars/baseline.yml`), which you adjust with variable layers.

| Playbook | Role | Default hosts | Override |
|---|---|---|---|
| `auditd` | `auditd` | `baremetal` | `auditd_hosts` |
| `auto_upgrades` | `auto_upgrades` | `baremetal` | `auto_upgrades_hosts` |
| `ceph_config` | `ceph_config` | `ceph-admin` | `ceph_config_hosts` |
| `hygiene` | `hygiene` | `baremetal` | `hygiene_hosts` |
| `tuned` | `tuned` | `baremetal` | `tuned_hosts` |

## Requirements

- Kolla-Ansible with [kolla-ansible-plugin-playbooks](https://pypi.org/project/kolla-ansible-plugin-playbooks/)
- Inventory groups `baremetal` (Kolla default) and `ceph-admin` (you define it: hosts that have the `ceph` CLI)
- The collection in the `collections_path` of the `ansible.cfg` that kolla-ansible uses

## Register

`/etc/kolla/playbooks.yml` holds a list of entries (`name`, `path`, and optional `stages`, `enabled`, `become`, `limit`).
Relative paths are resolved against the Kolla config dir. `~` is expanded.
Use `path:` until the plugin accepts collection names.

```yaml
playbooks:
  - name: auditd
    path: <venv>/collections/ansible_collections/piricloud/toolbox/playbooks/auditd.yml
    stages: hosts
  - name: auto-upgrades
    path: <venv>/collections/ansible_collections/piricloud/toolbox/playbooks/auto_upgrades.yml
    stages: hosts
  - name: ceph-config
    path: <venv>/collections/ansible_collections/piricloud/toolbox/playbooks/ceph_config.yml
    stages: ceph
  - name: hygiene
    path: <venv>/collections/ansible_collections/piricloud/toolbox/playbooks/hygiene.yml
    enabled: false   # report only when named
  - name: tuned
    path: <venv>/collections/ansible_collections/piricloud/toolbox/playbooks/tuned.yml
    stages: hosts
```

```bash
kolla-ansible playbook run tuned -i inventory --check
```

Always run `--check` first. Applying changes needs your approval.

## Variable layers

Each layer overrides the one above it.

| Layer | Name pattern | Where |
|---|---|---|
| Baseline | `piri_*` | `vars/baseline.yml` (do not edit) |
| Common | `<x>_common` | `globals.yml` |
| Region | `<x>_region` | inventory `group_vars` |
| Host | `<x>_host` | host vars (only `auto_upgrades_unattended_host`, `hygiene_paths_host`, `hygiene_allow_host`, and `tuned_profile` to pin a profile) |

`<x>` is `auditd_conf`, `auditd_rules`, `auto_upgrades_allowed_origins`, `auto_upgrades_needrestart_never_restart`, `auto_upgrades_package_blacklist`, `ceph_config`, `ceph_config_checks`, `ceph_config_mgr_modules`, `hygiene_allow`, `hygiene_paths`, `tuned_main_conf`, `tuned_profiles`.
`auto_upgrades_unattended` has common, region and host layers.
`tuned_group_profiles_region` replaces the baseline `piri_tuned_group_profiles` as a whole.
Role variables that `vars/layers.yml` does not set (e.g. `auditd_sshd_log_level`, `ceph_config_admin_node_aliases`, `ceph_config_apt_repo_regex`) are set in inventory or `globals.yml` as usual.

Do not set the role input names (`auditd_rules`, `ceph_config_settings`, `tuned_profiles`, ...) anywhere.
In `globals.yml` they replace the whole baseline (extra vars). In inventory they are silently ignored (the play's `vars_files` win). Use the layer names.
`<role>_hosts` and `<role>_serial` are evaluated at play level. Set them in `globals.yml` or with `-e`, not in inventory.

Hyperconverged hosts: the default `tuned_group_profiles` picks the first matching group (storage, compute, control), so they get `piri-storage`.
Set `tuned_group_profiles_region` with `{group: <your hci group>, profile: piri-hci}` first.

## Remove baseline entries

Removal means "no longer managed", not "reset".
The cluster, config files and services keep their current state: Ceph settings show up in the drift report,
`auditd.conf` and `tuned-main.conf` lines stay, and a removed mgr module or config check stays as it is (a module stays enabled and shows as drift).

- Dict key: set it to `null` (TuneD profiles: at any depth).
- List item: add `{remove: <item>}`.
- auditd block: set it to `null` in any layer. `[]` also works and renders nothing.
- Ceph setting: add the `who` and `option` with `value: null`.

```yaml
tuned_profiles_region:
  piri-hci:
    sections:
      sysctl:
        net.ipv4.tcp_rmem: null
auto_upgrades_package_blacklist_common:
  - {remove: ^maas}
```

## Ceph RGW with Keystone

The Keystone settings for RGW apply only when `enable_ceph_rgw` is true.
Set `ceph_config_rgw_keystone: false` to skip them. They need `ceph_rgw_keystone_password`.
`rgw_keystone_url` is `http://<internal VIP>:5000`. With internal TLS, override it in `ceph_config_common`.
