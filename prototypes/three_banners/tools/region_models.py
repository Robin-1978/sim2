"""Painted terrain and working architecture for the reed estuary and red pass."""

import math

from mathutils import Vector

from kit_geometry import MATERIALS, box, cone, empty, mesh, shaft


def hinged_bar(root, x, y, height, material):
    pivot = empty(f"{root.name}_barrier", root, (x, y, height))
    length = abs(x) * 2
    box(pivot, "Boom", (length * 0.45, 0, 0), (length * 1.10, 0.14, 0.16), material, 0.024)
    for t in (0.18, 0.47, 0.76):
        box(pivot, "Binding", (length * t, 0, 0), (0.16, 0.155, 0.175), "hemp", 0.014)
    box(pivot, "Counterbalance", (-0.23, 0, 0), (0.29, 0.24, 0.25), "iron", 0.032)
    for side in (-1, 1):
        box(root, "Gate socket", (side * abs(x), y, height / 2), (0.21, 0.25, height), material, 0.025)


def reed_pontoon(root):
    # Hulls run transverse to the deck. Their pointed bows remain visible at
    # the side of the crossing when the planks are covered by an actual cart.
    for y in (-1.48, 1.48):
        hull, faces = [], []
        stations = [
            (-2.69, 0.05, 0.02),
            (-2.13, 0.38, -0.24),
            (-1.58, 0.51, -0.33),
            (1.44, 0.51, -0.33),
            (2.14, 0.36, -0.18),
            (2.67, 0.045, 0.14),
        ]
        for x, half, z in stations:
            hull.extend(
                [
                    (x, y - half, z),
                    (x, y - half * 0.64, z - 0.39),
                    (x, y, z - 0.48),
                    (x, y + half * 0.64, z - 0.39),
                    (x, y + half, z),
                ]
            )
        for i in range(len(stations) - 1):
            for j in range(4):
                a = i * 5 + j
                faces.append((a, a + 1, a + 6, a + 5))
            for edge in (0, 4):
                shaft(root, "Gunwale", hull[5 * i + edge], hull[5 * (i + 1) + edge], 0.055, "oak_light", 7)
        hull_mesh = mesh(root, "Tarred punt", hull, faces, "reed_tar", 0.038)
        hull_mesh.data.materials.append(MATERIALS["ferry_timber"])
        for face in hull_mesh.data.polygons:
            face.material_index = int(face.index % 4 in (0, 3))
        for x in (-1.48, 0, 1.48):
            box(root, "Hull seat", (x, y, -0.22), (0.20, 0.82, 0.095), "wood", 0.018)
    for x in (-1.55, 1.55):
        box(root, "Bridge stringer", (x, 0, -0.15), (0.22, 5.99, 0.24), "ferry_timber", 0.025)
    for i in range(19):
        box(
            root,
            "Ferry planking",
            (0, -2.84 + i * 0.316, -0.018),
            (3.65, 0.301, 0.12),
            "ferry_board" if i % 4 else "ferry_plank",
            0.012,
        )
    for side in (-1, 1):
        x = side * 1.88
        for y in (-2.70, -1.05, 0.72, 2.70):
            shaft(
                root, "Bamboo stanchion", (x, y, -0.23), (x + 0.028 * side, y, 0.64), 0.075, "reed_straw", 7
            )
            cone(root, "Dark rope collar", (x, y, 0.51), 0.105, 0.081, 0.081, "reed_tar", 7)
        for a, b in [(-2.70, -1.05), (-1.05, 0.72), (0.72, 2.70)]:
            mid = (a + b) / 2
            shaft(root, "Hemp handrope", (x, a, 0.53), (x, mid, 0.40), 0.034, "hemp", 7)
            shaft(root, "Hemp handrope", (x, mid, 0.40), (x, b, 0.53), 0.034, "hemp", 7)
    # Dyer's blue wind streamer and an ochre daymark identify the chain ferry.
    shaft(root, "Tide pole", (-1.98, 1.46, -0.43), (-2.17, 1.50, 2.95), 0.086, "reed_straw", 8)
    shaft(root, "Streamer yard", (-2.17, 1.50, 2.87), (-2.12, 0.31, 2.78), 0.044, "ferry_timber", 7)
    verts = [
        (-2.17, 1.49, 2.82),
        (-2.14, 0.91, 2.81),
        (-2.12, 0.32, 2.75),
        (-2.03, 0.24, 2.15),
        (-2.04, 0.90, 2.35),
        (-2.08, 1.46, 2.40),
    ]
    mesh(root, "Oilcloth signal", verts, [(0, 5, 4, 1), (1, 4, 3, 2)], "wool_blue", 0.025)
    cone(root, "Ochre daymark", (-2.16, 1.50, 2.09), 0.22, 0.137, 0.124, "saffron", 9)
    for x in (-2.01, 2.01):
        shaft(root, "Mooring post", (x, -2.64, -0.76), (x, -2.64, 0.74), 0.11, "reed_tar", 8)
        shaft(root, "Punt mooring", (x, -2.64, 0.44), (x * 1.19, -1.50, -0.09), 0.040, "hemp", 6)
    hinged_bar(root, -1.73, -0.48, 0.92, "ferry_timber")


