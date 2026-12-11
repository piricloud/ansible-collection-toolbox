# piricloud.toolbox

Ansible collection by [Piri Cloud](https://piri.cloud) for Ubuntu hosts that run Kolla-Ansible OpenStack and cephadm Ceph.

## Included content

### Roles

| Role | Purpose |
|---|---|
| [`auditd`](roles/auditd/README.md) | Record login session commands and copy audit records to the journal |
| [`auto_upgrades`](roles/auto_upgrades/README.md) | Control unattended-upgrades and stop needrestart from restarting services |
| [`ceph_config`](roles/ceph_config/README.md) | Manage Ceph config options, config-checks and mgr modules |
| [`hygiene`](roles/hygiene/README.md) | Report stray files and Docker leftovers, and optionally quarantine the files |
| [`tuned`](roles/tuned/README.md) | Manage TuneD profiles and select one per host group |

### Playbooks

`auditd`, `auto_upgrades`, `ceph_config`, `hygiene`, `tuned`: one per role, each with the Piri Cloud baseline.
See [playbooks/README.md](playbooks/README.md).

### Modules

- `hygiene_scan`: scan, quarantine and purge for the `hygiene` role

### Filters

- `ceph_config_*`: used by the `ceph_config` role
- `hygiene_report`, `hygiene_summary`: used by the `hygiene` role
- `layer_dict`, `layer_list`: merge the variable layers in the playbooks

## Requirements

- ansible-core 2.18 or newer
- Ubuntu 22.04 or 24.04

## Install

`requirements.yml`:

```yaml
collections:
  - name: https://github.com/piricloud/ansible-collection-toolbox.git
    type: git
    version: v0.2.0
```

```bash
ansible-galaxy collection install -r requirements.yml -p $VIRTUAL_ENV/collections
```

Install into a directory that your `collections_path` covers (default `~/.ansible/collections`).

## Tests

```bash
pytest tests/unit
tests/molecule.sh [<role> [<scenario>]]
```

No containers are needed: the scenarios use fake CLIs.
Never set `MOLECULE_EPHEMERAL_DIRECTORY` to an empty value: molecule then uses the current directory as its scratch directory and deletes it at the end of the run.

## License

Apache-2.0
