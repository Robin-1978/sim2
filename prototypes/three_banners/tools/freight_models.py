"""Removable freight fittings and the ferryman's day-and-night signals."""

from kit_geometry import box, cone, empty, mesh, shaft


def paper_lamp(parent, x, y, z, radius):
    for height, depth, base, top, material in [
        (0.27, 0.14, 0.78, 1.08, "iron"), (0, 0.44, 0.78, 0.92, "flame"),
        (-0.25, 0.09, 0.76, 0.83, "iron"), (-0.34, 0.14, 0.20, 0.25, "vermilion"),
    ]:
        cone(parent, "Folded paper lantern", (x, y, z + height), depth,
             radius * base, radius * top, material, 8)


def caravan_tilt(root):
    # Half-length bowed hood keeps the front end and loading slots visible.
    for y in (0.32, 0.94):
        for side in (-1, 1):
            shaft(root, "Ash bow", (side * 0.52, y, 0.68), (side * 0.61, y, 1.38), 0.043, "oak")
            shaft(root, "Ash bow", (side * 0.61, y, 1.38), (0, y, 1.65), 0.038, "oak")
    for i, textile in enumerate(("vermilion", "linen", "vermilion", "vermilion", "linen", "vermilion")):
        ys = (0.26 + i * 0.126, 0.26 + (i + 1) * 0.126)
        verts = [(x, y, z) for y in ys for x, z in
                 [(-0.67, 1.23), (-0.61, 1.43), (0, 1.69), (0.61, 1.43), (0.67, 1.23)]]
        mesh(root, "Striped felt hood", verts, [(k, k+1, k+6, k+5) for k in range(4)], textile, 0.023)


def quarry_yoke(root):
    for side in (-1, 1):
        x = 0.56 * side
        shaft(root, "Lifting shear", (x, 0.80, 0.70), (0.10 * side, 0.67, 1.91), 0.077, "indigo", 6)
        shaft(root, "Raking stay", (x, -0.55, 0.77), (x, 0.68, 1.33), 0.055, "oak_light", 6)
        box(root, "Painted board", (x, 0, 0.92), (0.10, 1.36, 0.22), "indigo", 0.018)
        for y in (-0.34, -0.02, 0.30):
            shaft(root, "Chalk tally", (x * 1.10, y, 0.83), (x * 1.10, y+0.13, 1.02), 0.025, "linen", 5)
    shaft(root, "Hoist pin", (-0.23, 0.68, 1.84), (0.23, 0.68, 1.84), 0.087, "iron")
    shaft(root, "Hoist line", (0, 0.66, 1.86), (0, 0.66, 1.31), 0.034, "hemp")
    cone(root, "Pulley block", (0, 0.66, 1.33), 0.18, 0.12, 0.12, "oak_light", 8)


def lantern_yard(root):
    for side in (-1, 1):
        x = side * 0.50
        shaft(root, "Painted stanchion", (x, 0.72, 0.70), (x, 0.72, 1.81), 0.050, "mantel")
        shaft(root, "Swept bracket", (x, 0.72, 1.48), (side * 0.89, 0.72, 1.80), 0.044, "saffron")
        paper_lamp(root, side * 0.82, 0.72, 1.40, 0.19)
    box(root, "Lamp yard", (0, 0.72, 1.79), (1.87, 0.12, 0.12), "gate_lacquer", 0.024)


def ferry_daymark(root):
    box(root, "Stone footing", (0, 0, 0.18), (0.73, 0.64, 0.41), "chalk", 0.072)
    shaft(root, "Tarred mast", (0, 0, 0.23), (0, 0, 3.15), 0.115, "ferry_timber", 8)
    shaft(root, "Lamp arm", (-0.15, 0, 2.10), (0.68, 0, 2.21), 0.071, "oak")
    paper_lamp(root, 0.53, 0, 1.81, 0.245)
    # Each shape remains distinct against the terrain when its hue is lost.
    go = empty("FairwayOpen", root)
    mesh(go, "Forked sail", [(0,0,3.12),(1.12,0,3.12),(0.68,0,2.79),(1.09,0,2.47),(0,0,2.47)],
         [(0,1,2),(0,2,4),(2,3,4)], "linen", 0.028)
    wait = empty("WaitTurn", root)
    for h in (2.55, 2.93):
        box(wait, "Ochre tally", (0,0,h), (1.36,0.15,0.20), "saffron", 0.03)
    stop = empty("GateClosed", root)
    for sign in (-1, 1):
        shaft(stop, "Crossbuck", (-0.60,0.02*sign,2.76-0.54*sign),
              (0.60,0.02*sign,2.76+0.54*sign), 0.14, "vermilion", 4)


def survey_camp(root):
    for y in (-0.75, 0.80):
        for side in (-1, 1):
            shaft(root, "Splayed trestle", (side * 0.68, y, 0), (-side * 0.16, y, 1.03), 0.089, "oak", 7)
        shaft(root, "Cross brace", (-0.53, y, 0.35), (0.53, y, 0.35), 0.06, "oak_light")
    box(root, "Squared timber", (0, 0, 1.03), (0.35, 2.45, 0.30), "oak_light", 0.036)
    shaft(root, "Survey rod", (0.85, 0.82, 0), (0.85, 0.82, 2.12), 0.065, "linen")
    for z in (0.65, 1.14, 1.63, 1.99):
        cone(root, "Vermilion measure", (0.85, 0.82, z), 0.17, 0.073, 0.073, "vermilion", 8)
    mesh(root, "Surveyor's pennant", [(0.85,0.82,2.10),(1.53,0.82,2.02),(0.85,0.82,1.76)],
         [(0,1,2)], "saffron", 0.022)


def roadside_lamp(root):
    box(root, "Mortised foot", (0, 0, 0.13), (0.55, 0.47, 0.31), "chalk", 0.047)
    shaft(root, "Post", (0, 0, 0.23), (0, 0, 2.31), 0.098, "ferry_timber")
    shaft(root, "Hook", (-0.16, 0, 2.29), (0.62, 0, 2.29), 0.069, "oak")
    shaft(root, "Bracket", (0, 0, 1.86), (0.44, 0, 2.27), 0.050, "oak")
    paper_lamp(root, 0.47, 0, 1.91, 0.23)


FREIGHT_MODELS = (
    ("props/survey_camp", "施工马架与丈杆", survey_camp),
    ("props/roadside_lamp", "入镇货栈路灯", roadside_lamp),
    ("units/mabang_rig", "马帮条纹篷", caravan_tilt),
    ("units/stone_rig", "石工起吊架", quarry_yoke),
    ("units/lantern_rig", "灯会双灯架", lantern_yard),
    ("props/ferry_daymark", "渡口灯标与号形", ferry_daymark),
)
