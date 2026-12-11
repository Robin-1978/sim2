"""Shared mesh construction and painted material palette for the Blender asset kit."""

import math

import bmesh
import bpy
from mathutils import Matrix, Vector

PALETTE = {
    "lacquer_ink": (0.026, 0.067, 0.087),
    "chine_red": (0.378, 0.046, 0.029),
    "antique_gold": (0.56, 0.31, 0.092),
    "bone_inlay": (0.80, 0.67, 0.43),
    "madder": (0.264, 0.035, 0.045),
    "tea_shade": (0.035, 0.105, 0.065),
    "tea_leaf": (0.067, 0.208, 0.095),
    "tea_flush": (0.196, 0.338, 0.108),
    "red_earth": (0.42, 0.137, 0.071),
    "canyon_shadow": (0.205, 0.078, 0.053),
    "burnt_siena": (0.53, 0.212, 0.112),
    "sunwashed_clay": (0.65, 0.365, 0.193),
    "chalk": (0.69, 0.55, 0.36),
    "reed": (0.28, 0.34, 0.109),
    "reed_shadow": (0.132, 0.235, 0.11),
    "reed_straw": (0.52, 0.414, 0.184),
    "thatch": (0.42, 0.277, 0.104),
    "thatch_tip": (0.445, 0.279, 0.103),
    "thatch_shadow": (0.225, 0.148, 0.067),
    "thatch_dry": (0.54, 0.37, 0.161),
    "delta_lime": (0.62, 0.61, 0.480),
    "wool_blue": (0.067, 0.171, 0.218),
    "reed_tar": (0.108, 0.093, 0.064),
    "dust": (0.58, 0.37, 0.20),
    "dust_light": (0.68, 0.47, 0.29),
    "shoulder": (0.36, 0.25, 0.14),
    "grass": (0.19, 0.29, 0.19),
    "grass_light": (0.28, 0.37, 0.23),
    "grass_dark": (0.12, 0.23, 0.17),
    "fir": (0.068, 0.133, 0.088),
    "fir_tips": (0.12, 0.199, 0.121),
    "fir_shadow": (0.048, 0.105, 0.077),
    "aspen_gold": (0.55, 0.34, 0.085),
    "aspen_leaf": (0.39, 0.29, 0.115),
    "aspen_shade": (0.26, 0.22, 0.098),
    "birch": (0.45, 0.39, 0.25),
    "willow": (0.20, 0.285, 0.15),
    "willow_tip": (0.264, 0.355, 0.157),
    "willow_shade": (0.092, 0.155, 0.091),
    "willow_bark": (0.202, 0.164, 0.109),
    "water": (0.09, 0.27, 0.35),
    "water_light": (0.17, 0.37, 0.43),
    "water_dark": (0.07, 0.22, 0.30),
    "rock": (0.33, 0.35, 0.36),
    "rock_light": (0.46, 0.48, 0.44),
    "rock_dark": (0.24, 0.29, 0.30),
    "slate": (0.159, 0.186, 0.172),
    "slate_face": (0.248, 0.260, 0.228),
    "slate_seam": (0.185, 0.213, 0.199),
    "plaster": (0.67, 0.56, 0.38),
    "wood": (0.32, 0.16, 0.076),
    "oak": (0.49, 0.28, 0.13),
    "beam": (0.19, 0.086, 0.038),
    "oak_light": (0.59, 0.39, 0.21),
    "roof": (0.17, 0.23, 0.27),
    "roof_edge": (0.26, 0.33, 0.35),
    "blue_tile": (0.105, 0.189, 0.247),
    "tile_shadow": (0.097, 0.142, 0.163),
    "clay_tile": (0.38, 0.158, 0.078),
    "clay_worn": (0.46, 0.224, 0.125),
    "ferry_timber": (0.15, 0.093, 0.060),
    "ferry_board": (0.313, 0.227, 0.141),
    "ferry_plank": (0.352, 0.262, 0.173),
    "gate_lacquer": (0.356, 0.085, 0.047),
    "red_canvas": (0.49, 0.13, 0.086),
    "cobbles": (0.24, 0.225, 0.178),
    "field_soil": (0.19, 0.102, 0.052),
    "furrow": (0.159, 0.095, 0.053),
    "grain_leaf": (0.191, 0.223, 0.070),
    "grain_head": (0.52, 0.344, 0.11),
    "linen": (0.76, 0.65, 0.46),
    "awning": (0.21, 0.28, 0.25),
    "hemp": (0.44, 0.35, 0.20),
    "skin": (0.63, 0.37, 0.20),
    "pants": (0.17, 0.22, 0.20),
    "work_coat": (0.55, 0.31, 0.15),
    "guard_coat": (0.23, 0.32, 0.35),
    "mantel": (0.09, 0.22, 0.23),
    "iron": (0.12, 0.16, 0.17),
    "vermilion": (0.59, 0.10, 0.076),
    "indigo": (0.13, 0.31, 0.48),
    "saffron": (0.87, 0.54, 0.093),
    "fire_core": (0.98, 0.50, 0.07),
    "fire_tip": (0.89, 0.18, 0.018),
    "flame": (1.0, 0.42, 0.061),
    "mule_coat": (0.31, 0.206, 0.129),
    "mule_belly": (0.43, 0.309, 0.214),
    "mule_points": (0.145, 0.106, 0.076),
    "mule_muzzle": (0.48, 0.363, 0.249),
}
MATERIALS: dict[str, bpy.types.Material] = {}


