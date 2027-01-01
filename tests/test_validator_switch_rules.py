"""Validator tests for virtual and linked switch rules."""


from tests.tests_functions_library import (
    _cubes_at,
    _ensure_alt_properties,
    _ensure_surface_properties,
    _register_test_classes,
    _unregister_test_classes,
    bpy,
    load_operators,
    load_package_module,
    struct,
    test,
)


@test(order=117)
def test_virtual_switch_rules_are_reported():
    """Starts On in Wait mode can never fire, and a lever that is also a switch is doubled.

    A volume sends only `I_request_on` (`bh_binsw.c:327`) and a switch that starts on
    ignores it (`:547-548`), so the first combination is a dead trigger. The second writes
    strategy 52 on the object and strategy 68 again as a VIOBJECT of its own.
    """
    _ensure_surface_properties()
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    registered = _register_test_classes(placeables.RIF_SwitchTarget, group)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    try:
        dead, doubled = _cubes_at([(0.0, 0.0, 0.0), (2.0, 0.0, 0.0)])
        dead.name = "DeadVolume"
        doubled.name = "DoubledSwitch"
        for obj, kind in ((dead, placeables.KIND_AREA_SWITCH),
                          (doubled, placeables.KIND_MULTI_SWITCH)):
            obj[placeables.PLACEABLE_PROP] = kind
            obj.rif_placeable.kind = kind
        dead.rif_placeable.switch_mode = "1"
        dead.rif_placeable.switch_rest_on = True
        doubled.rif_placed_switch = True

        operators = load_operators()
        problems = operators._virtual_switch_problems(bpy.context, [dead, doubled])
        text = " | ".join(problems)
        assert "starts on while in Wait mode" in text, text
        assert "exported twice" in text, text

        # Turning the rest state off clears the first one.
        dead.rif_placeable.switch_rest_on = False
        rest = operators._virtual_switch_problems(bpy.context, [dead])
        assert not rest, rest
        print("    dwie reguly: Wait + Starts On, oraz dwoja strategia")
    finally:
        del bpy.types.Object.rif_placeable
        _unregister_test_classes(registered)


@test(order=201)
def test_link_switch_links_come_from_the_switches_that_target_it():
    """A Link Switch's linked switches are the switches whose target it is.

    Retail wires the gate the other way round: each condition switch sends its
    target at the Link Switch, and the 61 record's LinkedSwitches is exactly
    that set (all 121 retail gates agree, with no gate waiting for a switch that
    never targets it). The list is derived from the scene, so a rename keeps
    the link; only Area, Multi and Link Switches and Levers count, and the
    request code on the row is ignored. Multi and Area switches carry no links.
    """
    import struct

    _ensure_alt_properties()
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    registered = _register_test_classes(placeables.RIF_SwitchTarget, group)
    if not hasattr(bpy.types.Object, "rif_switch_target"):
        bpy.types.Object.rif_switch_target = bpy.props.PointerProperty(
            type=bpy.types.Object)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    try:
        gate, gate2, sensor, multi, lever, lamp = _cubes_at([
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (2.0, 0.0, 0.0),
            (3.0, 0.0, 0.0), (4.0, 0.0, 0.0), (5.0, 0.0, 0.0)])
        for obj, name in zip((gate, gate2, sensor, multi, lever, lamp),
                             ("Gate", "Gate2", "Sensor", "Multi", "Lever",
                              "Lamp")):
            obj.name = name
        for obj, kind in ((gate, placeables.KIND_LINK_SWITCH),
                          (gate2, placeables.KIND_LINK_SWITCH),
                          (sensor, placeables.KIND_AREA_SWITCH),
                          (multi, placeables.KIND_MULTI_SWITCH)):
            obj[placeables.PLACEABLE_PROP] = kind
            obj.rif_placeable.kind = kind
        lever.rif_placed_switch = True
        lever.rif_switch_target = gate
        gate.rif_placeable.switch_targets.add().target_name = "Lamp"
        gate.rif_placeable.switch_targets[0].target_request = "3"
        gate.rif_placeable.switch_targets.add().target_name = "Sensor"
        # An "off" request code still makes the switch a condition.
        sensor.rif_placeable.switch_targets.add().target_name = "Gate"
        sensor.rif_placeable.switch_targets[0].target_request = "0"
        multi.rif_placeable.switch_targets.add().target_name = "Gate"
        gate2.rif_placeable.switch_targets.add().target_name = "Gate"

        operators = load_operators()
        trigger = load_package_module("rif.chunks.trigger")
        objs = operators._gather_meshes(bpy.context, False)
        names = [other.name for other, _kind in
                 placeables.switch_contributors(gate, bpy.context)]
        assert names == ["Gate2", "Lever", "Multi", "Sensor"], names
        switches, problems = operators._collect_link_switches(
            bpy.context, objs, "Bugout")
        collected = next(spec for spec in switches if spec.name == "Gate")
        assert any("row 2" in text for text in problems), problems
        assert collected.links == [
            trigger.virtual_object_id("Gate2"),
            trigger.object_id("Bugout", "Lever"),
            trigger.virtual_object_id("Multi"),
            trigger.virtual_object_id("Sensor"),
        ], collected.links
        assert collected.target.request == 3, collected.target.request
        assert collected.target.target_id == trigger.object_id("Bugout", "Lamp")
        payload = collected.chunk().children[1].payload()
        assert len(payload) == 52 + 8 * 4, len(payload)   # 84 with four links
        assert payload[36:44] == collected.target.target_id
        assert struct.unpack_from("<i", payload, 44)[0] == 3
        assert struct.unpack_from("<i", payload, 48)[0] == 4
        assert payload[52:60] == collected.links[0]

        # Renaming a condition switch keeps it in the list (the id follows).
        sensor.name = "Sensor2"
        switches, _p = operators._collect_link_switches(
            bpy.context, objs, "Bugout")
        renamed = next(spec for spec in switches if spec.name == "Gate")
        assert renamed.links[-1] == trigger.virtual_object_id("Sensor2"), \
            renamed.links

        # Multi and Area switches write NumLinks = 0.
        area_switches, _p = operators._collect_area_switches(
            bpy.context, objs, "Bugout")
        multi_switches, _p = operators._collect_multi_switches(
            bpy.context, objs, "Bugout")
        for spec in list(area_switches) + list(multi_switches):
            body = spec.chunk().children[1].payload()
            count = struct.unpack_from("<i", body, 36)[0]
            assert struct.unpack_from("<i", body, 40 + 12 * count)[0] == 0, \
                spec.name
            assert not hasattr(spec, "links"), spec.name

        # A gate whose target is itself is reported, and so is the extra row.
        gate.rif_placeable.switch_targets[0].target_name = "Gate"
        text = " ".join(operators._virtual_switch_problems(bpy.context))
        assert "sends its target to itself" in text, text
        assert "one target only" in text, text
        print("    Link Switch: linki z obiektow celujacych w bramke; "
              "rename dziala; walidator")
    finally:
        del bpy.types.Object.rif_placeable
        _unregister_test_classes(registered)
