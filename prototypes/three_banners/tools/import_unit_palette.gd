@tool
extends EditorScenePostImport

const FIGURE_PAINT := preload("res://scenes/figure_paint.gdshader")
const LANDSCAPE_PALETTE := preload("res://scenes/landscape_palette.gdshader")


func _post_import(scene: Node) -> Object:
	var figures := ShaderMaterial.new()
	figures.shader = FIGURE_PAINT
	var landscape := ShaderMaterial.new()
	landscape.shader = LANDSCAPE_PALETTE
	for part: MeshInstance3D in scene.find_children("*", "MeshInstance3D", true, false):
		var material := part.mesh.surface_get_material(0) as StandardMaterial3D
		if material == null:
			continue
		if material.resource_name == "UnitPalette":
			material.vertex_color_use_as_albedo = true
		elif material.resource_name == "FigurePaint":
			part.mesh.surface_set_material(0, figures)
		elif material.resource_name == "LandscapePalette":
			part.mesh.surface_set_material(0, landscape)
	return scene