def thatched_hip(root, x, y, width, depth, eave, height):
    """Overlapping thatch skirts, with a low hipped end and bound ridge."""
    half_x, half_y = width / 2, depth / 2
    for course in range(3):
        t0, t1 = course / 3, (course + 1) / 3
        levels = []
        for t, overhang, lift in [(t0, 0.05, 0.0), (min(t0 + 0.06, t1), 0.045, 0.08), (t1, 0, 0.05)]:
            dx = half_x - t * half_y * 0.64 + overhang
            dy = half_y * (1 - t) + 0.11
            z = eave + height * t + lift
            levels.extend(
                [(x - dx, y - dy, z), (x + dx, y - dy, z), (x + dx, y + dy, z), (x - dx, y + dy, z)]
            )
        # Separate tied bundles make the drip edge uneven. Each cut end,
        # shoulder and crest belongs to the same bundle on both slopes.
        verts, faces, shades = [], [], []
        for side in range(4):
            count = 22 if side % 2 == 0 else 12
            for bundle in range(count):
                skew = math.sin(bundle * 4.27 + side + course * 1.71)
                start = len(verts)
                for level in range(3):
                    left = Vector(levels[level * 4 + side])
                    right = Vector(levels[level * 4 + (side + 1) % 4])
                    for u in (0.0, 0.46, 1.0):
                        v = left.lerp(right, (bundle + u) / count)
                        v.z += (0.025 if u == 0.46 else 0.0) - (0.043 + 0.032 * skew if level == 0 else 0)
                        verts.append(tuple(v))
                for row in (0, 1):
                    for col in (0, 1):
                        j = start + row * 3 + col
                        faces.append((j, j + 1, j + 4, j + 3))
                        shades.append(0 if row == 0 else (1, 2, 1, 3, 2, 1)[(bundle + side + course) % 6])
        roof = mesh(root, "Bound reed courses", verts, faces, "thatch_shadow")
        for color in ("thatch", "thatch_tip", "thatch_dry"):
            roof.data.materials.append(MATERIALS[color])
        for face, shade in zip(roof.data.polygons, shades, strict=True):
            face.material_index = shade
    shaft(
        root,
        "Bound reed crest",
        (x - half_x + half_y * 0.60, y, eave + height + 0.06),
        (x + half_x - half_y * 0.60, y, eave + height + 0.06),
        0.12,
        "reed_straw",
        9,
    )
    for i in range(7):
        xx = x + (i / 6 - 0.5) * (width - depth * 0.70)
        for side in (-1, 1):
            shaft(
                root,
                "Roof lashing",
                (xx, y, eave + height + 0.18),
                (xx, y + side * (half_y + 0.11), eave + 0.095),
                0.027,
                "thatch_shadow",
                6,
            )


