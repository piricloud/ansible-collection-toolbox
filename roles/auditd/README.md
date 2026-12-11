# auditd

Install the Linux audit daemon, record every command started from a login session and copy
the audit records to the journal so a log shipper can keep them off the host.

- **Rules as data**: `auditd_rules` is `{block-name: [auditctl rule lines]}`, written to one
  file in `rules.d` in block-name order and loaded with `augenrules --load`.
  `auditd_rules_overrides` replaces whole blocks per environment (`[]` removes a block).
- **Control settings** (`-b`, `--backlog_wait_time`, `-f`, `-r`, `-i`, `-e 2`) come from
  `auditd_control` / `auditd_immutable`. Rule blocks containing them are rejected. Failure mode 2
  (kernel panic) is not allowed.
- **Off-host copy**: the `audisp-syslog` plugin copies every record to syslog, which on
  systemd hosts lands in the journal. The role lifts journald's per-unit rate limit for auditd
  (`LogRateLimitIntervalSec=0`) before installing the package, so bursts aren't dropped.
- **Who ran it**: with a shared login account, the audit `auid` is the same for everyone.
  `auditd_sshd_log_level: VERBOSE` makes sshd log the fingerprint of the key used for each
  login. Use it to map an audit session (`ses=`) to a person or agent.
- **auditd.conf**: sets only the options you declare.
- **Verification**: after applying, checks that auditing is enabled and that every `-k` key
  declared in the rules is loaded (`auditctl -l`). It also reports the `lost` counter.

Check mode (`--check`) shows the pending changes. A host where auditd isn't installed yet
stops after the package task in check mode.

## Requirements

- Ubuntu 22.04 or 24.04 (apt). On 24.04, `audisp-syslog` comes with the `auditd` package.
- ansible-core 2.18 or newer, become.

## Role Variables

See `defaults/main.yml` and `meta/argument_specs.yml`. The main ones:

| Variable | Default | Purpose |
|---|---|---|
| `auditd_rules` | `{}` | Rule blocks |
| `auditd_rules_overrides` | `{}` | Per-environment block replacements |
| `auditd_control` | `{}` | Merged over `auditd_control_defaults` (backlog 16384, failure 1, ignore_errors) |
| `auditd_immutable` | `false` | Write `-e 2`; rule changes then need a reboot |
| `auditd_conf` | `{}` | auditd.conf options |
| `auditd_syslog_plugin` | `true` | Copy records to syslog/journal |
| `auditd_journal_rate_limit_disable` | `true` | No journald rate limit for auditd |
| `auditd_sshd_log_level` | `VERBOSE` | sshd LogLevel (`""` leaves sshd alone) |
| `auditd_verify` / `auditd_verify_fail` | `true` / `true` | Post-apply check |

## Dependencies

None.

## Example Playbook

```yaml
- hosts: all
  become: true
  roles:
    - role: piricloud.toolbox.auditd
      vars:
        auditd_rules:
          30-exec:
            - -a always,exit -F arch=b64 -S execve,execveat -F auid!=unset -k exec
            - -a always,exit -F arch=b32 -S execve,execveat -F auid!=unset -k exec
          40-identity:
            - -w /etc/passwd -p wa -k identity
            - -w /etc/sudoers.d -p wa -k privilege
        auditd_conf:
          log_format: ENRICHED
          max_log_file_action: ROTATE
          disk_full_action: SUSPEND
```

Search the records: `sudo ausearch -k exec -i --start today`,
`sudo ausearch -k exec -i --session <ses>`, `sudo aureport -x --summary`.

## Notes

- Commands that run in processes not started from a login session aren't recorded by
  `auid!=unset` rules. This includes commands typed in a `docker exec` shell: they run under
  containerd. The `docker exec` command line itself is recorded.
- root can stop auditd or change the rules unless `auditd_immutable` is set. Even then, a
  root user can reboot. Ship the records off the host quickly; stopping auditd is itself
  recorded (`DAEMON_END`, `CONFIG_CHANGE`).

## Testing

The scenarios run against a fake `auditctl`, so no containers are needed.

```bash
tests/molecule.sh auditd [<scenario>]
```

| Scenario | Covers |
|---|---|
| `default` | renders every file into a temporary root with `auditd_install` and `auditd_manage_service` off; idempotence; invalid rule blocks are rejected |

## License

Apache-2.0
