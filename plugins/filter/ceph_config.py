"""Filters used by the ceph_config role."""

import re

from ansible.errors import AnsibleFilterError

SCALARS = (str, int, float, bool)


def _key(entry):
    return "%s %s" % (entry["who"], entry["option"])


def _check_list(entries, name, allow_null=False):
    seen = set()
    for entry in entries:
        if not isinstance(entry.get("who"), str) or not entry["who"]:
            raise AnsibleFilterError("%s: every entry needs a 'who'" % name)
        if not isinstance(entry.get("option"), str) or not entry["option"]:
            raise AnsibleFilterError("%s: every entry needs an 'option'" % name)
        value = entry.get("value")
        if not (allow_null and value is None) and not isinstance(value, SCALARS):
            raise AnsibleFilterError(
                "%s: value of '%s' must be a scalar (string, number or boolean)"
                % (name, _key(entry)))
        if _key(entry) in seen:
            raise AnsibleFilterError(
                "%s: duplicate entry for '%s'" % (name, _key(entry)))
        seen.add(_key(entry))


def ceph_config_merge(settings, overrides):
    """Validate both lists and return settings with overrides applied."""
    _check_list(settings, "ceph_config_settings")
    _check_list(overrides, "ceph_config_settings_overrides", allow_null=True)
    merged = {_key(e): e for e in settings}
    merged.update({_key(e): e for e in overrides})
    return [e for e in merged.values() if e["value"] is not None]


def ceph_config_unknown_options(effective, known):
    """`<who> <option>` entries whose option the cluster doesn't know (`ceph config ls`)."""
    known = set(known)
    return sorted(_key(e) for e in effective if e["option"] not in known)


def ceph_config_value(value):
    """Return the string passed to `ceph config set`."""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value).strip()


def ceph_config_normalize(value):
    """Canonical form used only for comparing desired and current values."""
    text = ceph_config_value(value)
    if text.lower() in ("true", "false"):
        return text.lower()
    try:
        number = float(text)
    except ValueError:
        return ",".join(part.strip() for part in text.split(","))
    return str(int(number)) if number.is_integer() else repr(number)


def _current(dump):
    current = {}
    for entry in dump:
        who = entry["section"]
        if entry.get("mask"):
            who = "%s/%s" % (who, entry["mask"])
        current["%s %s" % (who, entry["name"])] = entry["value"]
    return current


def ceph_config_pending(effective, dump, secret_regex=None):
    """Entries whose value differs from the cluster (or that are unset).

    An entry is treated as secret when flagged `secret: true` or when its
    option name matches `secret_regex`.
    """
    current = _current(dump)
    secret_pattern = re.compile(secret_regex) if secret_regex else None
    pending = []
    for entry in effective:
        old = current.get(_key(entry))
        if old is not None and ceph_config_normalize(old) == ceph_config_normalize(entry["value"]):
            continue
        pending.append({
            "who": entry["who"],
            "option": entry["option"],
            "value": ceph_config_value(entry["value"]),
            "current": old,
            "secret": bool(entry.get("secret", False)) or bool(
                secret_pattern and secret_pattern.search(entry["option"])),
        })
    return pending


def ceph_config_removals(effective, dump):
    """Entries to `ceph config rm` so that `exclusive` declarations apply.

    For every declared entry with `exclusive: true`, the same option set under any
    other section or mask is returned as {who, option}.
    """
    exclusive = {e["option"]: _key(e) for e in effective if e.get("exclusive")}
    removals = []
    for key in sorted(_current(dump)):
        who, _, option = key.rpartition(" ")
        if option in exclusive and key != exclusive[option]:
            removals.append({"who": who, "option": option})
    return removals


def ceph_config_describe(pending):
    """Human-readable change lines; secret values are masked."""
    lines = []
    for entry in pending:
        if entry["secret"]:
            old = "***" if entry["current"] is not None else "(unset)"
            new = "***"
        else:
            old = entry["current"] if entry["current"] is not None else "(unset)"
            new = entry["value"]
        lines.append("%s %s: %s -> %s" % (entry["who"], entry["option"], old, new))
    return lines


def ceph_config_drift(dump, effective, ignore):
    """`<who> <option>` keys set in the cluster but not declared."""
    declared = {_key(e) for e in effective}
    patterns = [re.compile(p) for p in ignore]
    return sorted(
        key for key in _current(dump)
        if key not in declared and not any(p.search(key) for p in patterns))


def ceph_config_restarts(changed_whos, restart_map):
    """Services to restart for the changed `who` values, each once."""
    services = []
    for item in restart_map:
        pattern = re.compile(item["who_regex"])
        if any(pattern.search(who) for who in changed_whos) and item["service"] not in services:
            services.append(item["service"])
    return services


def ceph_config_checks_pending(desired, current):
    """Config-checks whose status differs: list of {name, action, status}."""
    pending = []
    for name, enabled in desired.items():
        status = "enabled" if enabled else "disabled"
        if current.get(name) != status:
            pending.append({"name": name, "status": status,
                            "action": "enable" if enabled else "disable"})
    return pending


def _modules(ls):
    always_on = ls.get("always_on_modules", [])
    if isinstance(always_on, dict):  # older releases: {release: [names]}
        always_on = sorted({m for names in always_on.values() for m in names})
    disabled = {m["name"]: m for m in ls.get("disabled_modules", [])}
    return set(always_on), set(ls.get("enabled_modules", [])), disabled


