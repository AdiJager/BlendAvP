"""Shared framework and pure helpers for the level validator."""
from dataclasses import dataclass, field
from mathutils import Vector


@dataclass
class ValidationContext:
    """Inputs gathered once for one validation run."""

    context: object
    objs: list
    hierarchy: object = None
    visibility: object = None
    player_start: object = None
    spawns: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    world: object = None


@dataclass
class ValidationReport:
    """Problems and diagnostic notes produced without reporting to Blender."""

    issues: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    object_count: int = 0


@dataclass(frozen=True)
class ValidationCheck:
    """One registered validation entry and the sets it belongs to."""

    name: str
    run: object
    in_validate: bool = True
    in_layout: bool = False


def run_selected_checks(view, checks, flag):
    """Run registered checks whose boolean attribute `flag` is true."""
    problems = []
    for check in checks:
        if getattr(check, flag):
            problems.extend(check.run(view))
    return problems


def _is_module(obj):
    """Return True when the object is level geometry, not a placeable marker.

    Keep this predicate in one place: operators and the validator both ask it
    which objects count as modules.
    """
    from ..placeables import PLACEABLE_PROP

    if not (obj is not None
            and getattr(obj, "type", None) == "MESH"
            and PLACEABLE_PROP not in obj
            and getattr(obj, "rif_object_type", None) == "MODULE"):
        return False
    parent = getattr(obj, "parent", None)
    if parent is not None and getattr(parent, "rif_fragments", False):
        return False
    return True


def _module_meshes(objs):
    """Return only the objects that are modules."""
    return [obj for obj in objs if _is_module(obj)]


def _world_box(obj):
    """Return ((min), (max)) of an object's bounds in world metres, or None."""
    corners = getattr(obj, "bound_box", None)
    if not corners:
        return None
    matrix = obj.matrix_world
    xs, ys, zs = [], [], []
    for corner in corners:
        world = matrix @ Vector(corner)
        xs.append(world.x)
        ys.append(world.y)
        zs.append(world.z)
    return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))
