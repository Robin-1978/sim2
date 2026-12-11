"""Independent costume pieces, hand tools and scenery for regional occupations."""

import math
from kit_geometry import box, cone, mesh, oval, shaft, shaped_body
from guild_art import head_wrap, rush_hat


def watch_cap(root):
    shaped_body(
        root,
        "Folded watch cap",
        [
            ((0, 0, 0.203), 0.148, 0.137),
            ((0, 0, 0.25), 0.163, 0.153),
            ((0, 0.018, 0.31), 0.141, 0.129),
            ((0, 0.05, 0.346), 0.095, 0.085),
            ((0, 0.082, 0.345), 0.04, 0.045),
        ],
        "chine_red",
    )
    band = cone(root, "Bound cap band", (0, 0, 0.221), 0.04, 0.151, 0.155, "lacquer_ink", 18)
    band.scale.y = 0.93
    oval(root, "Brass knot", (0, -0.142, 0.239), (0.029, 0.018, 0.029), "antique_gold")


def dip_net(root):
    shaft(root, "Ash net handle", (0, 0.106, 0.085), (0, -0.57, -0.075), 0.021, "oak", 9)
    center_y = -0.78
    circle = [
        (0.197 * math.cos(i * math.tau / 14), center_y + 0.237 * math.sin(i * math.tau / 14), -0.084)
        for i in range(14)
    ]
    for i, point in enumerate(circle):
        shaft(root, "Steam-bent bamboo hoop", point, circle[(i + 1) % 14], 0.016, "thatch_dry", 7)

    def knot(i, t):
        a = i * math.tau / 14 + t * 0.51
        return (
            0.191 * (1 - t * 0.78) * math.cos(a),
            center_y + 0.23 * (1 - t * 0.78) * math.sin(a),
            -0.085 - 0.205 * t,
        )

    for i in range(14):
        for k in range(3):
            for j in [i, i + 1]:
                shaft(root, "Knotted flax mesh", knot(i, k / 3), knot(j, (k + 1) / 3), 0.0045, "hemp", 4)


def mallet(root):
    shaft(root, "Mallet grip", (0, 0.065, -0.006), (0, -0.248, 0.132), 0.026, "wood", 9)
    head = cone(root, "Ironwood hammer", (0, -0.264, 0.15), 0.214, 0.072, 0.083, "beam", 10)
    head.rotation_euler.y = math.pi / 2
    for x in (-0.072, 0.072):
        shaft(
            root, "Forged head band", (x - 0.009, -0.264, 0.15), (x + 0.009, -0.264, 0.15), 0.081, "iron", 10
        )


def chisel(root):
    shaft(root, "Octagonal chisel", (0, -0.005, -0.128), (0, 0.006, 0.093), 0.024, "iron", 8)
    cone(root, "Honed chisel edge", (0, -0.005, -0.149), 0.054, 0.006, 0.024, "rock_light", 4)


def hand_lantern(root):
    handle = [(-0.078, 0, -0.096), (-0.066, 0, -0.019), (0, 0, 0.035), (0.066, 0, -0.019), (0.078, 0, -0.096)]
    for start, end in zip(handle, handle[1:]):
        shaft(root, "Arched bail", start, end, 0.009, "iron", 6)
    cone(root, "Lantern lid", (0, 0, -0.112), 0.047, 0.104, 0.074, "antique_gold", 8)
    cone(root, "Oiled amber paper", (0, 0, -0.219), 0.19, 0.085, 0.094, "flame", 8)
    cone(root, "Lantern base", (0, 0, -0.322), 0.036, 0.089, 0.095, "lacquer_ink", 8)
    for i in range(8):
        a = math.tau * i / 8
        shaft(
            root,
            "Lacquered cage",
            (0.087 * math.cos(a), 0.087 * math.sin(a), -0.306),
            (0.095 * math.cos(a), 0.095 * math.sin(a), -0.133),
            0.007,
            "beam",
            5,
        )
    cone(root, "Silk tassel", (0, 0, -0.384), 0.087, 0.023, 0.012, "chine_red", 8)


def shoulder_roll(root):
    shaft(root, "Waxed travel roll", (-0.209, 0.05, 0.025), (0.209, 0.05, 0.025), 0.084, "wool_blue", 14)
    for x in (-0.125, 0.125):
        shaft(
            root, "Twice-wound binding", (x - 0.021, 0.05, 0.025), (x + 0.021, 0.05, 0.025), 0.09, "hemp", 14
        )
        shaft(root, "Leather strap", (x, 0.012, 0.065), (x, 0.015, -0.112), 0.017, "beam", 6)