def reed_granary(root):
    for x in (-2.23, -0.77, 0.78, 2.23):
        for y in (-1.26, 1.03):
            shaft(root, "Flood pile", (x, y, -0.45), (x, y, 0.90), 0.13, "reed_tar", 8)
        shaft(root, "Cross bearer", (x, -1.51, 0.72), (x, 1.26, 0.72), 0.12, "ferry_timber", 7)
    for i in range(16):
        box(root, "Raised wharf", (-2.27 + i * 0.301, -0.11, 0.86), (0.29, 2.78, 0.14), "ferry_plank", 0.015)
    box(root, "Limewashed store", (-0.44, 0.18, 1.58), (3.42, 1.80, 1.32), "delta_lime", 0.045)
    for x in (-2.12, -1.08, 0.03, 1.24):
        box(root, "Dark wall stile", (x, -0.75, 1.60), (0.13, 0.12, 1.40), "reed_tar", 0.014)
    box(root, "Store threshold", (-0.39, -0.82, 1.00), (1.05, 0.32, 0.14), "oak", 0.020)
    box(root, "Open loading hatch", (-0.39, -0.75, 1.56), (0.80, 0.08, 1.05), "reed_tar", 0.035)
    for side in (-1, 1):
        door = box(
            root,
            "Woven shutter",
            (-0.39 + side * 0.56, -0.91, 1.61),
            (0.34, 0.075, 0.91),
            "thatch_tip",
            0.025,
        )
        door.rotation_euler.z = side * 0.45
    thatched_hip(root, -0.46, 0.18, 4.38, 2.64, 2.23, 0.98)
    for y in (0.00, 0.89):
        cone(root, "Plaited rice bin", (1.76, y, 1.35), 0.84, 0.37, 0.42, "thatch_tip", 13)
        for z in (1.08, 1.33, 1.64):
            cone(root, "Bamboo basket hoop", (1.76, y, z), 0.046, 0.413, 0.416, "reed_tar", 13)
        cone(root, "Basket lid", (1.76, y, 1.84), 0.28, 0.48, 0.10, "thatch", 13)
    for x in (-1.06, -0.52):
        shaft(root, "Wharf ladder rail", (x, -1.83, -0.06), (x, -1.37, 1.02), 0.050, "oak_light", 7)
    for i in range(5):
        y, z = -1.78 + 0.089 * i, 0.08 + 0.20 * i
        shaft(root, "Ladder rung", (-1.09, y, z), (-0.49, y, z), 0.044, "oak", 7)
    shaft(root, "Bollard", (1.52, -1.32, 0.88), (1.52, -1.32, 1.34), 0.125, "reed_tar", 9)


def reed_bed(root):
    verts, faces, tints = [], [], []
    for i in range(16):
        phase = i * 2.39996
        radius = 0.19 + 0.78 * ((i + 0.5) / 16) ** 0.5
        x, y = math.cos(phase) * radius * 1.15, math.sin(phase) * radius * 0.77
        height = 0.56 + 0.38 * (0.5 + 0.5 * math.sin(i * 5.31)) + 0.18 * (1 - radius)
        for leaf in range(3):
            angle = phase + leaf * 1.65
            d = Vector((math.cos(angle), math.sin(angle), 0))
            side = Vector((-d.y, d.x, 0))
            base = len(verts)
            for t, w in [(0, 0.035), (0.43, 0.051), (0.76, 0.032), (1, 0.001)]:
                center = (
                    Vector((x, y, -0.14 + height * t))
                    + d * (0.29 * t * t)
                    + Vector((t * t * 0.19, 0, -0.14 * t**3))
                )
                for k in (-1, 0, 1):
                    verts.append(tuple(center + side * w * k + d * (0.022 if k == 0 else 0)))
            for step in range(3):
                for k in (0, 1):
                    j = base + step * 3 + k
                    faces.append((j, j + 3, j + 4, j + 1))
                    tints.append(0 if (leaf + step + i) % 4 else 1)
        if i % 3 == 0:
            tip = (x + 0.19, y, -0.03 + height * 1.25)
            shaft(root, "Seed spike stem", (x, y, -0.16), tip, 0.018, "reed_straw", 6)
            cone(root, "Cattail head", tip, 0.18, 0.043, 0.034, "ferry_timber", 7)
    leaf_mesh = mesh(root, "Bladed marsh grass", verts, faces, "reed", 0.006)
    leaf_mesh.data.materials.append(MATERIALS["reed_shadow"])
    for poly, tint in zip(leaf_mesh.data.polygons, tints, strict=True):
        poly.material_index = tint


