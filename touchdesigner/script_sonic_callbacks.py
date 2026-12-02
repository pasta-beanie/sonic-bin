# script_sonic: gathers sonic-bin's OSC channels (oscin1, port 7002) into one clean set.
# Every channel has a safe default, so nothing errors before sonic-bin sends anything.
# Output (one sample each):
#   loud dens bright rough silence novelty tension   0-1, what the organism hears in itself
#   cut section step bar                             structure and timing
#   level      overall loudness, 0 (-60 dB or less) .. 1 (0 dB)
#   hit        any layer's onset, decaying (~0.15 s)
#   new        1 when a new organism starts, decaying (~1 s)
#   id gen fit the organism playing (number of its id, generation, fitness)
#   t          seconds, wraps at 1000 (for motion)
#   shift      pixels the history should move this frame (20 px/s in whole pixels)
#   l0..l7     each layer's hits (layer index mod 8), decaying
#   steps      steps per bar of the organism playing (learned from the step counter)
#   rewire     1 when a regulator rewires itself (a step change), decaying (~0.7 s)
#   settle     1 when a rewired regulator is back in its band, decaying (~1.5 s)
import math

P = 'sonicbin/chop/'
NAMES = {'loud': 'sensor/loudness', 'dens': 'sensor/density', 'bright': 'sensor/brightness',
         'rough': 'sensor/roughness', 'silence': 'sensor/silence', 'novelty': 'sensor/novelty',
         'tension': 'tension', 'cut': 'cut', 'section': 'section', 'step': 'step', 'bar': 'bar',
         'id': 'evo/id', 'gen': 'evo/generation', 'fit': 'evo/fitness'}


def onSetupParameters(scriptOp):
	return


def onPulse(par):
	return


def onCook(scriptOp):
	src = scriptOp.inputs[0] if scriptOp.inputs else None

	def get(name, default=0.0):
		c = src.chan(P + name) if src is not None else None
		return float(c.eval()) if c is not None else default

	st = scriptOp.storage
	hit = 0.0
	lanes = [0.0] * 8
	if src is not None:
		for c in src.chans(P + 'onset*'):
			v = float(c.eval())
			hit = max(hit, v)
			try:
				k = int(c.name.rsplit('onset', 1)[1]) % 8
				lanes[k] = max(lanes[k], v)
			except ValueError:
				pass
	st['hit'] = max(min(1.0, hit), st.get('hit', 0.0) * 0.88)
	prev = st.get('lanes', [0.0] * 8)
	st['lanes'] = [v if v > 1e-6 else 0.0 for v in (max(min(1.0, a), b * 0.85) for a, b in zip(lanes, prev))]
	st['scroll'] = st.get('scroll', 0.0) + absTime.stepSeconds * 20.0   # history moves 20 px/s
	shift = int(st['scroll'])
	st['scroll'] -= shift
	st['new'] = max(get('evo/new'), st.get('new', 0.0) * 0.95)
	st['rewire'] = max(get('stepchange'), st.get('rewire', 0.0) * 0.93)
	st['settle'] = max(get('settle'), st.get('settle', 0.0) * 0.97)
	st['t'] = (st.get('t', 0.0) + absTime.stepSeconds) % 1000.0
	rms = max(get('rmsL'), get('rmsR'))
	level = max(0.0, min(1.0, (20 * math.log10(rms) + 60) / 60)) if rms > 0 else 0.0

	scriptOp.clear()
	scriptOp.isTimeSlice = False
	scriptOp.numSamples = 1
	for k, n in NAMES.items():
		scriptOp.appendChan(k)[0] = get(n)
	step_now = get('step')
	st['steps'] = 0 if st['new'] > 0.9 else max(st.get('steps', 0), int(step_now) + 1)   # steps per bar, relearned per organism
	for k, v in (('level', level), ('hit', st['hit']), ('new', st['new']), ('t', st['t']), ('shift', shift),
	             ('steps', st['steps']), ('rewire', st['rewire']), ('settle', st['settle'])):
		scriptOp.appendChan(k)[0] = v
	for i, v in enumerate(st['lanes']):
		scriptOp.appendChan('l%d' % i)[0] = v
	return
