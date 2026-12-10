# ceph_config

Declaratively manage the settings of a running Ceph cluster:

- **`ceph config` options** in the monitor configuration database: compares the declared
  value with the cluster and runs `ceph config set` only when they differ.
- **cephadm config-checks**: enables or disables them by name.
- **Ceph manager modules**: enables or disables them by name (`ceph mgr module enable|disable`).
- **Drift report**: lists options set in the cluster, and enabled mgr modules, that aren't declared
  (never removes or disables them).
- **Opt-in restarts**: restarts orchestrator services whose options changed.

Check mode (`--check`) shows the pending changes without running any mutating command.
Pending changes are printed by a debug task in every run; `--diff` adds nothing extra.
Values marked `secret: true` never appear in output, diffs or error messages.

## Requirements

- ansible-core 2.18 or newer (tested with 2.18, 2.20 and 2.21).
- Run against a host that can run the Ceph CLI with admin rights, e.g. a cephadm host with
  the `_admin` label. Use `become: true` when the keyring is readable by root only.
- Ceph with the cephadm orchestrator. CLI output formats checked against Ceph 19.2 (Squid)
  and 20.2 (Tentacle).

## Role variables

| Variable | Default | Description |
|---|---|---|
| `ceph_config_cli` | `ceph` | CLI command, split on whitespace (e.g. `cephadm shell -- ceph`). |
| `ceph_config_secret_regex` | `(?i)(password\|secret\|token\|(^\|_)key$\|access_key)` | Option names matching it are masked even without `secret: true`; `""` disables. |
| `ceph_config_settings` | `[]` | Desired options: list of `{who, option, value, secret}`. |
| `ceph_config_settings_overrides` | `[]` | Same shape; replaces entries with the same `who` + `option`, adds the rest. |
| `ceph_config_checks` | `{}` | `{check_name: true\|false}` → enable / disable. |
| `ceph_config_mgr_modules` | `{}` | `{module_name: true\|false}` → enable / disable. |
| `ceph_config_mgr_modules_overrides` | `{}` | Same shape; replaces entries of `ceph_config_mgr_modules`. |
| `ceph_config_report_drift` | `true` | Print undeclared options and enabled mgr modules. |
| `ceph_config_drift_ignore` | see `defaults/main.yml` | Regexes on `"<who> <option>"` excluded from drift (only values Ceph/cephadm write themselves, e.g. `mgr/cephadm/migration_current`, and `public_network`/`cluster_network`, which differ per cluster). |
| `ceph_config_restart` | `false` | Restart services from `ceph_config_restart_map` whose options changed. |
| `ceph_config_restart_force` | `false` | Restart every mapped service matching a declared `who`, even if nothing changed in this run. |
| `ceph_config_restart_map` | `[]` | List of `{who_regex, service}`. |

`who` is a section with an optional mask, as accepted by `ceph config set`:
`global`, `mon`, `osd`, `osd.12`, `client.rgw`, `osd/host:node1`, `osd/class:ssd`.

`exclusive: true` makes an entry the only place its option is set: the role removes the option from
every other section and mask with `ceph config rm` (shown first in `--check`). Use it when a more
specific value would otherwise win, e.g. measured per-OSD `osd.N osd_mclock_max_capacity_iops_ssd`
values overriding a `global` one. Undeclared options are never removed otherwise.

`value` may be a string, number or boolean. Booleans are written as `true`/`false`.
Comparison ignores case of booleans, numeric formatting (`3` = `3.000000`) and spaces
around commas, so values Ceph echoes back differently don't show up as changes.

Inputs are validated: missing keys, non-scalar values, duplicate `who` + `option` inside one
list, options the cluster doesn't know (`ceph config ls`, e.g. removed in a newer release), unknown
config-check names, unknown mgr modules, disabling an always-on module and enabling
a module that reports it can't run fail the run before anything is changed.

Restarts follow the changes of the current run. If options were applied in an earlier run
without a restart, use `ceph_config_restart_force=true` (or `ceph orch restart <service>`).

### Facts set by the role

