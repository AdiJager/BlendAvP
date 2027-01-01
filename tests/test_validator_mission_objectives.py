"""Validator tests for mission objective flags and collectors."""


from tests.tests_functions_library import (
    _clear_scene,
    _register_test_classes,
    _unregister_test_classes,
    bpy,
    load_operators,
    load_package_module,
    struct,
    test,
)


@test(order=203)
def test_mission_objective_flags_follow_objective_possible():
    """The goal's flags: Visible stays on, Possible is the bit the panel controls.

    MissionFlag_Visible (0x1) is an internal state of the old mission-profile
    system with no in-game effect, so the panel no longer offers it -- the writer
    keeps it set. The Possible box owns MissionFlag_CurrentlyPossible (0x2):
    flags 3 when the goal can be completed, 1 when a switch must send MakePossible
    first. The record stays the 56-byte one.
    """
    objective = load_package_module("rif.chunks.objective")
    assert objective.OBJECTIVE_FLAG_VISIBLE == 0x1
    assert objective.OBJECTIVE_FLAG_POSSIBLE == 0x2
    assert objective.DEFAULT_OBJECTIVE_FLAGS == 3

    for possible, expected in ((True, 3), (False, 1)):
        flags = objective.OBJECTIVE_FLAG_VISIBLE
        if possible:
            flags |= objective.OBJECTIVE_FLAG_POSSIBLE
        chunk = objective.MissionObjectiveStrategyChunk(0, 0, 0, flags=flags)
        payload = chunk.payload()
        assert len(payload) == objective.OBJECTIVE_BYTES, len(payload)
        assert struct.unpack_from("<i", payload, 32)[0] == expected, expected

    for flags in (3, 1):
        record = objective.MissionObjective("Goal", (0, 0, 0), flags=flags).chunk()
        strategy = record.children[1]
        assert struct.unpack_from("<i", strategy.payload(), 32)[0] == flags
    print("    Possible on -> flags 3, off -> flags 1")


@test(order=204)
def test_mission_objective_collector_reads_objective_possible():
    """The collector writes flags from the Possible box; the old fields keep going.

    A fresh goal has Possible on and writes flags 3 -- the same bytes the old
    fixed flags gave, so an old scene exports identically. Clearing it writes 1.
    Complete Text is no longer drawn (the goal ends the level in the same frame)
    but the stored property is still written, so old scenes do not lose it.
    """
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    registered = _register_test_classes(placeables.RIF_SwitchTarget, group)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    try:
        _clear_scene()
        goal = bpy.data.objects.new("Goal", None)
        bpy.context.collection.objects.link(goal)
        goal[placeables.PLACEABLE_PROP] = placeables.KIND_MISSION_OBJECTIVE
        goal.rif_placeable.kind = placeables.KIND_MISSION_OBJECTIVE
        assert goal.rif_placeable.objective_possible is True

        operators = load_operators()
        objective, problems = operators._collect_mission_objective(bpy.context, [])
        assert not problems, problems
        payload = objective.chunk().children[1].payload()
        assert struct.unpack_from("<i", payload, 32)[0] == 3

        goal.rif_placeable.objective_complete = 48
        objective, problems = operators._collect_mission_objective(bpy.context, [])
        payload = objective.chunk().children[1].payload()
        assert struct.unpack_from("<i", payload, 24)[0] == 48, \
            "the hidden Complete Text property must still be written"
        goal.rif_placeable.objective_complete = 0

        goal.rif_placeable.objective_possible = False
        objective, problems = operators._collect_mission_objective(bpy.context, [])
        payload = objective.chunk().children[1].payload()
        assert struct.unpack_from("<i", payload, 32)[0] == 1
        print("    collector: Possible on -> 3, off -> 1")
    finally:
        del bpy.types.Object.rif_placeable
        _unregister_test_classes(registered)


@test(order=205)
def test_mission_objective_possible_off_needs_a_makepossible_switch():
    """A goal that starts not possible is ignored until a switch sends MakePossible.

    The only way out is a request carrying the code bit (`on, code 6` = 13, or
    `on, code 2` = 5), or a lever whose Extra Info has bit 2. Validate Level now
    says so when no switch in the scene does it.
    """
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    registered = _register_test_classes(placeables.RIF_SwitchTarget, group)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    try:
        _clear_scene()
        goal = bpy.data.objects.new("Goal", None)
        bpy.context.collection.objects.link(goal)
        goal[placeables.PLACEABLE_PROP] = placeables.KIND_MISSION_OBJECTIVE
        goal.rif_placeable.kind = placeables.KIND_MISSION_OBJECTIVE
        goal.rif_placeable.objective_possible = False
        operators = load_operators()
        problems = operators._mission_objective_problems(bpy.context)
        assert problems and "Goal" in problems[0] and "MakePossible" in problems[0], \
            problems

        switch = bpy.data.objects.new("Gate", None)
        bpy.context.collection.objects.link(switch)
        switch[placeables.PLACEABLE_PROP] = placeables.KIND_MULTI_SWITCH
        switch.rif_placeable.kind = placeables.KIND_MULTI_SWITCH
        row = switch.rif_placeable.switch_targets.add()
        row.target_name = "Goal"
        row.target_request = "1"
        problems = operators._mission_objective_problems(bpy.context)
        assert problems, "a plain on cannot make the goal possible"
        row.target_request = "3"
        assert operators._mission_objective_problems(bpy.context), \
            "MakeVisible alone does not make it possible"
        row.target_request = "12"
        assert operators._mission_objective_problems(bpy.context), \
            "an off request is ignored by the objective"
        row.target_request = "13"
        assert not operators._mission_objective_problems(bpy.context)
        row.target_request = "5"
        assert not operators._mission_objective_problems(bpy.context)

        row.target_request = "1"
        lever = bpy.data.objects.new("Lever", None)
        bpy.context.collection.objects.link(lever)
        lever.rif_placed_switch = True
        lever.rif_switch_target = goal
        lever.rif_switch_extra = 0
        assert operators._mission_objective_problems(bpy.context)
        lever.rif_switch_extra = 2
        assert not operators._mission_objective_problems(bpy.context)
        lever.rif_switch_press_state = False
        lever.rif_switch_off_none = True
        assert operators._mission_objective_problems(bpy.context), \
            "a lever that only ever sends off never makes the goal possible"
        print("    Possible off: only MakePossible (5, 13 or a lever) clears the warning")
    finally:
        del bpy.types.Object.rif_placeable
        _unregister_test_classes(registered)


@test(order=206)
def test_mission_objective_complete_text_is_not_reported():
    """Complete Text is valid now; the old statistics-screen warning is gone."""
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    registered = _register_test_classes(placeables.RIF_SwitchTarget, group)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    try:
        _clear_scene()
        goal = bpy.data.objects.new("Goal", None)
        bpy.context.collection.objects.link(goal)
        goal[placeables.PLACEABLE_PROP] = placeables.KIND_MISSION_OBJECTIVE
        goal.rif_placeable.kind = placeables.KIND_MISSION_OBJECTIVE
        goal.rif_placeable.objective_complete = 48
        operators = load_operators()
        assert not operators._mission_objective_problems(bpy.context), \
            "Complete Text must no longer be reported"
    finally:
        del bpy.types.Object.rif_placeable
        _unregister_test_classes(registered)
