"""Build the editable Blender kit and export its modular runtime assets."""

from __future__ import annotations

import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

WIDTH = 3.4
HALF_TILE = 3.0
FLOOR = 0.035
PALETTE = {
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
    "willow_tip": (0.36, 0.40, 0.192),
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
    "flame": (1.0, 0.42, 0.061),
    "mule_coat": (0.31, 0.206, 0.129),
    "mule_belly": (0.43, 0.309, 0.214),
    "mule_points": (0.145, 0.106, 0.076),
    "mule_muzzle": (0.48, 0.363, 0.249),
}
MATERIALS: dict[str, bpy.types.Material] = {}
FACTIONS = {
    "mabang": ("马帮", "vermilion"),
    "stone": ("石工社", "indigo"),
    "lantern": ("灯会", "saffron"),
}
BAKED_PALETTES = {
    "units/work_crew", "units/guard_squad", "units/draft_mule", "terrain/slate_bluff",
    "landmarks/grain_field", "landmarks/market_homes", "landmarks/market_stalls",
    "landmarks/stone_cuttings", "landmarks/forest_yard",
    "props/dry_wall", "props/stone_causeway", "props/river_landing", "props/waystone",
    "landmarks/ferry_shed", "landmarks/caravan_yard", "landmarks/irrigation_head",
    "props/moored_skiff", "props/market_gate", "terrain/bank_willow",
    "props/terrace_stair", "terrain/scree_fan",
    "terrain/pine_cluster", "terrain/autumn_grove", "terrain/rock_cluster",
    "landmarks/market_weighhouse", "landmarks/forest_logyard", "landmarks/ferry_signal",
    "landmarks/quarry_gallery", "units/freight_handler",
}


@dataclass
class Asset:
    key: str
    label: str
    root: bpy.types.Object
    notes: dict


def make_materials() -> None:
    for name, value in PALETTE.items():
        material = bpy.data.materials.new(name)
        material.diffuse_color = (*value, 1.0)
        if material.node_tree is None:
            material.use_nodes = True
        shader = material.node_tree.nodes.get("Principled BSDF")
        shader.inputs["Base Color"].default_value = (*value, 1.0)
        shader.inputs["Roughness"].default_value = 0.44 if name.startswith("water") else 0.83
        if name == "flame":
            shader.inputs["Emission Color"].default_value = (*value, 1.0)
            shader.inputs["Emission Strength"].default_value = 0.75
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


def platform(parent, width, depth, color="rock", height=0.18):
    box(parent, "Footing", (0, 0, height / 2), (width, depth, height), color, 0.07)


def yard(parent, width, depth, color, height=0.13):
    outline = [(-0.33, -0.50), (0.22, -0.51), (0.48, -0.34), (0.50, 0.18),
               (0.32, 0.47), (-0.16, 0.50), (-0.49, 0.29), (-0.50, -0.21)]
    vertices = [(x * width * taper, y * depth * taper, z)
                for z, taper in [(-0.13, 1.0), (height, 0.94)] for x, y in outline]
    count = len(outline)
    faces = [(j, (j + 1) % count, (j + 1) % count + count, j + count) for j in range(count)]
    faces.append(tuple(range(count, count * 2)))
    mesh(parent, "Graded yard", vertices, faces, color)


def crate(parent, x, y, z, size=0.45):
    box(parent, "Crate", (x, y, z + size / 2), (size, size * 0.9, size), "oak", 0.025)
    for offset in (-0.31, 0.31):
        box(parent, "Crate binding", (x + offset * size, y, z + size + 0.012),
            (0.055, size * 0.89, 0.025), "beam")


def roof(parent, width, depth, eave, ridge, color):
    x, y = width / 2, depth / 2
    vertices = [
        (-x, -y, eave), (0, -y, ridge), (x, -y, eave),
        (-x, y, eave), (0, y, ridge), (x, y, eave),
    ]
    faces = [(1, 4, 3, 0), (2, 5, 4, 1), (2, 1, 0), (4, 5, 3), (3, 5, 2, 0)]
    mesh(parent, "Gabled roof", vertices, faces, color)
    shaft(parent, "Ridge cap", (0, -y - 0.03, ridge), (0, y + 0.03, ridge), 0.068, "roof_edge")
    for side in (-1, 1):
        shaft(parent, "Eave trim", (side * x, -y - 0.01, eave),
              (side * x, y + 0.01, eave), 0.052, "beam")
        for index in range(1, 5):
            fraction = index / 5
            x_rib = side * x * fraction
            z_rib = ridge * (1 - fraction) + eave * fraction + 0.009
            shaft(parent, "Tile course", (x_rib, -y, z_rib), (x_rib, y, z_rib),
                  0.018, "roof_edge" if color == "roof" else color, 6)
    if color not in ("roof", "blue_tile", "clay_tile"):
        return
    tints = (color, "clay_worn" if color == "clay_tile" else "tile_shadow")
    for shade, tint in enumerate(tints):
        tiles, faces = [], []
        columns = max(4, int(depth / 0.29))
        for side in (-1, 1):
            for course in range(6):
                back = side * x * course / 6
                front = back + side * x / 6
                for column in range(columns + 1):
                    if ((course * 17 + column * 7 + side) % 5 < 2) != bool(shade):
                        continue
                    lower = -y + (column - 0.5 * (course % 2)) * depth / columns
                    upper = min(y, lower + depth / columns - 0.019)
                    lower = max(-y, lower)
                    if upper - lower < 0.025:
                        continue
                    start = len(tiles)
                    for xx, yy in [(back, lower), (front, lower), (front, upper), (back, upper)]:
                        zz = ridge - abs(xx) / x * (ridge - eave) + 0.017
                        tiles.append((xx, yy, zz))
                    face = tuple(range(start, start + 4))
                    faces.append(face if side == 1 else face[::-1])
        mesh(parent, "Staggered roof tiles", tiles, faces, tint)


def building(parent, name, location, width, depth, wall_height, cover="roof", wall="plaster"):
    house = empty(name, parent, location)
    box(house, "Wall", (0, 0, wall_height / 2), (width, depth, wall_height), wall, 0.043)
    box(house, "Stone sill", (0, 0, 0.10), (width + 0.1, depth + 0.1, 0.20), "rock_light")
    for x in (-width / 2 + 0.09, width / 2 - 0.09):
        for y in (-depth / 2 + 0.035, depth / 2 - 0.035):
            box(house, "Corner post", (x, y, wall_height / 2),
                (0.15, 0.13, wall_height + 0.02), "beam")
    front = -depth / 2
    box(house, "Door reveal", (0, front - 0.027, 0.49), (0.51, 0.063, 0.84), "beam")
    for column in (-1, 0, 1):
        box(house, "Door board", (column * 0.128, front - 0.068, 0.49),
            (0.121, 0.035, 0.74), "wood" if column else "oak", 0.009)
    box(house, "Door lintel", (0, front - 0.08, 0.91), (0.62, 0.17, 0.10), "beam", 0.022)
    box(house, "Threshold", (0, front - 0.14, 0.09), (0.70, 0.35, 0.12), "rock_dark", 0.025)
    for x in (-width * 0.27, width * 0.27):
        z = wall_height * 0.59
        box(house, "Window reveal", (x, front - 0.035, z), (0.29, 0.064, 0.34), "beam", 0.013)
        box(house, "Window bar", (x, front - 0.074, z), (0.045, 0.05, 0.29), "oak", 0.008)
        box(house, "Sill", (x, front - 0.081, z - 0.18), (0.37, 0.15, 0.064), "oak", 0.012)
    roof(house, width + 0.44, depth + 0.43, wall_height + 0.01, wall_height + 0.59, cover)
    return house


def timber_stack(parent, x, y, z=0.0):
    for row, count in enumerate((3, 2)):
        for index in range(count):
            dx = (index - (count - 1) / 2) * 0.25
            height = z + 0.13 + row * 0.20
            shaft(parent, "Log", (x + dx, y - 0.59, height), (x + dx, y + 0.59, height),
                  0.12, "wood")
            shaft(parent, "Cut end", (x + dx, y - 0.60, height),
                  (x + dx, y - 0.57, height), 0.09, "oak_light")


def sack(parent, x, y, z=0.0):
    oval(parent, "Sack", (x, y, z + 0.26), (0.235, 0.215, 0.26), "linen")
    cone(parent, "Sack knot", (x + 0.015, y, z + 0.53),
         0.12, 0.06, 0.09, "hemp", 9)


def banner(parent, faction, origin=(0.0, 0.0, 0.0), pole_height=2.16):
    banner_node = empty("Banner", parent, origin)
    shaft(banner_node, "Flagpole", (0, 0, 0), (0, 0, pole_height), 0.034, "beam")
    cone(banner_node, "Brass finial", (0, 0, pole_height + 0.055), 0.12, 0.055, 0.0, "oak_light")
    top, lower = pole_height - 0.11, pole_height - 0.60
    cloth = empty("BannerCloth", banner_node)
    vertices = []
    for row in range(7):
        v = row / 6
        tip = abs(2 * v - 1)
        reach = {"mabang": 0.68 + 0.19 * tip, "stone": 0.74, "lantern": 0.91 - 0.87 * tip}[faction]
        for column in range(11):
            u = column / 10
            z = top + (lower - top) * v
            if faction == "stone":
                z -= 0.075 * v**5 * (1 - abs(2 * u - 1))
            vertices.append((0.03 + (reach - 0.03) * u, 0, z))
    faces = [(i, i + 1, i + 12, i + 11) for i in range(66) if i % 11 < 10]
    mesh(cloth, "Dyed cloth", vertices, faces, FACTIONS[faction][1])
    return banner_node


def pine(parent, x, y, height):
    phase = x * 2.08 + y * 3.74
    lean = math.sin(phase) * height * 0.105
    shaft(parent, "Pine trunk", (x, y, -0.045), (x + lean, y, height * 0.91),
          height * 0.053, "beam", 7)
    sides = 9
    for tier, (level, spread, rise) in enumerate([
        (0.29, 0.25, 0.40), (0.46, 0.216, 0.36), (0.61, 0.168, 0.33), (0.77, 0.121, 0.29),
    ]):
        vertices = []
        for band, (radial, tall) in enumerate([(1.0, 0.0), (0.67, 0.30)]):
            for side in range(sides):
                angle = side * math.tau / sides + phase + tier * 0.72
                irregular = 0.85 + 0.18 * math.sin(side * 4.3 + phase) + 0.09 * math.cos(tier + side * 2)
                radius = height * spread * radial * irregular
                zipper = 0.035 * math.cos(side * 2.83 + band)
                vertices.append((x + lean * level + radius * math.cos(angle),
                                 y + radius * math.sin(angle) * 0.86,
                                 height * (level + tall * rise + zipper)))
        vertices.append((x + lean * (level + rise), y + 0.027 * height, height * (level + rise)))
        faces = [tuple(reversed(range(sides)))]
        for side in range(sides):
            next_side = (side + 1) % sides
            faces.extend([(side, next_side, next_side + sides, side + sides),
                          (side + sides, next_side + sides, sides * 2)])
        canopy = mesh(parent, "Fir branch tier", vertices, faces, "fir")
        canopy.data.materials.append(MATERIALS["fir_shadow"])
        canopy.data.materials.append(MATERIALS["fir_tips"])
        for face in canopy.data.polygons:
            face.material_index = 1 if face.index == 0 or face.index % 7 == 1 else int(face.index % 4 == 0) * 2


