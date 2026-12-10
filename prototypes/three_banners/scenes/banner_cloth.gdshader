shader_type spatial;
render_mode cull_disabled, specular_disabled;

uniform vec4 dye : source_color;
uniform float breeze;
varying float edge_light;

void vertex() {
	float reach = max(0.0, VERTEX.x - 0.04);
	float phase = breeze * 4.3 - reach * 9.2 + MODEL_MATRIX[3].x * 0.31;
	VERTEX.z += reach * (0.19 * sin(phase) + 0.05 * cos(phase * 1.83 + VERTEX.y * 3.9));
	VERTEX.y += reach * 0.055 * cos(phase * 0.93);
	edge_light = 0.92 + 0.15 * cos(phase);
}

void fragment() {
	ALBEDO = dye.rgb * edge_light;
	ROUGHNESS = 0.94;
}
