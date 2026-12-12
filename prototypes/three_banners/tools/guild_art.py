"""Wearable relief, woven cloth and shop fittings for the river-valley kit."""

import math

from kit_geometry import MATERIALS, box, cone, empty, mesh, oval, shaft, shaped_body


def plaque(parent, name, outline, depth, color, thickness=0.008):
    """Cut a relief from an outline in the X/Z plane, facing the camera at -Y."""
    return mesh(
        parent, name, [(x, depth, z) for x, z in outline], [tuple(range(len(outline)))], color, thickness
    )


def guard_helmet(head, member):
    captain = member == "LeadGuard"
    shaped_body(
        head,
        "Hammered helmet bowl",
        [
            ((0, 0, 0.209), 0.161, 0.159),
            ((0, -0.008, 0.233), 0.182, 0.172),
            ((0, 0, 0.276), 0.159, 0.15),
            ((0, 0.014, 0.338), 0.112, 0.117),
            ((0, 0.015, 0.386), 0.049, 0.052),
        ],
        "lacquer_ink",
    )
    rim = cone(head, "Hammered brass brow", (0, -0.008, 0.234), 0.021, 0.185, 0.176, "antique_gold", 20)
    rim.scale.y = 0.95
    for side in (-1, 1):
        shaft(
            head,
            "Raised helmet seam",
            (side * 0.112, -0.095, 0.274),
            (side * 0.034, -0.024, 0.382),
            0.011,
            "antique_gold",
            6,
        )
    cone(head, "Horsehair socket", (0, 0.012, 0.387), 0.062, 0.053, 0.028, "antique_gold", 10)
    # A high, swept brush identifies the captain even when the shield is hidden.
    scale = 1.0 if captain else 0.56
    brush = empty(member + "Crest", head, (0, 0, 0.39))
    rings = []
    for y, z, width, thickness in [
        (-0.057, 0.015, 0.022, 0.038),
        (-0.013, 0.084, 0.051, 0.075),
        (0.081, 0.11, 0.061, 0.082),
        (0.19, 0.094, 0.045, 0.062),
        (0.284, 0.015, 0.024, 0.044),
        (0.314, -0.058, 0.004, 0.008),
    ]:
        rings.append(((0, y * scale, z * scale), width * scale, thickness * scale))
    shaped_body(brush, "Swept horsehair brush", rings, "chine_red" if captain else "mantel", lengthwise=True)


def swallow_shield(hand):
    cx, cz = -0.049, -0.182
    contour = [
        (0, 0.304),
        (0.136, 0.268),
        (0.217, 0.171),
        (0.211, 0.005),
        (0.145, -0.173),
        (0, -0.316),
        (-0.145, -0.173),
        (-0.211, 0.005),
        (-0.217, 0.171),
        (-0.136, 0.268),
    ]
    rings = [(0.91, -0.192), (1.0, -0.227), (0.97, -0.244), (0.86, -0.254), (0.79, -0.263)]
    vertices = [(cx + x * size, y, cz + z * size) for size, y in rings for x, z in contour]
    n = len(contour)
    faces = [tuple(range(n))]
    for row in range(len(rings) - 1):
        for i in range(n):
            j = (i + 1) % n
            faces.append((row * n + i, row * n + j, (row + 1) * n + j, (row + 1) * n + i))
    faces.append(tuple(reversed(range(len(vertices) - n, len(vertices)))))
    shield = mesh(hand, "Lacquer and brass kite shield", vertices, faces, "beam")
    for tint in ["antique_gold", "chine_red", "lacquer_ink"]:
        shield.data.materials.append(MATERIALS[tint])
    for row, tint in enumerate([0, 1, 2, 1]):
        for face in range(1 + n * row, 1 + n * (row + 1)):
            shield.data.polygons[face].material_index = tint
    shield.data.polygons[-1].material_index = 3
    bird = [
        (0, 0.071),
        (0.034, 0.047),
        (0.15, 0.102),
        (0.11, 0.027),
        (0.044, -0.021),
        (0.073, -0.12),
        (0, -0.064),
        (-0.073, -0.12),
        (-0.044, -0.021),
        (-0.11, 0.027),
        (-0.15, 0.102),
        (-0.034, 0.047),
    ]
    plaque(hand, "Gilt diving swallow", [(cx + x, cz + z) for x, z in bird], -0.269, "bone_inlay")
    oval(hand, "Copper sun", (cx, -0.269, cz + 0.159), (0.035, 0.013, 0.035), "chine_red")


