"""Export panel, defaults, titles, and UI text catalogue tests."""


from tests.tests_functions_library import (
    Path,
    _draw_export,
    _export_rna,
    _title_case,
    load_operators,
    load_package_module,
    test,
)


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
