"""Waypoint and patrol path rules."""


def _waypoint_layout_problems(context):
    """Return what is wrong with the scene's waypoints.

    The one worth catching is an origin that has been zeroed. `centre` is the
    point a bot walks toward and it is read from the object's location, so
    `Object > Apply > All Transforms` -- which sets that location to zero --
    sends every applied waypoint's target to the world origin. The volume still
    looks correct, because it reads the mesh, so nothing on screen gives it
    away.
    """
    from ...placeables import KIND_WAYPOINT, PLACEABLE_PROP

    placed = [obj for obj in context.scene.objects
              if obj.get(PLACEABLE_PROP) == KIND_WAYPOINT]
    if not placed:
        return []

    translation = [obj.matrix_world.translation for obj in placed]
    at_origin = [obj.name for obj, loc in zip(placed, translation)
                 if max(abs(v) for v in loc) < 1e-6]
    # One waypoint genuinely at the origin is possible. Every one of them is an
    # apply, and nothing else produces that pattern.
    if len(at_origin) < 2 or len(at_origin) != len(placed):
        return []

    return [
        f"All {len(at_origin)} waypoint(s) have their origin at the world "
        f"origin. The centre -- the point a bot walks toward -- is read from "
        f"the object's location, so `Object > Apply > All Transforms` has sent "
        f"every target there. The volumes still look right, which is why this "
        f"is easy to miss. Undo the apply, or set each origin back with "
        f"`Object > Set Origin`"
    ]


def _path_layout_problems(context, objs):
    """Return what is wrong with the scene's patrol routes.

    Only the faults the engine cannot recover from are reported. A route is
    optional and a generator without a mission is normal, so silence is the
    common case.
    """
    from ..validator_functions_library import _world_box
    from ..collector_adapter import _curve_points, _module_index_at, _module_index_for
    from ...placeables import (KIND_NPC, KIND_DEFAULT_ENEMY, KIND_PATROL_PATH,
                             KIND_WEIGHTED, PLACEABLE_PROP)
    from ...sounds import NONE_CHOICE

    placed = [obj for obj in context.scene.objects
              if obj.get(PLACEABLE_PROP) == KIND_PATROL_PATH]
    generators = [obj for obj in context.scene.objects
                  if obj.get(PLACEABLE_PROP) in
                  (KIND_NPC, KIND_DEFAULT_ENEMY, KIND_WEIGHTED)]
    if not placed and not generators:
        return []

    routes = {obj.name: obj for obj in placed}
    bounds = [(obj.name, _world_box(obj)) for obj in objs]
    problems = []

    for obj in sorted(generators, key=lambda o: o.name):
        settings = obj.rif_placeable
        if int(settings.mission or 0) != 5:
            continue

        chosen = settings.patrol_path
        route = None if chosen in ("", NONE_CHOICE) else routes.get(chosen)
        if route is None:
            problems.append(
                f"Patrol generator {obj.name!r} has no route chosen. A patrol "
                f"is a list of modules to walk, so without one the creature has "
                f"nowhere to go")
            continue

        points = _curve_points(route) or []
        modules = set()
        sequence = []
        for point in points:
            index = _module_index_at(
                objs, bounds, point)
            if index is not None:
                modules.add(index)
                sequence.append(index)

        # Two points in one module are two steps asking for the same place,
        # because the engine walks `modules_in_path` and not the coordinates.
        # Retail never repeats: in all 69 paths it ships, the points number
        # exactly the distinct modules. A route that does repeat leaves the
        # creature pacing in one room while the file looks correct.
        repeated = [i for i, (a, b) in enumerate(zip(sequence, sequence[1:]))
                    if a == b]
        if repeated:
            problems.append(
                f"Patrol route {route.name!r} has {len(repeated)} place(s) "
                f"where two points in a row are in the same module "
                f"({len(sequence)} points in {len(modules)} module(s)). The "
                f"engine walks the list of modules, so those are steps that ask "
                f"for somewhere the creature already is, and it paces instead "
                f"of patrolling. Put at most one point in each module, and give "
                f"the route a point in every module it should visit")
        if not modules:
            problems.append(
                f"Patrol route {route.name!r} has no point inside any module. "
                f"A path is a list of modules, so a route that lies outside all "
                f"of them cannot be written")
            continue

        start = _module_index_for(obj, objs)
        if start is None:
            problems.append(
                f"Patrol generator {obj.name!r} stands outside every module, so "
                f"the engine cannot place it on route {route.name!r}")
        elif start not in modules:
            problems.append(
                f"Patrol generator {obj.name!r} stands in a module that is not "
                f"on route {route.name!r}. The engine looks the module up on the "
                f"route to find the starting step, and reports 'Error setting up "
                f"path' -- with an assertion behind it -- when it is missing. Add "
                f"a route point in this module")

    return problems
