"""Register the add-on's UI translations from one editable file.

`strings.json` holds every translatable string, keyed by its English text. A
translator edits that file; nothing in the code changes, because Blender
translates what it draws and an add-on only has to supply the table.

Only languages with at least one filled-in entry are registered, so an empty
`pl_PL` costs nothing and stays English until somebody starts. A key left empty
falls back to English on its own, which is why a half-finished language is
usable rather than a source of blanks.

The format is what `bpy.app.translations.register` expects:
`{locale: {("*", english): translation}}`.
"""
from __future__ import annotations

import json
from pathlib import Path

CATALOGUE = Path(__file__).with_name("strings.json")

# Blender's context for add-on interface strings. `*` matches any context,
# which is what an add-on that does not distinguish them wants.
CONTEXT = "*"


def load_catalogue():
    """Return the parsed catalogue, or None when it is absent or unreadable."""
    try:
        with CATALOGUE.open(encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def translations_for(locale):
    """Return `{(context, english): translation}` for one locale.

    Only the entries actually translated: an empty value means "keep English",
    and registering it would create an empty string in the interface.
    """
    catalogue = load_catalogue()
    if not catalogue:
        return {}
    filled = catalogue.get("languages", {}).get(locale, {})
    return {(CONTEXT, english): text
            for english, text in filled.items() if text}


def register():
    """Register every locale the catalogue has translations for.

    Does nothing when the catalogue is missing or no language has been filled
    in, which is the state a fresh checkout is in.
    """
    import bpy

    catalogue = load_catalogue()
    if not catalogue:
        return
    table = {}
    for locale in catalogue.get("languages", {}):
        entries = translations_for(locale)
        if entries:
            table[locale] = entries
    if not table:
        return
    try:
        bpy.app.translations.register(__package__, table)
    except (ValueError, RuntimeError):
        # Blender built without internationalisation: the interface stays
        # English, which is the documented behaviour of register().
        pass


def unregister():
    """Drop the translations again, quietly if they were never registered."""
    import bpy

    try:
        bpy.app.translations.unregister(__package__)
    except (ValueError, RuntimeError):
        pass


# ---------------------------------------------------------------- extraction
#
# The catalogue is keyed by English text, so every string the add-on draws has
# to be *in* it before a translator can find it. These helpers find those
# strings in the source, and both the sync tool and the test use them: one to
# refresh the file, the other to fail when a new label slipped past.

SOURCE_SUFFIX = ".py"

# Assignments whose value is drawn verbatim.
DRAWN_ATTRIBUTES = ("bl_label", "bl_description")

# Calls whose string arguments are messages the user reads.
MESSAGE_CALLS = ("report", "_report")

# Keyword names that carry user-facing text on their own.
TEXT_KEYWORDS = ("text",)

# Property definitions: `bpy.props.XProperty(name=..., description=...)`.
PROPERTY_KEYWORDS = ("name", "description")

# Data tables whose values end up in the interface: (constant, label) pairs.
LABEL_TABLES = ("CATEGORY_LABELS",)

# The menu entry helper: `_PlaceableSpec(key, label, description, ...)`.
SPEC_CALLS = ("_PlaceableSpec",)
SPEC_POSITIONS = (1, 2)


def source_files(package_dir):
    """Return the package's Python files, sorted, without the tools folder."""
    package_dir = Path(package_dir)
    found = []
    for path in sorted(package_dir.rglob(f"*{SOURCE_SUFFIX}")):
        if path.name.startswith("__"):
            continue
        if "tools" in path.relative_to(package_dir).parts:
            continue
        found.append(path)
    return found


def _constant(node):
    """Return the text of a string constant, or None for anything else."""
    import ast

    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _call_name(node):
    """Return the called function's last name: `x.y.foo` gives `foo`."""
    import ast

    if not isinstance(node, ast.Call):
        return ""
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ""


def _is_property_call(node):
    """True for a `bpy.props` property definition.

    `placeables.py` imports the classes directly (`from bpy.props import
    IntProperty`), so the test is on the name rather than on the module path:
    every property class ends in `Property`.
    """
    name = _call_name(node)
    return bool(name) and name.endswith("Property")


def strings_in_source(text, filename="<source>"):
    """Return the user-visible literals one source file draws.

    The rules are deliberately explicit rather than "every string literal": the
    code is full of chunk identifiers and file names, and a catalogue holding
    those would bury the labels a translator cares about. What is covered:

    * `bl_label` / `bl_description` values,
    * `report(...)` messages,
    * `text=` arguments,
    * `name=` / `description=` of `bpy.props.*Property`,
    * the label column of `CATEGORY_LABELS`,
    * the label and description of `_PlaceableSpec(...)`.

    Messages built with an f-string are *not* covered: their text is assembled
    at run time, so a catalogue key could never match. Those stay English.
    """
    import ast

    tree = ast.parse(text, filename=filename)
    found = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                # `bl_label = "..."` inside a class body is a plain name, not
                # an attribute; both spellings have to count.
                name_of_target = ""
                if isinstance(target, ast.Attribute):
                    name_of_target = target.attr
                elif isinstance(target, ast.Name):
                    name_of_target = target.id
                if name_of_target in DRAWN_ATTRIBUTES:
                    value = _constant(node.value)
                    if value:
                        found.append(value)
                elif name_of_target in LABEL_TABLES:
                    for item in ast.walk(node.value):
                        if isinstance(item, ast.Tuple) and len(item.elts) >= 2:
                            value = _constant(item.elts[1])
                            if value:
                                found.append(value)
            continue

        if not isinstance(node, ast.Call):
            continue
        name = _call_name(node)
        if name in MESSAGE_CALLS:
            for argument in node.args:
                value = _constant(argument)
                if value:
                    found.append(value)
        if name in SPEC_CALLS:
            for position in SPEC_POSITIONS:
                if position < len(node.args):
                    value = _constant(node.args[position])
                    if value:
                        found.append(value)
        if _is_property_call(node):
            for keyword in node.keywords:
                if keyword.arg in PROPERTY_KEYWORDS:
                    value = _constant(keyword.value)
                    if value:
                        found.append(value)
        for keyword in node.keywords:
            if keyword.arg in TEXT_KEYWORDS:
                value = _constant(keyword.value)
                if value:
                    found.append(value)
    return found


def iter_source_strings(package_dir):
    """Yield every user-visible literal in the package, sorted and unique."""
    seen = set()
    for path in source_files(package_dir):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for value in strings_in_source(text, filename=str(path)):
            if value and value not in seen:
                seen.add(value)
    return sorted(seen)


def catalogue_keys(path=None):
    """Return the catalogue's English keys."""
    catalogue_path = Path(path) if path else CATALOGUE
    try:
        with catalogue_path.open(encoding="utf-8") as handle:
            catalogue = json.load(handle)
    except (OSError, ValueError):
        return set()
    return set(catalogue.get("strings", {}))