def rock(parent, x, y, s=1.0):
    stone = oval(parent, "Boulder", (x, y, s * 0.25),
                 (s * 0.65, s * 0.50, s * 0.40), "rock")
    stone.rotation_euler.z = x * 0.85 + y * 0.70
    oval(parent, "Rock chip", (x + s * 0.45, y - s * 0.27, s * 0.13),
         (s * 0.27, s * 0.31, s * 0.20), "rock_light")


def road_strip(parent, samples, headings):
    offsets = (-WIDTH / 2, -WIDTH / 2 + 0.32, WIDTH / 2 - 0.32, WIDTH / 2)
    vertices = []
    for sample, heading in zip(samples, headings, strict=True):
        side = Vector((heading[1], -heading[0], 0)).normalized()
        vertices.extend(tuple(Vector(sample) + side * offset) for offset in offsets)
    for lane, color in enumerate(("shoulder", "dust", "shoulder")):
        faces = [
            (index * 4 + lane, index * 4 + lane + 1,
             (index + 1) * 4 + lane + 1, (index + 1) * 4 + lane)
            for index in range(len(samples) - 1)
        ]
        mesh(parent, "Road surface", vertices, faces, color)


def straight(root):
    road_strip(root, [(0, -HALF_TILE, FLOOR), (0, HALF_TILE, FLOOR)], [(0, 1)] * 2)


def bend(root):
    samples, headings = [], []
    for index in range(13):
        t = index / 12
        samples.append((HALF_TILE * t * t, -HALF_TILE * (1 - t) ** 2, FLOOR))
        headings.append((t, 1 - t))
    road_strip(root, samples, headings)


def junction(root):
    h, w = HALF_TILE, WIDTH / 2
    outline = [(-w, -h), (w, -h), (w, -w), (h, -w), (h, w), (w, w), (w, h), (-w, h)]
    mesh(root, "Junction surface", [(x, y, FLOOR) for x, y in outline],
         [tuple(range(len(outline)))], "dust")


def slope(root):
    road_strip(root, [(0, -HALF_TILE, FLOOR), (0, HALF_TILE, FLOOR + 0.9)], [(0, 1)] * 2)


def grass(root):
    box(root, "Grass slab", (0, 0, -0.17), (6, 6, 0.32), "grass")
    for x, y, width in [(-2.1, 1.5, 1.0), (1.2, 2.1, 1.1), (1.8, -2, 0.73)]:
        cone(root, "Ground patch", (x, y, -0.008), 0.008, width, width * 0.94, "grass_light", 7)


def slope_ground(root):
    mesh(root, "Sloped hilltop", [(-3, -3, -0.01), (3, -3, -0.01),
                                  (3, 3, 0.89), (-3, 3, 0.89)],
         [(0, 1, 2, 3)], "grass")
    mesh(root, "Rock underneath", [
        (-3, -3, -0.01), (3, -3, -0.01), (3, 3, 0.89), (-3, 3, 0.89),
        (-3, -3, -0.31), (3, -3, -0.31), (3, 3, -0.31), (-3, 3, -0.31),
    ], [(4, 5, 1, 0), (5, 6, 2, 1), (6, 7, 3, 2), (7, 4, 0, 3), (7, 6, 5, 4)],
         "rock")


def river(root):
    platform(root, 6.0, 6.0, "shoulder", 0.10)
    base_z = 0.105
    for first, last, color in [
        (-3, -2.48, "water_light"), (-2.48, -1.84, "water"),
        (-1.84, 1.72, "water_dark"), (1.72, 2.48, "water"),
        (2.48, 3.0, "water_light"),
    ]:
        mesh(root, "River surface", [(-3, first, base_z), (3, first, base_z),
                                     (3, last, base_z), (-3, last, base_z)],
             [(0, 1, 2, 3)], color)
    for x, y, length in [(-2.0, -1.3, 0.49), (-0.4, 0.39, 0.70),
                        (0.55, -0.64, 0.39), (1.74, 1.46, 0.60)]:
        box(root, "Water ripple", (x, y, base_z + 0.005), (length, 0.033, 0.006), "water_light")
    # Ground is the common placement datum for river, bridge and road meshes.
    for item in root.children:
        item.location.z -= 0.19


def forest_cluster(root):
    for x, y, h in [(-1.0, 0.2, 2.7), (0.05, 0.96, 3.0), (1.01, 0.48, 2.15), (0.52, -0.68, 2.5)]:
        pine(root, x, y, h)
    rock(root, -0.70, -0.81, 0.40)
    rock(root, 0.95, -0.70, 0.36)


def autumn_grove(root):
    for x, y, height in [(-0.65, 0.13, 2.56), (0.35, 0.59, 1.98), (0.77, -0.54, 1.68)]:
        shaft(root, "Aspen trunk", (x, y, -0.10), (x - 0.11, y + 0.12, height * 0.86),
              0.056, "birch", 6)
        for dx, dy, level, spread, color in [
            (-0.27, 0.03, 0.62, 0.24, "aspen_shade"),
            (0.25, 0.05, 0.69, 0.27, "aspen_leaf"),
            (0.06, -0.21, 0.78, 0.26, "aspen_gold"),
            (-0.19, 0.12, 0.86, 0.23, "aspen_gold"),
        ]:
            branch = (x + dx, y + dy, height * level)
            shaft(root, "Aspen branch", (x, y, height * (level - 0.23)), branch, 0.025, "birch", 5)
            oval(root, "Autumn leaves", branch, (height * spread, height * spread * 0.81, height * 0.22), color)


def rock_cluster(root):
    for x, y, size in [(-0.45, -0.06, 1.62), (0.65, 0.18, 1.15), (0.13, -0.69, 0.71)]:
        sides = 7
        phase = 1.03 + x * 4.08 + y * 5.9
        vertices = []
        for ring, (width, height) in enumerate([(0.47, -0.20), (0.63, 0.19), (0.51, 0.37), (0.31, 0.64)]):
            for side in range(sides):
                angle = phase + side * math.tau / sides
                grain = 0.83 + 0.24 * math.sin(side * 5.6 + phase)
                vertices.append((
                    x + size * (math.cos(angle) * width * grain + ring * 0.036),
                    y + size * math.sin(angle) * width * grain * 0.80,
                    size * (height + 0.14 * math.cos(angle) + 0.057 * math.sin(side * 3.28 + ring)),
                ))
        faces = [tuple(reversed(range(sides)))]
        for level in range(3):
            bottom, top = level * sides, (level + 1) * sides
            for side in range(sides):
                after = (side + 1) % sides
                faces.extend([(bottom + side, bottom + after, top + side),
                              (bottom + after, top + after, top + side)])
        faces.append(tuple(range(sides * 3, sides * 4)))
        boulder = mesh(root, "Veined slate outcrop", vertices, faces, "slate")
        boulder.data.materials.append(MATERIALS["slate_face"])
        boulder.data.materials.append(MATERIALS["slate_seam"])
        for face in boulder.data.polygons:
            face.material_index = 1 if face.index > sides * 4 else 2 if face.index > sides * 2 else 0


def slate_bluff(root):
    # Taper and offset the bedding planes to give these outcrops a downhill face.
    for index, (x, y, width, depth, dip) in enumerate([
        (-1.94, 0.33, 2.7, 1.68, 0.18),
        (-0.11, 0.05, 3.28, 2.04, 0.27),
        (1.79, -0.23, 2.65, 1.32, 0.14),
    ]):
        outline = [(-0.50, -0.24), (-0.24, -0.50), (0.39, -0.40), (0.50, 0.18),
                   (0.17, 0.50), (-0.43, 0.37)]
        for layer in range(4 - int(index == 2)):
            lift = layer * 0.29 - 0.17
            inset = 1 - layer * 0.14
            vertices = [
                (x + u * width * inset - layer * 0.12,
                 y + v * depth - layer * 0.12,
                 lift + cap - dip * u + 0.08 * math.sin(8 * u + layer))
                for cap in (0, 0.27) for u, v in outline
            ]
            sides = [(i, (i + 1) % 6, (i + 1) % 6 + 6, i + 6) for i in range(6)]
            mesh(root, "Fractured slate bed", vertices, [*sides, (6, 7, 8, 9, 10, 11)],
                 ["slate", "slate_seam", "slate_face", "rock_dark"][(layer + index) % 4])


def dry_wall(root):
    for course in range(3):
        for index in range(8 - course % 2):
            x = (index - (7 - course % 2) * 0.5) * 0.44
            y = 0.03 * math.cos(index * 13.3 + course)
            width = 0.43 + 0.045 * math.sin(index * 7.1 + course * 3.0)
            rock_color = ["slate_face", "slate_seam", "rock", "rock_dark"][(index * 3 + course) % 4]
            stone = box(root, "Dry-stacked block", (x, y, course * 0.19 + 0.04),
                        (width, 0.39 - course * 0.035, 0.22), rock_color, 0.045)
            stone.rotation_euler.z = 0.12 * math.sin(index * 8.3 + course)


def stone_causeway(root):
    box(root, "Causeway deck", (0, 0, -0.16), (3.30, 4.46, 0.24), "slate_face", 0.065)
    for side in (-1, 1):
        x = 1.50 * side
        for y in (-1.88, 1.88):
            box(root, "Built stone pier", (x, y, -0.58), (0.53, 0.70, 1.09), "slate_seam", 0.11)
        for index in range(11):
            angles = (math.pi * index / 11, math.pi * (index + 1) / 11 - 0.016)
            points = [(math.cos(a) * radius, -0.90 + math.sin(a) * radius * 0.40)
                      for radius in (1.56, 1.98) for a in angles]
            vertices = [(x + inset, y, z) for inset in (-0.26, 0.26) for y, z in points]
            mesh(root, "Arch stone", vertices,
                 [(0, 2, 3, 1), (5, 7, 6, 4), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)],
                 "rock_light" if index % 4 == 1 else "rock")
        for index in range(6):
            y = (index - 2.5) * 0.72
            box(root, "Low parapet", (x, y, 0.12), (0.30, 0.71, 0.37),
                "slate_face" if index % 3 else "slate_seam", 0.06)
            box(root, "Parapet coping", (x, y, 0.33), (0.39, 0.71, 0.10), "rock", 0.041)
    for row in range(10):
        for column in range(6):
            x = (column - 2.5) * 0.45 + 0.10 * (row % 2)
            y = (row - 4.5) * 0.43
            box(root, "Paved crown", (x, y, -0.017), (0.43, 0.41, 0.065),
                "cobbles" if (row + column) % 4 else "slate_face", 0.033)