| Fact | Content |
|---|---|
| `ceph_config_pending` | Changes found in this run (values of secret entries included — don't print it). |
| `ceph_config_changed_whos` | Sections changed in this run. |
| `ceph_config_drift` | `"<who> <option>"` entries set in the cluster but not declared. |
| `ceph_config_mgr_modules_drift` | Enabled mgr modules that aren't declared (always-on modules excluded). |
| `ceph_config_restart_services` | Services that need a restart for this run's changes. |

## Admin node checks

With `ceph_config_admin_checks: true`, the main entry point reads the hosts the cluster labels
`_admin` (`ceph orch host ls --label _admin`) and adds them to the in-memory group
`ceph_config_admin_nodes` (`ceph_config_admin_node_aliases` maps cluster hostnames to inventory
names). A second play runs `tasks_from: admin_node` on that group. It is read-only and checks:

- `ceph_config_admin_packages` (`cephadm`, `ceph-common`) are installed (`dpkg-query`);
- `ceph_config_admin_binaries` (`ceph`, `cephadm`) are in `PATH`;
- installed versions match the cluster (`ceph versions`): `ceph_config_admin_version_match`
  `full` (x.y.z), `release` (major) or `none`;
- the version apt would install comes from a repository matching `ceph_config_apt_repo_regex`
  (`apt-cache policy`), e.g. `download\.ceph\.com/debian-tentacle`.

Problems are printed per node (fact `ceph_config_admin_problems`) and fail the node unless
`ceph_config_admin_checks_fatal: false`. Debian/Ubuntu only.

```yaml
- name: Check Ceph admin nodes
  hosts: ceph_config_admin_nodes
  gather_facts: false
  tasks:
    - ansible.builtin.include_role:
        name: piricloud.toolbox.ceph_config
        tasks_from: admin_node
```

## Example playbook

```yaml
- name: Manage Ceph settings
  hosts: ceph_admin
  become: true
  gather_facts: false
  roles:
    - role: piricloud.toolbox.ceph_config
      vars:
        ceph_config_settings:
          - {who: global, option: mon_max_pg_per_osd, value: 300}
          - {who: osd, option: osd_mclock_profile, value: high_client_ops}
          - {who: global, option: device_failure_prediction_mode, value: local}
          - {who: client.rgw, option: rgw_keystone_url, value: "https://keystone.example.com:5000"}
          - {who: client.rgw, option: rgw_keystone_admin_password, value: "{{ vault_rgw_password }}", secret: true}
        ceph_config_checks:
          kernel_security: false
        ceph_config_mgr_modules:
          diskprediction_local: true
          restful: false
        ceph_config_restart_map:
          - {who_regex: '^client\.rgw', service: rgw.default}
```

Shared baseline plus per-cluster differences: put the baseline in `ceph_config_settings` (e.g.
`group_vars/all` of a shared inventory) and the cluster-specific entries in
`ceph_config_settings_overrides`.

Typical workflow:

```bash
ansible-playbook site.yml --check          # review pending changes and drift
ansible-playbook site.yml                  # apply
ansible-playbook site.yml -e ceph_config_restart=true   # apply and restart services whose options changed
ansible-playbook site.yml -e ceph_config_restart_force=true  # restart all mapped services (changes applied earlier)
```

## Testing

Molecule scenarios run against a fake `ceph` CLI (`molecule/resources/fake-ceph`), so no
cluster or containers are needed:

```bash
pip install ansible-core molecule ansible-lint yamllint
molecule test --all
ansible-lint
```

| Scenario | Covers |
|---|---|
| `default` | apply, overrides, exclusive entries, value normalization, idempotence, config-checks, mgr modules, drift |
| `validation` | duplicate entries, unknown option, unknown config-check, unknown / always-on / can't-run mgr module, non-scalar value, missing key |
| `check` | check mode makes no changes but reports them; secrets absent from `-vvv` output, including on failure |
| `restart` | opt-in restart of mapped services, once, and not on an unchanged rerun |
| `admin_nodes` | `_admin` discovery and aliases; missing packages/commands, version drift, wrong apt repo; fatal vs report-only |

## References

- Configuration database, `ceph config get/set/dump`, sections and masks:
  [squid](https://docs.ceph.com/en/squid/rados/configuration/ceph-conf/#monitor-configuration-database),
  [tentacle](https://docs.ceph.com/en/tentacle/rados/configuration/ceph-conf/#monitor-configuration-database)
- cephadm cluster configuration checks:
  [squid](https://docs.ceph.com/en/squid/cephadm/operations/#cluster-configuration-checks),
  [tentacle](https://docs.ceph.com/en/tentacle/cephadm/operations/#cluster-configuration-checks).
  The docs list `ls`, `status` and `disable` only; `ceph cephadm config-check enable <name>`
  exists in the CLI (`ceph cephadm config-check -h`, 19.2.3 and 20.2.4) but is undocumented.
- `ceph orch restart <service>`:
  [squid](https://docs.ceph.com/en/squid/cephadm/operations/#starting-and-stopping-daemons),
  [tentacle](https://docs.ceph.com/en/tentacle/cephadm/operations/#starting-and-stopping-daemons).
  Don't map OSD services for restart: the docs warn against restarting an OSD service on a
  running cluster.
- Mgr modules (`ceph mgr module ls|enable|disable`), section "Using modules":
  [squid](https://docs.ceph.com/en/squid/mgr/administrator/),
  [tentacle](https://docs.ceph.com/en/tentacle/mgr/administrator/).
  Always-on modules aren't documented; the role takes them from `always_on_modules` in
  `ceph mgr module ls --format json`.
- Admin nodes and the `_admin` label (`ceph orch host label add <host> _admin`), "Special host labels":
  [squid](https://docs.ceph.com/en/squid/cephadm/host-management/#special-host-labels),
  [tentacle](https://docs.ceph.com/en/tentacle/cephadm/host-management/#special-host-labels)
- Disk failure prediction (`diskprediction_local`, `device_failure_prediction_mode`), section "Enabling":
  [squid](https://docs.ceph.com/en/squid/mgr/diskprediction/),
  [tentacle](https://docs.ceph.com/en/tentacle/mgr/diskprediction/)
- RGW Keystone options (documented in spaced form, e.g. `rgw keystone url`):
  [squid](https://docs.ceph.com/en/squid/radosgw/keystone/),
  [tentacle](https://docs.ceph.com/en/tentacle/radosgw/keystone/)

## License

Apache-2.0
