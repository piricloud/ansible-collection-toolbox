import pytest
from ansible.errors import AnsibleFilterError

from ceph_config import ceph_config_merge


def entry(option, value):
    return {'who': 'osd', 'option': option, 'value': value}


def test_merge_null_removes():
    settings = [entry('a', 1), entry('b', 2)]
    assert ceph_config_merge(settings, [entry('b', None)]) == [entry('a', 1)]


def test_merge_null_in_settings_rejected():
    with pytest.raises(AnsibleFilterError, match='must be a scalar'):
        ceph_config_merge([entry('a', None)], [])


def test_merge_null_absent_option():
    settings = [entry('a', 1)]
    assert ceph_config_merge(settings, [entry('z', None)]) == settings
