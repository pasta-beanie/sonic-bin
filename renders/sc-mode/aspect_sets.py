"""Ears' aspects on the chip version and the 14 SuperCollider sets, against your verdicts
(liked 02, 04, 12; the rest disliked). The sets play the same notes, so only the sound differs:
beat, structure and novelty should barely move, while audibility (from each layer's own sound)
should separate them if a buried melody is what you disliked."""
import sys
sys.path.insert(0, '.'); sys.path.insert(0, 'renders/sc-mode')
import numpy as np
from scipy.io import wavfile
import motif_sets as M
from sonic_bin.ears.aspects import ORDER, WORDS, aspects
from sonic_bin.ears.features import analyse
from sonic_bin.tools.aspect_check import agreement

LIKE = {'set02', 'set04', 'set12'}
rows = {}
for name in ['chip_dry'] + [f'set{i:02d}' for i in range(1, 15)]:
    _, mix = wavfile.read(M.D / f'{name}.wav'); mix = mix.astype(np.float64)[:M.N]
    F = analyse(mix.astype(np.float32), M.SR, M.ev)
    rows[name] = aspects(F, M.SECS, M.ev, mix, M.SR, M.stems_of(name))
    print(name, {k: rows[name][k]['score'] for k in ORDER}, flush=True)
sets = [n for n in rows if n != 'chip_dry']
lab = [1 if n in LIKE else -1 for n in sets]
out = ["# Aspects on the 14 SuperCollider sets (same notes, different sound)", "",
       "| aspect | liked above disliked | liked | disliked | chip |", "|---|---|---|---|---|"]
for k in ORDER:
    s = [rows[n][k]['score'] for n in sets]
    ag = agreement(s, lab)
    out.append(f"| {WORDS[k]} | {'n/a' if ag is None else f'{ag:.0%}'} | "
               + ", ".join(f"{rows[n][k]['score']:.2f}" for n in sets if n in LIKE) + " | "
               + f"{np.mean([x for x, l in zip(s, lab) if l < 0]):.2f} (mean of 11) | {rows['chip_dry'][k]['score']:.2f} |")
out += ["", "| set | " + " | ".join(WORDS[k] for k in ORDER) + " |", "|---|" + "---|" * len(ORDER)]
for n in rows:
    out.append(f"| {n}{' (liked)' if n in LIKE else ''} | " + " | ".join(f"{rows[n][k]['score']:.2f}" for k in ORDER) + " |")
open(M.OUT / 'aspects.md', 'w').write("\n".join(out) + "\n")
print("\n".join(out))
