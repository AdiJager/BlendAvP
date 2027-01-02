"""Message, film, and FMV rules."""


def _message_trigger_problems(context):
    """Return problems for messages that nothing can ever make appear.

    The engine prints a message and starts its film only when the message is
    already active (`bh_mission.c:125`), or when a request explicitly asks for
    "activate and display" (`:114`). That request can come through a chain of
    switches, so the switch graph is walked rather than sampled one hop deep.
    """
    from ... import placeables

    messages = [obj for obj in context.scene.objects
                if obj.get(placeables.PLACEABLE_PROP) == placeables.KIND_MESSAGE]
    if not messages:
        return []

    def targets(obj):
        """Return the objects this one sends a request to."""
        found = []
        for attribute in ("rif_switch_target", "rif_trigger_target"):
            found_target = getattr(obj, attribute, None)
            if found_target is not None:
                found.append(found_target)
        return found

    # Which messages a chain of switches can reach, and with what extra data it
    # arrives: a switch that points at a message sends its own number.
    reached = {}
    for switch in context.scene.objects:
        if getattr(switch, "rif_switch_target", None) is None:
            continue
        queue = [(switch, int(getattr(switch, "rif_switch_extra", 0)), 0)]
        seen = set()
        while queue:
            sender, extra, depth = queue.pop()
            if depth > 6:
                continue
            for target in targets(sender):
                if target.name in seen:
                    continue
                seen.add(target.name)
                if target.get(placeables.PLACEABLE_PROP) == placeables.KIND_MESSAGE:
                    # The nearest sender wins: it is the one whose word arrives.
                    reached.setdefault(target.name, (sender, extra))
                elif getattr(target, "rif_switch_target", None) is not None:
                    queue.append((target, int(getattr(target, "rif_switch_extra", 0)),
                                  depth + 1))

    problems = []
    for message in messages:
        settings = message.rif_placeable
        if settings.message_shown_at_start:
            continue
        if message.name not in reached:
            problems.append(
                f"Message {message.name!r} is not active at start and no switch "
                f"chain reaches it, so its line is never printed and its film "
                f"never starts. Tick Show at start, or aim a switch at it")
            continue
        sender, extra = reached[message.name]
        if extra != 2:
            problems.append(
                f"Message {message.name!r} is reached by {sender.name!r} with "
                f"Extra info {extra}. A message needs 2 there: 0 only prints if "
                f"the message is already active and 1 only arms it, so as it "
                f"stands nothing shows and no film plays")
    return problems


def _film_number_problems(context):
    """Return a problem for a Message whose film will never play, or plays unasked.

    The engine resolves a film by name and gives up silently when it is not there
    (`smacker.c:266-289`), so a wrong Film Number looks like a broken screen rather
    than a missing file. A message with Film Number 0 is text only and is fine: the
    engine still passes the text number to the film starter, which returns at once
    when no such file exists, and the line prints.

    The one surprise is a text number that also has a film: a single field carries
    both (`bh_mission.c:119`), so that film would play although Film Number is
    None.
    """
    from ... import placeables

    if not placeables.FILM_NUMBERS:
        game = placeables._game_directory(context)
        if game:
            placeables._scan_films(game)
    if not placeables.FILM_NUMBERS:
        return []

    known = set(placeables.FILM_NUMBERS)
    problems = []
    seen = set()
    # The open scene only: the .blend also holds the texture gallery and the
    # shape gallery, whose messages belong to no level and must not be reported.
    scene = getattr(context, "scene", None)
    for obj in getattr(scene, "objects", ()) or ():
        if obj.get(placeables.PLACEABLE_PROP) != placeables.KIND_MESSAGE:
            continue
        settings = obj.rif_placeable
        number = int(settings.film)
        if number:
            if number in known or number in seen:
                continue
            seen.add(number)
            problems.append(
                f"Message {obj.name!r} asks for film {number} and there is no "
                f"FMVs/message{number}.smk: the engine gives up without a word, "
                f"so the film never starts. The shipped films are numbered "
                f"{min(known)} to {max(known)}")
            continue
        # Film Number 0 is a text-only message: no check against the film list.
        # A text number that has a film is still shared with it, so say so.
        number = int(settings.message_string)
        if number in known and number not in seen:
            seen.add(number)
            problems.append(
                f"Message {obj.name!r} has Film Number None but its text number "
                f"{number} also has FMVs/message{number}.smk -- the engine reads "
                f"one field for both, so that film would play with the line. "
                f"Pick a text number without a film for text only")
    return problems


def _fmv_case_problems(context):
    """Return a problem for every material that spells `FMVs` in another case.

    The engine's test is `strstr(ImageName, "FMVs")` (`smacker.c:129`), which is
    case-sensitive, while opening the file is not. A path with `fmvs` therefore
    draws but never registers, and the screen stays a still picture. Only the
    materials of the open scene are inspected: the library and the galleries
    live in scenes of their own and are not part of the level.
    """
    from ...rif.texture_library import RIM_PATH_PROP

    problems = []
    seen = set()
    for material in _scene_materials(context):
        path = str(material.get(RIM_PATH_PROP) or "")
        if not path or "FMVs" in path:
            continue
        if "fmvs" in path.lower() and path not in seen:
            seen.add(path)
            problems.append(
                f"Texture '{path}' spells FMVs in the wrong case: the engine "
                f"looks for the exact string FMVs, so this screen will never "
                f"play a film or show noise")
    return problems


def _fmv_screen_problems(objs):
    """Return a problem when the level holds more screens than the game keeps.

    A screen is a mesh whose texture path contains `FMVs`, which is the same test
    `smacker.c:129` makes. The engine records at most `MAX_NO_FMVTEXTURES` of them
    (`smacker.c:100`), so the rest never show a film.
    """
    from ...rif.texture_library import RIM_PATH_PROP

    screens = 0
    for obj in objs:
        for material in getattr(obj.data, "materials", ()):
            if material is None:
                continue
            path = material.get(RIM_PATH_PROP) or material.name or ""
            if "FMVs" in str(path):
                screens += 1
                break
    if screens > 10:
        return [f"{screens} FMV screens: the game records at most 10 "
                f"(MAX_NO_FMVTEXTURES), so the rest will never show a film"]
    return []


def _scene_materials(context):
    """Return the materials the objects of the open scene use, once each.

    A .blend carries more than the level: the texture gallery and the shape
    gallery are scenes of their own, and their materials come from the unpacked
    library with lower-case `graphics\\...` paths. Scanning `bpy.data.materials`
    therefore reported screens no level uses. The validator has to look at what
    the open scene actually draws, which is what gets exported.
    """
    scene = getattr(context, "scene", None)
    materials = []
    seen = set()
    for obj in getattr(scene, "objects", ()) or ():
        for slot in getattr(obj, "material_slots", ()) or ():
            material = slot.material
            if material is not None and material.name not in seen:
                seen.add(material.name)
                materials.append(material)
    return materials
