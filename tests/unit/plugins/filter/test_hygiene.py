from hygiene import hygiene_report, hygiene_summary

NO_DOCKER = {'available': False, 'dangling_images': 0, 'dangling_bytes': 0, 'exited_containers': []}


def result(**kwargs):
    base = {'strays': [], 'quarantined': [], 'skipped': [], 'purged': [], 'docker': NO_DOCKER}
    base.update(kwargs)
    return base


def test_report_empty_when_clean():
    assert hygiene_report(result()) == []


def test_report_lines():
    stray = {'path': '/root/a b', 'type': 'file', 'owner': 'root', 'size_bytes': 1536,
             'size_partial': False, 'age_days': 12}
    tree = {'path': '/tmp/d', 'type': 'dir', 'owner': 'ubuntu', 'size_bytes': 3 * 1024 ** 3,
            'size_partial': True, 'age_days': 40}
    docker = {'available': True, 'dangling_images': 2, 'dangling_bytes': 2 * 1024 ** 2,
              'exited_containers': [{'name': 'old', 'image': 'img:1', 'status': 'Exited (0)'}]}
    lines = hygiene_report(result(
        strays=[stray, tree],
        quarantined=[{'path': '/root/a b', 'dest': '/q/run/root/a b'}],
        skipped=[{'path': '/tmp/d', 'reason': 'mount point'}],
        purged=['/q/old'],
        docker=docker))
    assert lines == [
        'stray        /root/a b  file  root  1.5 KiB  12d',
        'stray        /tmp/d  dir  ubuntu  >3.0 GiB  40d',
        'quarantined  /root/a b -> /q/run/root/a b',
        'skipped      /tmp/d: mount point',
        'purged       /q/old',
        'docker       2 dangling images, 2.0 MiB',
        'docker       exited container old (img:1, Exited (0))',
    ]


def test_report_docker_error():
    docker = dict(NO_DOCKER, error='Cannot connect')
    assert hygiene_report(result(docker=docker)) == ['docker       error: Cannot connect']


def test_summary_rows_skip_hosts_without_result():
    hostvars = {'hv01': {'hygiene_result': result(strays=[{}, {}])},
                'hv02': {},
                'cn01': {'hygiene_result': result(quarantined=[{}], docker=dict(
                    NO_DOCKER, dangling_images=3, exited_containers=[{}]))}}
    assert hygiene_summary(['hv01', 'hv02', 'cn01'], hostvars) == [
        'host  strays  quarantined  dangling_images  exited_containers',
        'hv01  2  0  0  0',
        'cn01  0  1  3  1',
    ]