def lined_cloak(mantle):
    # The shoulders wrap around the figure. The raised folds widen toward the hem.
    verts, faces = [], []
    count = 17
    for row, (rx, ry, cy, height) in enumerate(
        [
            (0.105, 0.106, -0.116, 0.079),
            (0.256, 0.147, -0.105, 0.014),
            (0.248, 0.187, -0.045, -0.28),
            (0.27, 0.201, -0.018, -0.424),
            (0.274, 0.204, -0.012, -0.456),
        ]
    ):
        for i in range(count):
            t = i / (count - 1)
            a = (t - 0.5) * 1.36 * math.pi
            fold = math.cos(t * math.pi * 8) * 0.014 * row / 4
            z = height + (0.115 * abs(2 * t - 1) ** 2 - 0.026 * math.sin(3 * math.pi * t)) * row / 4
            verts.append(((rx + fold) * math.sin(a), cy + (ry + fold) * math.cos(a), z))
            if row and i:
                b = row * count + i
                faces.append((b - count - 1, b - count, b, b - 1))
    cloak = mesh(mantle, "Scalloped riding cloak", verts, faces, "mantel", 0.014)
    cloak.data.materials.append(MATERIALS["antique_gold"])
    for face in cloak.data.polygons[-(count - 1) :]:
        face.material_index = 1


def lamellar_shoulder(arm, side):
    for level in range(3):
        z = 0.047 - level * 0.046
        center = side * (0.016 + level * 0.01)
        panel = [
            (center - side * 0.086, -0.035, z + 0.027),
            (center - side * 0.059, -0.097, z - 0.004),
            (center + side * 0.050, -0.081, z - 0.043),
            (center + side * 0.105, -0.014, z - 0.041),
            (center + side * 0.086, 0.059, z - 0.012),
            (center + side * 0.012, 0.075, z + 0.028),
        ]
        mesh(arm, "Lapped shoulder lame", panel, [tuple(range(6))],
             "lacquer_ink" if level == 1 else "iron", 0.012)
        shaft(arm, "Ochre shoulder binding", panel[1], panel[2], 0.009, "antique_gold", 6)
        oval(arm, "Shoulder rivet", (center + side * 0.007, -0.091, z - 0.026),
             (0.011, 0.006, 0.011), "antique_gold")


def work_clothes(chest, name):
    shaped_body(
        chest,
        "Dyed neckerchief",
        [
            ((0, -0.012, 0.335), 0.195, 0.156),
            ((0, -0.014, 0.423), 0.145, 0.112),
            ((0, -0.014, 0.461), 0.087, 0.079),
        ],
        "lacquer_ink",
    )
    apron = empty(name + "Apron", chest, (0, -0.158, 0.048))
    sections = [
        (-0.118, -0.147, -0.158),
        (-0.049, -0.080, -0.003),
        (0.024, 0.006, -0.046),
        (0.106, 0.140, -0.174),
    ]
    panel = [(x, 0.0, 0.015) for x, _, _ in sections]
    panel += [(x, -0.026 - 0.014 * (i % 2), length - 0.04)
              for i, (_, x, length) in enumerate(sections)]
    mesh(apron, "Folded leather work apron", panel, [(i, i + 4, i + 5, i + 1) for i in range(3)],
         "thatch_shadow", 0.013)
    for i in range(3):
        edge = [tuple(v + shift for v, shift in zip(point, (0, -0.004, 0.009)))
                for point in panel[4 + i:6 + i]]
        shaft(apron, "Work apron bound edge", *edge, 0.008, "hemp", 6)
    shaft(apron, "Leather centre seam", (0.027, -0.006, -0.019),
          (0.011, -0.031, -0.083), 0.006, "oak_light", 5)


