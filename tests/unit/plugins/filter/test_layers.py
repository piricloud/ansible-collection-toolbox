import pytest
from ansible.errors import AnsibleFilterError

from layers import layer_dict, layer_list


def test_dict_later_wins():
    assert layer_dict([{'a': 1, 'b': 1}, {'b': 2}]) == {'a': 1, 'b': 2}


def test_dict_null_removes():
    assert layer_dict([{'a': 1, 'b': 1}, {'b': None}]) == {'a': 1}


def test_dict_recursive_null_removes_nested():
    layers = [{'p': {'s': {'x': 1, 'y': 2}}}, {'p': {'s': {'y': None}}}]
    assert layer_dict(layers, recursive=True) == {'p': {'s': {'x': 1}}}


def test_dict_non_recursive_replaces_nested():
    layers = [{'p': {'x': 1, 'y': 2}}, {'p': {'y': 3}}]
    assert layer_dict(layers) == {'p': {'y': 3}}


def test_dict_none_layers():
    assert layer_dict([{'a': 1}, None, {}]) == {'a': 1}


def test_remove_absent_dict_key():
    assert layer_dict([{'a': 1}, {'z': None}]) == {'a': 1}


def test_dict_rejects_other_types():
    with pytest.raises(AnsibleFilterError, match='layer 1'):
        layer_dict([{'a': 1}, ['x']])


def test_list_concat_dedupe():
    assert layer_list([['^a', '^b'], ['^b', '^c']]) == ['^a', '^b', '^c']


def test_list_remove():
    assert layer_list([['^a', '^maas'], [{'remove': '^maas'}]]) == ['^a']


def test_remove_absent_list_item():
    assert layer_list([['^a'], [{'remove': '^x'}]]) == ['^a']


def test_list_readd_after_remove():
    layers = [['^a'], [{'remove': '^a'}], ['^a']]
    assert layer_list(layers) == ['^a']


def test_list_dict_items_kept():
    assert layer_list([[{'a': 1}], [{'a': 1}, {'a': 2}]]) == [{'a': 1}, {'a': 2}]


def test_list_none_layers():
    assert layer_list([['^a'], None]) == ['^a']


def test_list_rejects_other_types():
    with pytest.raises(AnsibleFilterError, match='layer 0'):
        layer_list([{'a': 1}])
