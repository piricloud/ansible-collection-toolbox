"""Filters that turn hygiene_scan results into report lines."""


def _human(size):
    if size < 1024:
        return '%d B' % size
    value = size / 1024.0
    for unit in ('KiB', 'MiB'):
        if value < 1024:
            return '%.1f %s' % (value, unit)
        value /= 1024
    return '%.1f GiB' % value


def hygiene_report(result):
    """Report lines for one host; empty when there is nothing to show."""
    lines = []
    for stray in result['strays']:
        size = ('>' if stray['size_partial'] else '') + _human(stray['size_bytes'])
        lines.append('stray        %s  %s  %s  %s  %dd'
                     % (stray['path'], stray['type'], stray['owner'], size, stray['age_days']))
    for moved in result['quarantined']:
        lines.append('quarantined  %s -> %s' % (moved['path'], moved['dest']))
    for skipped in result['skipped']:
        lines.append('skipped      %s: %s' % (skipped['path'], skipped['reason']))
    for path in result['purged']:
        lines.append('purged       %s' % path)
    docker = result['docker']
    if docker.get('error'):
        lines.append('docker       error: %s' % docker['error'])
    if docker['dangling_images']:
        lines.append('docker       %d dangling images, %s'
                     % (docker['dangling_images'], _human(docker['dangling_bytes'])))
    for container in docker['exited_containers']:
        lines.append('docker       exited container %s (%s, %s)'
                     % (container['name'], container['image'], container['status']))
    return lines


def hygiene_summary(hosts, hostvars):
    """One row per host that has a hygiene_result, after a header row."""
    rows = ['host  strays  quarantined  dangling_images  exited_containers']
    for host in hosts:
        result = hostvars[host].get('hygiene_result')
        if result is None:
            continue
        rows.append('%s  %d  %d  %d  %d' % (
            host, len(result['strays']), len(result['quarantined']),
            result['docker']['dangling_images'], len(result['docker']['exited_containers'])))
    return rows


class FilterModule:
    def filters(self):
        return {'hygiene_report': hygiene_report, 'hygiene_summary': hygiene_summary}