def make_materials() -> None:
    for name, value in PALETTE.items():
        material = bpy.data.materials.new(name)
        material.diffuse_color = (*value, 1.0)
        if material.node_tree is None:
            material.use_nodes = True
        shader = material.node_tree.nodes.get("Principled BSDF")
        shader.inputs["Base Color"].default_value = (*value, 1.0)
        shader.inputs["Roughness"].default_value = 0.44 if name.startswith("water") else 0.83
        if name in {"flame", "fire_core", "fire_tip"}:
            shader.inputs["Emission Color"].default_value = (*value, 1.0)
            shader.inputs["Emission Strength"].default_value = 0.75 if name == "flame" else 0.42
        MATERIALS[name] = material


def empty(name: str, parent=None, origin=(0.0, 0.0, 0.0)):
    node = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(node)
    node.empty_display_size = 0.20
    node.parent = parent
    node.location = origin
    return node


def finish(obj, parent, name, color):
    obj.name = name
    obj.parent = parent
    obj.data.materials.append(MATERIALS[color])
    return obj


def primitive(parent, name, origin, color, create, **dimensions):
    # Build directly in mesh data so adding a plank or a stalk adds one object
    # without reevaluating the rest of the scenery board.
    geometry = bmesh.new()
    try:
        geometry.loops.layers.uv.new()
        create(geometry, calc_uvs=True, **dimensions)
        data = bpy.data.meshes.new(name)
        geometry.to_mesh(data)
    finally:
        geometry.free()
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    finish(obj, parent, name, color)
    obj.location = origin
    return obj


def box(parent, name, origin, size, color, bevel=0.0):
    obj = primitive(parent, name, origin, color, bmesh.ops.create_cube,
                    size=1, matrix=Matrix.Diagonal((*size, 1.0)))
    if bevel:
        modifier = obj.modifiers.new("Corner wear", "BEVEL")
        modifier.width = bevel
        modifier.segments = 1
    return obj


def mesh(parent, name, vertices, faces, color, thickness=0.0):
    data = bpy.data.meshes.new(name)
    data.from_pydata(vertices, [], faces)
    data.update()
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    finish(obj, parent, name, color)
    if thickness:
        shell = obj.modifiers.new("Material thickness", "SOLIDIFY")
        shell.thickness = thickness
        shell.offset = 0.0
    return obj


def shaft(parent, name, start, end, radius, color, sides=9):
    start, end = Vector(start), Vector(end)
    delta = end - start
    obj = cone(parent, name, (start + end) / 2, delta.length, radius, radius, color, sides)
    obj.rotation_euler = delta.to_track_quat("Z", "Y").to_euler()
    return obj


def cone(parent, name, origin, height, lower, upper, color, sides=8):
    return primitive(parent, name, origin, color, bmesh.ops.create_cone, cap_ends=True,
                     segments=sides, radius1=lower, radius2=upper, depth=height)


def oval(parent, name, origin, radii, color):
    return primitive(parent, name, origin, color, bmesh.ops.create_icosphere,
                     subdivisions=2, radius=1, matrix=Matrix.Diagonal((*radii, 1.0)))


def compact_meshes(root) -> None:
    """Keep the controls as separate nodes and merge the meshes they drive."""
    groups = [root, *(node for node in root.children_recursive if node.type == "EMPTY")]
    for node in groups:
        group = [part for part in node.children if part.type == "MESH"]
        if not group:
            continue
        bpy.ops.object.select_all(action="DESELECT")
        for part in group:
            part.select_set(True)
        bpy.context.view_layer.objects.active = group[0]
        bpy.ops.object.convert(target="MESH")
        if len(group) > 1:
            bpy.ops.object.join()
        bpy.context.object.name = f"{node.name}Mesh"


def bake_palette(root, layer: str) -> None:
    """Keep the palette with one draw surface for each matte model part."""
    material = bpy.data.materials.get(layer)
    if material is None:
        material = bpy.data.materials.new(layer)
        material.use_nodes = True
        tree = material.node_tree
        shader = tree.nodes.get("Principled BSDF")
        shader.inputs["Roughness"].default_value = 0.83
        colors = tree.nodes.new("ShaderNodeVertexColor")
        colors.layer_name = layer
        tree.links.new(colors.outputs["Color"], shader.inputs["Base Color"])
    for part in root.children_recursive:
        if part.type != "MESH":
            continue
        geometry = part.data
        palette = [entry.diffuse_color[:] for entry in geometry.materials]
        colors = geometry.color_attributes.new(name=layer, type="FLOAT_COLOR", domain="CORNER")
        for face in geometry.polygons:
            tint = palette[face.material_index]
            for corner in face.loop_indices:
                colors.data[corner].color = tint
        geometry.materials.clear()
        geometry.materials.append(material)


def shaped_body(parent, name, rings, color, lengthwise=False):
    """Join elliptical cross sections for cloth and animal silhouettes."""
    sides = 12
    vertices = []
    for center, rx, ry in rings:
        for index in range(sides):
            a = math.tau * index / sides
            u, v = rx * math.cos(a), ry * math.sin(a)
            dx, dy, dz = (u, 0, v) if lengthwise else (u, v, 0)
            vertices.append((center[0] + dx, center[1] + dy, center[2] + dz))
    faces = [tuple(reversed(range(sides)))]
    for row in range(len(rings) - 1):
        for i in range(sides):
            a, b = row * sides + i, row * sides + (i + 1) % sides
            faces.append((a, b, b + sides, a + sides))
    faces.append(tuple(range(len(vertices) - sides, len(vertices))))
    body = mesh(parent, name, vertices, [f[::-1] for f in faces] if lengthwise else faces, color)
    for face in body.data.polygons[1:-1]:
        face.use_smooth = True
    return body