def crossing(root):
    box(root, "Bridge deck", (0, 0, -0.17), (4.24, 6.0, 0.34), "rock")
    for index in range(24):
        y = -2.875 + index * 0.25
        box(root, "Trestle boards", (0.026 * math.sin(index * 2.3), y, 0.016),
            (3.55, 0.236, 0.073), ("oak", "wood", "oak_light", "oak")[index % 4], 0.016)
        for x in (-1.59, 1.59):
            box(root, "Trestle fastener", (x, y, 0.054), (0.035, 0.043, 0.014), "iron", 0.006)
    for side in (-1, 1):
        x = side * 1.98
        for y in (-1.68, 1.56):
            box(root, "Trestle pier", (x * 0.72, y, -0.56), (0.25, 0.34, 1.12), "beam", 0.04)
            box(root, "Stacked icebreak", (x * 0.72, y, -0.46), (0.43, 0.57, 0.29), "slate_face", 0.067)
        shaft(root, "Trestle brace", (x * 0.72, -1.64, -0.91), (x * 0.72, 1.56, -0.23),
              0.086, "wood", 6)
        for course in range(4):
            box(root, "Stone abutment", (x, -0.49, 0.075 + course * 0.177),
                (0.76 - course * 0.034, 0.91 - course * 0.033, 0.171),
                "slate_face" if course % 2 else "rock", 0.035)
        box(root, "Gatepost", (x, -0.49, 1.61), (0.25, 0.30, 2.41), "beam", 0.035)
        shaft(root, "Gate shoulder brace", (x, -0.49, 2.18), (x * 0.66, -0.49, 2.71), 0.094, "wood", 8)
        shaft(root, "Bridge guardrail", (x, -2.98, 0.51), (x, 2.98, 0.51), 0.060, "beam")
        for y in (-2.72, -1.42, 0.84, 2.62):
            box(root, "Rail post", (x, y, 0.22), (0.15, 0.16, 0.57), "wood")
        box(root, "Lantern", (x, -0.70, 2.12), (0.20, 0.18, 0.31), "flame", 0.025)
    box(root, "Gate lintel", (0, -0.49, 2.70), (4.56, 0.28, 0.23), "wood")
    cap = empty("Gate roof", root, (0, -0.49, 0))
    roof(cap, 4.73, 0.92, 2.80, 3.22, "roof")
    pivot = empty("BarrierPivot", root, (-1.84, -0.52, 1.03))
    box(pivot, "Lift beam", (1.75, 0, 0), (3.50, 0.17, 0.19), "wood", 0.026)
    for x in (0.52, 1.24, 1.96, 2.68, 3.34):
        box(pivot, "Gate marking", (x, -0.092, 0), (0.33, 0.025, 0.15), "vermilion")
    crate(root, -1.42, -2.50, 0.065, 0.37)


def tower_foundation(root):
    yard(root, 4.65, 4.52, "slate_seam", height=0.29)
    box(root, "Front step", (0, -2.38, 0.10), (1.25, 0.69, 0.20), "rock_light", 0.035)


def masonry_course(root, z, sides, jagged=False):
    positions = {
        "back": [(-1.22, 1.22), (-0.58, 1.22), (0.04, 1.22), (0.66, 1.22), (1.28, 1.22)],
        "left": [(-1.30, -0.73), (-1.30, -0.12), (-1.30, 0.50)],
        "right": [(1.30, -0.73), (1.30, -0.12), (1.30, 0.50)],
        "front": [(-1.06, -1.23), (1.06, -1.23)],
    }
    for side in sides:
        narrow = side in ("left", "right")
        for i, (x, y) in enumerate(positions[side]):
            height = 0.21 + (i % 3) * 0.041 if jagged else 0.30
            color = "rock_light" if i % 3 == 1 else "rock"
            box(root, "Masonry block", (x, y, z + height / 2),
                (0.42, 0.58, height) if narrow else (0.59, 0.42, height),
                color, 0.030)


def ruined(root):
    tower_foundation(root)
    masonry_course(root, 0.29, ("back", "left", "right", "front"))
    masonry_course(root, 0.59, ("back", "left", "front"), jagged=True)
    masonry_course(root, 0.83, ("back",), jagged=True)
    for x, y, size in [(-1.59, -1.51, 0.44), (1.24, -0.62, 0.32),
                       (0.13, 0.52, 0.49), (1.58, 0.29, 0.38)]:
        rock(root, x, y, size)
    shaft(root, "Fallen rafter", (-0.88, 0.55, 0.37), (0.92, -0.33, 0.46), 0.11, "beam")


def restored_shell(root):
    tower_foundation(root)
    for i in range(3):
        masonry_course(root, 0.29 + i * 0.30, ("back", "left", "right", "front"))
    box(root, "Stone podium", (0, 0, 1.17), (2.68, 2.50, 0.20), "rock_light", 0.055)
    for x in (-1.07, 1.07):
        for y in (-0.96, 0.96):
            box(root, "Beacon post", (x, y, 1.89), (0.16, 0.16, 1.36), "beam", 0.032)


def scaffolded(root):
    restored_shell(root)
    for direction in (-1, 1):
        x = direction * 1.65
        for y in (-1.45, 1.45):
            shaft(root, "Scaffold post", (x, y, 0.26), (x, y, 2.69), 0.062, "oak")
        box(root, "Scaffold deck", (x, 0, 1.43), (0.54, 2.91, 0.13), "oak_light")
        shaft(root, "Diagonal brace", (x, -1.45, 0.43), (x, 1.45, 1.43), 0.04, "wood")
        shaft(root, "Upper rail", (x, -1.45, 2.19), (x, 1.45, 2.19), 0.04, "wood")
    timber_stack(root, -1.25, -1.68, 0.29)
    crate(root, 1.55, -1.62, 0.29, 0.36)


def restored(root):
    restored_shell(root)
    roof(root, 2.87, 2.72, 2.52, 3.24, "blue_tile")
    cone(root, "Bronze brazier", (0, 0, 1.42), 0.32, 0.21, 0.45, "iron")
    cone(root, "Beacon flame", (0, 0, 1.84), 0.59, 0.24, 0, "flame", 6)
    for x in (-0.92, 0.92):
        box(root, "Watch rail", (x, -0.98, 1.53), (0.58, 0.07, 0.08), "wood")


def camp_boundary(root):
    for x in (-2.73, 2.73):
        for y in (-1.5, 2.11):
            box(root, "Boundary stake", (x, y, 0.05), (0.13, 0.13, 0.74), "beam")


def camp_mabang(root):
    camp_boundary(root)
    for x, y, size, turn in [(-0.75, 0.63, 1.0, -0.13), (1.78, 0.95, 0.68, 0.26)]:
        tent = empty("Caravan canopy", root, (x, y, 0.12))
        tent.rotation_euler.z = turn
        for across in (-1.18, 1.18):
            for along in (-0.91, 0.91):
                shaft(tent, "Tent pole", (across, along, -0.20), (across, along, 1.38), 0.059, "beam")
            for along in (-0.93, -0.62, 0.68):
                shaft(tent, "Woven tent seam", (0, along, 1.95), (across * 1.09, along, 1.43),
                      0.023, "hemp", 5)
        roof(tent, 2.64, 2.1, 1.37, 1.88, "red_canvas")
        tent.scale = (size,) * 3
    for position in [(-1.98, -1.35, 0.13), (-1.48, -1.31, 0.13), (0.42, 1.25, 0.13)]:
        sack(root, *position)
    crate(root, -1.97, 1.15, 0.13)
    crate(root, -1.45, 1.10, 0.13, 0.40)
    banner(root, "mabang", (1.30, -1.55, 0.13), 2.52)


def caravan_yard(root):
    yard(root, 5.7, 3.1, "cobbles", 0.074)
    for x in (-2.20, 0.0, 2.20):
        shaft(root, "Baggage arcade post", (x, 0.56, -0.02), (x, 0.56, 1.92), 0.086, "beam")
        shaft(root, "Brace", (x, 0.60, 1.35), (x + (0.49 if x <= 0.0 else -0.49), 0.60, 1.86),
              0.048, "oak", 6)
    for y in (0.56, 1.41):
        shaft(root, "Arcade rail", (-2.48, y, 1.91), (2.48, y, 1.91), 0.074, "beam")
    for index in range(16):
        x = (index - 7.5) * 0.29
        for y, drop in [(0.95, 0.09), (0.27, 0.27)]:
            stripe = box(root, "Twill awning panel", (x, y, 2.04 - drop), (0.294, 0.76, 0.055),
                         "red_canvas" if index % 4 < 3 else "hemp", 0.009)
            stripe.rotation_euler.x = 0.27
        box(root, "Woven valance", (x, -0.13, 1.71), (0.286, 0.049, 0.23 - index % 3 * 0.031),
            "red_canvas" if index % 4 < 3 else "linen", 0.020)
    for x, y, size in [(-1.92, 1.05, 0.48), (-1.44, 0.78, 0.4), (0.46, 1.12, 0.54), (1.03, 1.0, 0.35)]:
        crate(root, x, y, 0.08, size)
    for x in (-1.90, -1.25, 1.34, 1.79, 2.08):
        sack(root, x, -0.18 + 0.22 * math.cos(x * 6.0), 0.073)
    for x in (-2.08, -0.49):
        shaft(root, "Tether post", (x, -1.15, -0.04), (x, -1.15, 0.80), 0.071, "beam")
    shaft(root, "Tether rail", (-2.19, -1.15, 0.65), (-0.38, -1.15, 0.65), 0.049, "oak")


def camp_stone(root):
    camp_boundary(root)
    building(root, "Masons lodge", (-0.75, 0.72, 0.32), 2.61, 2.22, 1.55, "blue_tile", "plaster")
    box(root, "Lodge terrace", (-0.75, 0.73, 0.23), (2.98, 2.64, 0.29), "slate_face", 0.055)
    box(root, "Lodge stair", (-0.75, -0.67, 0.19), (1.12, 0.49, 0.19), "slate_face", 0.045)
    kiln = building(root, "Kiln shed", (1.79, 1.12, 0.13), 1.38, 1.29, 1.17, "slate", "rock")
    kiln.rotation_euler.z = 0.16
    box(kiln, "Kiln chimney", (0.36, 0.38, 2.11), (0.42, 0.38, 1.17), "slate", 0.044)
    box(kiln, "Kiln cap", (0.36, 0.38, 2.70), (0.56, 0.51, 0.11), "slate_seam", 0.035)
    for index, (x, y) in enumerate([(1.18, -1.24), (1.75, -1.00), (1.49, -0.68), (-1.95, -1.35)]):
        box(root, "Dressed stone", (x, y, 0.25), (0.54, 0.49, 0.24), "rock_light", 0.043)
        if index % 2:
            box(root, "Stone on top", (x - 0.05, y, 0.45), (0.46, 0.37, 0.16), "rock", 0.034)
    banner(root, "stone", (1.35, -1.7, 0.13), 2.55)


