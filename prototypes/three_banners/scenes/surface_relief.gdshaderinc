// Screen-space derivatives recover a view-space surface gradient even on
// bent roads and triplanar cliffs without a tangent stream in the mesh.
vec3 relief_normal(vec3 point, vec3 normal, float height) {
	vec3 right = dFdx(point);
	vec3 up = dFdy(point);
	vec3 across = cross(up, normal);
	vec3 along = cross(normal, right);
	float area = dot(right, across);
	vec3 slope = dFdx(height) * across + dFdy(height) * along;
	slope *= sign(area) / max(abs(area), 0.0000001);
	return normalize(normal - slope / max(1.0, length(slope) * 1.8));
}
