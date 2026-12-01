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
	if src is not None:
		for c in src.chans(P + 'onset*'):
			hit = max(hit, float(c.eval()))
	st['hit'] = max(min(1.0, hit), st.get('hit', 0.0) * 0.88)
	st['new'] = max(get('evo/new'), st.get('new', 0.0) * 0.95)
	st['t'] = (st.get('t', 0.0) + absTime.stepSeconds) % 1000.0
	rms = max(get('rmsL'), get('rmsR'))
	level = max(0.0, min(1.0, (20 * math.log10(rms) + 60) / 60)) if rms > 0 else 0.0

	scriptOp.clear()
	scriptOp.isTimeSlice = False
	scriptOp.numSamples = 1
	for k, n in NAMES.items():
		scriptOp.appendChan(k)[0] = get(n)
	for k, v in (('level', level), ('hit', st['hit']), ('new', st['new']), ('t', st['t'])):
		scriptOp.appendChan(k)[0] = v
	return
