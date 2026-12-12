shader_type canvas_item;

// Mineral wash on three receding ridges. The menu and loading screen share
// a horizon, with the setting sun clear of the title and the controls.
float ridge(float x, float seed) {
	float slope = sin(x * 12.0 + seed) * 0.7 + sin(x * 19.0) * 0.37;
	slope += sin(x * 46.0 + seed) * 0.16 + sin(x * 81.0) * 0.075;
	return slope + 0.035 * sin(x * 181.0 + seed) + 0.013 * sin(x * 642.0);
}

void fragment() {
	vec2 p = UV;
	vec2 sun = (p - vec2(0.69, 0.09)) * vec2(1.6, 1.0);
	float haze = exp(-length(sun) * 3.0);
	vec3 paint = mix(vec3(0.026, 0.096, 0.133), vec3(0.85, 0.55, 0.31), haze * 0.63);
	paint = mix(paint, vec3(1.0, 0.8, 0.44), 1.0 - smoothstep(0.047, 0.049, length(sun)));
	for (int i = 0; i < 3; i++) {
		float level = float(i);
		float h = p.y - (0.116 + 0.087 * level) + 0.082 * ridge(p.x, level * 2.51);
		vec3 hill = mix(vec3(0.062, 0.162, 0.177), vec3(0.018, 0.067, 0.088), level * 0.5);
		hill += (0.51 - 0.21 * level) * (0.18 + haze) * vec3(0.55, 0.46, 0.29) * smoothstep(0.0, 0.15, h);
		paint = mix(paint, hill, smoothstep(-0.002, 0.002, h));
	}
	float grain = fract(52.982 * fract(dot(FRAGCOORD.xy, vec2(0.0671, 0.00584))));
	COLOR = vec4(paint + 0.024 * (grain - 0.5), 1.0);
}
