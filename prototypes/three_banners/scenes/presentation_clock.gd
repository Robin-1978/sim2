extends RefCounted

var second := 0.0
var latest := -1
var rate := 0.0
var stopped := true
var velocity := 0.0
var correction := 0.0


func observe(sample: int, speed: float, paused: bool, reset: bool) -> void:
	if reset or latest < 0:
		second = float(sample)
		latest = sample
		stopped = paused
		velocity = speed
		correction = 0.0
	elif paused or stopped:
		# A pause can confirm an earlier integer tick than the frame already on screen.
		latest = maxi(latest, sample)
		second = maxf(second, float(latest))
		stopped = paused
		velocity = speed
		correction = 0.0
	elif sample > latest:
		latest = sample
		if float(sample) - second > maxf(2.0, speed * 0.42):
			# Re-anchor a stale projection when the renderer could not keep pace.
			# The scene still eases figures into position using their current momentum.
			second = float(sample) - minf(speed * 0.13, 8.0)
			velocity = speed
			correction = 0.0
		else:
			# A snapshot is an integer tick. Accept the whole interval it represents.
			var observed := clampf(second, float(sample) - 0.25, float(sample) + 1.0)
			correction = clampf((observed - second) * 1.2, -speed * 0.36, speed * 0.65)
	if speed < rate:
		velocity = minf(velocity, speed * 1.25)
		correction = clampf(correction, -speed * 0.36, speed * 0.65)
	rate = speed


func advance(delta: float) -> float:
	if stopped:
		return second
	# Change pace gradually, including when braking toward the end of a connection gap.
	velocity = lerpf(velocity, rate + correction, 1.0 - exp(-3.6 * delta))
	var remaining := maxf(0.0, float(latest) + 1.0 + rate * 0.95 - second)
	second += minf(delta * clampf(velocity, 0.0, remaining * 6.0), remaining)
	return second
