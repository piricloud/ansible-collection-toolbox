# Changelog

## 0.2.0

- Module `hygiene_scan`: reports stray top-level entries in scanned directories against an
  allowlist, dangling Docker images and exited containers; optional quarantine, purge and prune.
- Role and playbook `hygiene`, with baseline `piri_hygiene_paths` and `piri_hygiene_allow` and
  `_common`, `_region` and `_host` layers.
- Filters `hygiene_report` and `hygiene_summary`.

## 0.1.0

- Roles `ceph_config`, `tuned`, `auditd` and `auto_upgrades`.
- Playbooks of the same names for `kolla-ansible playbook run`, with a Piri Cloud baseline.
- Variable layers: baseline, `*_common`, `*_region`, `*_host`. `null` and `{remove: x}` remove entries.
- Filters `layer_dict`, `layer_list` and `ceph_config_merge`.
