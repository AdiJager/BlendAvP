"""Track, fan, and PARGENDA particle tests."""


from tests.tests_functions_library import (
    _cubes_at,
    _ensure_module_stub_properties,
    _ensure_track_properties,
    _fan_wind_direction,
    bpy,
    load_operators,
    load_package_module,
    struct,
    test,
)


@test(order=164)
def test_track_quaternions_are_floats_and_the_fan_blows_along_plus_y():
    """A fan's track stores float quats and its wind follows the axle.

    `ChunkQuat` is four floats and the loader copies it raw, so the old 16.16
    ints read as denormal noise and every track lost its orientation. The wind
    is the axis of the rotation between two sections, taken as a world vector;
    with a step about the axle it lands on the fan's local +Y, which Blender
    calls forward.
    """
    _ensure_track_properties()
    _ensure_module_stub_properties()
    builder = load_package_module("rif.builder")
    fan = _cubes_at([(0.0, 0.0, 0.0)])[0]
    fan.rif_module_fan = True
    fan.rif_track_enabled = True
    fan.rif_track_sections = 3
    fan.rif_track_turn_degrees = 120.0

    chunk = builder._track_for(fan)
    payload = chunk.payload()
    count = struct.unpack_from("<i", payload, 0)[0]
    assert count == 3, count
    flags = struct.unpack_from("<i", payload, 4 + 76 * count)[0]
    assert flags & 0x80000000, hex(flags & 0xFFFFFFFF)   # quats already sorted
    assert flags & 0x3 == 0x3, hex(flags & 0xFFFFFFFF)    # loop + play at start

    for index in range(count):
        base = 4 + 76 * index
        start = struct.unpack_from("<4f", payload, base)
        end = struct.unpack_from("<4f", payload, base + 16)
        assert abs(sum(v * v for v in start) - 1.0) < 1e-4, start
        assert abs(sum(v * v for v in end) - 1.0) < 1e-4, end
        direction = _fan_wind_direction(start, end)
        assert direction == (0.0, 0.0, 1.0), direction

    # Turning the object has to turn the wind with it: that is what "local +Y"
    # means, and retail does it (`Genshd1 fan01` blows along its own axle).
    fan.rotation_euler = (0.0, 0.0, 1.5707963267948966)
    bpy.context.view_layer.update()
    turned = builder._track_for(fan).payload()
    start = struct.unpack_from("<4f", turned, 4)
    end = struct.unpack_from("<4f", turned, 4 + 16)
    turned_direction = _fan_wind_direction(start, end)
    assert turned_direction != (0.0, 0.0, 1.0), \
        "the wind ignored the object's rotation"
    # A quarter turn about Blender's Z (RIF Y) puts the axle on the X line. The
    # engine reads the axis of the turn with its own fixed-point arithmetic and
    # can land on either sign of it, so only the line is asserted here.
    assert abs(turned_direction[0]) > 0.99, turned_direction
    print("    floaty, 3 sekcje, wiatr +Z; po obrocie o 90 st. wiatr (1,0,0)")


@test(order=165)
def test_track_end_point_rotation_sets_the_final_orientation():
    """A turned End Point aims the track: the object arrives in that rotation.

    The marker used to be read for its position only, so an author who rotated
    it saw nothing happen. For a fan the turn is split over its sections, which
    is how a fan is aimed by eye; for everything else the section simply ends in
    the marker's orientation.
    """
    import math

    _ensure_track_properties()
    _ensure_module_stub_properties()
    builder = load_package_module("rif.builder")
    fan, marker, lift = _cubes_at([(0.0, 0.0, 0.0), (3.0, 0.0, 0.0),
                                   (-3.0, 0.0, 0.0)])
    marker.rotation_euler = (0.0, 0.0, math.radians(180.0))
    bpy.context.view_layer.update()

    fan.rif_module_fan = True
    fan.rif_track_enabled = True
    fan.rif_track_sections = 3
    fan.rif_track_end = marker

    track = load_package_module("rif.chunks.track")
    expected = track.conjugate(track.quaternion_payload(marker.matrix_world))
    payload = builder._track_for(fan).payload()
    count = struct.unpack_from("<i", payload, 0)[0]
    assert count == 3, count
    last = struct.unpack_from("<4f", payload, 4 + 76 * (count - 1) + 16)
    # The last section ends where the marker points.
    difference = max(abs(a - b) for a, b in zip(last, expected))
    assert difference < 1e-3, (last, expected)

    # A lift has no spin: its single section just ends turned.
    lift.rif_track_enabled = True
    lift.rif_track_end = marker
    lift_payload = builder._track_for(lift).payload()
    lift_end = struct.unpack_from("<4f", lift_payload, 4 + 16)
    difference = max(abs(a - b) for a, b in zip(lift_end, expected))
    assert difference < 1e-3, (lift_end, expected)
    print("    koniec trasy ustawia orientacje, fan dzieli obrot na sekcje")


