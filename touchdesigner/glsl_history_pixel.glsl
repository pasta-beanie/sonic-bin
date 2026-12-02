// glsl_history: the organism's life as a waterfall (input 0: last frame, via feedback).
// The image moves up uShift pixels; the bottom row (next to the present) is now:
//   the line pattern (as in the monitor), dim, so the texture of steps and sections shows,
//   8 lanes across the width that light up when their layer hits (rhythm becomes visible),
//   black for a silence cut, a full white row when a new organism starts,
//   a dashed bright row when the organism rewires itself (it changed its mind),
//   a dim solid row when a rewiring worked and it settled again.
// Between shifts the top row keeps the brightest it saw, so no hit is lost.
uniform vec4 uA;   // loud, dens, bright, rough
uniform vec4 uB;   // silence, novelty, tension, hit
uniform vec4 uC;   // cut, step, bar, t
uniform vec4 uD;   // level, new, section, fitness
uniform vec4 uL0;  // layer hits 0-3
uniform vec4 uL1;  // layer hits 4-7
uniform float uShift;
uniform vec4 uE;   // rewire, settle (decaying envelopes)

out vec4 fragColor;

float Hash(float n) { return fract(sin(n * 12.9898) * 43758.5453); }

void main()
{
	vec2 uv = vUV.st;
	float py = 1.0 / uTDOutputInfo.res.w;
	float isTop = 1.0 - step(max(uShift, 1.0) * py, uv.y);         // the newest row is at the bottom
	vec4 prev = texture(sTD2DInputs[0], uv - vec2(0.0, uShift * py)); // everything moves up
	if (isTop < 0.5) {
		fragColor = prev;
		return;
	}
	// the present
	float cols = mix(32.0, 360.0, uA.y);
	float col = floor(uv.x * cols);
	float seed = col * 1.37 + uC.y * 97.0 + uD.z * 1013.0;
	float on = step(mix(0.82, 0.35, uA.y), Hash(seed)) * step(fract(uv.x * cols), mix(0.45, 0.08, uA.z));
	float v = on * (0.04 + 0.12 * uD.x);
	int lane = int(clamp(floor(uv.x * 8.0), 0.0, 7.0));
	float lanes[8] = float[8](uL0.x, uL0.y, uL0.z, uL0.w, uL1.x, uL1.y, uL1.z, uL1.w);
	float h = sqrt(lanes[lane]);                   // even soft hits stay visible
	float laneEdge = step(0.02, fract(uv.x * 8.0)) * step(fract(uv.x * 8.0), 0.98);   // thin gaps between lanes
	v = max(v, h * mix(0.55, 1.0, on) * laneEdge);
	v *= 1.0 - step(0.5, uC.x);                    // silence cut: a black row
	float dash = step(0.5, fract(uv.x * 40.0));
	v = max(v, step(0.6, uE.x) * dash);            // rewiring: a dashed row
	v = max(v, 0.35 * step(0.6, uE.y));            // settled: a dim row
	v = max(v, step(0.6, uD.y));                   // new organism: a white row
	v = (uShift < 0.5) ? max(v, prev.r) : v;       // between shifts keep the brightest
	fragColor = TDOutputSwizzle(vec4(vec3(v), 1.0));
}