def head_wrap(head):
    shaped_body(
        head,
        "Knotted indigo headcloth",
        [
            ((0, -0.012, 0.195), 0.14, 0.131),
            ((0, -0.009, 0.235), 0.153, 0.14),
            ((0, 0.003, 0.299), 0.133, 0.123),
            ((0, 0.021, 0.335), 0.071, 0.064),
        ],
        "wool_blue",
    )
    oval(head, "Headcloth side knot", (0.119, 0.057, 0.238), (0.058, 0.058, 0.051), "lacquer_ink")
    for x, tip in [(0.117, 0.044), (0.152, 0.089)]:
        plaque(
            head,
            "Folded cloth end",
            [(x - 0.029, 0.24), (x + 0.028, 0.231), (x + 0.031, tip + 0.014), (x - 0.017, tip)],
            0.085,
            "wool_blue",
        )


def rush_hat(head):
    # Plaited rushes follow a dipped elliptical brim with a slight lifted right edge.
    rows = [
        (0.043, 0.377),
        (0.091, 0.357),
        (0.144, 0.297),
        (0.207, 0.245),
        (0.262, 0.217),
        (0.283, 0.219),
        (0.287, 0.207),
    ]
    vertices, faces = [], []
    n = 32
    for row, (r, z) in enumerate(rows):
        for i in range(n):
            a = math.tau * i / n
            lift = (0.020 * math.cos(2 * a + 0.3) + 0.022 * math.cos(a)) * (r / 0.287) ** 2
            vertices.append((r * math.cos(a), r * 0.91 * math.sin(a), z + lift))
            if row:
                j = (i + 1) % n
                faces.append(((row - 1) * n + i, row * n + i, row * n + j, (row - 1) * n + j))
    hat = mesh(head, "Handwoven rush hat", vertices, [tuple(range(n)), *faces], "thatch_dry", 0.009)
    for tint in ["thatch", "lacquer_ink", "thatch_shadow"]:
        hat.data.materials.append(MATERIALS[tint])
    for i, face in enumerate(hat.data.polygons[1:]):
        row, spoke = divmod(i, n)
        face.material_index = 2 if row in (1, 5) else (3 if row == 4 else int(spoke % 4 == 0))


def saddle_weave(root):
    # Broad lozenges on both flanks remain visible from either road direction.
    for s in (-1, 1):
        vertices, faces, indices = [], [], []
        profile = [
            (0.046, 1.35),
            (0.19, 1.307),
            (0.284, 1.222),
            (0.326, 1.105),
            (0.338, 0.962),
            (0.342, 0.936),
            (0.344, 0.910),
        ]
        for row, (x, z) in enumerate(profile):
            for col in range(9):
                y = -0.653 + col * 0.069
                dz = 0.052 if row == 6 and col % 2 else 0
                vertices.append((s * x, y, z + dz))
                if row and col:
                    k = row * 9 + col
                    quad = (k - 10, k - 9, k, k - 1)
                    faces.append(quad if s < 0 else quad[::-1])
                    indices.append(1 if row in (1, 5) else (2 if row == 6 else 0))
        blanket = mesh(root, "Bound and scalloped saddlecloth", vertices, faces, "wool_blue", 0.012)
        for tint in ["antique_gold", "madder"]:
            blanket.data.materials.append(MATERIALS[tint])
        for face, tint in zip(blanket.data.polygons, indices):
            face.material_index = tint
        for y in (-0.491, -0.253):
            for radius, color, offset in [(1, "bone_inlay", 0), (0.53, "madder", 0.006)]:
                pts = [
                    (s * (0.343 + offset), y + dy * radius, 1.061 + dz * radius)
                    for dy, dz in [(0, 0.085), (0.097, 0), (0, -0.085), (-0.097, 0)]
                ]
                mesh(root, "Woven eye lozenge", pts, [(0, 1, 2, 3)], color, 0.006)
        for strand in range(11):
            y = -0.622 + strand * 0.052
            tip = 0.868 + 0.023 * math.sin(strand * 1.9)
            shaft(root, "Saddlecloth fringe", (s * 0.343, y, 0.914),
                  (s * 0.351, y + 0.015, tip), 0.009, "hemp", 5)
        anchor_y, anchor_z = -0.748, 1.07
        hanger = empty("MuleTasselLeft" if s < 0 else "MuleTasselRight", root,
                       (s * 0.264, anchor_y, anchor_z))
        for y, z in [(-0.784, 0.99), (-0.728, 0.89)]:
            y, z = y - anchor_y, z - anchor_z
            shaft(hanger, "Bell thong", (-s * 0.003, y, z + 0.07), (s * 0.018, y, z), 0.013, "madder", 6)
            cone(
                hanger, "Brass harness bell", (s * 0.019, y, z - 0.031), 0.068, 0.043, 0.022, "antique_gold", 12
            )
            oval(hanger, "Bell clapper", (s * 0.019, y, z - 0.066), (0.013, 0.013, 0.014), "iron")