def rammed_walls(root, name, x, y, width, depth, z, height, color):
    vertices = [
        (x + dx * width * t * 0.5, y + dy * depth * t * 0.5, z + level * height)
        for level, t in ((0, 1.0), (1, 0.93))
        for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1))
    ]
    faces = [(0, 3, 2, 1), (4, 5, 6, 7)] + [(i, (i + 1) % 4, 4 + (i + 1) % 4, 4 + i) for i in range(4)]
    mesh(root, name, vertices, faces, color)


def arch_paving(root):
    box(root, "Mortar bed", (0, 0, -0.10), (3.83, 6.0, 0.17), "canyon_shadow", 0.018)
    joints = [(-0.82, 0.53), (-1.32, -0.08, 1.16), (-0.45, 0.89)]
    colors = ("clay_worn", "burnt_siena", "clay_tile", "burnt_siena", "clay_worn")
    for course in range(10):
        limits = (-1.915, *joints[course % len(joints)], 1.915)
        y = -2.70 + course * 0.60
        for i, (left, right) in enumerate(zip(limits, limits[1:])):
            color = colors[(course * 3 + i * 2) % len(colors)]
            box(
                root,
                "Sandstone paver",
                ((left + right) / 2, y, -0.043),
                (right - left - 0.020, 0.578, 0.16),
                color,
                0.016,
            )


def red_arch_gate(root):
    # A complete masonry barrel vault: the warm inner arch can also be seen
    # looking up the gorge. Both abutments meet the original deck datum.
    parts = 13
    for i in range(parts):
        vertices = []
        for x in (-1.94, 1.94):
            for angle, r_y, r_z in [
                (i * math.pi / parts, 2.63, 1.46),
                ((i + 1) * math.pi / parts, 2.63, 1.46),
                ((i + 1) * math.pi / parts, 2.98, 1.80),
                (i * math.pi / parts, 2.98, 1.80),
            ]:
                vertices.append((x, math.cos(angle) * r_y, -1.92 + math.sin(angle) * r_z))
        color = ("red_earth", "burnt_siena", "red_earth", "sunwashed_clay")[i % 4]
        if i == parts // 2:
            color = "chalk"
        mesh(
            root,
            "Wedge of the vault",
            vertices,
            [(0, 1, 2, 3), (7, 6, 5, 4), (4, 5, 1, 0), (5, 6, 2, 1), (6, 7, 3, 2), (7, 4, 0, 3)],
            color,
        )
        for flank in (-1, 1):
            x = 1.90 * flank
            top = [(x, vertices[k][1], -0.10) for k in (3, 2)]
            bottom = [(x, vertices[k][1], vertices[k][2]) for k in (3, 2)]
            face = (0, 1, 3, 2) if flank == -1 else (2, 3, 1, 0)
            mesh(root, "Spandrel", bottom + top, [face], "red_earth")
    for y in (-2.77, 2.77):
        box(root, "Bank footing", (0, y, -1.28), (4.00, 0.53, 2.52), "red_earth", 0.08)
    arch_paving(root)
    for i in range(10):
        y = -2.70 + i * 0.60
        for side in (-1, 1):
            x = side * 1.87
            height = 0.32 if i not in (0, 3, 6, 9) else 0.60
            box(
                root,
                "Carved parapet",
                (x, y, height * 0.5),
                (0.26, 0.56, height),
                "red_earth" if i % 3 else "sunwashed_clay",
                0.034,
            )
            box(root, "Parapet lip", (x, y, height + 0.04), (0.32, 0.59, 0.085), "sunwashed_clay", 0.023)
    # The tall rock-cut shrine is built against the right bank, leaving the
    # roadway and the rotating gate a full cart width.
    x, y = 2.09, 1.33
    rammed_walls(root, "Gate pylon", x, y, 0.94, 1.24, -0.07, 2.54, "red_earth")
    box(root, "Sandstone belt", (x, y, 1.99), (0.97, 1.23, 0.13), "sunwashed_clay", 0.028)
    box(root, "Weather cornice", (x, y, 2.48), (1.03, 1.33, 0.17), "chalk", 0.036)
    for dx in (-0.27, 0.27):
        box(root, "Notched crown", (x + dx, y, 2.72), (0.27, 1.12, 0.40), "burnt_siena", 0.033)
    box(root, "Pier recess", (x, y - 0.602, 1.41), (0.31, 0.04, 0.65), "canyon_shadow", 0.012)
    box(root, "Carved threshold", (x, y - 0.63, 1.11), (0.44, 0.14, 0.09), "chalk", 0.022)
    shaft(root, "Signal stick", (x, y, 2.45), (x + 0.03, y, 3.32), 0.037, "ferry_timber", 7)
    mesh(
        root,
        "Courier pennon",
        [
            (x + 0.03, y, 3.23),
            (x + 0.43, y + 0.11, 3.12),
            (x + 0.72, y + 0.06, 3.15),
            (x + 0.44, y + 0.12, 2.94),
            (x + 0.04, y, 3.02),
        ],
        [(0, 4, 3, 1), (1, 3, 2)],
        "wool_blue",
        0.015,
    )
    hinged_bar(root, -1.72, -0.65, 1.04, "ferry_timber")


