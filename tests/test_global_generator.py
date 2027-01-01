"""Global generator data, defaults, overrides, and panel tests."""


from tests.tests_functions_library import (
    MP_SPAWN_FLAGS,
    NPC_FLAGS,
    _find_chunk,
    _make_cube,
    _read_i32,
    bpy,
    build_rif_level,
    load_operators,
    load_package_module,
    test,
)


@test(order=74)
def test_player_spawns_alone_need_no_global_generator():
    """A level of nothing but player spawns must not gain a GLOGENDC.

    The engine places players itself, so a budget would be dead weight — and
    adding one silently would make the exporter's own test files differ from
    what the user placed.
    """
    obj = _make_cube()
    spawn = {"location": (0, 0, 0), "name": "gen1", "orientation": 0,
             "type": 0, "flags": MP_SPAWN_FLAGS}
    data = build_rif_level([obj], "lvl", spawns=[spawn])
    assert _find_chunk(data, "AVPGENER")[0] > 0, "the spawn itself is missing"
    assert _find_chunk(data, "GLOGENDC")[0] < 0, \
        "player spawns must not force a GLOGENDC"


@test(order=75)
def test_global_generator_defaults_match_retail():
    """The default budget is the commonest retail combination."""
    obj = _make_cube()
    npc = {"location": (0, 0, 0), "name": "gen1", "orientation": 0,
           "type": 1, "flags": NPC_FLAGS}
    data = build_rif_level([obj], "lvl", spawns=[npc])
    idx, _size = _find_chunk(data, "GLOGENDC")
    fields = [_read_i32(data, idx + 12 + 4 * i) for i in range(7)]
    enemy, max_npcs, per_minute, accel, hive, spare1, spare2 = fields
    assert enemy == 0, f"default should be aliens, got {enemy}"
    assert max_npcs == 25, f"MaxNPCSOnLevel default is {max_npcs}"
    assert per_minute == 4, f"NPCSPerMinute default is {per_minute}"
    assert accel == 2, f"NPCAcceleration default is {accel}"
    assert hive == 32000, f"HiveStateChangeTime default is {hive}"
    assert (spare1, spare2) == (0, 0), "spares must stay zero"


@test(order=76)
def test_global_generator_can_be_suppressed_and_overridden():
    """`False` omits the chunk; a dict overrides individual fields."""
    obj = _make_cube()
    npc = {"location": (0, 0, 0), "name": "gen1", "orientation": 0,
           "type": 1, "flags": NPC_FLAGS}

    data = build_rif_level([obj], "lvl", spawns=[npc],
                           global_generator=False)
    assert _find_chunk(data, "GLOGENDC")[0] < 0, \
        "an explicit False must suppress the chunk"

    data = build_rif_level([obj], "lvl", spawns=[npc],
                           global_generator={"max_npcs": 40,
                                             "enemy_generated": 1})
    idx, _size = _find_chunk(data, "GLOGENDC")
    assert _read_i32(data, idx + 12) == 1, "enemy_generated override ignored"
    assert _read_i32(data, idx + 16) == 40, "max_npcs override ignored"


@test(order=87)
def test_global_generator_panel_fields_reach_the_chunk():
    """The placed marker's budget fields must be what lands in GLOGENDC.

    The panel used to show a static note with no fields at all, so the level's
    NPC cap and rate could not be set from Blender even though the chunk
    supports them.
    """
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    # The group carries a collection of switch targets, and Blender will not
    # build it unless the target group is registered first.
    bpy.utils.register_class(placeables.RIF_SwitchTarget)
    bpy.utils.register_class(group)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    holder = None
    try:
        # The cube comes first: `_make_cube` clears the scene, which would take
        # the marker with it.
        cube = _make_cube()
        holder = bpy.data.objects.new("GlobalGen", None)
        bpy.context.collection.objects.link(holder)
        # Both must be set: the marker property is what the collector finds the
        # object by, the group field is what it reads. The menu operator sets
        # both together, so a divergence here would be a test artefact.
        holder[placeables.PLACEABLE_PROP] = placeables.KIND_GLOBAL_GENERATOR
        holder.rif_placeable.kind = placeables.KIND_GLOBAL_GENERATOR
        holder.rif_placeable.max_npcs = 7
        holder.rif_placeable.npcs_per_minute = 30
        holder.rif_placeable.npc_acceleration = 5
        holder.rif_placeable.hive_state_change_time = 1000
        holder.rif_placeable.enemy_kind = "marines"

        # The operator reads the marker off the scene, so it must be the active
        # object for `_collect_global_generator` to find the settings.
        bpy.context.view_layer.objects.active = holder
        operators = load_operators()
        overrides = operators._collect_global_generator(bpy.context)
        assert overrides is not None, "the marker was not collected"
        assert overrides["max_npcs"] == 7, overrides
        assert overrides["npcs_per_minute"] == 30, overrides
        assert overrides["enemy_generated"] == 1, \
            "marines must map to EnemyGenerated = 1"

        cube = _make_cube()
        data = build_rif_level([cube], "lvl", spawns=[{
            "location": (0, 0, 0), "name": "gen1", "orientation": 0,
            "type": 1, "flags": NPC_FLAGS}],
            global_generator=overrides)
        idx, _size = _find_chunk(data, "GLOGENDC")
        assert idx > 0, "GLOGENDC missing"
        fields = [_read_i32(data, idx + 12 + 4 * i) for i in range(7)]
        assert fields[0] == 1, f"enemy_generated is {fields[0]}, expected 1"
        assert fields[1] == 7, f"MaxNPCSOnLevel is {fields[1]}, expected 7"
        assert fields[2] == 30, f"NPCSPerMinute is {fields[2]}, expected 30"
        assert fields[4] == 1000, f"HiveStateChangeTime is {fields[4]}"
    finally:
        try:
            if holder is not None:
                bpy.data.objects.remove(holder, do_unlink=True)
        except (ReferenceError, RuntimeError):
            pass
        del bpy.types.Object.rif_placeable
        bpy.utils.unregister_class(group)
        bpy.utils.unregister_class(placeables.RIF_SwitchTarget)
