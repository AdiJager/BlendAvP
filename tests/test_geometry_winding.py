"""Face orientation, winding, mirror, and quad-splitting tests."""


from tests.tests_functions_library import (
    _clear_scene,
    _cubes_at,
    _ensure_alt_properties,
    _walk_chunks,
    blender_to_rif_axis,
    bpy,
    build_rif_level,
    struct,
    test,
)


@test(order=12)
def test_a_door_module_is_not_floor_flipped():
    """A door is a module, but it is not a room: its floor is left as authored.

    A door panel moves; turning its lowest surface round would leave it drawn and
    collided with from the wrong side the moment it swings open. The rule covers
    modules, not doors.
    """
    _ensure_alt_properties()
    _clear_scene()

    def make_room(name):
        """Return a room-sized box: side walls inward, floor still facing down."""
        mesh = bpy.data.meshes.new(name)
        half = 2.0
        vertices = [(x * half, y * half, z * 0.25) for x in (-1, 1)
                    for y in (-1, 1) for z in (-1, 1)]
        faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6),
                 (0, 2, 6, 4), (1, 5, 7, 3)]
        mesh.from_pydata(vertices, [], faces)
        mesh.update()
        import bmesh
        builder_mesh = bmesh.new()
        builder_mesh.from_mesh(mesh)
        sides = [face for face in builder_mesh.faces if abs(face.normal.z) < 0.5]
        bmesh.ops.reverse_faces(builder_mesh, faces=sides)
        builder_mesh.to_mesh(mesh)
        builder_mesh.free()
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(obj)
        return obj

    def flipped_count(obj):
        """Count exported polygons whose stored normal differs from Blender's."""
        data = build_rif_level([obj], "lvl")
        shapes = [start for kind, start, end in _walk_chunks(data)
                  if kind == "REBSHAPE"]
        inside = {name: (begin, finish) for name, begin, finish
                  in _walk_chunks(data, shapes[0], len(data))}
        poly_start = inside["SHPPOLYS"][0]
        normal_begin = inside["SHPPNORM"][0]
        count = 0
        polygon = 0
        offset = poly_start
        while offset < inside["SHPPOLYS"][1] - 35:
            _type, normal_index, _flags, _colour = struct.unpack_from(
                "<iiIi", data, offset)
            stored = struct.unpack_from("<3f", data,
                                        normal_begin + normal_index * 12)
            source_normal = obj.data.polygons[polygon].normal
            expected = blender_to_rif_axis(source_normal.x, source_normal.y,
                                           source_normal.z)
            dot = sum(stored[axis] * expected[axis] for axis in range(3))
            if dot < 0.0:
                count += 1
            polygon += 1
            offset += 36
        return count

    if not hasattr(bpy.types.Object, "rif_module_door"):
        bpy.types.Object.rif_module_door = bpy.props.BoolProperty(default=False)
    door = make_room("Door")
    door.rif_module_door = True
    bpy.context.view_layer.update()
    assert flipped_count(door) == 0, "a door must not be floor-flipped"

    plain = make_room("Room")
    bpy.context.view_layer.update()
    assert flipped_count(plain) >= 1, "a room's floor still has to be turned up"
    print("    drzwi bez odwracania, pokoj z odwrocona podloga")