def net_frame(root):
    for x in (-0.74, 0.74):
        shaft(root, "Forked drying post", (x, 0, 0), (x, 0, 1.35), 0.052, "ferry_timber", 9)
        shaft(root, "Footing brace", (x, -0.30, 0.025), (x, 0, 0.44), 0.045, "wood", 7)
    shaft(root, "Net yard", (-0.88, 0, 1.22), (0.88, 0, 1.22), 0.043, "oak", 8)

    def knot(i, j):
        u = i / 12
        return (
            (u - 0.5) * 1.36,
            0.052 * math.sin(u * math.pi * 3) + 0.014 * j,
            1.18 - 0.085 * j - 0.14 * math.sin(math.pi * u),
        )

    for j in range(7):
        for i in range(12):
            shaft(root, "Hung net twine", knot(i, j), knot(i + 1, j + 1), 0.009, "hemp", 5)
            shaft(root, "Cross knot", knot(i + 1, j), knot(i, j + 1), 0.009, "thatch_dry", 5)
    for i in (0, 3, 6, 9, 12):
        oval(root, "Cork float", knot(i, 0), (0.048, 0.043, 0.062), "burnt_siena")


def mason_block(root):
    for x in (-0.35, 0.35):
        for y in (-0.17, 0.17):
            shaft(root, "Splayed bench leg", (x * 1.14, y * 1.35, 0), (x, y, 0.53), 0.057, "beam", 7)
    box(root, "Worktop", (0, 0, 0.53), (1.03, 0.50, 0.13), "oak", 0.027)
    shaped_body(
        root,
        "Part-dressed stone",
        [
            ((0, 0, 0.598), 0.335, 0.218),
            ((0.035, 0, 0.692), 0.355, 0.198),
            ((0.053, 0.012, 0.77), 0.27, 0.173),
        ],
        "slate_face",
    )
    for i in range(6):
        x = (i - 2) * 0.133
        chip = cone(
            root,
            "Chisel spall",
            (x, 0.29 + 0.065 * math.sin(i * 2.5), 0.022),
            0.043,
            0.067,
            0.022,
            "slate",
            5,
        )
        chip.rotation_euler.z = i


def lamp_arch(root):
    for x in (-0.51, 0.51):
        box(root, "Shrine stone foot", (x, 0, 0.08), (0.26, 0.28, 0.16), "slate_face", 0.043)
        shaft(root, "Lacquer loom", (x, 0, 0.13), (x, 0, 1.62), 0.047, "gate_lacquer", 8)
    shaft(root, "Brass rail", (-0.67, 0, 1.59), (0.67, 0, 1.59), 0.044, "antique_gold", 8)
    for x in (-0.30, 0, 0.30):
        end = 1.38 if x else 1.22
        shaft(root, "Lantern thread", (x, 0, 1.58), (x, 0, end), 0.009, "beam", 5)
        cone(root, "Lamp crown", (x, 0, end), 0.048, 0.12, 0.073, "lacquer_ink", 8)
        shaped_body(
            root,
            "Festival lamp",
            [
                ((x, 0, end - 0.29), 0.081, 0.076),
                ((x, 0, end - 0.16), 0.133, 0.123),
                ((x, 0, end - 0.025), 0.094, 0.08),
            ],
            "red_canvas" if x else "flame",
        )
        cone(root, "Brass lamp shoe", (x, 0, end - 0.293), 0.028, 0.076, 0.084, "antique_gold", 8)
        shaft(root, "Hanging tassel", (x, 0, end - 0.311), (x, 0, end - 0.414), 0.018, "chine_red", 7)


FIELD_MODELS = [
    ("rush_hat", "编竹雨笠", rush_hat, "HeadwearSocket"),
    ("head_wrap", "靛布包头", head_wrap, "HeadwearSocket"),
    ("watch_cap", "朱砂巡夜帽", watch_cap, "HeadwearSocket"),
    ("dip_net", "竹圈抄网", dip_net, "RightHandSocket"),
    ("stone_mallet", "铁箍木槌", mallet, "RightHandSocket"),
    ("stone_chisel", "八棱石錾", chisel, "LeftHandSocket"),
    ("hand_lantern", "提梁风灯", hand_lantern, "RightHandSocket"),
    ("shoulder_roll", "束带行囊", shoulder_roll, "BackSocket"),
    ("net_frame", "渔网晾架", net_frame, None),
    ("mason_block", "石匠工作台", mason_block, None),
    ("lamp_arch", "灯市挂架", lamp_arch, None),
]
