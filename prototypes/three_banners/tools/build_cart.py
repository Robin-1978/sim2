"""Export the editable cart as a neutral chassis with vehicle and cargo pivots."""

import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix


def socket(parent, name: str, origin: tuple[float, float, float]):
    node = bpy.data.objects.get(name)
    if node is None:
        node = bpy.data.objects.new(name, None)
        bpy.context.collection.objects.link(node)
    node.parent = parent
    node.location = origin
    node.empty_display_size = 0.11
    return node


def move_reference_parts(root) -> None:
    reference = bpy.data.objects.get("SourceReference")
    if reference is None:
        reference = socket(None, "SourceReference", (0, 0, 0))
    for name in ("Banner post", "Swallowtail", "Cargo"):
        original = next((obj for obj in root.children_recursive if obj.name == name), None)
        if original is None:
            continue
        original.parent = reference
        original.hide_viewport = True
        original.hide_render = True
        for child in original.children_recursive:
            child.hide_viewport = True
            child.hide_render = True


def combine_group(group) -> None:
    meshes = [obj for obj in group.children if obj.type == "MESH"]
    if not meshes:
        raise ValueError(f"No meshes on cart assembly {group.name}")
    bpy.ops.object.select_all(action="DESELECT")
    for obj in meshes:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.convert(target="MESH")
    if len(meshes) > 1:
        bpy.ops.object.join()
    bpy.context.object.name = f"{group.name}Mesh"


def main() -> None:
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    assets = Path(args[0]).resolve() if args else Path(__file__).resolve().parents[1] / "assets"
    source = assets / "source" / "grain_cart.blend"
    if Path(bpy.data.filepath).resolve() != source:
        bpy.ops.wm.open_mainfile(filepath=str(source))
    root = bpy.data.objects["GrainCart"]
    move_reference_parts(root)
    socket(root, "BannerSocket", (-0.53, -0.76, 0.66))
    socket(root, "CargoSlot1", (-0.20, -0.40, 0.665))
    socket(root, "CargoSlot2", (0.18, 0.19, 0.665))
    socket(root, "HitchSocket", (0.0, 1.74, 0.0))
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(source))

    for name in ("Frame", "WheelLeft", "WheelRight"):
        combine_group(bpy.data.objects[name])
    # Blender's original chassis faces +Y, while all game rigs face Godot +Z.
    forward = Matrix.Rotation(math.pi, 4, "Z")
    for part in root.children:
        if part.name in ("WheelLeft", "WheelRight"):
            part.location = forward @ part.location
            for panel in part.children:
                panel.matrix_basis = forward @ panel.matrix_basis
        else:
            part.matrix_basis = forward @ part.matrix_basis
    bpy.ops.object.select_all(action="DESELECT")
    for obj in (root, *root.children_recursive):
        obj.select_set(True)
    bpy.context.view_layer.objects.active = root
    bpy.ops.export_scene.gltf(
        filepath=str(assets / "models" / "units" / "grain_cart.glb"),
        export_format="GLB",
        use_selection=True,
        export_animations=False,
    )


if __name__ == "__main__":
    main()