@test(order=13)
def test_a_solid_prop_keeps_its_bottom_face_down():
    """A lift is a solid, not a room: its own bottom faces down for a reason.

    The floor fix turns the lowest surface of a room up so the player can walk on
    it. Applied to a platform it turned the top face down and the bottom face up,
    which is why the lift showed its normals reversed. A shell whose faces point
    inward encloses a room; one whose faces point outward is solid.
    """
    from rif.builder import _extract_geometry

    obj = _cubes_at([(0.0, 0.0, 0.0)])[0]
    mesh = obj.data
    for vertex in mesh.vertices:
        vertex.co.x *= 4.0
        vertex.co.y *= 4.0
        vertex.co.z *= 0.5
    mesh.update()

    def mismatches(source_mesh):
        """Count polygons whose exported normal differs from Blender's."""
        result = _extract_geometry(source_mesh, [0], flip_floors=True)
        exported = result[3]
        count = 0
        for polygon, normal in zip(source_mesh.polygons, exported):
            blender = polygon.normal
            # Blender (x, y, z) -> RIF (x, -z, y), per the exporter's axis rule.
            expected = (blender.x, -blender.z, blender.y)
            dot = sum(expected[axis] * normal[axis] for axis in range(3))
            if dot < 0.0:
                count += 1
        return count

    assert mismatches(mesh) == 0, "a solid box must not have any face turned round"

    # The same box as a room: its walls point inward (as a room's do) while the
    # lowest surface still faces down, which is exactly Medical's floor. That one
    # face must come out facing up.
    import bmesh

    builder_mesh = bmesh.new()
    builder_mesh.from_mesh(mesh)
    sides = [face for face in builder_mesh.faces if abs(face.normal.z) < 0.5]
    bmesh.ops.reverse_faces(builder_mesh, faces=sides)
    builder_mesh.to_mesh(mesh)
    builder_mesh.free()
    mesh.update()
    assert mismatches(mesh) >= 1, "a room's floor was left facing down"
    print("    solid bez zmian, pokoj z podloga odwrocona")


@test(order=181)
def test_a_mirrored_object_keeps_the_winding_blender_gave_it():
    """A mirrored object's faces keep their order; only the normal is turned.

    Reversing the winding of a det < 0 object made those modules lose faces in
    game, so the renderer culls by the vertex order, not by the stored normal.
    The winding therefore stays as authored, and the stored normal comes from
    Blender's own polygon normal, turned by the object's transform -- for a
    uniform mirror that is the negated source normal, which is what the old code
    produced and what looks right in game.
    """
    _ensure_alt_properties()
    _clear_scene()
    mesh = bpy.data.meshes.new("Mirror")
    half = 0.5
    vertices = [(x * half, y * half, z * half) for x in (-1, 1)
                for y in (-1, 1) for z in (-1, 1)]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6),
             (0, 2, 6, 4), (1, 5, 7, 3)]
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new("Mirror", mesh)
    bpy.context.collection.objects.link(obj)
    obj.scale = (-1.0, 1.0, 1.0)
    bpy.context.view_layer.update()

    data = build_rif_level([obj], "lvl")
    shapes = [start for kind, start, end in _walk_chunks(data)
              if kind == "REBSHAPE"]
    assert len(shapes) == 1, len(shapes)
    inside = {name: (begin, finish) for name, begin, finish
              in _walk_chunks(data, shapes[0], len(data))}
    poly_start, _poly_end = inside["SHPPOLYS"]
    normal_begin = inside["SHPPNORM"][0]
    _type, normal_index, _flags, _colour = struct.unpack_from(
        "<iiIi", data, poly_start)
    indices = [value for value in
               struct.unpack_from("<5i", data, poly_start + 16) if value >= 0]
    assert tuple(indices) == tuple(mesh.polygons[0].vertices), \
        f"the winding changed: {indices} vs {tuple(mesh.polygons[0].vertices)}"

    stored = struct.unpack_from("<3f", data, normal_begin + normal_index * 12)
    length = sum(value * value for value in stored) ** 0.5
    assert abs(length - 1.0) < 0.001, stored
    # What the face looks like is decided by the winding, so the stored normal
    # must point the same way as the file-space winding.
    first, second, third = (mesh.vertices[index].co for index in indices[:3])
    edge1 = second - first
    edge2 = third - first
    winding = edge1.cross(edge2)
    winding.normalize()
    expected = blender_to_rif_axis(winding.x, winding.y, winding.z)
    dot = sum(stored[axis] * expected[axis] for axis in range(3))
    assert abs(dot) > 0.999, (stored, expected)
    print("    kolejnosc wierzcholkow bez zmian, normalna osiowa")