def camp_lantern(root):
    camp_boundary(root)
    hall = building(root, "Lamplighters hall", (0, 0.88, 0.13), 2.93, 2.01, 1.70, "clay_tile", "wood")
    roof(hall, 1.96, 1.49, 2.15, 2.84, "clay_tile")
    box(hall, "Upper lantern room", (0, 0, 1.97), (1.35, 1.08, 0.48), "beam", 0.06)
    for x in (-1.64, 1.64):
        shaft(root, "Pavilion colonnade", (x, -0.51, 0.13), (x, -0.51, 1.99), 0.095, "vermilion")
    shaft(root, "Lantern arcade crossbeam", (-1.79, -0.51, 1.96), (1.79, -0.51, 1.96),
          0.076, "beam")
    for index in range(5):
        x = (index - 2) * 0.63
        oval(root, "Paper lantern", (x, -0.57, 1.62 + 0.02 * index), (0.12, 0.12, 0.18), "flame")
    for x in (-0.88, 0.88):
        shaft(root, "Lantern support", (x, -1.06, 0.13), (x, -1.06, 2.34), 0.065, "beam")
        for z in (1.74, 2.16):
            oval(root, "Hanging lamp", (x, -1.16, z), (0.14, 0.15, 0.20), "flame")
    crate(root, -1.83, -0.46, 0.13)
    banner(root, "lantern", (1.55, -1.4, 0.13), 2.56)


def market(root):
    granary = building(root, "Town granary", (-1.49, 0.88, 0.14), 3.47, 2.62, 2.14, "blue_tile", "plaster")
    box(root, "Granary footing", (-1.49, 0.88, 0.01), (3.65, 2.85, 0.32), "slate_face", 0.06)
    building(root, "Tally hall", (2.05, 0.99, 0.0), 2.48, 2.27, 1.66, "clay_tile", "plaster")
    porch = empty("Granary loading porch", granary, (0, -1.50, 0))
    roof(porch, 3.73, 0.94, 1.56, 1.82, "slate")
    for x in (-1.64, 1.64):
        shaft(porch, "Porch post", (x, -0.36, 0.0), (x, -0.36, 1.57), 0.059, "beam")
    for x in (-1.15, 1.15):
        box(granary, "Granary hatch", (x, -1.33, 1.56), (0.42, 0.11, 0.42), "beam", 0.028)
    for row in range(4):
        for column in range(8):
            x = (column - 3.5) * 0.46 + 0.16 * (row % 2)
            y = -2.68 + row * 0.38 + 0.04 * math.sin(column * 13.2 + row)
            box(root, "Worn forecourt paving", (x, y, 0.042), (0.43, 0.34, 0.075),
                "slate_face" if (row + column) % 5 == 0 else "cobbles", 0.045)
    for x in (-2.94, 2.40):
        box(root, "Unload platform", (x, -1.67, 0.24), (1.33, 1.27, 0.23), "wood", 0.045)
        for offset in (-0.27, 0.25):
            sack(root, x + offset, -1.74, 0.355)
    for x in (-0.38, 0.37):
        crate(root, x, -0.96, 0.14)
    for x in (-1.12, 1.12):
        shaft(root, "Yard lamp stand", (x, -2.98, 0.14), (x, -2.98, 2.1), 0.050, "beam")
        oval(root, "Yard lamp", (x, -2.98, 2.08), (0.14, 0.14, 0.20), "flame")
    for side in (-1, 1):
        x = side * 3.83
        box(root, "Granary yard wall", (x, 0.68, 0.39), (0.31, 4.61, 0.49), "slate_seam", 0.065)
        for y in (-1.56, 0.63, 2.90):
            box(root, "Yard wall pillar", (x, y, 0.46), (0.48, 0.48, 0.63), "slate_face", 0.062)
    for x, y in [(-2.45, 1.46), (2.59, 1.53)]:
        box(root, "Chimney", (x, y, 2.24), (0.34, 0.34, 0.91), "slate", 0.038)
        box(root, "Chimney cap", (x, y, 2.72), (0.48, 0.46, 0.13), "slate_face", 0.026)
    booth = empty("Weighhouse awning", root, (1.96, -0.44, 0.14))
    for x in (-0.74, 0.74):
        shaft(booth, "Awning support", (x, -0.45, 0), (x, -0.45, 1.2), 0.052, "beam")
    roof(booth, 1.91, 0.84, 1.20, 1.39, "hemp")


def market_homes(root):
    for index, (location, width, depth, angle) in enumerate([
        ((-1.92, 0.17, 0.10), 2.02, 1.64, 0.11),
        ((0.24, 0.72, 0.29), 2.52, 1.82, -0.07),
        ((2.08, -0.49, 0.10), 1.56, 1.56, -0.18),
    ]):
        cover = ["blue_tile", "slate", "clay_tile"][index]
        home = building(root, "Hillside residence", location, width, depth, 1.44, cover, "plaster")
        home.rotation_euler.z = angle
        box(root, "Stone doorstep", (location[0], location[1] - depth * 0.56, location[2] * 0.48),
            (0.75, 0.55, location[2] + 0.08), "slate_face", 0.049)
        box(home, "Chimney", (width * 0.31, 0.21, 1.87), (0.26, 0.34, 0.81), "slate", 0.033)
        box(home, "Chimney cap", (width * 0.31, 0.21, 2.28), (0.35, 0.42, 0.12), "slate_face", 0.026)
        for side in (-1, 1):
            x = side * width * 0.36
            box(home, "Wall lamp", (x, -depth * 0.51, 1.06), (0.12, 0.09, 0.16), "hemp", 0.022)
    for i in range(10):
        x = (i - 4.5) * 0.41
        box(root, "Back street cobbles", (x, -1.17 + 0.13 * math.sin(i), 0.051),
            (0.39, 0.48, 0.119), "cobbles", 0.052)


def market_stalls(root):
    for index, (x, y, turn) in enumerate([(-1.42, 0.39, -0.15), (0.16, 0.10, 0.08), (1.55, 0.50, 0.24)]):
        booth = empty("Trading stall", root, (x, y, 0.0))
        booth.rotation_euler.z = turn
        box(booth, "Table", (0, 0, 0.51), (1.20, 0.72, 0.12), "oak", 0.032)
        for side in (-1, 1):
            for back in (-1, 1):
                shaft(booth, "Stall pole", (side * 0.54, back * 0.39, 0),
                      (side * 0.54, back * 0.39, 1.44), 0.044, "beam", 7)
        roof(booth, 1.44, 1.24, 1.42, 1.67, ["awning", "red_canvas", "hemp"][index])
        for column in range(4):
            xstripe = (column - 1.5) * 0.31
            box(booth, "Woven valance", (xstripe, -0.61, 1.39),
                (0.29, 0.045, 0.14), "linen" if (index + column) % 2 else "wood", 0.01)
        for column in (-0.32, 0.12, 0.42):
            oval(booth, "Display jar", (column, 0.07, 0.71), (0.12, 0.12, 0.15), "clay_tile")
    crate(root, -2.17, -0.50, 0.0, 0.42)


def market_weighhouse(root):
    yard(root, 5.2, 3.36, "cobbles", 0.18)
    building(root, "Granary office", (-0.46, 0.46, 0.15),
             3.65, 1.85, 1.68, "blue_tile", "plaster")
    canopy = empty("Weighing porch", root, (-0.38, -0.92, 0.12))
    for x in (-1.94, -0.63, 0.68, 1.95):
        box(canopy, "Stone pier", (x, -0.70, 0.17), (0.26, 0.25, 0.32), "rock_light", 0.035)
        box(canopy, "Warehouse pillar", (x, -0.70, 0.88), (0.12, 0.12, 1.28), "beam", 0.014)
    box(canopy, "Porch lintel", (0, -0.70, 1.49), (4.25, 0.15, 0.16), "wood", 0.028)
    roof(canopy, 4.34, 1.68, 1.57, 1.99, "clay_tile")
    for x, y in [(-1.52, -1.15), (-0.72, -1.17), (0.98, -1.34), (1.58, -0.88)]:
        sack(root, x, y, 0.18)
    for x in (1.80, 2.20):
        crate(root, x, 0.61, 0.18, 0.39)
    box(root, "Scale bed", (-0.09, -1.19, 0.30), (0.92, 0.66, 0.20), "oak", 0.035)
    shaft(root, "Scale upright", (-0.09, -1.16, 0.38), (-0.09, -1.16, 1.08), 0.048, "iron")
    shaft(root, "Suspended scale beam", (-0.47, -1.16, 0.98), (0.30, -1.16, 1.02), 0.037, "oak", 7)
    for x, height in ((-0.41, 0.65), (0.22, 0.73)):
        shaft(root, "Pan cord", (x, -1.16, height), (x, -1.16, 0.98), 0.017, "hemp", 6)
        cone(root, "Scale pan", (x, -1.16, height), 0.09, 0.08, 0.18, "oak_light", 9)


def forest_logyard(root):
    yard(root, 4.82, 3.04, "dust", 0.10)
    for side in (-1, 1):
        x = side * 1.23
        for y in (0.52, -0.64):
            for end in (-0.41, 0.41):
                post = box(root, "Timber rack trestle", (x + end, y, 0.43),
                           (0.13, 0.14, 0.76), "beam", 0.018)
                post.rotation_euler.y = end * 0.64
            box(root, "Trestle bar", (x, y, 0.52), (1.09, 0.13, 0.12), "oak", 0.025)
        for row, offsets in enumerate([(-0.32, 0, 0.33), (-0.18, 0.18), (0,)]):
            for column, offset in enumerate(offsets):
                a = (x + offset, -1.20 + column * 0.095, 0.61 + 0.208 * row)
                b = (a[0] + 0.04 * side, 1.08 - offset, a[2] - 0.02)
                shaft(root, "Barked larch", a, b, 0.126, "wood", 9)
                for end in (a, b):
                    tip = Vector(end) + (Vector(end) - Vector(b if end == a else a)).normalized() * 0.018
                    shaft(root, "Log heartwood", end, tip, 0.109, "oak_light", 9)
    shaft(root, "Splitting block", (-0.08, -0.84, 0.11), (-0.08, -0.84, 0.51), 0.30, "wood", 9)
    for x, y in [(0.23, -1.03), (-0.43, -1.20), (0.36, -0.68), (-0.42, -0.44)]:
        box(root, "Fresh split billet", (x, y, 0.18), (0.14, 0.32, 0.12), "oak_light", 0.02)
    lean = empty("Rain shelter", root, (0.0, 0.86, 0.08))
    for x in (-0.56, 0.56):
        box(lean, "Shelter upright", (x, 0.23, 0.78), (0.12, 0.12, 1.55), "beam")
    roof(lean, 1.42, 1.27, 1.48, 1.76, "roof")


def ferry_signal(root):
    yard(root, 3.4, 2.6, "cobbles", 0.16)
    canopy = empty("Signal landing shelter", root, (-0.27, 0.32, 0.15))
    for x in (-1.13, 1.13):
        for y in (-0.69, 0.69):
            box(canopy, "Pier collar", (x, y, 0.16), (0.31, 0.29, 0.29), "rock", 0.037)
            box(canopy, "Quay upright", (x, y, 0.89), (0.16, 0.16, 1.43), "beam", 0.019)
    roof(canopy, 2.75, 1.81, 1.62, 2.09, "blue_tile")
    for x, y in ((-1.21, -0.28), (-0.85, 0.49), (0.47, 0.36)):
        crate(canopy, x, y, 0.11, 0.48)
    shaft(root, "High water staff", (1.13, -0.87, 0.13), (1.13, -0.87, 2.77), 0.075, "wood", 10)
    shaft(root, "Signal crosspiece", (0.48, -0.88, 2.42), (1.72, -0.88, 2.42), 0.067, "beam")
    for x, color in ((0.59, "vermilion"), (1.60, "saffron")):
        shaft(root, "Signal hook", (x, -0.88, 2.47), (x, -0.88, 2.18), 0.026, "iron", 6)
        box(root, "Painted lamp frame", (x, -0.88, 2.10), (0.25, 0.25, 0.33), "beam", 0.028)
        oval(root, "Paper shade", (x, -0.88, 2.12), (0.15, 0.15, 0.16), color)


