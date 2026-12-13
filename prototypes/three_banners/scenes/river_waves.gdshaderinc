// Reuse the water surface's phase for the reflection ray. Both passes
// receive the same paused presentation clock.
vec2 river_ripple(vec2 at, float seconds) {
	vec2 drift = at * vec2(4.6, 7.3) + vec2(-seconds * 1.57, seconds * 0.83);
	return sin(drift + 1.6 * sin(drift.yx * 0.69)) + 0.46 * cos(drift.yx * 2.3);
}
