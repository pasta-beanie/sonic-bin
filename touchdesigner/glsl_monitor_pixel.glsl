// glsl_monitor: sonic-bin organism monitor. Black and white only.
// Top two-thirds: the organism's history (glsl_history via input 0), flowing up;
// its newest row touches the present.
// Bottom third, the present, in the same 8 lanes as the history (one per layer):
//   each lane is a field of thin lines (count follows density, finer when brighter,
//   reseeded every step and section, brighter with level);
//   a hit drops a bright burst from the boundary, as long as the hit is strong,
//   which then shrinks back: you see it pass into the history above;
//   tension bends the lanes in bands; a silence cut blacks everything out.
// Bottom: a step ruler (one cell per step of the bar, the current one lit),
// six sensor bars (loudness, density, brightness, roughness, silence, novelty)
// and the organism's id, generation and fitness (text_organism, laid over this).
// A new organism sends one scanline sweeping down the screen.
// Adaptation: when the organism rewires itself the present tears sideways and every
// lane flashes; when it settles again the lanes straighten (tension's bending is held off).
uniform vec4 uA;    // loud, dens, bright, rough
uniform vec4 uB;    // silence, novelty, tension, hit
uniform vec4 uC;    // cut, step, bar, t
uniform vec4 uD;    // level, new, section, fitness
uniform vec4 uL0;   // layer hits 0-3
uniform vec4 uL1;   // layer hits 4-7
uniform float uSteps;
uniform vec4 uE;    // rewire, settle (decaying envelopes)

out vec4 fragColor;

float Hash(float n) { return fract(sin(n * 12.9898) * 43758.5453); }

void main()
{
	vec2 uv = vUV.st;
	vec2 res = uTDOutputInfo.res.zw;
	float px = 1.0 / res.x;
	float py = 1.0 / res.y;
	const float SPLIT = 1.0 / 3.0;
	float v;

	if (uv.y > SPLIT) {
		// --- the history ---
		v = texture(sTD2DInputs[0], vec2(uv.x, (uv.y - SPLIT) / (1.0 - SPLIT))).r;
		v = max(v, 0.5 * (1.0 - step(py, abs(uv.y - SPLIT - py))));
	} else {
		// --- the present ---
		float depth = 1.0 - uv.y / SPLIT;                                   // 0 at the boundary
		float tension = uB.z;
		float band = floor(uv.y / SPLIT * 6.0);
		float bend = tension * tension * 0.025 * (1.0 - uE.y);                // settling straightens
		float tear = (Hash(band * 3.1 + floor(uC.w * 30.0)) - 0.5) * 0.12 * uE.x * uE.x;   // rewiring tears
		float x = uv.x + (Hash(band + floor(uC.w * 12.0) * 7.0) - 0.5) * bend + tear;
		int lane = int(clamp(floor(x * 8.0), 0.0, 7.0));
		float lanes[8] = float[8](uL0.x, uL0.y, uL0.z, uL0.w, uL1.x, uL1.y, uL1.z, uL1.w);
		float h = max(sqrt(lanes[lane]), 0.8 * uE.x);                       // a rewiring lights every lane
		float lx = fract(x * 8.0);
		float edge = step(0.02, lx) * step(lx, 0.98);
		float cols = mix(4.0, 40.0, uA.y);
		float seed = floor(lx * cols) * 1.37 + float(lane) * 31.0 + uC.y * 97.0 + uD.z * 1013.0;
		float on = step(mix(0.8, 0.35, uA.y), Hash(seed));
		float inLine = step(fract(lx * cols), mix(0.45, 0.1, uA.z));
		v = on * inLine * (0.15 + 0.3 * uD.x);
		float burst = (1.0 - step(0.38 * h, depth)) * inLine * step(0.25, Hash(seed + 0.7));
		v = max(v, burst * (0.55 + 0.45 * h)) * edge;
		v *= 1.0 - step(0.5, uC.x);                                         // silence cut: black
	}

	// --- new organism: one scanline sweeping down ---
	float scan = uD.y;
	v = max(v, scan * (1.0 - step(2.0 * py, abs(uv.y - scan))));

	// --- step ruler, bottom right ---
	float rx0 = 0.27, rx1 = 0.97, ry = 30.0 * py;
	if (uv.x > rx0 - 8.0 * px && uv.x < rx1 + 8.0 * px && abs(uv.y - ry) < 9.0 * py) {
		v = 0.0;
		float n = max(uSteps, 1.0);
		float f = (uv.x - rx0) / (rx1 - rx0) * n;
		float cell = floor(f);
		if (uv.x >= rx0 && uv.x <= rx1 && abs(uv.y - ry) < 3.0 * py && fract(f) < 0.8)
			v = (abs(cell - uC.y) < 0.5) ? 1.0 : 0.22;
	}

	// --- sensor bars and text, bottom left, on a black panel ---
	float panelW = 0.16;                                   // labels (text_labels) sit left of the bars
	vec2 p0 = vec2(120.0 * px, 64.0 * py);
	if (uv.x < p0.x + panelW + 16.0 * px && uv.y > 14.0 * py && uv.y < p0.y + 82.0 * py)
		v = 0.0;
	float sens[6] = float[6](uA.x, uA.y, uA.z, uA.w, uB.x, uB.y);
	for (int i = 0; i < 6; i++) {
		float y0 = p0.y + float(5 - i) * 14.0 * py;
		if (abs(uv.y - y0) < 1.5 * py && uv.x > p0.x) {
			float len = uv.x - p0.x;
			v = max(v, len < sens[i] * panelW ? 1.0 : (len < panelW ? 0.15 : 0.0));
		}
	}

	fragColor = TDOutputSwizzle(vec4(vec3(v), 1.0));
}
