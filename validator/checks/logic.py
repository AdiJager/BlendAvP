"""Virtual switch and mission objective rules."""


def _virtual_switch_problems(context, objs=None):
    """Return problems for virtual switches that cannot do what their panel says.

    `Starts On` is the field the loader turns into the switch's starting state for a Multi
    or Area Switch (`Objsetup.cpp:1573`), and bit `0x1` in its flags is ignored -- unlike the
    lever, where that bit is what writes the same starts-on state (`:1478`). A
    volume-triggered switch that starts on can never react, because a volume only sends
    `I_request_on` (`bh_binsw.c:327`) and a switch already on ignores it (`:547-548`).

    The Link Switch (61) is the opposite: its own state is forced on every frame
    (`BH_LNKSW.C:388-393`), so what matters is its single target. Its linked
    switches are derived from the switches that target it (retail wires the gate
    that way, all 121 of them), so there is no link list to go wrong here.
    """
    from ..collector_adapter import _addressable_objects
    from ...placeables import (KIND_AREA_SWITCH, KIND_LINK_SWITCH,
                             KIND_MULTI_SWITCH, PLACEABLE_PROP)

    problems = []
    if objs is None:
        # Every object of the open scene by default, not the caller's meshes: a
        # virtual switch is an empty, so a mesh-only walk would never see one.
        # Other scenes are not part of the level and are left alone.
        scene = getattr(context, "scene", None)
        objs = getattr(scene, "objects", ()) or ()
    addressable = _addressable_objects(context)
    for obj in objs:
        kind = obj.get(PLACEABLE_PROP)
        if kind not in (KIND_AREA_SWITCH, KIND_MULTI_SWITCH, KIND_LINK_SWITCH):
            continue
        settings = obj.rif_placeable

        if getattr(obj, "rif_placed_switch", False):
            # Two strategies for one object: the lever wins in the object loop and the
            # virtual switch is written again as a VIOBJECT of its own.
            label = {KIND_AREA_SWITCH: "Area", KIND_MULTI_SWITCH: "Multi",
                     KIND_LINK_SWITCH: "Link"}.get(kind, "virtual")
            problems.append(
                f"{obj.name!r} is both a lever and a {label} Switch, so it is "
                f"exported twice. Clear Lever or change the placeable type")
            continue

        if kind == KIND_LINK_SWITCH:
            rows = list(settings.switch_targets)
            if len(rows) > 1:
                problems.append(
                    f"Link Switch {obj.name!r} sends to one target only, so "
                    f"its row {len(rows)} and any after it are ignored")
            for entry in rows[:1]:
                name = entry.target_name.strip()
                if not name:
                    problems.append(
                        f"Link Switch {obj.name!r} has a target with no object "
                        f"named, so there is nothing to send to")
                elif name not in addressable:
                    problems.append(
                        f"Link Switch {obj.name!r} sends to {name!r}, and no "
                        f"mesh of this scene has that name. The engine matches "
                        f"on an id derived from the name, so this target would "
                        f"never be found")
                elif name == obj.name:
                    problems.append(
                        f"Link Switch {obj.name!r} sends its target to itself, "
                        f"so opening the gate requests the gate and nothing "
                        f"else happens")
            continue

        if settings.switch_rest_on and settings.switch_mode == "1":
            problems.append(
                f"{obj.name!r} is an "
                f"{'Area' if kind == KIND_AREA_SWITCH else 'Multi'} Switch that starts "
                f"on while in Wait mode. A switch that is already on ignores the first "
                f"request, so nothing will ever trigger it -- set Starts On off, or "
                f"use Toggle")
    return problems


def _mission_objective_problems(context):
    """Return warnings for a goal that starts impossible.

    Clearing `Possible` clears `MissionFlag_CurrentlyPossible`, and the engine then
    ignores every request to the goal: `bAchievable()` is false until a switch sends
    the MakePossible bit of the code (`on, code 6` = 13, or `on, code 2` = 5). A level
    whose goal waits for that and no switch in the scene sends it can never finish.
    A lever sends the code through its Extra Info field (bit 2).
    """
    from ...placeables import (KIND_AREA_SWITCH, KIND_LINK_SWITCH,
                             KIND_MISSION_OBJECTIVE, KIND_MULTI_SWITCH,
                             PLACEABLE_PROP)

    scene = getattr(context, "scene", None)
    if scene is None:
        return []

    def makes_possible(value):
        """True for a request that carries MakePossible with the state on."""
        value = int(value)
        return bool(value & 1) and bool((value >> 1) & 2)

    problems = []
    for obj in scene.objects:
        if obj.get(PLACEABLE_PROP) != KIND_MISSION_OBJECTIVE:
            continue
        settings = getattr(obj, "rif_placeable", None)
        if settings is None:
            continue
        if bool(settings.objective_possible):
            continue
        enabled = False
        for other in scene.objects:
            other_settings = getattr(other, "rif_placeable", None)
            if other_settings is None:
                continue
            if other.get(PLACEABLE_PROP) in (KIND_AREA_SWITCH, KIND_MULTI_SWITCH,
                                             KIND_LINK_SWITCH):
                for entry in other_settings.switch_targets:
                    if entry.target_name.strip() != obj.name:
                        continue
                    if makes_possible(entry.target_request):
                        enabled = True
                        break
            if enabled:
                break
            if not getattr(other, "rif_placed_switch", False):
                continue
            if getattr(other, "rif_switch_target", None) is not obj:
                continue
            if not (int(getattr(other, "rif_switch_extra", 0)) & 2):
                continue
            # A lever sends both states on its two presses, unless the second
            # one is the same as the first or sends nothing at all.
            press_on = bool(getattr(other, "rif_switch_press_state", False))
            if press_on or not (getattr(other, "rif_switch_off_same", False)
                                or getattr(other, "rif_switch_off_none", False)):
                enabled = True
                break
        if not enabled:
            problems.append(
                f"Mission Objective {obj.name!r} starts not possible and no "
                f"switch sends it MakePossible (on, code 6) - it can never "
                f"complete")
    return problems
