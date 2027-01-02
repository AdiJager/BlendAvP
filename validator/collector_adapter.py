"""Bridge to the collector helpers that still live in operators.py.

This is the only validator module that reaches into operators.py, so the
dependency on those collectors is confined to one seam.
"""


def _operators():
    """Import the operators module only when a helper is called."""
    from .. import operators
    return operators


def _gather_meshes(*args, **kwargs):
    """Delegate gathering exportable meshes."""
    return _operators()._gather_meshes(*args, **kwargs)


def _build_hierarchy(*args, **kwargs):
    """Delegate building the module hierarchy."""
    return _operators()._build_hierarchy(*args, **kwargs)


def _visibility_links(*args, **kwargs):
    """Delegate building the visibility graph."""
    return _operators()._visibility_links(*args, **kwargs)


def _collect_spawns(*args, **kwargs):
    """Delegate collecting spawn and generator specifications."""
    return _operators()._collect_spawns(*args, **kwargs)


def _resolve_player_start(*args, **kwargs):
    """Delegate resolving the single-player player start."""
    return _operators()._resolve_player_start(*args, **kwargs)


def _scene_world(*args, **kwargs):
    """Delegate finding the scene's World datablock."""
    return _operators()._scene_world(*args, **kwargs)


def _report(*args, **kwargs):
    """Delegate reporting a message to Blender and the console."""
    return _operators()._report(*args, **kwargs)


def _addressable_objects(*args, **kwargs):
    """Delegate building the switch-addressable object map."""
    return _operators()._addressable_objects(*args, **kwargs)


def _collect_global_generator(*args, **kwargs):
    """Delegate finding the Global Generator Data marker."""
    return _operators()._collect_global_generator(*args, **kwargs)


def _curve_points(*args, **kwargs):
    """Delegate reading a curve's control points."""
    return _operators()._curve_points(*args, **kwargs)


def _has_generators(*args, **kwargs):
    """Delegate checking whether the scene contains generators."""
    return _operators()._has_generators(*args, **kwargs)


def _is_door_morph_target(*args, **kwargs):
    """Delegate checking the door morph-target relationship."""
    return _operators()._is_door_morph_target(*args, **kwargs)


def _module_index_at(*args, **kwargs):
    """Delegate finding the module containing a point."""
    return _operators()._module_index_at(*args, **kwargs)


def _module_index_for(*args, **kwargs):
    """Delegate finding the module containing an object."""
    return _operators()._module_index_for(*args, **kwargs)


def _texture_uv_layer(*args, **kwargs):
    """Delegate finding the UV layer used by texture animation."""
    return _operators()._texture_uv_layer(*args, **kwargs)
