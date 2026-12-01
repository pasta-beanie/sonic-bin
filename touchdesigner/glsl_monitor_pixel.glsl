// glsl_monitor: sonic-bin organism monitor. Black and white only.
// Top two-thirds: the organism's history (glsl_history via input 0), scrolling down.
// Bottom third, the present: a field of thin vertical lines: how many follows density, the pattern reseeds every step
// and section, line width follows brightness (brighter sound, finer lines), intensity
// follows level and hits. Tension makes rows jitter. A silence cut blacks it out.
// A new organism sends one scanline sweeping down the screen.
// Bottom left: six sensor bars, top to bottom: loudness, density, brightness,
// roughness, silence, novelty (what the organism hears in itself, 0-1).
uniform vec4 uA;   // loud, dens, bright, rough
uniform vec4 uB;   // silence, novelty, tension, hit
uniform vec4 uC;   // cut, step, bar, t
uniform vec4 uD;   // level, new, section, fitness

out vec4 fragColor;

float Hash(float n) { return fract(sin(n * 12.9898) * 43758.5453); }

void main()
{
	vec2 uv = vUV.st;
	vec2 res = uTDOutputInfo.res.zw;
	float px = 1.0 / res.x;
	float py = 1.0 / res.y;

	// --- line field ---
	float tension = uB.z;
	float row = floor(uv.y * 12.0);                                     // tension bends broad bands
	float jit = (Hash(row + floor(uC.w * 12.0) * 7.0) - 0.5) * tension * tension * 0.025;
	float x = uv.x + jit;
	float cols = mix(32.0, 360.0, uA.y);
	float col = floor(x * cols);
	float seed = col * 1.37 + uC.y * 97.0 + uD.z * 1013.0;
	float on = step(mix(0.82, 0.35, uA.y), Hash(seed));
	float width = mix(0.45, 0.08, uA.z);
	float inLine = step(fract(x * cols), width);
	float inten = 0.4 + 0.4 * uD.x + 0.6 * uB.w;
	float extra = step(1.0 - 0.25 * uB.w, Hash(seed + 0.5)) * uB.w;    // hits light extra lines
	float v = clamp(max(on * inten, extra) * inLine, 0.0, 1.0);
	v *= 1.0 - step(0.5, uC.x);                                          // silence cut: black

	// --- top two-thirds: the history waterfall (input 0), a hairline above the present ---
	const float SPLIT = 1.0 / 3.0;
	if (uv.y > SPLIT) {
		v = texture(sTD2DInputs[0], vec2(uv.x, (uv.y - SPLIT) / (1.0 - SPLIT))).r;
		v = max(v, 0.5 * (1.0 - step(py, abs(uv.y - SPLIT - py))));
	}

	// --- new organism: one scanline sweeping down ---
	float scan = uD.y;
	v = max(v, scan * (1.0 - step(2.0 * py, abs(uv.y - scan))));

	// --- sensor bars, bottom left, on a black panel ---
	vec2 p0 = vec2(32.0 * px, 70.0 * py);
	float panelW = 0.32;
	if (uv.x < p0.x + panelW + 16.0 * px && uv.y > 14.0 * py && uv.y < p0.y + 78.0 * py)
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
