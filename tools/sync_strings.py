"""Refresh strings.json from the add-on's source.

Every user-visible string the add-on draws has to be a key in `strings.json`
before a translator can find it. This tool walks the package, collects those
strings with the same rules the test uses, and rewrites the catalogue:

* keys that are new are added with an empty translation,
* keys already there keep whatever a translator wrote,
* keys no longer in the source are dropped, because a label that was reworded
  leaves an entry nobody can see.

Run it after adding or rewording a label:

    python avp_rif_exporter/tools/sync_strings.py

Nothing in the add-on imports this file, so it can use plain Python.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent


def _load_i18n():
    """Load `i18n.py` by path.

    Importing the package would import `operators`, which needs `bpy`, and this
    tool has to run in a plain Python interpreter. `i18n` itself touches Blender
    only inside `register`, so loading the file on its own is enough.
    """
    spec = importlib.util.spec_from_file_location("rif_i18n",
                                                  PACKAGE / "i18n.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


i18n = _load_i18n()


def sync(path=None, dry_run=False):
    """Rewrite the catalogue; return (added, removed, total)."""
    catalogue_path = Path(path) if path else i18n.CATALOGUE
    with catalogue_path.open(encoding="utf-8") as handle:
        catalogue = json.load(handle)

    current = catalogue.get("strings", {})
    wanted = i18n.iter_source_strings(PACKAGE)

    added = [text for text in wanted if text not in current]
    removed = [text for text in current if text not in set(wanted)]

    strings = {}
    for text in wanted:
        strings[text] = current.get(text, "")
    # Anything the extractor cannot see but a translator filled in stays: an
    # interpolated message may still have been translated by hand.
    for text, translation in current.items():
        if text not in strings and translation:
            strings[text] = translation

    if not dry_run:
        catalogue["strings"] = dict(sorted(strings.items()))
        with catalogue_path.open("w", encoding="utf-8", newline="") as handle:
            json.dump(catalogue, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    return added, removed, len(strings)


def main():
    """Run the sync and print what changed."""
    added, removed, total = sync(dry_run="--dry-run" in sys.argv)
    print(f"  catalogue: {i18n.CATALOGUE}")
    print(f"  nowych: {len(added)}, usunietych: {len(removed)}, razem: {total}")
    for text in added[:10]:
        print(f"    + {text[:90]}")
    for text in removed[:10]:
        print(f"    - {text[:90]}")


if __name__ == "__main__":
    main()
