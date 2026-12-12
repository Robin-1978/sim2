"""Build the editable Blender kit and export its modular runtime assets."""

from __future__ import annotations

import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import bpy
from mathutils import Vector

# Blender's --python launcher does not add the script directory to sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit_geometry import MATERIALS, bake_palette, box, compact_meshes, cone, empty, make_materials, mesh, oval, shaft
from kit_geometry import shaped_body
from guild_art import (ferry_crest, guard_helmet, head_wrap, lamellar_shoulder, lined_cloak,
                       market_canopy, rush_hat, saddle_weave, swallow_shield, work_clothes)
from tea_models import bamboo_brake, tea_garden, tea_hall
from region_models import REGION_MODELS
from field_models import FIELD_MODELS
from freight_models import FREIGHT_MODELS

WIDTH = 3.4
HALF_TILE = 3.0
FLOOR = 0.035
FACTIONS = {
    "mabang": ("马帮", "vermilion"),
    "stone": ("石工社", "indigo"),
    "lantern": ("灯会", "saffron"),
}
BAKED_PALETTES = {
    *(key for key, _, _ in REGION_MODELS),
    "terrain/tea_garden", "terrain/bamboo_brake", "landmarks/tea_hall",
    "kit/artisan", "units/work_crew", "units/guard_squad", "units/draft_mule", "terrain/slate_bluff",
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


def tiled_roof(parent, width, depth, eave, ridge, color):
    """Swept gables with lapped pan tiles, round cover tiles and kicked ridge ends."""
    bays = max(5, round(depth / 0.22))
    courses = 5
    rise = ridge - eave
    trim = "clay_worn" if color == "clay_tile" else "roof_edge"

    def surface(slope, span, side, relief=0.0):
        # The verge flares out towards the eave, where the corner also turns up.
        x = side * slope * width * 0.5
        y = span * (depth * 0.5 - 0.12 * (1 - slope))
        z = eave + rise * (1 - slope) ** 1.48
        z += abs(span) ** 4 * (0.065 + 0.16 * slope ** 2)
        return (x, y, z + relief)

    for side in (-1, 1):
        vertices, faces, shades = [], [], []
        for bay in range(bays):
            left, right = 2 * bay / bays - 1, 2 * (bay + 1) / bays - 1
            for course in range(courses):
                upper, lower = course / courses, (course + 1) / courses
                # Each pan overlaps the next course. One rolled edge per pan
                # catches the light and leaves a scalloped fascia over the wall.
                start = len(vertices)
                profile = [(0, 0.025), (0.13, 0.066), (0.27, 0.028), (0.57, 0), (1, 0.025)]
                for slope, lip in [(upper, 0), (lower, 0.025), (lower, -0.033)]:
                    for u, z in profile:
                        vertices.append(surface(slope, left + u * (right - left), side, z + lip))
                pan_tint = int((bay * 7 + course * 13) % 11 < 2)
                for row in range(2):
                    for k in range(4):
                        a = start + row * 5 + k
                        face = (a, a + 5, a + 6, a + 1)
                        faces.append(face if side > 0 else face[::-1])
                        shades.append(2 if row else pan_tint)
        tiles = mesh(parent, "Overlapping barrel tiles", vertices, faces, color)
        weathered = "clay_worn" if color == "clay_tile" else "tile_shadow"
        for tint in (weathered, "beam"):
            tiles.data.materials.append(MATERIALS[tint])
        for face, tint in zip(tiles.data.polygons, shades, strict=True):
            face.material_index = tint
        for end in (-1, 1):
            rim = [surface(c / courses, end, side) for c in range(courses + 1)]
            base = [(x, y, eave - 0.065) for x, y, z in rim]
            mesh(parent, "Gable verge boards", rim + base,
                 [(c, c + 1, c + courses + 2, c + courses + 1) for c in range(courses)],
                 "wood", thickness=0.036)
            for a, b in zip(rim, rim[1:]):
                shaft(parent, "Barge cap", a, b, 0.043, trim, 7)
    spine = [surface(0, v, 1, 0.06) for v in (-1, -0.75, 0, 0.75, 1)]
    for a, b in zip(spine, spine[1:]):
        shaft(parent, "Ceramic ridge", a, b, 0.079, trim, 8)
    for end, tip in [(-1, spine[0]), (1, spine[-1])]:
        x, y, z = tip
        shaft(parent, "Raised ridge terminal", tip, (x, y + end * 0.12, z + 0.135), 0.062, trim, 8)


def roof(parent, width, depth, eave, ridge, color):
    if color in {"roof", "blue_tile", "clay_tile", "slate"}:
        tiled_roof(parent, width, depth, eave, ridge, color)
        return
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
    axis = Vector((lean, 0, height * 0.92))
    trunk = cone(parent, "Tapered pine bole", Vector((x, y, -0.045)) + axis * 0.5,
                 axis.length, height * 0.046, height * 0.005, "willow_bark", 7)
    trunk.rotation_euler = axis.to_track_quat("Z", "Y").to_euler()
    # Model individual flattened sprays around an open bole. Staggered whorls
    # leave sky between branches and a narrower, denser crown at the top.
    vertices, faces, tints = [], [], []
    for tier in range(8):
        level = 0.24 + 0.095 * tier
        count = 5 if tier < 5 else 4
        for branch in range(count):
            angle = phase + tier * 2.40 + branch * math.tau / count
            irregular = math.sin(angle * 2.6 + tier)
            length = height * (0.34 - 0.034 * tier) * (1 + 0.19 * irregular)
            origin = Vector((x + lean * level, y, height * (level + 0.023 * irregular)))
            outward = Vector((math.cos(angle), math.sin(angle), 0))
            across = Vector((-outward.y, outward.x, 0))
            # Sawtoothed outline with a folded spine and a drooping outer tip.
            outline = [(0, 0, 0.04), (0.30, -0.23, 0.02), (0.59, -0.38, -0.06),
                       (0.56, -0.20, 0), (0.84, -0.25, -0.09), (0.78, -0.11, -0.03),
                       (1, 0, -0.12), (0.77, 0.13, -0.02), (0.82, 0.28, -0.10),
                       (0.51, 0.20, 0), (0.59, 0.36, -0.08), (0.27, 0.23, 0.03)]
            start = len(vertices)
            for u, v, z in [*outline, (0.48, 0, 0.20), (0.49, 0, -0.16)]:
                point = origin + length * (u * outward + v * across)
                point.z += z * length
                vertices.append(tuple(point))
            for k in range(len(outline)):
                nxt = (k + 1) % len(outline)
                faces.extend([(start + k, start + nxt, start + 12),
                              (start + nxt, start + k, start + 13)])
                tints.extend([2 if tier >= 4 or (branch + tier) % 4 == 0 else 0, 1])
    canopy = mesh(parent, "Tiered needle sprays", vertices, faces, "fir")
    canopy.data.materials.append(MATERIALS["fir_shadow"])
    canopy.data.materials.append(MATERIALS["fir_tips"])
    for face, tint in zip(canopy.data.polygons, tints, strict=True):
        face.material_index = tint
    cone(parent, "Terminal shoot", (x + lean * 0.93, y, height * 0.935),
         height * 0.145, height * 0.043, 0, "fir_tips", 6)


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
    """Open crowns of gold leaves on pale, bending stems."""
    leaves, faces, tints = [], [], []
    for tree, (x, y, height) in enumerate(
        [(-0.65, 0.13, 2.56), (0.35, 0.59, 1.98), (0.77, -0.54, 1.68)]
    ):
        foot = Vector((x, y, -0.10))
        bend = foot + Vector((0.08, -0.05, height * 0.44))
        top = foot + Vector((-0.13, 0.12, height * 0.99))
        shaft(root, "Aspen stem", foot, bend, 0.063, "birch", 7)
        shaft(root, "Swaying leader", bend, top, 0.043, "birch", 6)
        for limb in range(8):
            phase = tree * 1.87 + limb * 2.41
            level = 0.50 + 0.062 * limb
            axis = Vector((math.cos(phase), math.sin(phase), 0))
            across = Vector((-axis.y, axis.x, 0))
            spread = height * (0.22 - 0.010 * limb)
            joint = bend.lerp(top, (level - 0.44) / 0.55)
            middle = joint + axis * spread * 0.50 + Vector((0, 0, 0.072 * height))
            tip = middle + axis * spread * 0.56 + Vector((0, 0, 0.11 * height))
            shaft(root, "Birch fork", joint, middle, 0.029, "birch", 6)
            shaft(root, "Fine twig", middle, tip, 0.017, "birch", 5)
            # Stagger fans along the branch. A lifted ridge and serrated edge
            # retain the clustered leaf silhouette at the overview camera.
            for spray in range(6):
                t = 0.26 + 0.13 * spray
                origin = joint.lerp(tip, t)
                sign = -1 if spray % 2 else 1
                direction = (axis + sign * across * (1.4 - 0.14 * spray)).normalized()
                cross = Vector((-direction.y, direction.x, 0))
                length = (0.11 + 0.032 * math.cos(spray + phase)) * height
                width = length * (0.51 + 0.08 * math.sin(phase - spray))
                origin.z += 0.04 * math.sin(spray + phase)
                base = len(leaves)
                shape = [
                    (0.0, 0.0, 0.08),
                    (0.27, -0.77, 0.02),
                    (0.60, -0.97, -0.13),
                    (0.62, -0.60, -0.09),
                    (0.86, -0.62, -0.21),
                    (1.04, -0.10, -0.25),
                    (0.80, 0.26, -0.18),
                    (0.72, 0.85, -0.21),
                    (0.53, 0.63, -0.12),
                    (0.39, 0.85, -0.09),
                    (0.18, 0.59, -0.02),
                    (0.48, 0.0, 0.20),
                ]
                for along, side, lift in shape:
                    point = origin + direction * (length * along) + cross * (width * side)
                    point.z += length * lift
                    leaves.append(tuple(point))
                tint = 2 if limb < 3 else (0 if (limb + spray + tree) % 4 else 1)
                for i in range(11):
                    faces.append((base + i, base + (i + 1) % 11, base + 11))
                    tints.append(1 if i in (7, 8) and tint == 0 else tint)
                faces.append(tuple(base + i for i in reversed(range(11))))
                tints.append(2)
    crown = mesh(root, "Aspen leaf clusters", leaves, faces, "aspen_gold")
    crown.data.materials.append(MATERIALS["aspen_leaf"])
    crown.data.materials.append(MATERIALS["aspen_shade"])
    for face, tint in zip(crown.data.polygons, tints, strict=True):
        face.material_index = tint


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


def gate_canopy(root, center_y):
    """Shallow hipped tile roof, swept upward at the four exposed corners."""
    width, depth, ridge = 2.42, 0.79, 1.56
    bays = 12

    def point(u, course, side):
        half_width = width + (ridge - width) * course
        z = 2.66 + 0.54 * course**1.5 + 0.26 * u**4 * (1 - course)
        return (half_width * u, center_y + side * depth * (1 - course), z)

    levels = (0.0, 0.32, 0.66, 1.0)
    for side in (-1, 1):
        vertices = [point(2 * i / bays - 1, course, side) for course in levels for i in range(bays + 1)]
        faces = []
        for row in range(len(levels) - 1):
            for i in range(bays):
                a = row * (bays + 1) + i
                face = (a, a + 1, a + bays + 2, a + bays + 1)
                faces.append(face if side < 0 else face[::-1])
        mesh(root, "Swept tiles", vertices, faces, "blue_tile", 0.055)
        for i in range(bays):
            u, v = 2 * i / bays - 1, 2 * (i + 1) / bays - 1
            shaft(root, "Eave rim", point(u, 0, side), point(v, 0, side), 0.049, "roof_edge", 6)
        for i in range(1, bays):
            u = 2 * i / bays - 1
            for a, b in zip(levels, levels[1:]):
                shaft(root, "Tile roll", point(u, a, side), point(u, b, side), 0.032, "roof_edge", 6)
    for u in (-1, 1):
        verts = [point(u, c, side) for c in levels for side in (-1, 1)]
        faces = [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(2)]
        faces.append((4, 5, 6))
        mesh(
            root, "Hip end", verts, [face if u > 0 else face[::-1] for face in faces], "blue_tile", 0.055
        )
        for side in (-1, 1):
            for a, b in zip(levels, levels[1:]):
                shaft(root, "Hip cap", point(u, a, side), point(u, b, side), 0.056, "roof_edge", 8)
    shaft(root, "Ridge", (-ridge, center_y, 3.23), (ridge, center_y, 3.23), 0.064, "tile_shadow", 8)


def crossing(root):
    for index in range(20):
        y = -2.85 + index * 0.30
        tint = ("ferry_plank", "ferry_board", "ferry_board", "ferry_plank", "ferry_board")[index % 5]
        box(
            root,
            "Worn oak decking",
            (0.016 * math.sin(index * 2.3), y, -0.025),
            (3.88, 0.293, 0.15),
            tint,
            0.014,
        )
    gate_y = 0.68
    for side in (-1, 1):
        x = side * 1.88
        box(root, "Longitudinal girder", (x * 0.77, 0, -0.24), (0.28, 5.93, 0.39), "beam", 0.035)
        for y in (-1.72, 1.72):
            box(root, "Stone pier", (x * 0.78, y, -0.65), (0.52, 0.79, 0.95), "slate_face", 0.085)
            box(root, "Pier cap", (x * 0.78, y, -0.33), (0.62, 0.90, 0.18), "rock", 0.04)
            shaft(root, "Knee brace", (x * 0.77, y, -0.79), (x * 0.77, y * 0.38, -0.19), 0.13, "beam", 6)
        for y in (-2.87, -1.50, 0.06, 1.52, 2.87):
            box(root, "Bridge newel", (x, y, 0.32), (0.15, 0.15, 0.62), "ferry_timber", 0.017)
            box(root, "Newel cap", (x, y, 0.65), (0.19, 0.19, 0.07), "oak_light", 0.018)
        for z, radius in ((0.43, 0.049), (0.25, 0.036)):
            shaft(root, "Hand rail", (x, -2.88, z), (x, 2.88, z), radius, "ferry_timber", 8)
        box(root, "Post foot", (x, gate_y, 0.19), (0.58, 0.66, 0.39), "slate_face", 0.065)
        box(root, "Stone drip edge", (x, gate_y, 0.41), (0.61, 0.68, 0.13), "rock", 0.035)
        box(root, "Vermilion column", (x, gate_y, 1.53), (0.29, 0.31, 2.22), "gate_lacquer", 0.036)
        box(root, "Corbel", (x, gate_y, 2.48), (0.54, 0.48, 0.17), "ferry_timber", 0.025)
        shaft(
            root,
            "Cantilever bracket",
            (x, gate_y, 1.91),
            (x * 0.68, gate_y, 2.53),
            0.104,
            "gate_lacquer",
            8,
        )
        lantern_y = gate_y - 0.45
        shaft(
            root,
            "Lantern cord",
            (x * 0.73, lantern_y, 2.65),
            (x * 0.73, lantern_y, 2.27),
            0.018,
            "iron",
            6,
        )
        cone(root, "Lantern hood", (x * 0.73, lantern_y, 2.25), 0.12, 0.19, 0.10, "iron", 8)
        cone(root, "Oiled paper", (x * 0.73, lantern_y, 2.04), 0.34, 0.145, 0.175, "flame", 8)
        cone(root, "Lantern shoe", (x * 0.73, lantern_y, 1.85), 0.07, 0.11, 0.16, "ferry_timber", 8)
    box(root, "Gate lintel", (0, gate_y, 2.60), (4.51, 0.34, 0.20), "gate_lacquer", 0.035)
    gate_canopy(root, gate_y)
    ferry_crest(root, gate_y)

    # Keep the swinging timber clear of the canopy, even at full lift.
    pivot = empty(f"{root.name}_barrier", root, (-1.84, -0.52, 1.03))
    for x in (-1.84, 1.84):
        box(root, "Barrier support", (x, -0.52, 0.54), (0.17, 0.27, 1.06), "ferry_timber", 0.024)
    box(pivot, "Lift beam", (1.62, 0, 0), (3.86, 0.15, 0.20), "oak_light", 0.036)
    box(pivot, "Counterweight", (-0.32, 0, 0), (0.31, 0.30, 0.32), "iron", 0.055)
    for x in (0.51, 1.55, 2.58):
        box(pivot, "Painted binding", (x, 0, 0), (0.31, 0.164, 0.21), "gate_lacquer", 0.02)


def tower_foundation(root):
    yard(root, 4.55, 4.40, "slate_seam", height=0.24)
    for step in range(4):
        tread = 0.16 + 0.19 * step
        box(
            root,
            "Worn granite step",
            (0, -2.40 + 0.29 * step, tread / 2),
            (1.07, 0.36, tread),
            "slate_face" if step % 2 else "rock",
            0.035,
        )


def beacon_walls(root, ruined_wall=False):
    tower_foundation(root)
    # Alternate the joints and taper each course towards the watch platform.
    for row in range(5):
        half = 1.43 - 0.057 * row
        z = 0.24 + 0.24 * row
        for side in range(4):
            angle = side * math.pi / 2
            for bay in range(4):
                if side == 0 and bay in (1, 2) and row >= 2:
                    continue
                if ruined_wall and row > (2, 3, 4, 1)[(side + bay // 2) % 4]:
                    continue
                start = -half + (2 * half) * bay / 4
                end = -half + (2 * half) * (bay + 1) / 4
                if bay:
                    start += 0.12 * (-1) ** (row + bay)
                if bay < 3:
                    end += 0.12 * (-1) ** (row + bay + 1)
                offset = (start + end) / 2
                outside = -half + 0.14
                x = math.cos(angle) * offset - math.sin(angle) * outside
                y = math.sin(angle) * offset + math.cos(angle) * outside
                tint = ("slate", "slate_face", "slate_seam", "slate_face", "rock_dark")[
                    (2 * bay + row + side) % 5
                ]
                block = box(
                    root,
                    "Battered stone",
                    (x, y, z + 0.117),
                    (end - start - 0.014, 0.31, 0.232),
                    tint,
                    0.026,
                )
                block.rotation_euler.z = angle
    if not ruined_wall:
        box(root, "Watch platform", (0, 0, 1.49), (2.53, 2.53, 0.19), "rock_dark", 0.070)
        for x in (-0.95, 0.95):
            for y in (-0.95, 0.95):
                box(root, "Parapet merlon", (x, y, 1.76), (0.49, 0.49, 0.45), "slate_face", 0.047)
                box(root, "Parapet cap", (x, y, 2.01), (0.56, 0.56, 0.11), "rock", 0.041)
        for side in (-1, 1):
            box(root, "Parapet sill", (side * 1.00, 0, 1.68), (0.27, 1.63, 0.23), "slate_seam", 0.036)
    for i in range(4):
        z = 0.73 + 0.22 * i
        box(root, "Upper stair", (0, -1.42 + 0.24 * i, z / 2), (1.04, 0.31, z), "rock_dark", 0.032)


def ruined(root):
    beacon_walls(root, ruined_wall=True)
    for x, y, size in [(-1.56, -1.35, 0.49), (0.91, 0.53, 0.39), (-0.84, 0.32, 0.41)]:
        rock(root, x, y, size)
    shaft(root, "Charred signal post", (-0.86, 0.65, 0.26), (-0.97, 0.74, 1.90), 0.126, "beam", 6)
    shaft(root, "Fallen signal spar", (-1.01, 0.73, 0.37), (0.91, -0.55, 0.57), 0.12, "ferry_timber", 6)
    bowl = cone(root, "Overturned brazier", (0.53, 0.18, 0.58), 0.45, 0.26, 0.51, "iron", 10)
    bowl.rotation_euler.y = math.radians(67)


def scaffolded(root):
    beacon_walls(root)
    for x in (-1.52, 1.52):
        for y in (-1.23, 1.23):
            shaft(root, "Scaffold upright", (x, y, 0.24), (x, y, 2.75), 0.072, "oak", 7)
        for level in (1.15, 2.19):
            box(root, "Work stage", (x, 0, level), (0.42, 2.84, 0.105), "ferry_plank", 0.02)
        shaft(root, "Diagonal brace", (x, -1.23, 0.46), (x, 1.23, 2.17), 0.055, "wood", 6)
    for x in (-0.94, -0.51):
        shaft(root, "Ladder stile", (x, -1.98, 0.22), (x, -1.09, 2.18), 0.057, "oak_light", 8)
    for i in range(7):
        y, z = -1.90 + i * 0.121, 0.39 + i * 0.267
        shaft(root, "Ladder rung", (-0.98, y, z), (-0.47, y, z), 0.040, "oak", 7)
    timber_stack(root, 1.44, -1.47, 0.24)


def restored(root):
    beacon_walls(root)
    # The open fire is the signal; keep it visible from above and from the river.
    cone(root, "Brazier plinth", (0, 0.09, 1.68), 0.22, 0.54, 0.43, "slate_face", 8)
    cone(root, "Brazier bowl", (0, 0.09, 2.04), 0.56, 0.29, 0.62, "iron", 10)
    cone(root, "Forged lip", (0, 0.09, 2.31), 0.09, 0.63, 0.65, "beam", 10)
    for i in range(6):
        angle = math.tau * i / 6
        x, y = math.cos(angle), math.sin(angle)
        shaft(
            root,
            "Brazier stave",
            (0.39 * x, 0.09 + 0.39 * y, 1.88),
            (0.57 * x, 0.09 + 0.57 * y, 2.51),
            0.039,
            "iron",
            6,
        )
    for dx, dy, height, lean in [
        (-0.20, -0.02, 0.79, 0.20),
        (0.13, 0.14, 1.16, 0.26),
        (0.24, -0.14, 0.58, 0.12),
    ]:
        tiers = [(0.0, 0.125), (0.20, 0.24), (0.48, 0.15), (0.73, 0.095)]
        verts = [
            (
                dx
                + lean * (t * t - 0.36 * math.sin(t * math.pi * 1.5))
                + radius * math.cos(i * math.tau / 7),
                0.09 + dy + 0.075 * math.sin(t * math.pi) + radius * math.sin(i * math.tau / 7),
                2.33 + t * height,
            )
            for t, radius in tiers
            for i in range(7)
        ]
        verts.append((dx + 1.36 * lean, 0.11 + dy, 2.33 + height))
        faces = [
            (j * 7 + i, j * 7 + (i + 1) % 7, (j + 1) * 7 + (i + 1) % 7, (j + 1) * 7 + i)
            for j in range(3)
            for i in range(7)
        ]
        faces.extend((21 + i, 21 + (i + 1) % 7, 28) for i in range(7))
        mesh(root, "Beacon fire", verts, faces, "fire_tip" if height > 0.7 else "fire_core")
    shaft(root, "Watch rail", (-0.84, 0.95, 1.76), (0.84, 0.95, 1.76), 0.047, "ferry_timber", 8)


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
    market_canopy(booth)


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
    """Forked pollard with overlapping bowed sprays and fine hanging shoots."""
    fork = Vector((0.12, -0.05, 1.03))
    elbow = Vector((-0.09, 0.01, 0.53))
    shaft(root, "Weathered foot", (-0.04, 0, -0.15), elbow, 0.128, "willow_bark", 8)
    shaft(root, "Split trunk", elbow, fork, 0.097, "willow_bark", 8)
    leaves, faces, tints = [], [], []

    def spray(start, angle, reach, fall, width, phase, tint):
        forward = Vector((math.cos(angle), math.sin(angle), 0))
        across = Vector((-forward.y, forward.x, 0))
        # A broad folded shoulder and two narrow leaf tips give the canopy
        # a broken hanging outline from overhead and at wagon level.
        for blade in (-1, 1):
            direction = (forward + across * (blade * 0.23)).normalized()
            blade_reach = reach * (0.88 + 0.12 * blade)
            base = len(leaves)
            for t, w in [
                (0.0, 0.07),
                (0.22, 0.78),
                (0.48, 1.0),
                (0.71, 0.74),
                (0.86, 0.41),
                (1.0, 0.018),
            ]:
                curl = 0.09 * math.sin(t * math.pi + phase) * t
                mid = start + direction * (blade_reach * (1 - (1 - t) ** 2)) + across * curl
                mid.z += 0.18 * math.sin(t * math.pi) - fall * t**1.52 * (1 + 0.10 * blade)
                half = width * w
                for edge in (-1, 0, 1):
                    point = mid + across * half * edge
                    point.z += half * (0.34 if edge == 0 else -0.14 * edge * blade)
                    leaves.append(tuple(point))
            for row in range(5):
                for col in range(2):
                    index = base + 3 * row + col
                    faces.append((index, index + 3, index + 4, index + 1))
                    tints.append(tint if col else min(tint + 1, 2))
                ridge = base + 3 * row
                faces.append((ridge, ridge + 2, ridge + 5, ridge + 3))
                tints.append(2)

    for index, (x, y, z) in enumerate(
        [
            (-0.50, 0.19, 2.01),
            (0.50, -0.18, 1.94),
            (0.05, 0.27, 2.57),
            (-0.40, -0.29, 1.70),
            (0.45, 0.38, 2.21),
            (-0.22, 0.42, 1.61),
            (0.24, -0.37, 2.28),
        ]
    ):
        crown = Vector((x, y, z))
        joint = fork.lerp(crown, 0.63) + Vector((0.18 * x, 0.18 * y, -0.25))
        shaft(root, "Willow limb", fork, joint, 0.075 - 0.004 * index, "willow_bark", 7)
        shaft(root, "Curving bough", joint, crown, 0.047, "willow_bark", 6)
        bearing = math.atan2(y, x)
        for j in range(6):
            angle = bearing + (j - 2.5) * 0.69 + 0.17 * math.sin(index * 2.4 + j)
            reach = 0.51 + 0.16 * math.cos(index * 2.1 + j * 1.3)
            drop = 0.43 + 0.25 * (1 + math.sin(index * 1.9 + j * 3.1))
            tint = 2 if z < 1.8 else (index + j) % 2
            spray(crown, angle, reach, drop, 0.12, index + j, tint)
            if j % 2 == 0:
                twig = crown + Vector(
                    (math.cos(angle) * reach * 0.78, math.sin(angle) * reach * 0.78, -0.30 * drop)
                )
                spray(twig, angle + 0.39, 0.25, drop * 0.9, 0.073, j, min(tint + 1, 2))
    canopy = mesh(root, "Weeping leaf fans", leaves, faces, "willow_tip")
    canopy.data.materials.append(MATERIALS["willow"])
    canopy.data.materials.append(MATERIALS["willow_shade"])
    for face, tint in zip(canopy.data.polygons, tints, strict=True):
        face.material_index = tint


def waystone(root):
    box(root, "Dressed foot", (0, 0, 0.08), (0.46, 0.32, 0.23), "slate", 0.051)
    shaft(root, "Waystone shaft", (0, 0, 0.09), (0.06, 0.015, 1.11), 0.14, "slate_face", 5)
    cone(root, "Cap stone", (0.06, 0.015, 1.11), 0.14, 0.19, 0.12, "rock", 5)
    box(root, "Painted strip", (0.04, -0.125, 0.77), (0.22, 0.052, 0.084), "oak_light", 0.02)


def grain_bag(root):
    # A filled hessian sack settles flat on the bed and pinches in at its tie.
    sides = 20
    sections = [
        (0.015, 0.16, 0.14),
        (0.065, 0.245, 0.21),
        (0.19, 0.257, 0.235),
        (0.30, 0.234, 0.205),
        (0.386, 0.119, 0.105),
        (0.426, 0.066, 0.059),
        (0.466, 0.084, 0.07),
    ]
    verts = []
    for layer, (z, rx, ry) in enumerate(sections):
        for i in range(sides):
            angle = i * math.tau / sides
            crease = 1 + math.sin(3 * angle + layer * 0.4) * 0.052
            verts.append(
                (
                    rx * math.cos(angle) * crease + 0.019 * layer / 6,
                    ry * math.sin(angle) * crease,
                    z + 0.010 * math.sin(2 * angle + layer),
                )
            )
    faces = [
        (
            layer * sides + i,
            layer * sides + (i + 1) % sides,
            (layer + 1) * sides + (i + 1) % sides,
            (layer + 1) * sides + i,
        )
        for layer in range(len(sections) - 1)
        for i in range(sides)
    ]
    faces.extend([tuple(reversed(range(sides))), tuple(range(len(verts) - sides, len(verts)))])
    bag = mesh(root, "Settled sacking", verts, faces, "linen")
    for face in bag.data.polygons[:-2]:
        face.use_smooth = True
    for angle in (1, 11):
        seam = [(x * 1.014, y * 1.014, z) for x, y, z in
                (verts[layer * sides + angle] for layer in range(len(sections) - 1))]
        for start, end in zip(seam, seam[1:]):
            shaft(root, "Raised sack seam", start, end, 0.007, "hemp", 6)
        for layer in range(1, 4):
            x, y, z = seam[layer]
            shaft(root, "Oversewn sack stitch", (x, y - 0.012, z - 0.019),
                  (x, y + 0.012, z + 0.004), 0.005, "thatch_shadow", 5)
    cone(root, "Sack tie", (0.02, 0, 0.421), 0.028, 0.077, 0.074, "reed_tar", 10)
    shaft(root, "Dangling tie", (0.067, 0.028, 0.425), (0.112, 0.061, 0.351), 0.009, "hemp", 5)
    seal = oval(root, "Madder warehouse seal", (0.007, -0.230, 0.235), (0.06, 0.018, 0.049), "madder")
    seal.rotation_euler.x = -0.24


def wood_bundle(root):
    logs = [(-0.14, 0.084, 0.267), (0, 0.078, 0.281), (0.14, 0.085, 0.267),
            (-0.07, 0.21, 0.248), (0.073, 0.211, 0.276)]
    for x, z, end in logs:
        shaft(root, "Rough bark", (x, -end, z), (x, end, z), 0.077, "ferry_timber", 10)
        for side in (-1, 1):
            shaft(root, "Fresh cut", (x, side * end, z), (x, side * (end + 0.004), z), 0.065, "oak_light", 10)
            shaft(root, "Heartwood", (x - 0.007, side * (end + 0.004), z + 0.003),
                  (x - 0.007, side * (end + 0.006), z + 0.003), 0.034, "oak", 10)
            shaft(root, "Split in end grain", (x - 0.049, side * (end + 0.008), z + 0.005),
                  (x + 0.009, side * (end + 0.008), z - 0.020), 0.005, "beam", 5)
    for y in (-0.146, 0.146):
        loop = [(-0.221, 0.073), (-0.199, 0.181), (-0.116, 0.269), (-0.034, 0.290),
                (0.114, 0.271), (0.199, 0.181), (0.221, 0.073)]
        for a, b in zip(loop, loop[1:]):
            shaft(root, "Twisted bundle binding", (a[0], y, a[1]), (b[0], y, b[1]), 0.014, "hemp", 7)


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
        shaped_body(hip, "Gathered breeches", [
            ((0, -0.012, -0.26), 0.061, 0.068), ((0, -0.016, -0.18), 0.081, 0.086),
            ((0, 0.008, -0.07), 0.099, 0.108), ((0, 0, 0.035), 0.079, 0.084)], "pants")
        shaped_body(knee, "Wrapped calf", [
            ((0, -0.012, -0.28), 0.060, 0.063), ((0, 0.009, -0.13), 0.071, 0.085),
            ((0, 0, 0.022), 0.064, 0.071)], "reed_tar" if guard else "thatch_shadow")
        shaped_body(foot, "Turned leather shoe", [
            ((0, -0.055, -0.032), 0.073, 0.132), ((0, -0.061, -0.005), 0.076, 0.137),
            ((0, -0.031, 0.035), 0.070, 0.098), ((0, 0, 0.073), 0.054, 0.056)], "beam")
        for height in (-0.081, -0.132):
            wrap = cone(knee, "Bias leg wrap", (0, 0.007, height), 0.026, 0.077, 0.079, "hemp", 10)
            wrap.scale.y = 1.13
            wrap.rotation_euler.y = side * 0.19
        arm = empty(f"{name}{label}Arm", chest, (0.193 * side, 0, 0.37))
        elbow = empty(f"{name}{label}Elbow", arm, (0.026 * side, -0.05, -0.17))
        hands.append(empty(f"{name}{label}Grip", elbow, (-0.026 * side, 0.05, 0.17)))
        shaped_body(arm, "Pleated upper sleeve", [
            (tuple(elbow.location), 0.064, 0.070), ((side * 0.018, -0.024, -0.09), 0.095, 0.092),
            ((0, 0, -0.012), 0.104, 0.098), ((0, 0, 0.051), 0.062, 0.061)], color)
        shaped_body(elbow, "Turned sleeve", [
            ((0.018 * side, -0.061, -0.14), 0.058, 0.055), ((0.012 * side, -0.039, -0.079), 0.081, 0.079),
            ((0, 0, 0.029), 0.066, 0.069)], color)
        shaft(elbow, "Cuff", (0.016 * side, -0.048, -0.104), (0.020 * side, -0.067, -0.154),
              0.065, "iron" if guard else "linen", 8)
        oval(elbow, "Hand", (0.022 * side, -0.079, -0.17), (0.056, 0.059, 0.067), "skin")
        if guard:
            lamellar_shoulder(arm, side)
    shaped_body(chest, "Wrapped tunic", [
        ((0, 0.008, -0.105), 0.227, 0.174), ((0, 0, 0.052), 0.167, 0.14),
        ((0, 0, 0.29), 0.216, 0.156), ((0, 0, 0.368), 0.208, 0.142),
        ((0, -0.008, 0.439), 0.091, 0.09)], color)
    for start, end in [((-0.07, -0.078, 0.433), (0.098, -0.142, 0.27)),
                       ((0.098, -0.142, 0.27), (0.124, -0.10, 0.081))]:
        shaft(chest, "Bound overlap", start, end, 0.018, "linen", 6)
    box(chest, "Waist sash", (0, -0.016, 0.05), (0.402, 0.299, 0.089), "beam", 0.014)
    box(chest, "Buckle", (0.025, -0.169, 0.05), (0.098, 0.029, 0.07), "oak_light", 0.011)
    head = empty(f"{name}Head", chest, (0, -0.016, 0.51))
    cone(chest, "Neck above collar", (0, -0.012, 0.473), 0.15, 0.065, 0.076, "skin", 10)
    shaped_body(head, "Jaw cheekbones and temples", [
        ((0, -0.038, 0.008), 0.065, 0.073), ((0, -0.031, 0.063), 0.101, 0.092),
        ((0, -0.023, 0.138), 0.128, 0.112), ((0, -0.013, 0.19), 0.134, 0.12),
        ((0, 0, 0.251), 0.119, 0.108), ((0, 0.008, 0.29), 0.069, 0.064)], "skin")
    oval(head, "Bound hair", (0, 0.047, 0.215), (0.134, 0.116, 0.098), "mule_points")
    shaft(head, "Mouth", (-0.032, -0.121, 0.075), (0.035, -0.12, 0.076), 0.006, "wood", 5)
    oval(head, "Nose", (0, -0.13, 0.13), (0.039, 0.037, 0.044), "skin")
    for side in (-1, 1):
        oval(head, "Ear", (side * 0.127, 0, 0.14), (0.037, 0.027, 0.05), "skin")
        eye = oval(head, "Dark eye", (side * 0.055, -0.129, 0.154),
                   (0.021, 0.011, 0.009), "mule_points")
        eye.rotation_euler.z = side * 0.29
        shaft(head, "Brow", (side * 0.029, -0.131, 0.179),
              (side * 0.089, -0.106, 0.18), 0.012, "mule_points", 5)
    left, right = hands
    if guard:
        guard_helmet(head, name)
        for row in range(3):
            for column in range(6):
                x = (column - 2.5) * 0.057
                y = -0.155 + 0.052 * (x / 0.16) ** 2
                plate = box(chest, "Laced brigandine plate", (x, y, 0.142 + row * 0.071),
                            (0.055, 0.029, 0.082), "iron" if row != 1 else "rock_dark", 0.012)
                plate.rotation_euler.z = x * 2.2
        for side in (-1, 1):
            cheek = box(head, "Helmet cheekpiece", (side * 0.139, -0.014, 0.159),
                        (0.04, 0.142, 0.148), "iron", 0.023)
            cheek.rotation_euler.y = side * 0.14
        swallow_shield(left)
        shaft(right, "Guard pole", (0.049, -0.13, -0.57), (0.065, -0.13, 0.68), 0.027, "wood", 7)
        cone(right, "Guard pole cap", (0.065, -0.13, 0.734), 0.18, 0.054, 0.006, "iron", 5)
        mantle = empty(f"{name}Mantle", chest, (0, 0.14, 0.38))
        lined_cloak(mantle)
        oval(chest, "Bronze cloak clasp", (0.11, -0.143, 0.367), (0.047, 0.022, 0.037), "antique_gold")
    else:
        work_clothes(chest, name)
        if tool == "modular":
            empty("HeadwearSocket", head)
            empty("BackSocket", chest, (0, 0.175, 0.20))
            for grip, label, side in [(left, "Left", -1), (right, "Right", 1)]:
                empty(label + "HandSocket", grip.parent, (0.022 * side, -0.079, -0.17))
            return
        if name == "WorkerRight":
            head_wrap(head)
        else:
            rush_hat(head)
        for side in (-1, 1):
            shaft(chest, "Woven shoulder strap", (side * 0.142, -0.077, 0.397),
                  (side * 0.116, -0.145, 0.075), 0.025, "hemp", 6)
        basket = empty("Wicker creel", chest, (0, 0.205, 0))
        cone(basket, "Basket shadow", (0, 0, 0.17), 0.33, 0.125, 0.184, "thatch_shadow", 12)
        for level in range(6):
            z = 0.025 + level * 0.059
            radius = 0.134 + level * 0.0105
            cone(basket, "Wicker wale", (0, 0, z), 0.035, radius, radius + 0.003, "thatch_dry", 12)
        for rib in range(10):
            a = math.tau * rib / 10
            shaft(basket, "Willow upright", (0.131 * math.cos(a), 0.131 * math.sin(a), 0.016),
                  (0.19 * math.cos(a), 0.19 * math.sin(a), 0.336), 0.011, "oak", 5)
        if tool == "none":
            return
        travel = empty(f"{name}CarryTool", right)
        shaft(travel, "Tool haft", (0.048, 0.055, -0.27), (0.048, -0.43, -0.50), 0.021, "oak")
        if tool == "spade":
            blade = box(travel, "Spade", (0.048, -0.467, -0.535), (0.182, 0.157, 0.04), "iron", 0.023)
            blade.rotation_euler.x = 0.45
        else:
            box(travel, "Mallet", (0.048, -0.431, -0.51), (0.23, 0.112, 0.11), "beam", 0.021)
        for name_suffix, length in [("Sickle", 0.31), ("Axe", 0.48), ("Hammer", 0.37), ("Rule", 0.40)]:
            implement = empty(f"{name}{name_suffix}", right, (0.048, -0.129, -0.339))
            if name_suffix == "Rule":
                box(implement, "Bamboo measuring rule", (0, -0.19, 0), (0.074, 0.61, 0.028), "oak_light", 0.006)
                for mark in range(7):
                    box(implement, "Inked division", (0.014, -0.43 + mark * 0.077, 0.015),
                        (0.04, 0.012, 0.005), "beam")
                continue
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
    shaped_body(root, "Shoulder barrel and croup", [
        ((0, -0.97, 1.03), 0.157, 0.188), ((0, -0.80, 1.00), 0.266, 0.326),
        ((0, -0.58, 0.98), 0.31, 0.353), ((0, -0.33, 0.963), 0.323, 0.347),
        ((0, -0.08, 0.977), 0.256, 0.269), ((0, 0.14, 0.98), 0.29, 0.305),
        ((0, 0.32, 0.962), 0.234, 0.254), ((0, 0.386, 0.963), 0.118, 0.16)],
        "mule_coat", lengthwise=True, sides=24)
    # The folded pad sits beneath the harness. Bound hems remain visible
    # down both flanks in the ordinary overhead convoy view.
    for side in (-1, 1):
        profile = [(0, 1.343), (0.18, 1.292), (0.295, 1.15), (0.322, 1.015), (0.326, 0.965)]
        verts = [(side * x, y, z) for x, z in profile for y in (-0.62, -0.18)]
        strips = [(k, k + 1, k + 3, k + 2) for k in range(0, 8, 2)]
        pad = mesh(root, "Indigo collar pad", verts, strips if side < 0 else [f[::-1] for f in strips],
                   "wool_blue", thickness=0.014)
        pad.data.materials.append(MATERIALS["reed_straw"])
        pad.data.polygons[-1].material_index = 1

    saddle_weave(root)
    head = empty("MuleHead", root, (0, -0.79, 1.13))
    shaped_body(head, "Arched neck", [
        ((0, -0.021, -0.086), 0.19, 0.25), ((0, -0.065, 0.07), 0.205, 0.243),
        ((0, -0.134, 0.219), 0.162, 0.197), ((0, -0.199, 0.363), 0.127, 0.152),
        ((0, -0.236, 0.433), 0.104, 0.098)], "mule_coat")
    shaft(head, "Dark poll and mane", (0, 0.075, 0.08), (0, -0.128, 0.46),
          0.075, "mule_points", 7)
    # Put the blaze into the facial mesh itself so it follows the brow at every angle.
    profile = [
        (-0.604, 0.222, 0.067, 0.049, 0.13), (-0.56, 0.234, 0.116, 0.076, 0.17),
        (-0.497, 0.254, 0.114, 0.087, 0.19), (-0.431, 0.287, 0.101, 0.109, 0.24),
        (-0.349, 0.329, 0.124, 0.135, 0.39), (-0.27, 0.35, 0.139, 0.15, 0.29),
        (-0.19, 0.341, 0.124, 0.131, 0.15), (-0.151, 0.319, 0.087, 0.094, 0.13)]
    vertices, faces, tints = [], [], []
    for row, (y, z, width, height, blaze) in enumerate(profile):
        angles = [0, blaze, 0.74, 1.16, 1.57, 2.10, 2.63, math.pi,
                  math.tau-2.63, math.tau-2.10, math.tau-1.57, math.tau-1.16, math.tau-0.74, math.tau-blaze]
        n = len(angles)
        for i, angle in enumerate(angles):
            vertices.append((width * math.sin(angle), y, z + height * math.cos(angle)))
            if row:
                j = (i + 1) % n
                faces.append(((row-1)*n+i, (row-1)*n+j, row*n+j, row*n+i))
                tint = 0
                if row <= 2:
                    tint = 1
                elif i in (0, n-1) and row < 7:
                    tint = 2
                elif 5 <= i <= 8:
                    tint = 3
                tints.append(tint)
    face = mesh(head, "Poll to soft muzzle", vertices, [*faces, tuple(reversed(range(n))),
                tuple(range(len(vertices)-n, len(vertices)))], "mule_coat")
    for tint in ("mule_muzzle", "bone_inlay", "mule_belly"):
        face.data.materials.append(MATERIALS[tint])
    for polygon, tint in zip(face.data.polygons, [*tints, 1, 0]):
        polygon.material_index = tint
        polygon.use_smooth = True
    for tuft in range(6):
        t = tuft / 5
        mane = cone(head, "Mane lock", (0, 0.061 - t * 0.186, 0.17 + t * 0.304),
                    0.145, 0.057 - t * 0.012, 0.01, "mule_points", 7)
        mane.rotation_euler.x = -0.36
    for side in (-1, 1):
        x = side * 0.088
        swivel = empty("MuleEarLeft" if side < 0 else "MuleEarRight", head, (x, -0.215, 0.427))
        shaped_body(swivel, "Lanceolate mule ear", [
            ((0, 0, 0), 0.033, 0.039), ((side*0.018, 0.003, 0.082), 0.054, 0.049),
            ((side*0.043, 0.014, 0.196), 0.055, 0.039),
            ((side*0.072, 0.033, 0.287), 0.028, 0.023), ((side*0.085, 0.044, 0.324), 0.004, 0.006)
        ], "mule_points")
        mesh(swivel, "Warm inner ear", [(side*0.014, -0.048, 0.082), (side*0.064, -0.015, 0.174),
             (side*0.071, 0.01, 0.267), (side*0.022, -0.026, 0.187)],
             [(0, 1, 2, 3)], "mule_muzzle", 0.009)
        oval(head, "Eye socket", (side*0.116, -0.337, 0.377), (0.018, 0.047, 0.033), "mule_belly")
        oval(head, "Dark eye", (side*0.13, -0.337, 0.378), (0.015, 0.029, 0.021), "lacquer_ink")
        oval(head, "Warm iris", (side*0.140, -0.345, 0.378), (0.006, 0.014, 0.014), "mule_muzzle")
        oval(head, "Pupil", (side*0.144, -0.350, 0.378), (0.004, 0.007, 0.009), "lacquer_ink")
        oval(head, "Eye glint", (side*0.147, -0.354, 0.386), (0.0025, 0.004, 0.003), "linen")
        oval(head, "Nostril", (side*0.082, -0.574, 0.26), (0.023, 0.026, 0.016), "mule_points")
        shaft(head, "Noseband", (0, -0.507, 0.345), (side*0.112, -0.494, 0.278), 0.015, "reed_tar", 6)
        shaft(head, "Bridle cheek", (side*0.116, -0.225, 0.416), (side*0.116, -0.484, 0.263),
              0.015, "beam", 6)
        for offset in (0.0, 0.027):
            oval(head, "Brass bridle fitting", (side * 0.119, -0.384 + offset, 0.325 + 0.6 * offset),
                 (0.009, 0.013, 0.012), "antique_gold")
        shaft(root, "Leather trace", (side * 0.33, 0, 0.713), (side * 0.266, -0.81, 0.92),
              0.027, "beam", 6)
    collar = oval(root, "Harness collar", (0, -0.802, 0.921), (0.254, 0.095, 0.275), "beam")
    collar.rotation_euler.x = -0.34
    for side in (-1, 1):
        strap = [(-0.54, 1.32, 0.09), (-0.55, 1.23, 0.245), (-0.56, 1.05, 0.32),
                 (-0.57, 0.84, 0.285), (-0.55, 0.72, 0.18)]
        for a, b in zip(strap, strap[1:]):
            shaft(root, "Harness girth", (a[2] * side, a[0], a[1]), (b[2] * side, b[0], b[1]),
                  0.025, "reed_tar", 7)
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
        bend = knee.location.y
        shaped_body(hip, "Shaped upper leg", [
            ((0, 0, 0.172), 0.106, 0.124), ((0, 0.005, 0.030), 0.114, 0.155),
            ((0, bend * 0.35, -0.111), 0.094, 0.123),
            ((0, bend * 0.76, -0.247), 0.066, 0.087),
            ((0, bend, -0.359), 0.064, 0.070),
        ], "mule_coat", sides=16)
        shaped_body(knee, "Tapered cannon and fetlock", [
            ((0, 0, 0.046), 0.067, 0.067), ((0, -0.003, -0.067), 0.054, 0.061),
            ((0, -0.008, -0.190), 0.046, 0.053), ((0, -0.026, -0.281), 0.058, 0.070),
            ((0, -0.034, -0.360), 0.047, 0.058),
        ], "mule_points")
        shaped_body(hoof, "Dark horn hoof", [
            ((0, -0.037, -0.054), 0.069, 0.095), ((0, -0.038, -0.042), 0.071, 0.096),
            ((0, -0.014, 0.019), 0.059, 0.071), ((0, -0.002, 0.036), 0.043, 0.046)], "reed_tar")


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
    add("units/draft_mule", "粮车驮骡", draft_mule,
        controls=["MuleHead", "MuleTail", "MuleTasselLeft", "MuleTasselRight"])
    for key, label, builder in REGION_MODELS:
        notes = {}
        if key in ("landmarks/reed_pontoon", "landmarks/red_arch_gate"):
            notes["control"] = {"node": "BarrierPivot", "property": "rotation_degrees:z", "closed": 0, "open": 78}
        add(key, label, builder, **notes)
    for key, label, builder in FREIGHT_MODELS:
        add(key, label, builder)
    add("kit/artisan", "通用行旅人物", lambda root: person(root, "Artisan", (0, 0, 0), tool="modular"),
        controls=["HeadwearSocket", "BackSocket", "LeftHandSocket", "RightHandSocket"])
    for key, label, builder, socket in FIELD_MODELS:
        add("kit/" + key, label, builder, **({"socket": socket} if socket else {}))
    add("terrain/bamboo_brake", "山溪竹丛", bamboo_brake)
    add("terrain/tea_garden", "等高茶垄", tea_garden)
    add("landmarks/tea_hall", "云岫焙茶楼", lambda root: tea_hall(root, tiled_roof))
    return assets


def export_kit(assets: list[Asset], destination: Path) -> None:
    for item in assets:
        target = destination / "models" / f"{item.key}.glb"
        target.parent.mkdir(parents=True, exist_ok=True)
        item.root.location = (0, 0, 0)
        bpy.context.view_layer.update()
        compact_meshes(item.root)
        if item.key in BAKED_PALETTES:
            bake_palette(item.root, "FigurePaint" if item.key.startswith("units/") or item.key == "kit/artisan" else "LandscapePalette")
        marker = item.notes.get("marker")
        control = item.notes.get("control")
        if marker or control:
            suffix = "banner_socket" if marker else "barrier"
            socket = bpy.data.objects[f"{item.root.name}_{suffix}"]
            source_name, socket.name = socket.name, marker or control["node"]
        bpy.ops.object.select_all(action="DESELECT")
        for node in (item.root, *item.root.children_recursive):
            node.select_set(True)
        bpy.context.view_layer.objects.active = item.root
        bpy.ops.export_scene.gltf(
            filepath=str(target), export_format="GLB",
            use_selection=True, export_animations=False,
        )
        if marker or control:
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

    write_catalog(assets, destination)


def write_catalog(assets: list[Asset], destination: Path) -> None:
    records = [
        dict(id=item.key, label=item.label, model=f"models/{item.key}.glb",
             source="source/frontier_kit.blend", **item.notes)
        for item in assets
    ]
    records.append({
        "id": "units/grain_cart", "label": "粮车",
        "model": "models/units/grain_cart.glb", "source": "source/grain_cart.blend",
        "controls": ["BannerSocket", "CargoSlot1", "CargoSlot2", "WheelLeft", "WheelRight", "HitchSocket"],
        "banner_scale": 0.85,
        "cargo_models": {"grain": "props/grain_bag", "wood": "props/wood_bundle"},
    })
    (destination / "catalog.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )


if __name__ == "__main__":
    main()