def quarry_gallery(root):
    # Exposed bedrock rises in thin benches above the cut, with worked blocks on the lower bench.
    for index, (width, height, y) in enumerate([(5.1, 0.61, 0.50), (4.59, 0.60, 0.84),
                                                 (3.76, 0.55, 1.26), (3.1, 0.46, 1.61)]):
        for j in range(3):
            x = (j - 1) * width / 3.0 + index * 0.24
            slab = box(root, "Split slate bench", (x, y, 0.27 + index * 0.51),
                       (width / 3.0 + 0.09, 1.54 - index * 0.16, height),
                       "slate_face" if (index + j) % 3 == 0 else "slate", 0.087)
            slab.rotation_euler.z = 0.046 * math.sin(j * 16 + index * 4)
    for x, y, height in [(-1.69, -0.63, 0.31), (-0.96, -0.73, 0.46), (1.27, -0.68, 0.39)]:
        box(root, "Dressed ashlar", (x, y, height / 2), (0.70, 0.53, height), "rock_light", 0.042)
        shaft(root, "Wedge groove", (x - 0.23, y, height), (x + 0.26, y, height), 0.013, "slate_seam", 5)


def forest_yard(root):
    saw_shed = building(root, "Saw shed", (-1.00, 0.99, 0.03), 2.12, 1.52, 1.35, "awning", "wood")
    saw_shed.rotation_euler.z = -0.15
    for x, y in [(-2.0, 0.43), (-1.86, 1.51)]:
        cone(root, "Cut stump", (x, y, 0.31), 0.37, 0.27, 0.20, "wood", 8)
        cone(root, "Exposed stump rings", (x, y, 0.50), 0.04, 0.194, 0.185, "oak_light", 8)
    for x in (-1.88, -1.46):
        crate(root, x, 0.15, 0.11, 0.33)
    pine(root, -2.08, 1.84, 2.15)


def ridge_cut(root):
    yard(root, 5.60, 4.42, "slate_seam")
    for y in (-1.64, 1.48):
        box(root, "Marked track", (-0.30, y, 0.15), (2.13, 0.97, 0.065), "dust")
    for x, y, s in [(-1.59, 0.4, 1.07), (0.40, 0.17, 0.69), (1.79, 1.56, 0.87)]:
        rock(root, x, y, s)
    for x in (-1.32, 1.32):
        shaft(root, "Survey stake", (x, -0.45, 0.13), (x, -0.45, 1.17), 0.055, "beam")
    shaft(root, "Closure rail", (-1.37, -0.45, 0.79), (1.37, -0.45, 0.79), 0.07, "vermilion")
    timber_stack(root, 1.16, -1.36, 0.13)
    crate(root, -1.84, -1.67, 0.13, 0.39)


def stone_cuttings(root):
    yard(root, 5.1, 4.3, "cobbles", height=0.08)
    for row in range(3):
        for column in range(5 - row):
            x = -1.78 + column * 0.82 + row * 0.29
            color = ("rock_dark", "slate_face", "slate")[((column + 2 * row) % 3)]
            box(root, "Exposed course", (x, 1.42 + row * 0.21, 0.22 + row * 0.28),
                (0.89, 1.22 - row * 0.19, 0.42), color, 0.062)
    for x, y, size in [(-1.36, -0.75, 0.68), (-0.68, -1.11, 0.50), (1.49, 0.98, 0.78),
                       (1.67, -0.34, 0.61), (1.76, -1.17, 0.49), (-1.93, 0.28, 0.34)]:
        block = box(root, "Rough squared slate", (x, y, size * 0.32), (size, size * 0.8, size * 0.63),
                    "rock" if y > 0 else "slate_face", 0.067)
        block.rotation_euler.z = y * 0.37
    pivot = (0.27, 0.24, 2.32)
    for x in (-0.65, 0.76):
        shaft(root, "Derrick brace", (x, 0.93, 0.08), pivot, 0.084, "beam", 7)
    shaft(root, "Derrick post", (0.27, 0.24, 0.08), pivot, 0.102, "oak", 8)
    tip = (0.36, -1.64, 2.79)
    shaft(root, "Lifting jib", (0.27, 0.84, 2.19), tip, 0.082, "wood", 8)
    shaft(root, "Tension rope", pivot, tip, 0.023, "hemp", 6)
    shaft(root, "Hoist fall", tip, (0.36, -1.64, 0.67), 0.020, "hemp", 6)
    box(root, "Sling plank", (0.36, -1.64, 0.64), (0.61, 0.48, 0.09), "oak", 0.019)
    for x in (-0.31, 0.65):
        shaft(root, "Quarry cart rail", (x, 0.13, 0.10), (x, -2.18, 0.11), 0.033, "iron", 6)
    for index in range(7):
        box(root, "Hauling track sleeper", (0.17, -2.03 + index * 0.32, 0.083),
            (1.16, 0.11, 0.07), "beam", 0.018)
    for course in range(4):
        for index in range(6 - course):
            x = (index - (5 - course) * 0.5) * 0.63 + 0.62
            z = 0.16 + course * 0.30
            y = 1.68 + course * 0.27
            stone = box(root, "Quarry bench", (x, y, z), (0.67, 1.2, 0.36),
                        ["slate", "slate_seam", "slate_face"][(index + course) % 3], 0.048)
            stone.rotation_euler.z = 0.03 * math.sin(index * 9.0 + course)
    for index in range(5):
        y = 0.54 + index * 0.27
        box(root, "Cut stone stair", (-1.81, y, 0.08 + index * 0.071), (0.61, 0.34, 0.19 + index * 0.13),
            "cobbles", 0.041)
    shaft(root, "Bench handrail", (-2.19, 0.46, 0.73), (-2.19, 1.89, 1.12), 0.039, "oak")
    for y, z in [(0.49, 0.68), (1.06, 0.86), (1.85, 1.08)]:
        shaft(root, "Bench rail post", (-2.18, y, z - 0.68), (-2.18, y, z), 0.047, "beam")


def irrigation_head(root):
    for i in range(5):
        x = (i - 2) * 0.47
        box(root, "Canal sill", (x, 0.0, 0.03), (0.49, 1.23, 0.36),
            "slate_face" if i % 2 == 0 else "rock", 0.045)
    for x in (-0.74, 0.74):
        for y in (-0.42, 0.42):
            box(root, "Gate foot", (x, y, 0.25), (0.38, 0.41, 0.35), "cobbles", 0.044)
            shaft(root, "Irrigation pavilion column", (x, y, 0.31), (x, y, 1.69), 0.075, "vermilion")
    roof(root, 2.16, 1.47, 1.74, 2.14, "clay_tile")
    for y in (-0.40, 0.40):
        shaft(root, "Gate beam", (-0.85, y, 1.59), (0.85, y, 1.59), 0.072, "beam")
        for x in (-0.46, 0.46):
            shaft(root, "Lamp ties", (x, y, 1.53), (x, y, 1.21), 0.019, "beam", 5)
            oval(root, "Ocher lantern", (x, y, 1.26), (0.095, 0.10, 0.13), "flame")
    box(root, "Sluice boards", (0, 0.13, 0.57), (1.05, 0.11, 0.49), "wood", 0.031)
    shaft(root, "Lift gate stem", (0, 0.13, 0.64), (0, 0.13, 1.34), 0.046, "iron")


def river_mill(root):
    house = building(root, "River mill", (0.31, -0.40, 0.12), 2.67, 1.91, 1.47, "blue_tile", "wood")
    for x in (-0.87, 0.96):
        shaft(house, "Mill foundation pile", (x, 0.69, -0.66), (x, 0.69, 0.29), 0.126, "beam")
    box(root, "Mill landing", (0.32, -1.47, 0.085), (2.74, 0.67, 0.16), "oak", 0.045)
    for x in (-0.76, 1.03):
        shaft(root, "Mill landing post", (x, -1.74, -0.18), (x, -1.74, 0.71), 0.063, "beam")
    shaft(root, "Landing rail", (-0.88, -1.74, 0.57), (1.14, -1.74, 0.57), 0.042, "wood")
    annex = empty("Mill drive housing", root, (-1.58, -0.01, 0.0))
    box(annex, "Drive housing walls", (0, 0, 0.30), (1.14, 1.17, 0.70), "wood", 0.041)
    roof(annex, 1.44, 1.40, 0.67, 1.12, "blue_tile")
    wheel = empty("WaterWheel", root, (-1.58, 1.12, 0.54))
    shaft(wheel, "Oak axle", (0, -1.03, 0), (0, 0.57, 0), 0.141, "oak", 10)
    for side in (-0.30, 0.30):
        for index in range(14):
            a = math.tau * index / 14
            b = math.tau * (index + 1) / 14
            rim = (1.06 * math.cos(a), side, 1.06 * math.sin(a))
            shaft(wheel, "Wheel felloes", rim, (1.06 * math.cos(b), side, 1.06 * math.sin(b)),
                  0.062, "beam", 6)
            if index % 2 == 0:
                shaft(wheel, "Spoke", (0, side, 0), rim, 0.037, "oak", 6)
    for index in range(14):
        angle = math.tau * (index + 0.4) / 14
        paddle = box(wheel, "Rim paddle", (0.95 * math.cos(angle), 0, 0.95 * math.sin(angle)),
                     (0.34, 0.70, 0.084), "oak_light" if index % 3 == 0 else "wood", 0.021)
        paddle.rotation_euler.y = -angle
    sack(root, 1.32, -1.26, 0.14)
    crate(root, 1.60, -0.98, 0.12, 0.34)