@test(order=166)
def test_turning_a_fan_on_gives_it_the_track_it_requires():
    """A fan cannot exist without a track, so enabling one enables the other.

    `add_fan` asserts on a missing track (`Objsetup.cpp:1159`), which makes a
    fan without one a level that will not load. The panel used to hide the
    blades fields behind that same switch, so the one control a fan needs was
    invisible until the author found it.
    """
    placeables = load_package_module("placeables")

    class Stand_in:
        pass

    fan = Stand_in()
    fan.rif_module_fan = True
    fan.rif_track_enabled = False
    placeables._fan_enables_its_track(fan, None)
    assert fan.rif_track_enabled is True

    tracking = Stand_in()
    tracking.rif_module_fan = True
    tracking.rif_track_enabled = True
    placeables._fan_enables_its_track(tracking, None)
    assert tracking.rif_track_enabled is True

    plain = Stand_in()
    plain.rif_module_fan = False
    plain.rif_track_enabled = False
    placeables._fan_enables_its_track(plain, None)
    assert plain.rif_track_enabled is False
    print("    Fan wlacza track, zwykly obiekt nie")


@test(order=167)
def test_end_point_is_not_reported_as_an_unexported_object():
    """A track's End Point is a marker, so it must not count as a skipped kind.

    It is read by the moving object's track (`rif_track_end`) and never becomes a
    chunk of its own. Missing from the "handled elsewhere" list, it made every
    level with a track warn about an object that was working exactly as intended.
    """
    import inspect as inspect_module

    operators = load_operators()
    source = inspect_module.getsource(operators._collect_spawns)
    assert "placeables.KIND_TRACK_END" in source, \
        "the End Point is not in the handled-elsewhere list"
    # It has to sit in that tuple, near the other handled kinds, and not in some
    # unrelated branch of the same function.
    marker = source.find("KIND_PARTICLE_GENERATOR")
    window = source[max(0, marker - 900):marker + 200]
    assert "KIND_TRACK_END" in window, window[-300:]
    print("    End Point nie jest zglaszany jako niewyeksportowany")


@test(order=168)
def test_a_negative_fan_strength_draws_things_in():
    """The strength keeps its sign: negative is the same push the other way.

    The loader keeps the magnitude and flips the wind direction when the
    strength is negative (`Objsetup.cpp:1196-1203`), so suction is a signed
    number and not a second field -- 37 of retail's 95 fans are written that way,
    and 16 more have zero strength and only spin.
    """
    _ensure_track_properties()
    builder = load_package_module("rif.builder")
    fan = _cubes_at([(0.0, 0.0, 0.0)])[0]
    fan.rif_module_fan = True

    fan.rif_fan_strength = -0.5
    drawn = struct.unpack_from(
        "<i", builder._build_fan_strategy_chunk(fan).payload(), 28)[0]
    assert drawn == -50, drawn

    fan.rif_fan_strength = 0.5
    blown = struct.unpack_from(
        "<i", builder._build_fan_strategy_chunk(fan).payload(), 28)[0]
    assert blown == 50, blown

    fan.rif_fan_strength = 0.0
    still = struct.unpack_from(
        "<i", builder._build_fan_strategy_chunk(fan).payload(), 28)[0]
    assert still == 0, still
    print("    -0.5 -> -50, 0.5 -> 50, 0 -> 0")


@test(order=169)
def test_pargenda_puts_the_inactive_flag_right_after_type():
    """The engine reads PARGENDA flags right after type, not after the two spares.

    `AVP_Particle_Generator_Data_Chunk`'s loader reads type, flags, the four shorts,
    the two spares (`AVPCHUNK.CPP:827-844`); the header struct lists the shorts first.
    The writer followed the struct, so `time` and `probability` landed where the engine
    reads `flags`: a silent pair (0, 0) read as active, and the Bugout Fan emitters
    fired from level load instead of waiting for the switch.
    """
    particle = load_package_module("rif.chunks.particle")
    trigger = load_package_module("rif.chunks.trigger")

    off = particle.ParticleGenerator(
        name="Sparks.Fan.001", position=(1000, 2000, 3000),
        particle_type=particle.PARGEN_TYPE_SPARK, frequency_seconds=2.0,
        probability=80, quantity=0, speed_metres=0.0, active=False)
    payload = off.chunk().data.payload()
    ptype, flags = struct.unpack_from("<2i", payload, 0)
    time_t, prob, speed, qty = struct.unpack_from("<4H", payload, 8)
    spare1, spare2 = struct.unpack_from("<2i", payload, 16)
    assert ptype == particle.PARGEN_TYPE_SPARK, ptype
    assert flags == particle.PARGEN_FLAG_INACTIVE, flags
    assert (time_t, prob, speed, qty) == (20, 80, 0, 0), (time_t, prob, speed, qty)
    assert (spare1, spare2) == (0, 0), (spare1, spare2)
    assert payload[24:32] == trigger.virtual_object_id("Sparks.Fan.001")
    assert payload[68:].split(b"\x00")[0] == b"Sparks.Fan.001"

    on = particle.ParticleGenerator(
        name="Steam.Fan.001", position=(0, 0, 0),
        particle_type=particle.PARGEN_TYPE_STEAM, quantity=50,
        speed_metres=4.0, active=True)
    payload = on.chunk().data.payload()
    ptype, flags = struct.unpack_from("<2i", payload, 0)
    time_t, prob, speed, qty = struct.unpack_from("<4H", payload, 8)
    assert (ptype, flags) == (particle.PARGEN_TYPE_STEAM, 0), (ptype, flags)
    assert (time_t, prob, speed, qty) == (0, 0, 400, 50), (time_t, prob, speed, qty)
    print("    PARGENDA: typ, flags, czas, szansa, szybkosc, ilosc")