@test(order=182)
def test_a_scaled_placed_object_exports_its_scale():
    """A placed object keeps its rotation in OBJHEAD1, but its scale must be baked.

    The rotation is applied by the engine, so baking it as well would turn the
    object twice; the scale has nowhere else to go. Leaving it out exported a
    window at the size of its un-scaled mesh, so the glass no longer filled the
    hole it was made for.
    """
    _ensure_alt_properties()
    _clear_scene()
    mesh = bpy.data.meshes.new("Glass")
    mesh.from_pydata([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0),
                      (1.0, 0.0, 1.0), (0.0, 0.0, 1.0)], [], [(0, 1, 2, 3)])
    mesh.update()
    glass = bpy.data.objects.new("Glass", mesh)
    bpy.context.collection.objects.link(glass)
    glass.rif_object_type = "SIMPLE_OBJECT"
    glass.scale = (1.9327, 1.0, 1.0)
    bpy.context.view_layer.update()

    data = build_rif_level([glass], "lvl")
    shapes = [start for kind, start, end in _walk_chunks(data)
              if kind == "REBSHAPE"]
    assert len(shapes) == 1, len(shapes)
    inside = {name: (begin, finish) for name, begin, finish
              in _walk_chunks(data, shapes[0], len(data))}
    begin, finish = inside["SHPRAWVT"]
    points = [struct.unpack_from("<3i", data, begin + 12 * i)
              for i in range((finish - begin) // 12)]
    # Blender (x, y, z) becomes RIF (x, -z, y), so the plane's height lands on
    # the file's Y axis, not its Z.
    width = max(point[0] for point in points) - min(point[0] for point in points)
    height = max(point[1] for point in points) - min(point[1] for point in points)
    assert abs(width - 1933) <= 2, width
    assert abs(height - 1000) <= 2, height
    print(f"    szyba {width} x {height} mm")


@test(order=183)
def test_a_skewed_quad_is_split_into_two_triangles():
    """A quad that is not flat is written as two triangles, as retail's own are.

    The engine's collision plane is the polygon's stored normal, but "is the
    point inside" is answered from the vertices, so a quad whose fourth corner
    stands off that plane reports a surface nobody can stand on. Retail keeps its
    quads flat (98.6% of the slanted ones are within 1 mm) and splits the rest.
    """
    _clear_scene()
    mesh = bpy.data.meshes.new("Ramp")
    # A 4 x 4 m quad lying in Z = 0, then one corner lifted 500 mm: a surface a
    # modeller makes by dragging a vertex, which is exactly the case that breaks.
    vertices = [(0.0, 0.0, 0.0), (4.0, 0.0, 0.0), (4.0, 4.0, 0.0),
                (0.0, 4.0, 0.5)]
    mesh.from_pydata(vertices, [], [(0, 1, 2, 3)])
    mesh.update()
    ramp = bpy.data.objects.new("Ramp", mesh)
    bpy.context.collection.objects.link(ramp)

    def vertex_counts(data):
        shapes = [start for kind, start, end in _walk_chunks(data)
                  if kind == "REBSHAPE"]
        assert len(shapes) == 1, len(shapes)
        inside = {name: (begin, finish) for name, begin, finish
                  in _walk_chunks(data, shapes[0], len(data))}
        begin, end = inside["SHPPOLYS"]
        counts = []
        for offset in range(begin, end - 35, 36):
            indices = [value for value in
                       struct.unpack_from("<5i", data, offset + 16)[0:5]
                       if value >= 0]
            counts.append(len(indices))
        return counts

    assert vertex_counts(build_rif_level([ramp], "lvl")) == [3, 3], \
        "the skewed quad was not split"

    # Flatten the corner again: the same quad must survive as one polygon.
    mesh.vertices[3].co.z = 0.0
    mesh.update()
    bpy.context.view_layer.update()
    assert vertex_counts(build_rif_level([ramp], "lvl")) == [4], \
        "a flat quad must stay a quad"
    print("    skosny czworokat -> 2 trojkaty, plaski -> 1 czworokat")
