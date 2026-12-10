"""Filters that combine configuration layers and let a later layer remove entries."""

from ansible.errors import AnsibleFilterError


def _layers(layers, kind, name):
    result = []
    for index, layer in enumerate(layers):
        if layer is None:
            layer = kind()
        elif not isinstance(layer, kind):
            raise AnsibleFilterError(
                "%s: layer %d must be a %s or null, got %s"
                % (name, index, kind.__name__, type(layer).__name__))
        result.append(layer)
    return result


def _merge(base, layer, recursive):
    for key, value in layer.items():
        if recursive and isinstance(value, dict) and isinstance(base.get(key), dict):
            base[key] = _merge(base[key], value, True)
        elif recursive and isinstance(value, dict):
            base[key] = _merge({}, value, True)
        else:
            base[key] = value
    return base


def _drop_nulls(data):
    return {k: _drop_nulls(v) if isinstance(v, dict) else v
            for k, v in data.items() if v is not None}


def layer_dict(layers, recursive=False):
    """Combine dicts left to right; a null value removes the key."""
    merged = {}
    for layer in _layers(layers, dict, "layer_dict"):
        _merge(merged, layer, recursive)
        if not recursive:
            merged = {k: v for k, v in merged.items() if v is not None}
    return _drop_nulls(merged) if recursive else merged


def _is_removal(item):
    return isinstance(item, dict) and list(item) == ["remove"]


def layer_list(layers):
    """Concatenate lists; `{'remove': x}` drops every earlier item equal to x."""
    result = []
    for layer in _layers(layers, list, "layer_list"):
        for item in layer:
            if _is_removal(item):
                result = [r for r in result if r != item["remove"]]
            elif item not in result:
                result.append(item)
    return result


class FilterModule:
    def filters(self):
        return {"layer_dict": layer_dict, "layer_list": layer_list}