def market_bellhouse(root):
    for course in range(4):
        for column in range(6):
            x = (column - 2.5) * 0.46 + 0.09 * (course % 2)
            for y in (-0.99, 0.96):
                box(root, "Bellhouse masonry", (x, y, -0.21 + course * 0.24),
                    (0.47, 0.38, 0.255), ("slate", "slate_face", "rock")[((course + column) % 3)], 0.046)
    box(root, "Stone porch", (0, 0, 0.49), (3.19, 2.45, 0.31), "slate_face", 0.06)
    box(root, "Worn entrance stair", (0, -1.25, 0.18), (1.46, 0.47, 0.37), "rock", 0.047)
    for x in (-1.17, 1.17):
        for y in (-0.75, 0.75):
            box(root, "Bellhouse column", (x, y, 1.54), (0.23, 0.25, 2.15), "beam", 0.034)
            shaft(root, "Angle brace", (x, y, 2.02), (x * 0.52, y, 2.63), 0.067, "wood", 7)
    for y in (-0.76, 0.76):
        box(root, "Lintel", (0, y, 2.65), (2.67, 0.24, 0.19), "wood", 0.023)
    shaft(root, "Bell hanger", (0, 0, 2.46), (0, 0, 2.78), 0.048, "iron")
    cone(root, "Bronze bell", (0, 0, 2.19), 0.58, 0.36, 0.20, "oak_light", 14)
    cone(root, "Bell skirt", (0, 0, 1.91), 0.08, 0.40, 0.38, "hemp", 14)
    oval(root, "Bell clapper", (0, 0, 1.82), (0.08, 0.08, 0.12), "iron")
    cover = empty("Upper roof", root)
    cover.rotation_euler.z = math.pi / 2
    roof(cover, 2.58, 3.92, 2.76, 3.55, "blue_tile")
    for x in (-1.88, 1.88):
        shaft(root, "Upturned ridge end", (x * 0.88, 0, 3.55), (x * 1.10, 0, 3.70), 0.071, "roof_edge")
    for x in (-0.99, 0.99):
        oval(root, "Porch lamp", (x, -0.87, 2.14), (0.11, 0.11, 0.16), "flame")


def terrace_stair(root):
    for index in range(7):
        y = -0.87 + index * 0.29
        height = 0.13 + index * 0.10
        box(root, "Worn stair slab", (0, y, height * 0.5 - 0.035),
            (1.41, 0.34, height + 0.10), "slate_face" if index % 3 else "rock", 0.034)
        for x in (-0.83, 0.83):
            box(root, "Retaining step", (x, y, height * 0.5 + 0.086), (0.29, 0.36, height + 0.26),
                "slate_seam", 0.066)


def scree_fan(root):
    for index in range(31):
        angle = index * 2.399963
        spread = math.sqrt((index + 0.5) / 31)
        x = math.cos(angle) * spread * 1.24
        y = math.sin(angle) * spread * 1.01
        size = (0.082 + 0.13 * (math.sin(index * 6.1) ** 2)) * (1.30 - 0.58 * spread)
        stone = box(root, "Slate chip", (x, y, size * 0.06),
                    (size * 1.42, size, size * 0.61),
                    ("slate_face", "slate", "rock", "cobbles")[index % 4], size * 0.23)
        stone.rotation_euler = (0.14 * math.cos(angle), 0.19 * math.sin(angle), angle)


def river_landing(root):
    for index in range(10):
        y = (index - 4.5) * 0.222
        box(root, "River-worn deck", (0, y, 0.10), (1.55, 0.213, 0.094),
            ("wood", "oak", "oak_light")[index % 3], 0.016)
    for x in (-0.58, 0.57):
        shaft(root, "Carrying beam", (x, -1.14, 0.006), (x, 1.14, 0.006), 0.077, "beam", 7)
        for y in (-0.85, 0.64):
            shaft(root, "Mooring pile", (x, y, -0.89), (x, y, 0.45), 0.088, "beam", 8)
            cone(root, "Cut pile cap", (x, y, 0.456), 0.026, 0.092, 0.082, "oak_light", 8)
    for index in range(3):
        box(root, "Bank step", (0, -1.18 - index * 0.22, 0.08 + index * 0.092),
            (1.24, 0.26, 0.105), "oak", 0.019)
    for index in range(4):
        cone(root, "Coiled rope", (-0.53, 0.63, 0.22 + index * 0.031),
             0.025, 0.117, 0.109, "hemp", 12)


def ferry_shed(root):
    for x in (-1.26, 1.26):
        for y in (-0.78, 0.82):
            box(root, "Stone pier foot", (x, y, -0.07), (0.37, 0.36, 0.54), "slate_face", 0.055)
            shaft(root, "Ferry shed post", (x, y, -0.01), (x, y, 1.50), 0.076, "beam")
            shaft(root, "Timber knee brace", (x, y, 1.03), (x * 0.72, y, 1.49), 0.046, "oak", 7)
    for index in range(12):
        x = (index - 5.5) * 0.226
        box(root, "Raised riverside plank", (x, 0.0, 0.15), (0.217, 1.86, 0.105),
            "oak" if index % 3 else "wood", 0.016)
    roof(root, 2.94, 2.11, 1.55, 2.31, "blue_tile")
    for index in range(9):
        x = (index - 4) * 0.275
        box(root, "Boarded lee wall", (x, 0.82, 0.73), (0.265, 0.082, 1.15),
            "wood" if index % 2 else "oak", 0.012)
    for x, y in [(-0.71, 0.32), (-0.10, 0.48)]:
        crate(root, x, y, 0.21, 0.41)
    oval(root, "Caged quay light", (0.97, -0.80, 1.24), (0.11, 0.11, 0.16), "flame")


def moored_skiff(root):
    hull = [(-0.04, -1.66), (0.29, -1.22), (0.47, -0.38), (0.46, 0.69),
            (0.34, 1.21), (-0.34, 1.21), (-0.46, 0.69), (-0.47, -0.38), (-0.29, -1.22)]
    for index in range(len(hull)):
        a, b = hull[index], hull[(index + 1) % len(hull)]
        vertices = [(x * scale, y, z + (0.10 if abs(y) > 1.38 else 0.0))
                    for scale, z in [(0.65, -0.15), (1.0, 0.20)] for x, y in (a, b)]
        mesh(root, "Clinker plank", vertices, [(0, 1, 3, 2)],
             "wood" if index % 3 else "clay_tile", thickness=0.037)
        shaft(root, "Gunwale", vertices[2], vertices[3], 0.043, "beam", 6)
    for index in range(9):
        y = -1.12 + index * 0.25
        width = 0.70 if -0.62 < y < 0.88 else 0.46
        box(root, "Hull floorboard", (0, y, 0.044), (width, 0.238, 0.064), "wood", 0.011)
    for y in (-0.64, 0.34, 0.89):
        box(root, "Thwart", (0, y, 0.142), (0.82 if y < 0.6 else 0.68, 0.22, 0.07), "oak_light", 0.019)
    shaft(root, "Oar haft", (-0.23, 1.02, 0.24), (0.30, -0.98, 0.19), 0.029, "oak_light", 7)
    oar = box(root, "Oar blade", (0.34, -1.16, 0.185), (0.18, 0.45, 0.052), "oak_light", 0.026)
    oar.rotation_euler.z = 0.25


def market_gate(root):
    for x in (-1.51, 1.51):
        for course in range(5):
            box(root, "Wall footing course", (x, 0, course * 0.223 - 0.11),
                (0.71, 0.82, 0.26), "rock" if course % 2 else "slate_face", 0.049)
        shaft(root, "Gate timber", (x, 0, 0.78), (x, 0, 2.11), 0.135, "beam", 8)
        shaft(root, "Throat brace", (x, 0, 1.48), (x * 0.64, 0, 2.08), 0.076, "wood", 7)
        oval(root, "Gate lantern", (x, -0.15, 1.44), (0.12, 0.13, 0.16), "flame")
    box(root, "Gate lintel", (0, 0, 2.04), (3.81, 0.39, 0.20), "beam", 0.04)
    cover = empty("Gate canopy", root)
    cover.rotation_euler.z = math.pi / 2
    roof(cover, 1.62, 4.04, 2.18, 2.85, "blue_tile")
    for x in (-0.85, 0, 0.85):
        box(root, "Threshold stone", (x, 0.03, 0.016), (0.80, 0.50, 0.095), "slate_face", 0.048)


def bank_willow(root):
    branch = (0.13, -0.05, 1.17)
    shaft(root, "Willow trunk", (0, 0, -0.18), branch, 0.104, "birch", 8)
    for index, (x, y, z, size) in enumerate([
        (-0.62, 0.09, 1.87, 0.66), (0.58, -0.16, 2.02, 0.79), (0.2, 0.39, 2.48, 0.63),
        (-0.31, 0.56, 1.65, 0.47), (0.88, -0.13, 1.45, 0.46), (-0.67, -0.38, 1.32, 0.48),
    ]):
        shaft(root, "Spreading branch", branch, (x, y, z), 0.066 - 0.006 * index, "beam", 7)
        oval(root, "Layered foliage", (x, y, z), (size, size * 0.77, size * 0.62),
             "willow_tip" if index < 3 else "willow")
        for leaf in range(3):
            angle = index * 3.7 + leaf * math.tau / 3
            crown = (x + size * 0.56 * math.cos(angle), y + size * 0.48 * math.sin(angle), z - size * 0.26)
            pendant = oval(root, "Drooping sprays", crown, (size * 0.34, size * 0.32, size * 0.58),
                           "willow" if leaf else "willow_tip")
            pendant.rotation_euler.y = 0.28 * math.cos(angle)


def waystone(root):
    box(root, "Dressed foot", (0, 0, 0.08), (0.46, 0.32, 0.23), "slate", 0.051)
    shaft(root, "Waystone shaft", (0, 0, 0.09), (0.06, 0.015, 1.11), 0.14, "slate_face", 5)
    cone(root, "Cap stone", (0.06, 0.015, 1.11), 0.14, 0.19, 0.12, "rock", 5)
    box(root, "Painted strip", (0.04, -0.125, 0.77), (0.22, 0.052, 0.084), "oak_light", 0.02)


def grain_bag(root):
    sack(root, 0, 0)


def wood_bundle(root):
    for x, z in [(-0.14, 0.084), (0, 0.078), (0.14, 0.085), (-0.07, 0.21), (0.073, 0.211)]:
        shaft(root, "Split log", (x, -0.273, z), (x, 0.273, z), 0.078, "wood", 7)
        shaft(root, "Fresh cut", (x, -0.275, z), (x, -0.267, z), 0.057, "oak_light", 7)
    for y in (-0.146, 0.146):
        box(root, "Binding", (0, y, 0.149), (0.49, 0.038, 0.020), "hemp")