def red_posthouse(root):
    box(root, "Drained terrace", (0, 0, 0.04), (5.29, 3.85, 0.23), "canyon_shadow", 0.10)
    for x, w, h in [(-1.70, 1.79, 2.51), (1.56, 2.17, 1.60)]:
        rammed_walls(root, "Adobe rooms", x, 0.23, w, 2.68, 0.15, h, "red_earth")
        for i in range(4):
            xx = x + (i / 3 - 0.5) * (w - 0.35)
            shaft(root, "Roof joist", (xx, -1.21, 0.12 + h), (xx, 1.69, 0.12 + h), 0.085, "ferry_timber", 7)
        box(root, "Drip edge", (x, 0.23, 0.22 + h), (w + 0.11, 2.77, 0.14), "sunwashed_clay", 0.03)
        box(root, "Flat roof", (x, 0.23, 0.33 + h), (w - 0.12, 2.62, 0.11), "reed_straw", 0.02)
        for y in (-0.99, 1.45):
            box(root, "Low parapet", (x, y, 0.46 + h), (w - 0.04, 0.17, 0.27), "burnt_siena", 0.016)
        for n in (-1, 1):
            xx = x + n * 0.42
            box(root, "Recessed vent", (xx, -1.098, h * 0.70), (0.24, 0.061, 0.35), "canyon_shadow", 0.014)
            box(root, "Vent sill", (xx, -1.146, h * 0.70 - 0.17), (0.33, 0.16, 0.08), "chalk", 0.016)
    box(root, "Gateway transom", (-0.15, -0.75, 1.61), (1.37, 0.43, 0.25), "sunwashed_clay", 0.042)
    box(root, "Courtyard back wall", (-0.13, 1.46, 0.98), (1.60, 0.29, 1.70), "red_earth", 0.03)
    for x in (-2.23, -0.94):
        for y in (-0.71, 0.99):
            box(root, "Lookout merlon", (x, y, 2.97), (0.34, 0.35, 0.56), "red_earth", 0.034)
    for x in (-1.95, -1.58):
        shaft(root, "Roof ladder", (x, -1.82, 0.12), (x, -1.22, 2.96), 0.052, "oak", 7)
    for i in range(10):
        y, z = -1.79 + i * 0.06, 0.32 + i * 0.27
        shaft(root, "Ladder rung", (-1.99, y, z), (-1.54, y, z), 0.035, "ferry_board", 7)
    for x in (0.69, 2.41):
        shaft(root, "Awning picket", (x, -1.84, 0.13), (x, -1.84, 1.47), 0.048, "ferry_timber", 7)
    for i in range(6):
        left, right = 0.54 + i * 0.34, 0.54 + (i + 1) * 0.34
        verts = [
            (left, -1.03, 1.83),
            (right, -1.03, 1.83),
            (right, -1.46, 1.53),
            (left, -1.46, 1.53),
            (right, -1.90, 1.44),
            (left, -1.90, 1.44),
        ]
        mesh(
            root, "Wool shade", verts, [(0, 3, 2, 1), (3, 5, 4, 2)], "hemp" if i == 1 else "wool_blue", 0.025
        )
    for x, y, s in [(1.06, -1.55, 0.29), (1.61, -1.53, 0.22), (2.08, -1.66, 0.24)]:
        cone(root, "Water jar belly", (x, y, 0.20 + s * 0.60), s * 1.2, s * 0.61, s, "burnt_siena", 10)
        cone(root, "Jar shoulder", (x, y, 0.20 + s * 1.50), s * 0.60, s, s * 0.49, "sunwashed_clay", 10)
        cone(root, "Dark mouth", (x, y, 0.20 + s * 1.83), s * 0.12, s * 0.42, s * 0.46, "canyon_shadow", 10)


