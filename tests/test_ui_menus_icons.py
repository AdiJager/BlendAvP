"""Placeable menu, icon, category, folder action, and spawn gizmo tests."""


from tests.tests_functions_library import (
    _PanelHost,
    _RecordingLayout,
    _sources_under_package,
    bpy,
    load_operators,
    load_package_module,
    test,
)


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