def logistics_post(root):
    platform(root, 2.68, 2.29, "rock", 0.13)
    for index in range(10):
        x = (index - 4.5) * 0.253
        box(root, "Raised floor slat", (x, 0, 0.15), (0.244, 2.14, 0.066),
            "oak" if index % 3 else "wood", 0.008)
    for x in (-1.11, 1.11):
        for y in (-0.66, 0.88):
            box(root, "Shelter post", (x, y, 0.92), (0.13, 0.13, 1.56), "beam", 0.025)
            shaft(root, "Knee brace", (x * 0.68, y, 1.58), (x, y, 1.24), 0.037, "oak", 6)
    roof(root, 2.66, 1.73, 1.66, 2.03, "awning")
    for index in range(13):
        x = (index - 6) * 0.20
        z = 1.63 + 0.36 * (1 - abs(x) / 1.33)
        shaft(root, "Canvas hem", (x - 0.09, -0.89, z), (x + 0.09, -0.89, z),
              0.024, "hemp" if index % 2 else "oak", 6)
    box(root, "Ledger table", (0.78, -0.69, 0.64), (0.62, 0.42, 0.13), "oak", 0.028)
    for x in (0.54, 1.03):
        box(root, "Table leg", (x, -0.68, 0.37), (0.10, 0.31, 0.48), "beam")
    box(root, "Ledger tablet", (0.79, -0.65, 0.724), (0.37, 0.24, 0.038), "linen")
    for index, (x, y) in enumerate([(-0.81, -0.57), (-0.20, -0.57), (-0.81, 0.17), (-0.20, 0.17)], 1):
        empty(f"StockSlot{index}", root, (x, y, 0.186))
    empty("PostBannerSocket", root, (1.17, 0.60, 0.186))

    depot = empty("DepotWorks", root)
    for row in range(6):
        z = 0.27 + row * 0.204
        box(depot, "Rear weatherboard", (0, 0.94, z), (2.25, 0.096, 0.19),
            "wood" if row % 2 else "oak", 0.012)
        box(depot, "Side weatherboard", (-1.13, 0.48, z), (0.094, 0.85, 0.19), "wood", 0.012)
    for x in (-0.95, 0.95):
        box(depot, "Painted sill", (x, -0.89, 0.175), (0.39, 0.42, 0.09), "slate", 0.017)
    box(depot, "Loading step", (0, -1.12, 0.08), (1.13, 0.38, 0.12), "wood", 0.03)
    box(depot, "Warehouse lintel", (0, -0.68, 1.52), (1.06, 0.12, 0.162), "beam", 0.014)
    for x in (-0.28, 0, 0.28):
        box(depot, "Warehouse tally mark", (x, -0.748, 1.52), (0.075, 0.015, 0.093), "oak_light", 0.006)


def grain_field(root):
    crops = empty("Crops", root)
    leaves, faces = [], []
    for index in range(5):
        center = -1.38 + index * 0.69
        sides = []
        for step in range(7):
            y = -1.52 + step * 0.50
            x = center + 0.069 * math.sin(step * 0.80 + index)
            width = 0.24 + 0.031 * math.cos(index * 7.3 + step) if 0 < step < 6 else 0.085
            sides.extend([(x - width, y, -0.014), (x, y, 0.043), (x + width, y, -0.014)])
        mesh(root, "Hand-turned furrow", sides, [
            (step * 3 + lane, step * 3 + lane + 1, (step + 1) * 3 + lane + 1, (step + 1) * 3 + lane)
            for step in range(6) for lane in range(2)
        ], "furrow")
        for row in range(20):
            phase = row * 7.47 + index * 3.97
            x = center + 0.172 * math.sin(phase)
            y = -1.43 + row * 0.147 + 0.044 * math.cos(phase)
            tip = (x + 0.077 * math.sin(phase), y + 0.038, 0.40 + 0.117 * math.sin(phase + 1.3))
            shaft(crops, "Bent stalk", (x, y, 0.029), tip, 0.012, "grain_leaf", 5)
            shaft(crops, "Grain ear", (tip[0] - 0.026, tip[1], tip[2] - 0.056),
                  (tip[0] + 0.023, tip[1], tip[2] + 0.062), 0.028, "grain_head", 6)
            lean = 0.123 * math.cos(phase)
            start = len(leaves)
            leaves.extend([(x, y, 0.10), (x + lean * 0.55, y - 0.046, 0.171),
                           (x + lean, y - 0.07, 0.235), (x + lean * 0.55, y - 0.016, 0.181)])
            faces.append(tuple(range(start, start + 4)))
    mesh(crops, "Grain leaves", leaves, faces, "grain_leaf", thickness=0.006)


def passing_bay(root):
    platform(root, 6.0, 6.0, "shoulder", 0.10)
    vertices = [(-1.7, -3, 0.11), (1.7, -3, 0.11), (2.68, -1.6, 0.11),
                (2.68, 1.6, 0.11), (1.7, 3, 0.11), (-1.7, 3, 0.11),
                (-2.68, 1.6, 0.11), (-2.68, -1.6, 0.11)]
    mesh(root, "Passing surface", vertices, [tuple(range(len(vertices)))], "dust")
    for side in (-1, 1):
        for y in (-1.4, 0.0, 1.4):
            box(root, "Wheel stop", (side * 2.71, y, 0.30), (0.43, 0.91, 0.38), "rock", 0.08)
    empty("BaySlotWest", root, (-1.13, 0, 0.12))
    empty("BaySlotEast", root, (1.13, 0, 0.12))


def person(parent, name, origin, guard=False, tool="spade"):
    """Export named joint pivots so the game can blend poses without replacing the model."""
    body = empty(name, parent, origin)
    chest = empty(f"{name}Chest", body, (0, 0, 0.58))
    color = "guard_coat" if guard else "work_coat"
    hands = []
    for side, label in [(-1, "Left"), (1, "Right")]:
        hip = empty(f"{name}{label}Hip", body, (0.11 * side, 0, 0.56))
        knee = empty(f"{name}{label}Knee", hip, (0, -0.015, -0.235))
        foot = empty(f"{name}{label}Foot", knee, (0, 0, -0.289))
        box(hip, "Breeches", (0, 0, -0.11), (0.154, 0.182, 0.29), "pants", 0.024)
        box(knee, "Gaiter", (0, 0, -0.11), (0.12, 0.142, 0.24), "pants", 0.017)
        box(knee, "Boot shaft", (0, -0.01, -0.20), (0.138, 0.163, 0.173), "beam", 0.025)
        box(foot, "Boot sole", (0, -0.062, -0.001), (0.147, 0.258, 0.073), "wood", 0.026)
        arm = empty(f"{name}{label}Arm", chest, (0.193 * side, 0, 0.37))
        elbow = empty(f"{name}{label}Elbow", arm, (0.026 * side, -0.05, -0.17))
        hands.append(empty(f"{name}{label}Grip", elbow, (-0.026 * side, 0.05, 0.17)))
        shaft(arm, "Upper sleeve", (0, 0, 0.018), tuple(elbow.location), 0.084, color, 8)
        shaft(elbow, "Forearm", (0, 0, 0.035), (0.018 * side, -0.06, -0.14), 0.076, color, 8)
        shaft(elbow, "Cuff", (0.016 * side, -0.048, -0.104), (0.020 * side, -0.067, -0.154),
              0.065, "iron" if guard else "linen", 8)
        oval(elbow, "Hand", (0.022 * side, -0.079, -0.17), (0.056, 0.059, 0.067), "skin")
    box(chest, "Jacket", (0, 0, 0.19), (0.39, 0.28, 0.49), color, 0.057)
    box(chest, "Waist sash", (0, -0.016, 0.05), (0.402, 0.299, 0.089), "beam", 0.014)
    box(chest, "Buckle", (0.025, -0.169, 0.05), (0.098, 0.029, 0.07), "oak_light", 0.011)
    head = empty(f"{name}Head", chest, (0, -0.016, 0.51))
    oval(head, "Head", (0, -0.014, 0.135), (0.137, 0.128, 0.17), "skin")
    oval(head, "Nose", (0, -0.13, 0.13), (0.039, 0.037, 0.044), "skin")
    left, right = hands
    if guard:
        cone(head, "Guard helmet", (0, 0, 0.29), 0.15, 0.173, 0.102, "iron", 10)
        cone(head, "Helmet rim", (0, -0.015, 0.224), 0.046, 0.18, 0.177, "rock_dark", 10)
        shield = cone(left, "Shield rim", (-0.05, -0.20, -0.205), 0.087, 0.234, 0.229, "iron", 8)
        shield.rotation_euler.x = math.pi / 2
        shield_face = cone(left, "Shield boards", (-0.05, -0.249, -0.205),
                           0.032, 0.211, 0.211, "oak_light", 8)
        shield_face.rotation_euler.x = math.pi / 2
        shaft(left, "Shield boss", (-0.05, -0.264, -0.205), (-0.05, -0.31, -0.205), 0.071, "iron")
        shaft(right, "Guard pole", (0.049, -0.13, -0.57), (0.065, -0.13, 0.68), 0.027, "wood", 7)
        cone(right, "Guard pole cap", (0.065, -0.13, 0.734), 0.18, 0.054, 0.006, "iron", 5)
        mantle = empty(f"{name}Mantle", chest, (0, 0.14, 0.38))
        mesh(mantle, "Shoulder cloth", [(-0.19, -0.04, 0.035), (0, -0.042, 0.05), (0.19, -0.04, 0.035),
                                       (-0.205, 0.091, -0.41), (0, 0.155, -0.44), (0.205, 0.091, -0.39)],
             [(0, 3, 4, 1), (1, 4, 5, 2)], "mantel", thickness=0.017)
        box(chest, "Shoulder clasp", (0.11, -0.155, 0.36), (0.079, 0.037, 0.055), "oak_light", 0.015)
    else:
        cone(head, "Woven work hat", (0, -0.004, 0.276), 0.191, 0.25, 0.077, "linen", 12)
        cone(head, "Hat band", (0, 0, 0.273), 0.031, 0.176, 0.155, "hemp", 12)
        box(chest, "Back basket", (0, 0.21, 0.19), (0.34, 0.23, 0.34), "oak_light", 0.046)
        for height in (0.09, 0.25, 0.34):
            box(chest, "Basket binding", (0, 0.21, height), (0.347, 0.238, 0.035), "hemp", 0.012)
        if tool == "none":
            return
        travel = empty(f"{name}CarryTool", right)
        shaft(travel, "Tool haft", (0.048, 0.055, -0.27), (0.048, -0.43, -0.50), 0.021, "oak")
        if tool == "spade":
            blade = box(travel, "Spade", (0.048, -0.467, -0.535), (0.182, 0.157, 0.04), "iron", 0.023)
            blade.rotation_euler.x = 0.45
        else:
            box(travel, "Mallet", (0.048, -0.431, -0.51), (0.23, 0.112, 0.11), "beam", 0.021)
        for name_suffix, length in [("Sickle", 0.31), ("Axe", 0.48), ("Hammer", 0.37)]:
            implement = empty(f"{name}{name_suffix}", right, (0.045, -0.12, -0.18))
            shaft(implement, "Ash handle", (0, 0.10, 0.038), (0, -length, -0.05), 0.032, "wood", 8)
            if name_suffix == "Sickle":
                arc = []
                for step in range(8):
                    angle = step / 7 * math.pi * 1.14
                    center = Vector((0.108 + 0.122 * math.cos(angle), -length - 0.109 * math.sin(angle), -0.05))
                    rim = Vector((math.cos(angle), -math.sin(angle), 0)) * (0.022 - step * 0.0026)
                    arc.extend([tuple(center - rim), tuple(center + rim)])
                sectors = [(2 * step, 2 * step + 2, 2 * step + 3, 2 * step + 1) for step in range(7)]
                mesh(implement, "Curved cutting blade", arc, sectors, "iron", thickness=0.017)
            elif name_suffix == "Axe":
                box(implement, "Forged wedge", (0.055, -length, -0.05), (0.24, 0.12, 0.079), "iron", 0.032)
                box(implement, "Honed edge", (0.16, -length, -0.05), (0.039, 0.14, 0.064), "rock_light", 0.023)
            else:
                box(implement, "Mallet head", (0.0, -length, -0.05), (0.24, 0.105, 0.11), "oak", 0.026)
                for x in (-0.095, 0.095):
                    box(implement, "Head binding", (x, -length, -0.05), (0.025, 0.119, 0.122), "iron", 0.013)


