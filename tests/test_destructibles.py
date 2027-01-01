"""Static/destructible, integrity, mass, and lamp tests."""


from tests.tests_functions_library import (
    _ensure_trigger_properties,
    _make_cube,
    _strategy_fields,
    load_package_module,
    test,
)


@test(order=100)
def test_a_plain_module_carries_no_simple_strategy():
    """A module is architecture: only a door, a track or a video screen gets a strategy.

    Writing a SimpleStrategy on every module shadowed the door's own strategy, so the
    loader never registered a single door in the level.
    """
    builder = load_package_module("rif.builder")

    class _Stub:
        """A module with nothing switched on."""

        rif_placed_light = False
        rif_placed_switch = False
        rif_pickup = False
        rif_module_plat_lift = False
        rif_module_fan = False
        rif_track_enabled = False
        rif_trigger_on_destroy = False
        rif_trigger_on_pickup = False
        rif_destructible = False
        rif_trigger_explosion = "0"
        rif_video_screen = False
        rif_trigger_target = None
        rif_switch_target = None

    assert builder._placed_object_strategy(_Stub(), placed=False) is None, \
        "a plain module should carry no strategy"

    class _Screen(_Stub):
        """A video screen needs its strategy even as a module."""

        rif_video_screen = True

    assert builder._placed_object_strategy(_Screen(), placed=False) is not None, \
        "a video screen needs its strategy even as a module"
    print("    modul bez strategii, ekran z strategia")


@test(order=103)
def test_destructible_integrity_is_clamped_to_twenty():
    """Above 20 the engine marks the object indestructible, so 50 hits must not be written.

    `PVISIBLE.C:1144` reads an integrity above 20 as `Indestructable = Yes`, which is the
    opposite of what the Destructible checkbox asks for; a crate set to 50 hits never broke.
    """
    _ensure_trigger_properties()
    builder = load_package_module("rif.builder")

    obj = _make_cube()
    obj.rif_destructible = True
    obj.rif_integrity = 50
    _strategy_type, _type_id, _mass, integrity = _strategy_fields(
        builder._trigger_strategy(obj))
    assert integrity == 20, f"50 hits exported as {integrity}"

    obj.rif_integrity = 3
    _strategy_type, _type_id, _mass, integrity = _strategy_fields(
        builder._trigger_strategy(obj))
    assert integrity == 3, integrity

    obj.rif_integrity = 0
    _strategy_type, _type_id, _mass, integrity = _strategy_fields(
        builder._trigger_strategy(obj))
    assert integrity == 0, f"zero should mean one hit, got {integrity}"

    obj.rif_integrity = 20
    _strategy_type, _type_id, _mass, integrity = _strategy_fields(
        builder._trigger_strategy(obj))
    assert integrity == 20, integrity
    print("    0 i 20 zapisane bez zmian, 50 -> 20")


@test(order=104)
def test_plain_object_is_static_and_indestructible():
    """A placed object with no options is written as type 0 with integrity 21.

    Without the chunk the engine takes `add_default_object`, which is furniture with
    mass 5 and two hit points -- so the object could be shot across the room and broken.
    """
    _ensure_trigger_properties()
    builder = load_package_module("rif.builder")
    obj = _make_cube()
    chunk = builder._trigger_strategy(obj)
    assert chunk is not None, "a plain object still produces no strategy"
    strategy_type, type_id, mass, integrity = _strategy_fields(chunk)
    assert strategy_type == 62, strategy_type
    assert type_id == 0, f"type {type_id} is not IOT_Static"
    assert mass == 0, f"mass {mass} would let physics move it"
    assert integrity == 21, f"integrity {integrity} is not above 20 (indestructible)"
    print(f"    type={type_id} mass={mass} integrity={integrity}")


@test(order=105)
def test_destructible_object_keeps_its_hit_count():
    """Destructible keeps the author's integrity and a normal mass."""
    _ensure_trigger_properties()
    builder = load_package_module("rif.builder")
    obj = _make_cube()
    obj.rif_destructible = True
    obj.rif_integrity = 3
    chunk = builder._trigger_strategy(obj)
    _strategy_type, type_id, mass, integrity = _strategy_fields(chunk)
    assert type_id == 0, type_id
    assert mass != 0, "a destructible object should keep a mass"
    assert integrity == 3, f"integrity {integrity} lost the author's hit count"
    print(f"    mass={mass} integrity={integrity}")


@test(order=112)
def test_object_mass_comes_from_the_field():
    """A destructible object's mass is the artist's number, and 0 keeps it still.

    `SimpleStrategy.mass` becomes `DynPtr->Mass` (`PVISIBLE.C:1167`), so this is what
    decides whether a shot shifts the object. Retail uses 50 for most things and
    1000-2000 for furniture.
    """
    _ensure_trigger_properties()
    builder = load_package_module("rif.builder")
    obj = _make_cube()
    obj.rif_destructible = True

    obj.rif_object_mass = 1500
    _strategy_type, _type_id, mass, _integrity = _strategy_fields(
        builder._trigger_strategy(obj))
    assert mass == 1500, mass

    obj.rif_object_mass = 0
    _strategy_type, _type_id, mass, _integrity = _strategy_fields(
        builder._trigger_strategy(obj))
    assert mass == 0, "mass 0 should leave a breakable object where it stands"
    print("    1500 g i 0 g zapisane")


@test(order=113)
def test_a_lamp_breaks_in_one_hit_or_not_at_all():
    """The lamp's two states: integrity 0 (one hit) or 21 (indestructible).

    `add_placed_light` keeps only `integrity & 0xff`, and the loader reads 0 as "die
    immediately" and anything above 20 as indestructible, so a hit count would be a
    setting with no middle ground worth showing.
    """
    _ensure_trigger_properties()
    builder = load_package_module("rif.builder")
    obj = _make_cube()
    obj.rif_placed_light = True

    _strategy_type, type_id, mass, integrity = _strategy_fields(
        builder._placed_light_strategy(obj))
    assert integrity == 0, f"a breakable lamp should break in one hit, got {integrity}"
    assert mass == 50, mass

    obj.rif_light_indestructible = True
    _strategy_type, type_id, mass, integrity = _strategy_fields(
        builder._placed_light_strategy(obj))
    assert integrity == 21, f"indestructible should write 21, got {integrity}"
    print("    jedno trafienie (0) i niezniszczalna (21)")


@test(order=114)
def test_lamp_can_show_its_off_colour_instead_of_going_dark():
    """Switch a lamp off and it goes dark; SwapColourBright makes it the Off Color.

    `SendRequestToPlacedLight` sets LightBright to zero on a standard off request
    (`bh_light.c:692-707`), and only the flag uses the down colour instead
    (`:956-967`). The Off Color is otherwise only where a fade or a strobe ends.
    """
    _ensure_trigger_properties()
    builder = load_package_module("rif.builder")
    obj = _make_cube()
    obj.rif_placed_light = True
    obj.rif_light_colour = (1.0, 0.0, 0.0)
    obj.rif_light_off_colour = (0.0, 1.0, 0.0)

    chunk = builder._placed_light_for(obj)
    assert chunk.flags & 0x1, hex(chunk.flags)          # On at Start
    assert not chunk.flags & 0x2, hex(chunk.flags)      # dark, as before
    assert chunk.down_colour == 0x00FF00, hex(chunk.down_colour)

    obj.rif_light_swap_colour = True
    chunk = builder._placed_light_for(obj)
    assert chunk.flags & 0x2, hex(chunk.flags)
    print("    SwapColourBright: off pokazuje Off Color zamiast gasnac")
