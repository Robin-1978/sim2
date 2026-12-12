"""Author the two-wheeled freight cart, its neutral hitch and working load sockets."""

import math
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit_geometry import bake_palette, box, compact_meshes, empty, make_materials, mesh, shaft


def wheel_ring(parent, name, inner, outer, width, color):
    segments = 36
    vertices = [
        (axle, radius * math.cos(i * math.tau / segments), radius * math.sin(i * math.tau / segments))
        for axle in (-width / 2, width / 2)
        for radius in (inner, outer)
        for i in range(segments)
    ]
    faces = []
    for i in range(segments):
        j = (i + 1) % segments
        faces.extend(
            [
                (segments + i, segments + j, 3 * segments + j, 3 * segments + i),
                (2 * segments + i, 2 * segments + j, j, i),
                (i, j, segments + j, segments + i),
                (2 * segments + i, 3 * segments + i, 3 * segments + j, 2 * segments + j),
            ]
        )
    mesh(parent, name, vertices, faces, color)


def wagon_wheel(root, side, name):
    wheel = empty(name, root, (side * 0.72, -0.12, 0.44))
    wheel_ring(wheel, "Oak felloe", 0.334, 0.412, 0.116, "oak")
    wheel_ring(wheel, "Iron tyre", 0.410, 0.440, 0.129, "iron")
    wheel_ring(wheel, "Band at the shoulder of the felloe", 0.387, 0.405, 0.124, "ferry_timber")
    for i in range(10):
        angle = (i + 0.5) * math.tau / 10
        shaft(
            wheel,
            "Dished spoke",
            (side * 0.038, math.cos(angle) * 0.09, math.sin(angle) * 0.09),
            (0, math.cos(angle) * 0.354, math.sin(angle) * 0.354),
            0.025,
            "ferry_plank",
            7,
        )
    shaft(wheel, "Hub", (-0.12, 0, 0), (0.12, 0, 0), 0.101, "ferry_timber", 12)
    shaft(wheel, "Bronze hub washer", (side * 0.114, 0, 0), (side * 0.130, 0, 0), 0.092, "antique_gold", 16)
    shaft(wheel, "Axle cap", (side * 0.115, 0, 0), (side * 0.145, 0, 0), 0.068, "iron", 12)
    for i in range(6):
        angle = i * math.tau / 6
        y, z = 0.398 * math.cos(angle), 0.398 * math.sin(angle)
        shaft(wheel, "Rim rivet", (side * 0.06, y, z), (side * 0.074, y, z), 0.009, "antique_gold", 6)
    shaft(
        wheel,
        "Linchpin",
        (side * 0.142, -0.009, -0.072),
        (side * 0.142, 0.009, 0.089),
        0.015,
        "oak_light",
        7,
    )