def ferry_crest(root, y):
    # The curling twin carp flank a sun above the roof line. Both river approaches see the sign.
    fish = [
        (0.03, 0.02),
        (0.39, -0.015),
        (0.75, 0.064),
        (0.99, 0.23),
        (1.11, 0.46),
        (1.07, 0.62),
        (0.94, 0.48),
        (0.80, 0.49),
        (0.88, 0.32),
        (0.71, 0.206),
        (0.45, 0.166),
        (0.31, 0.24),
        (0.13, 0.207),
        (-0.02, 0.10),
    ]
    for s in (-1, 1):
        plaque(
            root,
            "Cast carp ridge finial",
            [(s * (0.21 + x), 3.26 + z) for x, z in fish],
            y,
            "antique_gold",
            0.104,
        )
    sun = cone(root, "Pierced sun bezel", (0, y, 3.61), 0.161, 0.335, 0.335, "antique_gold", 24)
    sun.rotation_euler.x = math.pi / 2
    for s in (-1, 1):
        disc = cone(
            root, "Cinnabar sun enamel", (0, y + s * 0.088, 3.61), 0.028, 0.261, 0.261, "chine_red", 24
        )
        disc.rotation_euler.x = math.pi / 2
        box(root, "Sun seal", (0, y + s * 0.107, 3.61), (0.128, 0.023, 0.128), "antique_gold", 0.01)


def market_canopy(booth):
    # A drooping striped counter awning exposes the produce below its scalloped valance.
    count = 9
    for i in range(count):
        x = -1.07 + i * 0.238
        tint = "madder" if i % 2 == 0 else "bone_inlay"
        sections = [(0.34, 1.57), (0, 1.48), (-0.29, 1.33), (-0.65, 1.28)]
        verts = [(u, y, z) for y, z in sections for u in (x, x + 0.238)]
        mesh(booth, "Striped canvas", verts, [(0, 2, 3, 1), (2, 4, 5, 3), (4, 6, 7, 5)], tint, 0.022)
        plaque(
            booth,
            "Scalloped shop valance",
            [
                (x, 1.281),
                (x + 0.238, 1.281),
                (x + 0.232, 1.117),
                (x + 0.174, 1.052),
                (x + 0.064, 1.052),
                (x + 0.008, 1.117),
            ],
            -0.65,
            tint,
            0.024,
        )
    box(booth, "Produce counter", (0, -0.46, 0.48), (1.82, 0.55, 0.085), "beam", 0.026)
    for x, tint in [(-0.58, "grain_head"), (0, "red_canvas"), (0.58, "reed")]:
        cone(booth, "Wicker market bowl", (x, -0.46, 0.57), 0.112, 0.132, 0.207, "thatch", 12)
        for dx, dy in [(-0.066, -0.063), (0.067, -0.045), (0.008, 0.069), (0.005, 0)]:
            oval(
                booth,
                "Fresh market produce",
                (x + dx, -0.46 + dy, 0.643 + 0.06 * (dy == 0)),
                (0.077, 0.072, 0.07),
                tint,
            )
