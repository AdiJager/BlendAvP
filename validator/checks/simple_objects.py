"""Fan, track-destruction, and alternate-location rules."""


def _fan_problems(context, objs):
    """Return what is wrong with the fans a level places.

    A fan runs on its track: `add_fan` takes the whole wind from the first
    section and asserts when there is none (`Objsetup.cpp:1159`), so a fan
    without a track is a level that will not load rather than a fan that does
    nothing.
    """
    problems = []
    for obj in objs:
        if not getattr(obj, "rif_module_fan", False):
            continue
        if not getattr(obj, "rif_track_enabled", False):
            problems.append(
                f"{obj.name!r} is a Fan without a track. The engine asserts on "
                f"that and the level will not load, so turn on Has a track")
    return problems


def _track_destruct_problems(context, objs):
    """Return what is wrong with the objects that move and break.

    A moving object that also breaks is `TrackDestruct`, and that strategy holds
    a track, an integrity and a destruction target -- nothing else. The
    Explosion field is therefore not shown for a moving object; its leftover
    value is ignored by both exporter and engine. A fan owns a strategy with
    no integrity at all, so Destructible on a fan will never break.
    """
    problems = []
    for obj in objs:
        if not getattr(obj, "rif_destructible", False):
            continue
        if getattr(obj, "rif_module_fan", False):
            problems.append(
                f"{obj.name!r} is a Fan and Destructible. The Fan strategy has "
                f"no integrity, so it will not break -- turn Destructible off")
            continue
        if not getattr(obj, "rif_track_enabled", False):
            continue
    return problems


def _alt_location_problems(context, objs):
    """Return what is wrong with the alternate location markers.

    A marker is a child of the object it belongs to, so the parenting *is* its
    ownership: a marker with no parent, or one parented to something the engine
    does not read, is a place the game will never use. The list needs two
    entries to do anything (`Objsetup.cpp:358`), and its order is written by the
    exporter, so there is no index to check here.
    """
    from ...placeables import (KIND_ALT_LOCATION, KIND_MODULE_DOOR,
                             KIND_MODULE_ROOM, PLACEABLE_PROP,
                             alt_location_markers, alt_locations_supported)

    problems = []
    owners = {}
    for obj in context.scene.objects:
        if obj.get(PLACEABLE_PROP) != KIND_ALT_LOCATION:
            continue
        parent = obj.parent
        if parent is None:
            problems.append(
                f"{obj.name!r} is an Alternate Location with no parent. "
                f"Parent it to the object it belongs to")
            continue
        owners.setdefault(parent.name, parent)
        if parent.get(PLACEABLE_PROP) in (KIND_MODULE_ROOM, KIND_MODULE_DOOR):
            problems.append(
                f"{obj.name!r} is a child of {parent.name!r}, which is a module. "
                f"Alternate locations belong to placed objects and generators")
        elif not alt_locations_supported(parent):
            problems.append(
                f"{obj.name!r} is a child of {parent.name!r}, which ignores "
                f"alternate locations: a fan, a lift, a lever or anything with "
                f"a track cannot use them")
    for name, owner in sorted(owners.items()):
        markers = alt_location_markers(owner)
        if len(markers) == 1 and alt_locations_supported(owner):
            problems.append(
                f"{name!r} has one alternate location. The game needs two or "
                f"more, so {markers[0].name!r} will do nothing")
        elif len(markers) > 1:
            problems.extend(_duplicate_location_problems(name, markers))
    return problems


def _duplicate_location_problems(name, markers):
    """Return a warning per pair of markers of one object in the same place.

    The engine picks an entry by index, so two entries at one spot make two
    outcomes of the roll land in the same place -- the list looks longer than it
    behaves. Retail has 11 such pairs across 399 chunks, so this is a warning
    rather than an error: the level still loads and still places the object.
    """
    problems = []
    places = [(marker.name, marker.matrix_world.translation) for marker in markers]
    reported = set()
    for index, (first_name, first) in enumerate(places):
        for second_name, second in places[index + 1:]:
            if (first - second).length > 0.01:
                continue
            if first_name in reported or second_name in reported:
                continue
            reported.update((first_name, second_name))
            problems.append(
                f"{name!r} has two alternate locations in the same place: "
                f"{first_name!r} and {second_name!r}. The game can pick that "
                f"spot twice, so move one of them")
    return problems
