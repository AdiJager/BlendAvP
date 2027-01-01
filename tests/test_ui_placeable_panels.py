"""Placeable panel and property registration tests."""


from tests.tests_functions_library import (
    _PanelHost,
    _RecordingLayout,
    bpy,
    load_package_module,
    test,
)


@test(order=10)
def test_the_lift_does_not_offer_the_track_behavior_options():
    """A platform lift ignores the track controller's options, so hide them.

    `add_platlift` reads the first section's vertical travel and the sounds; the
    loop / play-at-start / back-and-forth / smoothing flags belong to the track
    controller, which the platform lift never sets up. Offering them on the lift
    is a promise the engine does not keep.
    """
    import inspect

    placeables = load_package_module("placeables")
    source = inspect.getsource(placeables._draw_movement)
    assert "rif_module_plat_lift" in source, "the lift check is gone"
    assert source.count("rif_module_plat_lift") >= 2, "the seconds field is unguarded"
    guard = source.index("rif_module_plat_lift")
    behavior = source.index("rif_track_loop")
    assert guard < behavior, "Behavior is drawn before the lift guard"
    # The per-section time is a track-controller setting too: the lift's speed
    # is the fixed PLATFORMLIFT_SPEED, so the field is hidden with the rest.
    seconds_guard = source.index("rif_module_plat_lift", source.index("rif_track_end"))
    seconds = source.index("rif_track_seconds")
    assert seconds_guard < seconds, "Seconds per section is drawn for the lift"
    print("    opcje Behavior i Seconds per section rysowane tylko bez flagi windy")


@test(order=11)
def test_loop_back_and_forth_is_hidden_while_loop_is_on():
    """Loop wins in the engine, so do not offer the loser beside it.

    setup_track_controller uses if / else if (`Objsetup.cpp:289-292`): when
    TrackFlag_Loop is set, loop_backandforth is never set. The panel should
    therefore hide Loop Back and Forth while Loop is ticked.
    """
    import inspect

    placeables = load_package_module("placeables")
    source = inspect.getsource(placeables._draw_movement)
    guard = 'if not getattr(obj, "rif_track_loop", False):'
    assert guard in source, "the Loop guard for Loop Back and Forth is gone"
    assert source.index(guard) < source.index(
        'flags.prop(obj, "rif_track_loop_back_forth")')
    print("    Loop Back and Forth rysowane tylko przy wyłączonym Loop")


@test(order=78)
def test_placeable_properties_register_in_blender():
    """The property group really exposes its fields once registered.

    This is the check that a `from __future__ import annotations` mistake would
    break: that makes the annotations strings, Blender then registers nothing,
    and the panel silently comes up empty.

    A PropertyGroup cannot be constructed directly — Blender hands out one
    instance per ID through the pointer property — so the group is registered
    and read back off an object, which is also how the panel reaches it.
    """
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    annotations = getattr(group, "__annotations__", {})
    assert annotations, "the property group declares no fields"
    for field in ("race_marine", "race_alien", "race_predator", "npc_type",
                  "sub_type", "mix_drone"):
        assert field in annotations, f"missing declared field {field}"
        # A string annotation means Blender cannot build the property from it.
        assert not isinstance(annotations[field], str), (
            f"{field} is declared as a string annotation, so Blender would "
            "skip it — remove `from __future__ import annotations`")

    # The group carries a collection of switch targets, and Blender will not
    # build it unless the target group is registered first.
    bpy.utils.register_class(placeables.RIF_SwitchTarget)
    bpy.utils.register_class(group)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    holder = None
    try:
        holder = bpy.data.objects.new("PropTest", None)
        bpy.context.collection.objects.link(holder)
        settings = holder.rif_placeable
        assert settings.race_marine is True, "race_marine default is wrong"
        assert settings.race_alien is True, "race_alien default is wrong"
        assert settings.race_predator is True, "race_predator default is wrong"
        # An enum identifier is a string, not a number. The list is built by a
        # callback so it can follow the object's kind, and a callback enum has no
        # default to resolve -- Blender lands on the first item. Every entry that
        # needs a creature sets it explicitly, so this is the bare-object value.
        assert settings.npc_type == "0", "npc_type default is wrong"
        # Zero like the other fourteen, so a fresh generator is weightless and
        # falls back to the level default instead of silently rolling drones.
        assert settings.mix_drone == 0, "mix_drone default is wrong"
        # The fields must be writable, not read-only placeholders.
        settings.npc_type = "8"
        assert holder.rif_placeable.npc_type == "8", "npc_type is not writable"
    finally:
        if holder is not None:
            bpy.data.objects.remove(holder, do_unlink=True)
        del bpy.types.Object.rif_placeable
        bpy.utils.unregister_class(group)
        bpy.utils.unregister_class(placeables.RIF_SwitchTarget)


@test(order=81)
def test_placeable_panel_draws_for_every_kind():
    """The properties panel must draw for each placeable kind.

    Blender swallows exceptions raised while drawing a panel: the panel simply
    comes up empty and the console repeats the same traceback on every redraw.
    That is how the invalid `icon="LOGIC"` shipped unnoticed — a syntax-clean
    module that fails only at draw time.

    A recording layout stands in for the real one. It validates every icon
    against Blender's enum and resolves every `prop()` target, which is what
    catches a missing settings field.
    """
    placeables = load_package_module("placeables")
    panel = placeables.RIF_PT_placeable
    group = placeables.RIF_PlaceableSettings

    # The group carries a collection of switch targets, and Blender will not
    # build it unless the target group is registered first.
    bpy.utils.register_class(placeables.RIF_SwitchTarget)
    bpy.utils.register_class(group)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    holder = None
    try:
        holder = bpy.data.objects.new("PanelTest", None)
        bpy.context.collection.objects.link(holder)
        # Blender's panel draw reads the active object off the context.
        bpy.context.view_layer.objects.active = holder
        holder.select_set(True)

        layout = _RecordingLayout(record_icons=True)
        for kind in sorted({
                placeables.KIND_PLAYER_START_SP,
                placeables.KIND_PLAYER_START_MP,
                placeables.KIND_NPC,
                placeables.KIND_DEFAULT_ENEMY,
                placeables.KIND_WEIGHTED,
                placeables.KIND_WAYPOINT,
                placeables.KIND_PATROL_PATH,
                placeables.KIND_GLOBAL_GENERATOR}):
            holder.rif_placeable.kind = kind
            layout.reset()
            # Unbound call: the panel only needs a `self` carrying `.layout`.
            panel.draw(_PanelHost(layout), bpy.context)
            assert layout.calls, f"draw() did nothing for kind {kind}"
    finally:
        if holder is not None:
            bpy.data.objects.remove(holder, do_unlink=True)
        del bpy.types.Object.rif_placeable
        bpy.utils.unregister_class(group)
        bpy.utils.unregister_class(placeables.RIF_SwitchTarget)
