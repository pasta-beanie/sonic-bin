// glsl_monitor: sonic-bin organism monitor. Black and white only.
// Top two-thirds: the organism's history (glsl_history via input 0), flowing up;
// its newest row touches the present.
// Bottom third, the present, in the same 8 lanes as the history (one per layer):
//   each lane is a field of thin lines (count follows density, finer when brighter,
//   reseeded every step and section, brighter with level);
//   a hit drops a bright burst from the boundary, as long as the hit is strong,
//   which then shrinks back: you see it pass into the history above;
//   tension bends the lanes in bands; a silence cut blacks everything out.
// Readout band (1080x1920 phone layout, above the bottom 380 px Instagram covers): a step ruler (one cell per step, the current one lit),
// six labelled sensor bars (loudness, density, brightness, roughness, silence, novelty)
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
	// phone layout, bottom up: SAFE px left black (under Instagram's caption and buttons),
	// READ px of readouts, the present lanes, then the history above SPLIT
	const float SAFE = 380.0, READ = 300.0;
	const float SPLIT = 1020.0 / 1920.0;
	float y0p = (SAFE + READ) * py;                                         // bottom of the present
	float v = 0.0;

	if (uv.y > SPLIT) {
		// --- the history ---
		v = texture(sTD2DInputs[0], vec2(uv.x, (uv.y - SPLIT) / (1.0 - SPLIT))).r;
		v = max(v, 0.5 * (1.0 - step(py, abs(uv.y - SPLIT - py))));
	} else if (uv.y > y0p) {
		// --- the present ---
		float yrel = (uv.y - y0p) / (SPLIT - y0p);
		float depth = 1.0 - yrel;                                           // 0 at the boundary
		float tension = uB.z;
		float band = floor(yrel * 6.0);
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
		float burst = (1.0 - step(0.6 * h, depth)) * inLine * step(0.25, Hash(seed + 0.7));
		v = max(v, burst * (0.55 + 0.45 * h)) * edge;
		v *= 1.0 - step(0.5, uC.x);                                         // silence cut: black
	}

	// --- new organism: one scanline sweeping down ---
	float scan = uD.y;
	v = max(v, scan * (1.0 - step(2.0 * py, abs(uv.y - scan))));

	// --- readouts, above the safe zone ---
	if (uv.y < y0p)
		v = 0.0;
	// step ruler: one cell per step of the bar, the current one lit
	float rx0 = 40.0 * px, rx1 = 900.0 * px, ry = (SAFE + 100.0) * py;   // clear of the buttons on the right
	if (uv.x >= rx0 && uv.x <= rx1 && abs(uv.y - ry) < 4.0 * py) {
		float n = max(uSteps, 1.0);
		float f = (uv.x - rx0) / (rx1 - rx0) * n;
		if (fract(f) < 0.8)
			v = (abs(floor(f) - uC.y) < 0.5) ? 1.0 : 0.22;
	}
	// six sensor bars (labels from text_labels sit to their left)
	float barW = 600.0 * px;
	vec2 p0 = vec2(200.0 * px, (SAFE + 150.0) * py);
	float sens[6] = float[6](uA.x, uA.y, uA.z, uA.w, uB.x, uB.y);
	for (int i = 0; i < 6; i++) {
		float y0 = p0.y + float(5 - i) * 24.0 * py;
		if (abs(uv.y - y0) < 2.0 * py && uv.x > p0.x) {
			float len = uv.x - p0.x;
			v = max(v, len < sens[i] * barW ? 1.0 : (len < barW ? 0.15 : 0.0));
		}
	}

	fragColor = TDOutputSwizzle(vec4(vec3(v), 1.0));
}