def wagon_frame(root):
    frame = empty("Frame", root)
    shaft(frame, "Through axle", (-0.79, -0.12, 0.44), (0.79, -0.12, 0.44), 0.077, "iron", 10)
    for x in (-0.39, 0.39):
        box(frame, "Bolster", (x, 0, 0.51), (0.15, 1.67, 0.20), "ferry_timber", 0.024)
        shaft(frame, "Draw shaft", (x, -0.59, 0.51), (x * 0.86, -1.91, 0.62), 0.064, "oak", 8)
        shaft(
            frame, "Leather trace", (x * 0.86, -1.70, 0.61), (x * 0.86, -1.93, 0.63), 0.068, "reed_tar", 8
        )
    for i in range(7):
        box(
            frame,
            "Split bed plank",
            (-0.45 + i * 0.15, 0.03, 0.622),
            (0.146, 1.76, 0.082),
            "ferry_plank" if i % 3 == 0 else "ferry_board",
            0.009,
        )
    for side in (-1, 1):
        for i in range(3):
            z = 0.695 + i * 0.090
            x = side * (0.503 + 0.022 * i)
            verts = [
                (x, -0.83, z + 0.040),
                (x, -0.52, z),
                (x, 0.47, z),
                (x, 0.88, z + 0.10),
                (x + side * 0.017, -0.83, z + 0.12),
                (x + side * 0.017, -0.52, z + 0.079),
                (x + side * 0.017, 0.47, z + 0.079),
                (x + side * 0.017, 0.88, z + 0.18),
            ]
            faces = [(k, k + 1, k + 5, k + 4) for k in range(3)]
            mesh(frame, "Swept side boards", verts, faces, "lacquer_ink" if i == 1 else "wood", 0.031)
        for y, z in [(-0.78, 1.01), (-0.20, 0.94), (0.46, 0.94), (0.83, 1.09)]:
            shaft(
                frame, "Side stake", (side * 0.50, y, 0.59), (side * 0.57, y, z), 0.034, "ferry_timber", 7
            )
        for a, b in [
            ((-0.84, 1.015), (-0.52, 0.952)),
            ((-0.52, 0.952), (0.46, 0.952)),
            ((0.46, 0.952), (0.89, 1.08)),
        ]:
            shaft(
                frame,
                "Hand rail",
                (side * 0.565, a[0], a[1]),
                (side * 0.565, b[0], b[1]),
                0.038,
                "oak_light",
                8,
            )
        for y in (-0.78, 0.81):
            shaft(
                frame,
                "Lashing",
                (side * 0.579, y - 0.055, 0.80),
                (side * 0.579, y + 0.061, 0.92),
                0.021,
                "hemp",
                6,
            )
            plate = box(frame, "Forged stake shoe", (side * 0.535, y, 0.73), (0.04, 0.13, 0.19), "iron", 0.012)
            plate.rotation_euler.y = side * 0.16
            for height in (0.681, 0.779):
                shaft(frame, "Stake shoe pin", (side * 0.550, y, height), (side * 0.566, y, height),
                      0.016, "antique_gold", 7)
        for y in (-0.37, 0.24):
            x = side * 0.546
            shape = [(x, y - 0.15, 0.817), (x, y + 0.017, 0.836), (x, y + 0.15, 0.817),
                     (x, y - 0.017, 0.795)]
            mesh(frame, "Inlaid sideboard lozenge", shape, [(0, 1, 2, 3)], "reed_straw", 0.009)
    box(frame, "Tail board", (0, 0.858, 0.764), (1.03, 0.061, 0.23), "oak", 0.017)
    box(frame, "Foot board", (0, -0.81, 0.74), (1.01, 0.062, 0.16), "wood", 0.015)
    # A stowed raincloth identifies this as a freight wagon without masking
    # either cargo slot or displaying goods on an empty trip.
    shaft(frame, "Rolled oilcloth", (-0.51, 0.84, 0.97), (0.51, 0.84, 0.97), 0.096, "wool_blue", 12)
    for x in (-0.40, 0.36):
        shaft(frame, "Cloth binding", (x - 0.022, 0.84, 0.97), (x + 0.022, 0.84, 0.97), 0.102, "hemp", 11)
        box(frame, "Tailboard hinge", (x, 0.896, 0.747), (0.107, 0.024, 0.178), "iron", 0.012)
    shaft(frame, "Tailboard grab ring axle", (-0.092, 0.907, 0.827), (0.092, 0.907, 0.827),
          0.021, "antique_gold", 8)


def main():
    args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    assets = (Path(args[0]) if args else Path(__file__).resolve().parents[1] / "assets").resolve()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    make_materials()
    root = empty("GrainCart")
    wagon_frame(root)
    wagon_wheel(root, 1, "WheelLeft")
    wagon_wheel(root, -1, "WheelRight")
    for name, at in [
        ("BannerSocket", (0.53, 0.76, 0.66)),
        ("CargoSlot1", (0.20, 0.40, 0.665)),
        ("CargoSlot2", (-0.18, -0.19, 0.665)),
        ("HitchSocket", (0, -1.74, 0)),
    ]:
        node = empty(name, root, at)
        # Blender -Y converts to game +Z. The mule also faces this direction.
        if name != "HitchSocket":
            node.rotation_euler.z = math.pi
    (assets / "source").mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(assets / "source" / "grain_cart.blend"))
    compact_meshes(root)
    bake_palette(root, "FigurePaint")
    bpy.ops.object.select_all(action="DESELECT")
    for obj in (root, *root.children_recursive):
        obj.select_set(True)
    bpy.context.view_layer.objects.active = root
    (assets / "models" / "units").mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(assets / "models" / "units" / "grain_cart.glb"),
        export_format="GLB",
        use_selection=True,
        export_animations=False,
    )


if __name__ == "__main__":
    main()