def red_buttes(root):
    # Sedimentary ledges share an erosion direction, with real gaps between
    # the two pillars, undercuts below the caps and a bank of fallen scree.
    materials = ("canyon_shadow", "red_earth", "burnt_siena", "sunwashed_clay", "chalk")
    # Fractures give each outcrop a deep cut and a long slab face. Vary
    # both the aspect and the leaning direction as the sediment breaks.
    outline = [
        (1.03, 0.22),
        (0.75, 0.76),
        (0.15, 1.0),
        (-0.51, 0.94),
        (-1.0, 0.51),
        (-0.84, -0.09),
        (-0.98, -0.53),
        (-0.49, -0.97),
        (-0.12, -0.86),
        (0.04, -0.34),
        (0.28, -0.65),
        (0.72, -0.59),
        (1.13, -0.38),
    ]
    for n, (x, y, size, height, aspect, lean) in enumerate(
        [
            (-1.12, 0.12, 1.02, 2.18, 0.67, -0.26),
            (0.68, 0.48, 0.96, 1.34, 0.48, 0.45),
            (-0.08, -0.56, 0.72, 0.44, 0.46, -0.16),
            (1.52, -0.26, 0.37, 0.48, 0.74, -0.26),
            (-1.56, -0.64, 0.46, 0.29, 0.49, 0.13),
        ]
    ):
        verts = []
        faces = []
        tints = []
        sides = len(outline)
        rings = [
            (-0.1, 1.01),
            (0.14, 1.00),
            (0.27, 0.88),
            (0.32, 0.90),
            (0.48, 0.81),
            (0.53, 0.85),
            (0.69, 0.70),
            (0.78, 0.67),
            (0.81, 0.80),
            (0.96, 0.77),
            (1.0, 0.67),
        ]
        for level, width in rings:
            for j, (ox, oy) in enumerate(outline):
                taper = max(0.30, width - level * (0.24 + 0.17 * math.sin(n * 2 + j * 0.76)))
                shelf = level * (ox * 0.14 + oy * 0.085 + 0.07 * math.sin(j * 2.21 + n))
                verts.append(
                    (
                        x + ox * size * taper * 1.21 + lean * level,
                        y + oy * size * taper * aspect + 0.17 * level * math.cos(n),
                        (level + shelf) * height + 0.055 * size * (ox + oy),
                    )
                )
        for row, tint in enumerate((0, 1, 2, 2, 1, 1, 2, 0, 2, 1)):
            for j in range(sides):
                a = row * sides + j
                b = row * sides + (j + 1) % sides
                faces.append((a, b, b + sides, a + sides))
                tints.append(max(0, tint - 1) if (n + j * 2) % 7 == 0 else tint)
        faces.append(tuple(range(len(verts) - sides, len(verts))))
        tints.append(2)
        cliff = mesh(root, "Wind-cut strata", verts, faces, materials[0])
        for color in materials[1:]:
            cliff.data.materials.append(MATERIALS[color])
        for poly, tint in zip(cliff.data.polygons, tints, strict=True):
            poly.material_index = tint


REGION_MODELS = (
    ("landmarks/reed_pontoon", "芦湾系缆舟桥", reed_pontoon),
    ("landmarks/reed_granary", "芦湾架空粮栈", reed_granary),
    ("terrain/reed_bed", "浅滩水芦", reed_bed),
    ("landmarks/red_arch_gate", "赤峡砂岩拱闸", red_arch_gate),
    ("landmarks/red_posthouse", "赤峡驿站", red_posthouse),
    ("terrain/red_buttes", "层蚀丹崖", red_buttes),
)
