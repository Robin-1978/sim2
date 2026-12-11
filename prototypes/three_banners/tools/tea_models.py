"""Contour tea gardens and a ventilated drying hall for the mountain market."""

import math
import random

from kit_geometry import MATERIALS, box, cone, empty, mesh, shaft


def tea_garden(root):
    """Five contour benches taper into the hillside at both ends."""

    def point(t, across, height):
        slope = max(0, 1 - t * t) ** 0.55
        x = t * (4.32 - 0.17 * across) + across * 0.11
        y = across - 2.7 + 1.18 * t * t + 0.43 * math.sin(t * 2.25 + across * 0.18)
        return (x, y, height * slope - 0.045)

    count = 32
    for row in range(5):
        height = 0.18 + row * 0.29
        courses = [
            (row - 0.04, height - (0.95 if row == 0 else 0.31)),
            (row, height - 0.065),
            (row + 0.065, height),
            (row + 1.0, height),
        ]
        if row == 4:
            courses.append((row + 1.9, -0.45))
        vertices, faces = [], []
        for i in range(count + 1):
            t = 2 * i / count - 1
            for across, z in courses:
                vertices.append(point(t, across, z))
        stride = len(courses)
        for i in range(count):
            for j in range(stride - 1):
                a = i * stride + j
                faces.append((a, a + stride, a + stride + 1, a + 1))
        bank = mesh(root, "Earth and shale terrace", vertices, faces, "slate_face")
        for color in ("slate", "thatch_shadow", "field_soil", "grass_dark"):
            bank.data.materials.append(MATERIALS[color])
        for k, face in enumerate(bank.data.polygons):
            j = k % (stride - 1)
            face.material_index = [int((k * 7) % 5 < 2), 2, 3, 4][j]

        # Along each crown the clipping height and tipped leaves break the edge.
        for left, right in [(-0.94, -0.55 + row * 0.045), (-0.51 + row * 0.045, 0.96)]:
            steps = round((right - left) * 31)
            verts, quads = [], []
            for i in range(steps + 1):
                t = left + i * (right - left) / steps
                end = min(1.0, (min(i, steps - i) + 0.7) / 2.0)
                wiggle = 0.044 * math.sin(i * 2.27 + row)
                for offset, rise in [
                    (-0.34, 0.04),
                    (-0.36, 0.25),
                    (-0.27, 0.44),
                    (-0.095, 0.52),
                    (0.12, 0.49),
                    (0.30, 0.37),
                    (0.34, 0.10),
                ]:
                    verts.append(point(t, row + 0.52 + offset * end, height + (rise + wiggle) * end))
                if i:
                    for j in range(6):
                        a = (i - 1) * 7 + j
                        quads.append((a, a + 7, a + 8, a + 1))
            quads += [tuple(range(7)), tuple(reversed(range(len(verts) - 7, len(verts))))]
            hedge = mesh(root, "Hand-plucked tea hedge", verts, quads, "tea_shade")
            for color in ("tea_leaf", "tea_flush"):
                hedge.data.materials.append(MATERIALS[color])
            for k, face in enumerate(hedge.data.polygons[: steps * 6]):
                face.material_index = [0, 1, 1 + (k // 6 + row) % 3 // 2, 2, 1, 0][k % 6]

        # Stone treads align across the gap in consecutive rows.
        for step in range(2):
            t = -0.53 + row * 0.045
            x, y, z = point(t, row + 0.14 + step * 0.39, height - 0.045 + step * 0.07)
            box(root, "Split shale tread", (x, y, z), (0.40, 0.28, 0.105), "slate_face", 0.032)


def bamboo_brake(root):
    rng = random.Random(288)
    leaves, faces = [], []
    for stalk in range(13):
        angle, reach = rng.uniform(0, math.tau), rng.uniform(0.08, 1.16)
        x, y = reach * math.cos(angle), reach * math.sin(angle)
        h = rng.uniform(2.05, 3.47)
        dx, dy = 0.27 * x + rng.uniform(-0.11, 0.11), 0.27 * y
        shaft(root, "Bamboo culm", (x, y, -0.13), (x + dx, y + dy, h), 0.033, "tea_leaf", 7)
        for i in range(1, 7):
            t = i / 7
            cx, cy, cz = x + dx * t, y + dy * t, h * t
            cone(root, "Bamboo node", (cx, cy, cz), 0.034, 0.040, 0.037, "reed_straw", 7)
            if i < 3:
                continue
            a = angle + i * 2.4
            reach = (1.2 - t) * 0.72 + 0.19
            end = (cx + reach * math.cos(a), cy + reach * math.sin(a), cz + 0.20)
            shaft(root, "Fine branch", (cx, cy, cz), end, 0.017, "reed_shadow", 5)
            for frond in range(9):
                b = a + (frond - 4) * 0.34
                along = 0.33 + 0.65 * (1 - abs(frond - 4) / 6)
                x0 = cx + (end[0] - cx) * along
                y0 = cy + (end[1] - cy) * along
                z0 = cz + 0.2 * along
                length = rng.uniform(0.25, 0.54)
                ux, uy = math.cos(b), math.sin(b)
                k = len(leaves)
                leaves.extend(
                    [
                        (x0, y0, z0),
                        (
                            x0 + ux * length * 0.48 - uy * 0.04,
                            y0 + uy * length * 0.48 + ux * 0.04,
                            z0 + 0.015,
                        ),
                        (x0 + ux * length * 0.46, y0 + uy * length * 0.46, z0 + 0.045),
                        (
                            x0 + ux * length * 0.52 + uy * 0.038,
                            y0 + uy * length * 0.52 - ux * 0.038,
                            z0 + 0.012,
                        ),
                        (x0 + ux * length, y0 + uy * length, z0 - 0.12),
                    ]
                )
                faces.extend(
                    [(k, k + 2, k + 1), (k + 1, k + 2, k + 4), (k, k + 3, k + 2), (k + 2, k + 3, k + 4)]
                )
    canopy = mesh(root, "Bamboo leaf sprays", leaves, faces, "tea_leaf", 0.006)
    canopy.data.materials.append(MATERIALS["tea_flush"])
    for face in canopy.data.polygons:
        face.material_index = int(face.index % 4 in (1, 2))


def tea_hall(root, roof):
    box(root, "Limewashed plinth", (0, 0, 0.24), (3.5, 4.3, 0.55), "slate_face", 0.08)
    box(root, "Tea firing room", (0, 0.32, 1.16), (2.68, 2.78, 1.52), "plaster", 0.045)
    for x in (-1.53, 1.53):
        for y in (-1.88, -0.37, 1.4):
            shaft(root, "Gallery post", (x, y, 0.48), (x, y, 2.12), 0.081, "beam", 8)
        shaft(root, "Gallery rail", (x, -1.89, 1.13), (x, 1.45, 1.13), 0.041, "wood", 8)
    roof(root, 4.04, 4.7, 2.08, 2.93, "blue_tile")
    box(root, "Vented loft", (0, 0.42, 2.95), (1.76, 2.55, 0.85), "lacquer_ink", 0.035)
    for x in (-0.92, 0.92):
        for i in range(10):
            box(root, "Loft shutter", (x, -0.72 + i * 0.25, 2.98), (0.074, 0.09, 0.60), "thatch_dry", 0.009)
    lantern = empty("Loft roof", root, (0, 0.42, 0))
    roof(lantern, 2.62, 3.16, 3.39, 4.11, "blue_tile")
    for x in (-1.88, -2.67):
        for y in (-1.54, 0, 1.4):
            shaft(root, "Rack trestle", (x, y, 0), (x, y, 0.70), 0.052, "beam", 7)
        shaft(root, "Tea rack rail", (x, -1.80, 0.68), (x, 1.69, 0.68), 0.045, "oak", 7)
    for i in range(4):
        y = -1.38 + i * 0.77
        cone(root, "Bamboo drying sieve", (-2.27, y, 0.74), 0.092, 0.37, 0.39, "thatch_dry", 20)
        cone(
            root,
            "Tea on woven sieve",
            (-2.27, y, 0.792),
            0.019,
            0.328,
            0.33,
            "tea_leaf" if i % 2 else "tea_flush",
            20,
        )
    for x in (-0.70, 0, 0.70):
        box(root, "Indigo shop curtain", (x, -1.16, 1.42), (0.64, 0.045, 0.76), "wool_blue", 0.018)
        box(root, "Woven curtain hem", (x, -1.185, 1.14), (0.62, 0.018, 0.055), "bone_inlay")
