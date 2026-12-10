# Changelog

## 0.1.0

- Roles `ceph_config`, `tuned`, `auditd` and `auto_upgrades`.
- Playbooks of the same names for `kolla-ansible playbook run`, with a Piri Cloud baseline.
- Variable layers: baseline, `*_common`, `*_region`, `*_host`. `null` and `{remove: x}` remove entries.
- Filters `layer_dict`, `layer_list` and `ceph_config_merge`.