def ceph_config_modules_errors(desired, ls):
    """Problems with the declared mgr modules (names only, no values)."""
    always_on, enabled, disabled = _modules(ls)
    known = always_on | enabled | set(disabled)
    errors = []
    for name, enable in sorted(desired.items()):
        if name not in known:
            errors.append("unknown mgr module '%s'; known: %s" % (name, ", ".join(sorted(known))))
        elif not enable and name in always_on:
            errors.append("mgr module '%s' is always-on and cannot be disabled" % name)
        elif enable and name in disabled and not disabled[name].get("can_run", True):
            errors.append("mgr module '%s' cannot run: %s" % (name, disabled[name].get("error_string", "")))
    return errors


def ceph_config_modules_pending(desired, ls):
    """Mgr modules whose state differs: list of {name, action, status}."""
    always_on, enabled, _ = _modules(ls)
    pending = []
    for name, enable in sorted(desired.items()):
        is_enabled = name in enabled or name in always_on
        if bool(enable) != is_enabled:
            pending.append({"name": name,
                            "action": "enable" if enable else "disable",
                            "status": "enabled" if enable else "disabled"})
    return pending


def ceph_config_modules_drift(desired, ls):
    """Enabled mgr modules that are not declared (always-on modules excluded)."""
    _, enabled, _ = _modules(ls)
    return sorted(enabled - set(desired))


def ceph_config_cluster_versions(versions):
    """Ceph versions running in the cluster, from `ceph versions --format json`."""
    found = set()
    for key in versions.get("overall", {}):
        match = re.search(r"ceph version (\S+)", key)
        if match:
            found.add(match.group(1))
    return sorted(found)


def ceph_config_admin_nodes(hosts, aliases):
    """Inventory names and addresses of `ceph orch host ls` entries (aliases map names)."""
    return [{"name": aliases.get(h["hostname"], h["hostname"]), "addr": h.get("addr", "")}
            for h in hosts]


def _upstream(version):
    version = version.split(":", 1)[-1]
    return version.rsplit("-", 1)[0] if "-" in version else version


def _policy_candidate(policy):
    """(candidate version, [origins]) from `apt-cache policy <pkg>` output."""
    candidate, origins, current = None, {}, None
    in_table = False
    for line in policy.splitlines():
        stripped = line.strip()
        if stripped.startswith("Candidate:"):
            candidate = stripped.split(":", 1)[1].strip()
        elif stripped.startswith("Version table:"):
            in_table = True
        elif in_table and stripped:
            tokens = stripped.split()
            if tokens[0].isdigit() and len(tokens) > 1:
                known = origins.setdefault(current, []) if current is not None else []
                if current is not None and tokens[1] != "/var/lib/dpkg/status" \
                        and tokens[1] not in known:
                    known.append(tokens[1])
            else:
                current = tokens[1] if tokens[0] == "***" else tokens[0]
    if not candidate or candidate == "(none)":
        return None, []
    return candidate, origins.get(candidate, [])


def ceph_config_admin_problems(packages, binaries, policies, cluster_versions,
                               repo_regex="", version_match="full"):
    """Problems on an admin node, one line each.

    packages: {pkg: {rc, stdout}} from `dpkg-query -W -f='${Status}|${Version}'`
    binaries: {name: rc} from `command -v`
    policies: {pkg: stdout} from `apt-cache policy`
    """
    problems = []
    majors = {v.split(".")[0] for v in cluster_versions}
    for pkg, result in sorted(packages.items()):
        status, _, version = result.get("stdout", "").partition("|")
        if result.get("rc") != 0 or "installed" not in status.split():
            problems.append("%s: package not installed" % pkg)
            continue
        upstream = _upstream(version)
        if version_match == "full" and upstream not in cluster_versions or \
                version_match == "release" and upstream.split(".")[0] not in majors:
            problems.append("%s: installed %s, cluster runs %s"
                            % (pkg, version, ", ".join(cluster_versions)))
    for name, rc in sorted(binaries.items()):
        if rc != 0:
            problems.append("%s: command not found" % name)
    if repo_regex:
        pattern = re.compile(repo_regex)
        for pkg, policy in sorted(policies.items()):
            candidate, origins = _policy_candidate(policy)
            if candidate is None:
                problems.append("%s: no apt repository offers this package" % pkg)
            elif not any(pattern.search(o) for o in origins):
                problems.append("%s: apt would install %s from %s, expected repo matching %s"
                                % (pkg, candidate, ", ".join(origins) or "(unknown)", repo_regex))
    return problems


class FilterModule:
    def filters(self):
        return {
            "ceph_config_merge": ceph_config_merge,
            "ceph_config_cluster_versions": ceph_config_cluster_versions,
            "ceph_config_admin_nodes": ceph_config_admin_nodes,
            "ceph_config_admin_problems": ceph_config_admin_problems,
            "ceph_config_unknown_options": ceph_config_unknown_options,
            "ceph_config_pending": ceph_config_pending,
            "ceph_config_removals": ceph_config_removals,
            "ceph_config_describe": ceph_config_describe,
            "ceph_config_drift": ceph_config_drift,
            "ceph_config_restarts": ceph_config_restarts,
            "ceph_config_checks_pending": ceph_config_checks_pending,
            "ceph_config_modules_errors": ceph_config_modules_errors,
            "ceph_config_modules_pending": ceph_config_modules_pending,
            "ceph_config_modules_drift": ceph_config_modules_drift,
        }