def work_crew(root):
    person(root, "WorkerLeft", (-0.39, -0.43, 0))
    person(root, "WorkerRight", (0.36, 0.48, 0), tool="mallet")
    empty(f"{root.name}_banner_socket", root, (0.60, 0.48, 0))


def guard_squad(root):
    person(root, "LeadGuard", (0, -0.49, 0), guard=True)
    person(root, "LeftGuard", (-0.55, 0.22, 0), guard=True)
    person(root, "RightGuard", (0.55, 0.26, 0), guard=True)
    empty(f"{root.name}_banner_socket", root, (0.66, 0.35, 0))


def freight_handler(root):
    person(root, "FreightHandler", (0.0, 0.0, 0.0), tool="none")


def draft_mule(root):
    torso = oval(root, "Barrel", (0.0, -0.38, 0.97), (0.31, 0.65, 0.34), "mule_coat")
    torso.rotation_euler.x = -0.09
    oval(root, "Flank", (0, 0.09, 0.94), (0.31, 0.29, 0.33), "mule_belly")
    oval(root, "Withers", (0.0, -0.79, 1.03), (0.24, 0.27, 0.33), "mule_coat")
    oval(root, "Belly", (0, -0.35, 0.82), (0.267, 0.46, 0.205), "mule_belly")

    head = empty("MuleHead", root, (0, -0.79, 1.13))
    neck = oval(head, "Tapered neck", (0, -0.146, 0.166), (0.18, 0.24, 0.35), "mule_coat")
    neck.rotation_euler.x = -0.54
    shaft(head, "Dark poll and mane", (0, 0.075, 0.08), (0, -0.128, 0.46),
          0.075, "mule_points", 7)
    face = oval(head, "Face", (0, -0.29, 0.33), (0.132, 0.21, 0.17), "mule_coat")
    face.rotation_euler.x = 0.24
    oval(head, "Pale muzzle", (0, -0.475, 0.258), (0.13, 0.105, 0.086), "mule_muzzle")
    for side in (-1, 1):
        x = side * 0.088
        ear = oval(head, "Long ear", (x, -0.21, 0.55), (0.051, 0.052, 0.151), "mule_points")
        ear.rotation_euler.y = side * 0.23
        oval(head, "Inner ear", (x, -0.247, 0.554), (0.027, 0.024, 0.108), "mule_muzzle")
        oval(head, "Eye", (side * 0.119, -0.344, 0.374), (0.024, 0.026, 0.021), "iron")
        shaft(head, "Bridle cheek", (side * 0.116, -0.23, 0.40), (side * 0.118, -0.443, 0.256),
              0.019, "beam", 6)
        shaft(root, "Leather trace", (side * 0.33, 0, 0.713), (side * 0.266, -0.81, 0.92),
              0.027, "beam", 6)
    collar = oval(root, "Harness collar", (0, -0.802, 0.921), (0.254, 0.095, 0.275), "beam")
    collar.rotation_euler.x = -0.34
    for x in (-0.262, 0.262):
        oval(root, "Harness buckle", (x, -0.783, 0.921), (0.025, 0.071, 0.051), "oak_light")
    tail = empty("MuleTail", root, (0, 0.36, 1.08))
    shaft(tail, "Tail", (0, 0.0, 0.0), (0.014, 0.19, -0.32), 0.041, "mule_points", 7)
    oval(tail, "Tail tuft", (0.015, 0.21, -0.36), (0.061, 0.06, 0.12), "mule_points")
    for name, x, y in (("NearFore", -0.174, -0.78), ("FarFore", 0.174, -0.78),
                       ("NearHind", -0.206, 0.083), ("FarHind", 0.206, 0.083)):
        hip = empty(name + "Hip", root, (x, y, 0.76))
        knee = empty(name + "Knee", hip, (0, 0.068 if name.endswith("Hind") else -0.028, -0.337))
        hoof = empty(name + "Foot", knee, (0, -0.034, -0.367))
        shaft(hip, "Upper leg", (0, 0, 0.105), tuple(knee.location), 0.086, "mule_coat", 8)
        shaft(knee, "Cannon bone", (0, 0, 0.033), tuple(hoof.location), 0.053, "mule_points", 8)
        box(hoof, "Shod hoof", (0, -0.034, -0.018), (0.132, 0.189, 0.079), "iron", 0.020)


def add_assets() -> list[Asset]:
    assets = []

    def add(key, label, builder, **notes):
        name = key.rsplit("/", 1)[-1]
        node = empty(name)
        builder(node)
        assets.append(Asset(key, label, node, notes))

    south, north, east = (0, 0, 3), (0, 0, -3), (3, 0, 0)
    add("roads/straight", "直路", straight, sockets=[south, north])
    add("roads/bend", "弯路", bend, sockets=[south, east])
    add("roads/junction", "三岔路", junction, sockets=[south, north, east])
    add("roads/slope", "上坡路", slope, sockets=[south, (0, 0.9, -3)])
    add("terrain/grass", "草地地块", grass)
    add("terrain/slope", "坡地地块", slope_ground, height_gain=0.9)
    add("terrain/river", "河面地块", river)
    add("terrain/pine_cluster", "松林", forest_cluster)
    add("terrain/autumn_grove", "秋色白杨", autumn_grove)
    add("terrain/bank_willow", "河岸垂柳", bank_willow)
    add("terrain/rock_cluster", "山石", rock_cluster)
    add("terrain/slate_bluff", "层状板岩岩壁", slate_bluff)
    add("terrain/scree_fan", "板岩碎石与浅滩河砾", scree_fan)
    add("landmarks/river_gate", "河渡木闸", crossing,
        control={"node": "BarrierPivot", "property": "rotation_degrees:z", "closed": 0, "open": 78})
    add("landmarks/ferry_shed", "河渡停靠棚", ferry_shed)
    add("landmarks/river_mill", "河湾水车坊", river_mill, controls=["WaterWheel"])
    add("landmarks/ferry_signal", "渡口信号栈", ferry_signal)
    add("landmarks/caravan_yard", "西谷驮队货廊", caravan_yard)
    add("landmarks/irrigation_head", "南坡引水亭", irrigation_head)
    add("landmarks/beacon_ruined", "废烽台", ruined, stage="ruined")
    add("landmarks/beacon_scaffolded", "施工中的烽台", scaffolded, stage="scaffolded")
    add("landmarks/beacon_restored", "修复后的烽台", restored, stage="restored")
    add("landmarks/market", "集镇货场", market)
    add("landmarks/market_homes", "集镇坡地民居", market_homes)
    add("landmarks/market_stalls", "集镇幌布摊位", market_stalls)
    add("landmarks/market_bellhouse", "集镇北坡钟楼", market_bellhouse)
    add("landmarks/market_weighhouse", "集镇过秤公仓", market_weighhouse)
    add("landmarks/forest_yard", "林场木棚", forest_yard)
    add("landmarks/forest_logyard", "林场分料架", forest_logyard)
    add("landmarks/stone_cuttings", "石工营采石坡", stone_cuttings)
    add("landmarks/quarry_gallery", "烽台北坡的板岩工面", quarry_gallery)
    add("landmarks/ridge_cut", "脊地工地", ridge_cut)
    add("landmarks/logistics_post", "公用账仓与前哨存放点", logistics_post,
        controls=["StockSlot1", "StockSlot2", "StockSlot3", "StockSlot4", "PostBannerSocket", "DepotWorks"])
    add("landmarks/grain_field", "营地粮田", grain_field, controls=["Crops"])
    add("landmarks/passing_bay", "脊地会车台", passing_bay,
        sockets=[south, north], controls=["BaySlotWest", "BaySlotEast"])
    add("props/grain_bag", "一份粮", grain_bag)
    add("props/wood_bundle", "一份木", wood_bundle)
    add("landmarks/camp_mabang", "马帮营", camp_mabang)
    add("landmarks/camp_stone", "石工营", camp_stone)
    add("landmarks/camp_lantern", "灯会营", camp_lantern)
    add("props/dry_wall", "砌石挡土墙", dry_wall)
    add("props/stone_causeway", "北溪石拱涵", stone_causeway)
    add("props/river_landing", "河渡木栈", river_landing)
    add("props/moored_skiff", "停泊的渡船", moored_skiff)
    add("props/market_gate", "集镇北巷门", market_gate)
    add("props/terrace_stair", "坡地砌石踏步", terrace_stair)
    add("props/waystone", "路界石", waystone)
    for faction, (label, _) in FACTIONS.items():
        add(f"banners/{faction}", f"{label}旗", lambda node, faction=faction: banner(node, faction))
    add("units/work_crew", "工队", work_crew, marker="BannerSocket")
    add("units/guard_squad", "守备队", guard_squad, marker="BannerSocket")
    add("units/freight_handler", "粮车装卸工", freight_handler)
    add("units/draft_mule", "粮车驮骡", draft_mule, controls=["MuleHead", "MuleTail"])
    return assets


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


def export_kit(assets: list[Asset], destination: Path) -> None:
    for item in assets:
        target = destination / "models" / f"{item.key}.glb"
        target.parent.mkdir(parents=True, exist_ok=True)
        item.root.location = (0, 0, 0)
        bpy.context.view_layer.update()
        compact_meshes(item.root)
        if item.key in BAKED_PALETTES:
            bake_palette(item.root, "UnitPalette" if item.key.startswith("units/") else "LandscapePalette")
        marker = item.notes.get("marker")
        if marker:
            socket = bpy.data.objects[f"{item.root.name}_banner_socket"]
            source_name, socket.name = socket.name, marker
        bpy.ops.object.select_all(action="DESELECT")
        for node in (item.root, *item.root.children_recursive):
            node.select_set(True)
        bpy.context.view_layer.objects.active = item.root
        bpy.ops.export_scene.gltf(
            filepath=str(target), export_format="GLB",
            use_selection=True, export_animations=False,
        )
        if marker:
            socket.name = source_name


def main() -> None:
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    destination = (Path(args[0]) if args else Path(__file__).resolve().parents[1] / "assets").resolve()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    make_materials()
    assets = add_assets()

    # Store the editable models on an evenly spaced board in the source file.
    for i, asset in enumerate(assets):
        asset.root.location = ((i % 5) * 10, -(i // 5) * 9, 0)
    (destination / "source").mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(destination / "source" / "frontier_kit.blend"))
    export_kit(assets, destination)

    records = [
        dict(id=item.key, label=item.label, model=f"models/{item.key}.glb",
             source="source/frontier_kit.blend", **item.notes)
        for item in assets
    ]
    records.append({
        "id": "units/grain_cart", "label": "粮车",
        "model": "models/units/grain_cart.glb", "source": "source/grain_cart.blend",
        "controls": ["BannerSocket", "CargoSlot1", "CargoSlot2", "WheelLeft", "WheelRight", "HitchSocket"],
        "banner_scale": 0.47,
        "cargo_models": {"grain": "props/grain_bag", "wood": "props/wood_bundle"},
    })
    (destination / "catalog.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )


if __name__ == "__main__":
    main()
