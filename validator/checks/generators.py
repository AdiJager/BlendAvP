"""Generator budget validation rules."""


def _budget_layout_problems(context, spawns):
    """Return what is wrong with how the level pays for its creatures.

    Two faults stop spawning dead and neither looks like anything in game: a
    rate of zero turns the whole system off (`BH_GENER.C:189`), and a maximum of
    zero leaves no room for a creature to be alive. A missing budget is a third:
    `GLOGENDC` is what gives a generator its limits, so without the marker there
    is nothing to read.

    `_collect_global_generator` returns None when the scene has no marker, which
    is why the check for that comes first -- reaching into a missing budget
    raised AttributeError and took the export down, a worse outcome than the
    fault it was reporting.
    """
    from ..collector_adapter import _collect_global_generator
    from ... import placeables

    generators = [spec for spec in spawns
                  if spec.get("kind") not in (
                      placeables.KIND_PLAYER_START_MP,
                      placeables.KIND_PLAYER_START_SP)]
    if not generators:
        return []

    budget = _collect_global_generator(context)
    if budget is None:
        return [
            "The scene has generators but no Global Generator Data. GLOGENDC "
            "is what sets their budget; without it the engine falls back to "
            "its own defaults: 25 creatures at once, 4 a minute rising by 2, "
            "and always aliens. Add Global Generator Data to choose the enemy "
            "and the numbers yourself, or leave it out to keep those values"]

    problems = []
    if not budget.get("npcs_per_minute"):
        problems.append(
            "Global Generator Data has NPCSPerMinute = 0, which disables the "
            "whole generator system silently (BH_GENER.C:189). No generator "
            "will ever create an NPC")
    if not budget.get("max_npcs"):
        problems.append(
            "Global Generator Data has MaxNPCS = 0, so no creature can be "
            "alive at once and nothing will ever spawn")
    return problems
