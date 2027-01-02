"""Explicit validation registry and public entry points."""
from .checks import (
    audio,
    doors,
    generators,
    logic,
    messages,
    modules,
    navigation,
    objects,
    simple_objects,
)
from .collector_adapter import (
    _build_hierarchy,
    _collect_spawns,
    _gather_meshes,
    _report,
    _resolve_player_start,
    _scene_world,
    _visibility_links,
)
from .validator_functions_library import (
    ValidationCheck,
    ValidationContext,
    ValidationReport,
    run_selected_checks,
)


def _player_start_problem(view):
    """Return the missing-player-start warning when the level has no way in."""
    from .. import placeables

    mp_spawns = [
        spec for spec in view.spawns
        if spec.get("kind") == placeables.KIND_PLAYER_START_MP
    ]
    if view.player_start is None and not mp_spawns:
        return [
            "No Player Start and no multiplayer spawn: the level begins at "
            "the world origin, which is usually inside a wall"
        ]
    return []


def _skipped_objects_problem(view):
    """Return a warning when the spawn collector skipped objects."""
    if view.skipped:
        return [
            "Skipped objects: " + ", ".join(sorted(view.skipped)[:4])
        ]
    return []


def _world_problem(view):
    """Return the missing-World warning when the scene has no ambient light."""
    if view.world is None:
        return [
            "No World in the scene, so the level has no ambient light and "
            "every unlit surface renders black"
        ]
    return []


CHECKS = (
    ValidationCheck(
        "_module_layout_problems",
        lambda view: modules._module_layout_problems(
            view.context, view.objs, view.hierarchy, view.visibility),
        in_validate=True,
        in_layout=True,
    ),
    ValidationCheck(
        "_virtual_switch_problems",
        lambda view: logic._virtual_switch_problems(view.context),
    ),
    ValidationCheck(
        "_mission_objective_problems",
        lambda view: logic._mission_objective_problems(view.context),
    ),
    ValidationCheck(
        "_integrity_problems",
        lambda view: objects._integrity_problems(view.context, view.objs),
    ),
    ValidationCheck(
        "_fragment_sound_problems",
        lambda view: audio._fragment_sound_problems(view.context, view.objs),
    ),
    ValidationCheck(
        "_fan_problems",
        lambda view: simple_objects._fan_problems(view.context, view.objs),
    ),
    ValidationCheck(
        "_track_destruct_problems",
        lambda view: simple_objects._track_destruct_problems(
            view.context, view.objs),
    ),
    ValidationCheck(
        "_track_sound_problems",
        lambda view: audio._track_sound_problems(view.context, view.objs),
    ),
    ValidationCheck(
        "_alt_location_problems",
        lambda view: simple_objects._alt_location_problems(
            view.context, view.objs),
    ),
    ValidationCheck(
        "_negative_scale_problems",
        lambda view: objects._negative_scale_problems(view.context, view.objs),
    ),
    ValidationCheck(
        "_origin_problems",
        lambda view: objects._origin_problems(view.context, view.objs),
    ),
    ValidationCheck(
        "_uv_problems",
        lambda view: objects._uv_problems(view.context, view.objs),
    ),
    ValidationCheck(
        "_texture_anim_problems",
        lambda view: objects._texture_anim_problems(view.context, view.objs),
    ),
    ValidationCheck(
        "_ai_cluster_problems",
        lambda view: modules._ai_cluster_problems(view.context, view.objs),
    ),
    ValidationCheck(
        "_visibility_link_problems",
        lambda view: modules._visibility_link_problems(
            view.context, view.objs, view.hierarchy),
    ),
    ValidationCheck(
        "_sound_layout_problems",
        lambda view: audio._sound_layout_problems(view.context),
        in_validate=True,
        in_layout=True,
    ),
    ValidationCheck(
        "_waypoint_layout_problems",
        lambda view: navigation._waypoint_layout_problems(view.context),
        in_validate=True,
        in_layout=True,
    ),
    ValidationCheck(
        "_fmv_screen_problems",
        lambda view: messages._fmv_screen_problems(view.objs),
    ),
    ValidationCheck(
        "_fmv_case_problems",
        lambda view: messages._fmv_case_problems(view.context),
    ),
    ValidationCheck(
        "_film_number_problems",
        lambda view: messages._film_number_problems(view.context),
    ),
    ValidationCheck(
        "_message_trigger_problems",
        lambda view: messages._message_trigger_problems(view.context),
    ),
    ValidationCheck(
        "_path_layout_problems",
        lambda view: navigation._path_layout_problems(view.context, view.objs),
        in_validate=True,
        in_layout=True,
    ),
    ValidationCheck(
        "player_start",
        _player_start_problem,
    ),
    ValidationCheck(
        "_budget_layout_problems",
        lambda view: generators._budget_layout_problems(
            view.context, view.spawns),
        in_validate=True,
        in_layout=True,
    ),
    ValidationCheck(
        "skipped_objects",
        _skipped_objects_problem,
    ),
    ValidationCheck(
        "world",
        _world_problem,
    ),
    ValidationCheck(
        "_door_layout_problems",
        lambda view: doors._door_layout_problems(view.context),
        # Doors are reported by Validate Level and by the export warning path.
        in_validate=True,
        in_layout=True,
    ),
)


def _make_view(context, objs, hierarchy=None, visibility=None,
               *, validate):
    """Build the shared input view for one validation run."""
    spawns, skipped = _collect_spawns(context, objs)
    return ValidationContext(
        context=context,
        objs=list(objs),
        hierarchy=hierarchy,
        visibility=visibility,
        player_start=_resolve_player_start(context) if validate else None,
        spawns=spawns,
        skipped=skipped,
        world=_scene_world(context) if validate else None,
    )


def validate_scene(context, *, objs=None):
    """Collect validation problems and notes without reporting to Blender."""
    from .. import placeables

    if objs is None:
        objs = _gather_meshes(context, False)
    else:
        objs = list(objs)
    if not objs:
        return ValidationReport()

    hierarchy = _build_hierarchy(objs, "OUTLINER")
    visibility = _visibility_links(objs, "LIST")
    view = _make_view(context, objs, hierarchy, visibility, validate=True)
    problems = run_selected_checks(view, CHECKS, "in_validate")
    generators_found = [
        spec for spec in view.spawns
        if spec.get("kind") not in (
            placeables.KIND_PLAYER_START_MP,
            placeables.KIND_PLAYER_START_SP,
        )
    ]
    notes = [
        f"{len(objs)} module(s)",
        f"{len(generators_found)} generator(s)",
    ]
    return ValidationReport(problems, notes, len(objs))


def run_validate_level(operator, context):
    """Validate the scene, report every result, and return Blender's result set."""
    objs = _gather_meshes(context, False)
    if not objs:
        _report(operator, {"ERROR"}, "No mesh objects in the scene to export")
        return {"CANCELLED"}

    report = validate_scene(context, objs=objs)
    for line in report.notes:
        print(f"[RIF] validate: {line}")
    if not report.issues:
        _report(operator, {"INFO"},
                f"Level looks exportable ({', '.join(report.notes)})")
        return {"FINISHED"}
    for problem in report.issues:
        _report(operator, {"WARNING"}, problem)
    _report(operator, {"INFO"},
            f"{len(report.issues)} problem(s) in this level")
    return {"FINISHED"}


def collect_layout_issues(context, objs, hierarchy, visibility):
    """Return the layout-subset problems used by export warnings."""
    view = _make_view(context, list(objs), hierarchy, visibility, validate=False)
    return run_selected_checks(view, CHECKS, "in_layout")
