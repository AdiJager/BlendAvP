"""Operator UI, menus, panels, icons, and text catalogue tests."""


from tests.tests_functions_library import (
    Path,
    _PanelHost,
    _RecordingLayout,
    _draw_export,
    _export_rna,
    _sources_under_package,
    _title_case,
    bpy,
    load_operators,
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


@test(order=77)
def test_placeables_module_builds_the_menu():
    """Every placeable entry has its own operator description.

    Blender takes a menu item's tooltip from its operator class, so a shared
    operator would show one text everywhere. The table exists to avoid that, and
    this checks it in Blender rather than only against the stub.
    """
    placeables = load_package_module("placeables")
    assert len(placeables.PLACEABLES) == len(placeables.PLACEABLE_OPERATORS), \
        "one operator per menu entry expected"
    descriptions = {}
    for spec in placeables.PLACEABLES:
        cls = placeables.PLACEABLE_OPERATORS[spec.key]
        assert cls.bl_description == spec.description, spec.key
        assert len(spec.description) > 40, \
            f"{spec.label}: tooltip too short to be descriptive"
        assert spec.description not in descriptions.values(), \
            f"{spec.label} shares its tooltip with another entry"
        descriptions[spec.key] = spec.description
    # Categories must come first in the menu, and each must hold something.
    for category, label in placeables.CATEGORY_LABELS:
        entries = [s for s in placeables.PLACEABLES if s.category == category]
        assert entries, f"category {label} is empty"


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


@test(order=79)
def test_every_icon_name_exists_in_blender():
    """No `icon=` string may name an icon Blender does not have.

    An invented icon does not fail at import: it raises inside `draw()` on every
    redraw, so the panel never appears and the console fills with the same
    traceback. `icon="LOGIC"` shipped exactly that way.

    The scan walks the AST rather than matching text, because a regular
    expression also matches the `icon="LOGIC"` quoted inside this very
    docstring — which is how a guard ends up reporting itself.
    """
    import ast
    function = bpy.types.UILayout.bl_rna.functions["label"]
    valid = {item.identifier
             for item in function.parameters["icon"].enum_items}
    assert valid, "could not read Blender's icon enum"

    bad = []
    for path in _sources_under_package():
        text = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(text)
        except SyntaxError as exc:
            bad.append(f"{path.name} does not parse: {exc}")
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            for keyword in node.keywords:
                if keyword.arg != "icon":
                    continue
                value = keyword.value
                if isinstance(value, ast.Constant) and \
                        isinstance(value.value, str):
                    if value.value not in valid:
                        bad.append(f"{path.name}:{value.lineno} uses "
                                   f"{value.value!r}")
    assert not bad, "invalid icon names: " + "; ".join(bad)

    # The scan above only sees literal `icon="..."` keywords. A menu drawn as
    # `layout.operator(..., icon=spec.icon)` takes its icon from the table, and
    # that is where `EMPTY_CIRCLE` hid: valid to the AST scan, fatal at draw
    # time. The values have to be read from the table too.
    placeables = load_package_module("placeables")
    table_bad = [f"PLACEABLES[{s.key}].icon = {s.icon!r}"
                 for s in placeables.PLACEABLES if s.icon not in valid]
    assert not table_bad, \
        "invalid icons in the placeables table: " + "; ".join(table_bad)


@test(order=80)
def test_category_menus_draw():
    """Every category menu must draw, exercising each entry's icon.

    A menu is drawn far less often than a panel, so a bad icon here can sit
    unnoticed until the user happens to open that one category. The recording
    layout checks the icon passed to every operator call.
    """
    placeables = load_package_module("placeables")
    layout = _RecordingLayout(record_icons=True)
    for category, label in placeables.CATEGORY_LABELS:
        menu = placeables.CATEGORY_MENUS[category]
        layout.reset()
        menu.draw(_PanelHost(layout), bpy.context)
        assert layout.calls, f"menu {label} drew nothing"
        operators = [c for c in layout.calls if c[0] == "operator"]
        assert operators, f"menu {label} listed no entries"
    # The top-level AvP menu must also draw, including its separators.
    layout.reset()
    placeables.menu_draw(_PanelHost(layout), bpy.context)
    assert any(c[0] == "menu" for c in layout.calls), \
        "the AvP menu listed no categories"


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


@test(order=91)
def test_export_panel_is_sectioned_and_mode_aware():
    """The export settings must be grouped, and hide what a mode ignores.

    Blender lists an operator's properties flat, in declaration order, unless
    `draw()` says otherwise. `Level Name` is written only in Level mode, so
    showing it in Single Shape or Multi-Object invites the user to fill in a
    field that is silently discarded.
    """
    operators = load_operators()
    for mode in ("SHAPE", "COLLECTION", "LEVEL"):
        drawn = _draw_export(operators, mode)
        assert drawn, f"nothing drawn for mode {mode}"
        assert "export_mode" in drawn, drawn
        if mode == "LEVEL":
            # The name follows the scene by default, so the switch is always
            # there and the field only when it is turned on.
            assert "link_mode" in drawn, (
                f"Level mode must offer the link mode: {drawn}")
            assert "use_custom_name" in drawn, (
                f"Level mode must offer the custom-name switch: {drawn}")
            assert "level_name" not in drawn, (
                f"Level Name must stay hidden until Custom Name is on: {drawn}")
        else:
            assert "use_custom_name" not in drawn, (
                f"{mode} does not write an environment, so Custom Name must "
                f"not be offered: {drawn}")
            assert "level_name" not in drawn, (
                f"{mode} does not write an environment, so Level Name must "
                f"not be offered: {drawn}")

    custom = _draw_export(operators, "LEVEL", custom_name=True)
    assert "level_name" in custom, (
        f"Custom Name must reveal the field: {custom}")

    # Every name the layout uses has to be a real property of the operator, or
    # the panel raises on draw and Blender swallows the exception.
    available = set(_export_rna())
    used = set(_draw_export(operators, "LEVEL"))
    missing = sorted(n for n in used if n not in available)
    assert not missing, f"the layout uses unknown properties: {missing}"


@test(order=92)
def test_export_defaults_match_the_intended_workflow():
    """A level export must be the default, and the name must be memorable."""
    props = _export_rna()
    assert props["export_mode"].default == "LEVEL", \
        "exporting a level should not need the mode changed first"
    assert props["level_name"].default == "custom", \
        props["level_name"].default
    assert abs(props["global_scale"].default - 1.0) < 1e-9, \
        "unscaled must be the default, so no ENVSDSCL is written"


@test(order=95)
def test_panel_titles_follow_the_text_contract():
    """Titles are Title Case, plain, and carry an icon.

    A label that opens a box is a title; everything else is a status or help line and is
    free to be a sentence. Checked on the source rather than through `draw()`, because
    the panel needs a real context and the contract is about the text itself.
    """
    import pathlib
    import re

    module = load_package_module("placeables")
    source = pathlib.Path(module.__file__).read_text(encoding="utf-8")
    lines = source.splitlines()
    box = re.compile(r"^\s*(\w+)\s*=\s*(\w+)\.box\(\)")
    label = re.compile(r'^\s*(\w+)\.label\(\s*text="([^"]+)"(.*)$')
    dynamic = re.compile(r'^\s*\w+\.label\(\s*text=f"')

    boxes = []
    titles = []
    for number, line in enumerate(lines, 1):
        match = box.match(line)
        if match:
            boxes.append(number)
            continue
        if dynamic.match(line) and boxes and boxes[-1] == number - 1:
            titles.append((number, "<f-string>", line))
            continue
        match = label.match(line)
        if match and boxes and boxes[-1] == number - 1:
            titles.append((number, match.group(2), match.group(3)))

    assert titles, "no box titles found: the pattern is out of date"
    problems = []
    for number, phrase, rest in titles:
        if _title_case(phrase) != phrase:
            problems.append(f"{number}: {phrase!r} is not Title Case "
                            f"({_title_case(phrase)!r})")
        if phrase == "<f-string>":
            problems.append(f"{number}: a title must be a constant, not an f-string")
            continue
        if any(character.isdigit() or character in "?:"
               for character in phrase) or phrase.endswith("."):
            problems.append(f"{number}: {phrase!r} carries a number or punctuation")
        # A label may put its icon on the next line, so the call is read as a whole.
        call = rest + (lines[number] if number < len(lines) else "")
        if "icon=" not in call:
            problems.append(f"{number}: {phrase!r} has no icon")
    assert not problems, "\n    ".join(problems)
    print(f"    {len(titles)} tytulow spelnia kontrakt")


@test(order=162)
def test_add_menu_shows_the_game_folder_instead_of_launching_it():
    """The AvP menu ends with a folder shortcut, not a game launcher.

    Opening the folder is what an author needs after an export: the level file
    and its textures are inspected there, and it works when the game itself is
    not installed. The launcher needed the executable and could only ever do
    one thing with it.
    """
    import inspect as inspect_module

    operators = load_operators()
    assert hasattr(operators, "RIF_OT_show_directory"), \
        "the Show Directory operator is missing"
    assert not hasattr(operators, "RIF_OT_launch_game"), \
        "the game launcher is still defined"
    operator = operators.RIF_OT_show_directory
    assert operator.bl_idname == "object.rif_show_directory", operator.bl_idname
    assert operator.bl_label == "Show Directory", operator.bl_label

    source = inspect_module.getsource(operators.RIF_MT_add_avp.draw)
    assert "RIF_OT_show_directory.bl_idname" in source, source
    assert 'icon="FILE_FOLDER"' in source, source
    assert "rif_launch_game" not in source, source
    print("    menu pokazuje Show Directory, launcher usuniety")


@test(order=163)
def test_every_ui_text_has_a_catalogue_entry():
    """Every label, tooltip and message the add-on draws is in strings.json.

    The catalogue is keyed by the English text, so a string that is not a key
    cannot be translated -- it just stays English and never shows up in the
    translator's list. `i18n.iter_source_strings` defines what counts as a UI
    string; this test fails the moment a new label slips past, which is the only
    way the file stays honest without someone remembering to re-run the tool.
    """
    import importlib.util as importlib_util

    package_dir = Path(__file__).resolve().parent.parent
    spec = importlib_util.spec_from_file_location(
        "rif_i18n", package_dir / "i18n.py")
    i18n = importlib_util.module_from_spec(spec)
    spec.loader.exec_module(i18n)

    drawn = set(i18n.iter_source_strings(package_dir))
    catalogue = i18n.catalogue_keys()
    missing = sorted(drawn - catalogue)
    assert not missing, (
        f"{len(missing)} UI string(s) are not in strings.json; run "
        f"avp_rif_exporter/tools/sync_strings.py:\n    "
        + "\n    ".join(text[:80] for text in missing[:8]))
    print(f"    {len(drawn)} tekstow UI, wszystkie w katalogu "
          f"({len(catalogue)} kluczy)")


@test(order=196)
def test_single_player_gizmo_looks_like_the_multiplayer_spawn():
    """The single-player start uses the same marker as a multiplayer spawn.

    Both are player-start points and the developer asked for one look: the
    viewport display (Empty display type, set from `display` when the menu
    entry creates the object) and the menu icon must match the multiplayer
    spawn's.
    """
    placeables = load_package_module("placeables")
    specs = {spec.key: spec for spec in placeables.PLACEABLES}
    single = specs["player_start_sp"]
    multi = specs["player_start_mp"]
    assert single.display == multi.display == "CONE", \
        (single.display, multi.display)
    assert single.icon == multi.icon == "EMPTY_SINGLE_ARROW", \
        (single.icon, multi.icon)
    assert placeables.DISPLAY_BY_KIND[placeables.KIND_PLAYER_START_SP] == \
        placeables.DISPLAY_BY_KIND[placeables.KIND_PLAYER_START_MP]
    print("    Single Player: CONE + EMPTY_SINGLE_ARROW jak Multiplayer Spawn")
