"""The world's own voices under the four nodes (6 Dec): its field bed and its washes.

A world (styles/base.py) may lay a field recording under a texture that brings none of its own
(Style.bed), and Paulstretched washes on the drone's root (Style.stretch, each a Wash). They belong
to the world, not to an organism: they change when the world, the drone or the texture changes,
crossfading over the group's crossfade, and the weather moves their level like the part each one follows.

  WorldBeds(p, seed, xfade_s)
    apply(style, drone_genome, texture_genome, wait)   what the world wants now; wait(role): samples
                                                        until that role comes in (0 once it plays)
    tick(sc, t)                                          every step: the weather, and a wash still
                                                        being built comes in once it's ready
  prepare(styles, drone_genome, sr, seed)               every world's washes on this drone, built now
                                                        (the main thread), so the audio thread only
                                                        looks them up
"""
from __future__ import annotations

import threading

from ..evo.organism import CALIBRATE, LAYERS


STRETCH_VOICE = {"wave": "saw", "bright": 0.55}    # the wash's source voice (lumen's pad, iter15k)
BED_LAYER = LAYERS["texture"][1]                 # the field layer
PAD_LAYER = LAYERS["pad"][0]


def drone_tonic(g: dict) -> float:
    """The drone's pedal (organism.py DronePart._tonic): its root, its octave up."""
    return float(g["tuning"]["root_hz"]) * 2.0 ** g["drone"]["octave"]


def pad_voice(pad_genome: dict | None) -> dict:
    """The voice a wash with voice "pad" is stretched from: the pad organism's own (its wave, brightness,
    detune and copies, and its sound source's genes, evo/sources.py). Hashable values only."""
    if not pad_genome:
        return dict(STRETCH_VOICE)
    d = pad_genome["pad"]
    v = {"wave": d["wave"], "bright": round(float(d["bright"]), 3), "detune_cents": round(float(d["detune_cents"]), 2)}
    src = pad_genome.get("source")
    if src and src.get("family") in ("fm", "resonator"):
        v.update({k: (round(float(x), 4) if not isinstance(x, str) else x) for k, x in src.items()})
    return v


def stretch_args(s, i: int, drone_genome: dict, sr: int, seed: int, pad_genome: dict | None = None) -> tuple:
    """dsp/paulstretch.py bed()'s arguments for one of a world's washes (styles/base.Wash) on this drone
    (and, for a wash with voice "pad", this pad)."""
    voice = pad_voice(pad_genome) if getattr(s, "voice", "world") == "pad" else dict(STRETCH_VOICE)
    return (s.source, drone_tonic(drone_genome) * 2.0 ** s.octave, int(sr), s.factor, s.window_s, int(seed) + 13 + i,
            {**voice, "copies": s.copies}, s.spread)


def prepare(styles: dict, drone_genome: dict, sr: int, seed: int, pad_genome: dict | None = None) -> None:
    """Builds every world's washes for this drone (and pad) now (the main thread)."""
    from ..dsp.paulstretch import bed
    for st in styles.values():
        for i, s in enumerate(st.stretch or ()):
            bed(*stretch_args(s, i, drone_genome, sr, seed, pad_genome))


class WorldBeds:
    def __init__(self, p, seed: int, xfade_s: float):
        self.p, self.seed, self.xfade_s = p, int(seed), float(xfade_s)
        self.bed = None                          # the field bed (a held voice), if the world lays one
        self.bed_spec = None
        self.washes: list = []                   # (voice, the part it follows)
        self.wash_spec = None                    # what the washes playing were made for
        self._wanted = None                      # what the world wants: (style, drone genome, wait)
        self._building = False

    def apply(self, style, drone_genome: dict, texture_genome: dict, wait, pad_genome: dict | None = None) -> None:
        self._wanted = (style, drone_genome, wait, pad_genome)
        self._bed(style, texture_genome)
        self._washes()

    def tick(self, sc, t: float) -> None:
        p = self.p
        if self.bed is not None:
            self.bed.level_to(p.now, sc.knob(t, "texture"), p.sr)
        if self._wanted is not None:
            self._washes()                       # nothing, unless one wanted is still being built
        for v, part in self.washes:
            v.level_to(p.now, sc.knob(t, part), p.sr)

    def _bed(self, style, texture_genome: dict) -> None:
        """The world's field bed, under a texture organism that brings none of its own."""
        p, b = self.p, style.bed
        own = texture_genome["texture"]
        want = b if (b and not (own["field"] and own["field_level"] > 0)) else None
        if want == self.bed_spec:
            return
        if self.bed is not None:
            self.bed.release(p.now, int(self.xfade_s * p.sr))
            self.bed = None
        self.bed_spec = want
        if want:
            top = style.ceiling.field_hz or 5000.0           # under the world's ceiling, as a texture's own bed
            self.bed = p.field(BED_LAYER, want.name, amp=want.level * CALIBRATE["field"], band=(min(200.0, top / 2), top),
                               attack_ms=self.xfade_s * 1000.0)

    def _washes(self) -> None:
        """The world's washes on the drone's root. One not built yet (another sample rate) is built in
        the background and comes in once it's ready; the ones playing play on until then."""
        style, drone_genome, wait, pad_genome = self._wanted
        p, specs = self.p, tuple(style.stretch or ())
        by_pad = any(getattr(s, "voice", "world") == "pad" for s in specs)
        want = (specs, round(drone_tonic(drone_genome), 2),
                tuple(sorted(pad_voice(pad_genome).items())) if by_pad else None) if specs else None
        if want == self.wash_spec:
            return
        from ..dsp.paulstretch import bed, ready
        args = [stretch_args(s, i, drone_genome, p.sr, self.seed, pad_genome) for i, s in enumerate(specs)]
        bufs = [ready(*a) for a in args]
        if any(b is None for b in bufs):
            if not self._building:
                self._building = True

                def build():
                    for a in args:
                        bed(*a)
                    self._building = False
                threading.Thread(target=build, daemon=True).start()
            return                               # tick asks again every step until it's there
        for v, _ in self.washes:
            v.release(p.now, int(self.xfade_s * p.sr))
        self.washes = []
        self.wash_spec = want
        for s, buf in zip(specs, bufs):
            layer = PAD_LAYER if s.with_ == "pad" else BED_LAYER
            v = p.held_buffer(layer, buf, amp=s.level * CALIBRATE["field"], band=s.band, attack_ms=self.xfade_s * 1000.0,
                              delay=int(wait(s.with_)), drift=s.drift)
            self.washes.append((v, s.with_))
