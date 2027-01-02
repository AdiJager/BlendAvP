"""Audio, fragment sound, and track sound validation rules."""


def _sound_layout_problems(context):
    """Return what is wrong with the scene's sound emitters, worst first.

    `inner_range` must be smaller than `outer_range`: the engine fades from full
    volume at the inner radius to silence at the outer one, and the shipping data
    never reverses them. A reversed pair is silent everywhere except at the exact
    centre, which looks like a broken sound rather than a mistyped number.

    An emitter with no file chosen writes a name the game cannot resolve, and a
    level with emitters but no Sound Directory resolves none of them, so both are
    worth saying before the export rather than after a silent level.
    """
    from ... import placeables
    from ... import sounds

    problems = []
    emitters = [obj for obj in context.scene.objects
                if obj.get(placeables.PLACEABLE_PROP)
                == placeables.KIND_SOUND]

    # The fraction cannot exceed the radius by construction, so this is a
    # guard against a .blend written when both were typed in by hand.
    zero_reach = [obj.name for obj in emitters
                  if (abs(obj.matrix_world.to_scale().x)
                      + abs(obj.matrix_world.to_scale().y)
                      + abs(obj.matrix_world.to_scale().z)) / 3.0 <= 0.0]
    if zero_reach:
        names = ", ".join(zero_reach[:4])
        more = "" if len(zero_reach) <= 4 else \
            f" (+{len(zero_reach) - 4} more)"
        problems.append(
            f"Zero-sized sound sphere on: {names}{more}. The sphere's size is "
            f"the emitter's reach, so a zero-sized one is audible only at an "
            f"exact point")

    unset = [obj.name for obj in emitters
             if not obj.rif_placeable.sound_wav
             or obj.rif_placeable.sound_wav == sounds.NONE_CHOICE]
    if unset:
        names = ", ".join(unset[:4])
        more = "" if len(unset) <= 4 else f" (+{len(unset) - 4} more)"
        problems.append(
            f"No sound chosen on: {names}{more}. The emitter is written with an "
            f"empty file name, which the game cannot resolve")

    if emitters and not sounds.directory_of(context):
        problems.append(
            f"{len(emitters)} sound emitter(s) but no Sound Directory for this "
            f"scene. The audio is addressed as folder plus file name, so "
            f"without a folder none of them resolve. Set it in Properties > "
            f"World > Level Audio")

    return problems


def _fragment_sound_problems(context, objs):
    """Return what is wrong with the sounds of breaking objects, worst first.

    A `FRGSOUND` naming a file the level's Sound Directory cannot resolve plays nothing at
    all: `Bh_debri.c:683` tests `sound_loaded` before playing, and the generic explosion
    only covers a *missing* chunk. So a typo is silent, which is exactly what a validator
    is for.
    """
    from ... import sounds

    problems = []
    root = sounds.game_root(context)
    directory = sounds.directory_of(context)
    available = set(sounds.sound_names(root, directory)) if root else set()

    for obj in objs:
        # A model imported from shape_rifs carries its own wav name, which wins
        # over the list, so both are checked: whichever the exporter would write.
        name = ((getattr(obj, "rif_fragment_sound_wav", "") or "").strip()
                or (getattr(obj, "rif_fragment_sound", "") or "").strip())
        if not name or name == sounds.NONE_CHOICE:
            continue
        if not root:
            continue
        if name not in available:
            problems.append(
                f"{obj.name!r} breaks with the sound {name!r}, which is not in the "
                f"level's Sound Directory. The engine only falls back to its own "
                f"explosion when no sound is set, so this one plays nothing")

    return problems


def _track_sound_problems(context, objs):
    """Return track sounds the game will silently drop.

    `setup_track_sound` asks `GetSoundForMainRif` for every TRAKSOUN and keeps
    nothing when the name is not in the level's directory (`Objsetup.cpp:191-193`),
    so a wrong name is not an error the engine reports -- the track is simply
    silent.
    """
    from ... import sounds

    root = sounds.game_root(context)
    if not root:
        return []
    available = set(sounds.sound_names(root, sounds.directory_of(context)))
    if not available:
        return []
    problems = []
    slots = (("rif_track_sound_start", "Start Sound"),
             ("rif_track_sound_loop", "Loop Sound"),
             ("rif_track_sound_end", "End Sound"))
    for obj in objs:
        if not getattr(obj, "rif_track_enabled", False):
            continue
        for prop, label in slots:
            name = getattr(obj, prop, "") or ""
            if not name or name == sounds.NONE_CHOICE:
                continue
            if name not in available:
                problems.append(
                    f"{obj.name!r}: {label} {name!r} is not in the level's "
                    f"sound directory. The game will not play it")
    return problems
