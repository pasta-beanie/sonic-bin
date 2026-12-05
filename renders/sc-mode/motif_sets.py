"""Ears' motif report on the chip version and the 14 SuperCollider sets: the same 60 s of the
four-node group, so the engine column must be identical; only the audio column may differ.

Events: the group re-rendered exactly as capture_notes.py did (same opening, seed, depth), on
the WAV clock. Stems: chip = its dry per-layer render; a set = its raw per-layer SuperCollider
channels at the gains mix_sets.py gave them. Mix: each set's mastered WAV.
"""
import glob, json, os, sys
from pathlib import Path
sys.path.insert(0, '.')
import numpy as np
from scipy.io import wavfile
from sonic_bin.config import load
from sonic_bin.ears import motifs
from sonic_bin.ears.capture import _event_dict, split_cyber
from sonic_bin.ears.features import loudness
from sonic_bin.engine import piece as P
from sonic_bin.nodes.group import NODES, build_group
from sonic_bin.nodes.evolution import opening
from sonic_bin.tools.offline import render

D = Path('renders/sc-mode'); OUT = D / 'motifs'; OUT.mkdir(exist_ok=True)
meta = json.load(open(D / 'notes.json')); NAMES, SR, SECS = meta['layers'], meta['sr'], meta['seconds']
PRE = 0.1

# --- the events, as capture_notes.py rendered them ---
cfg = load(); c = cfg['nodes']
donors = opening('chip', dict(c['donors']), rng=np.random.default_rng(int(c['seed'])))
donors['texture'] = 'c00313'
assert donors == meta['donors'], (donors, meta['donors'])
mod = build_group(donors, style='chip', gains_db=c.get('gains_db'), chord_s=float(c.get('chord_s', 300)),
                  seed=int(c['seed']), candidates={r: [] for r in ('pulse',) + NODES},
                  rate=float(c.get('evolution_rate', 0.5)), styles=c.get('styles'), order=c.get('styles_on'))
r = render(P.PieceInstance(mod, None, SR, cfg['safety']), SECS, capture_pre=False, preroll=PRE, depth=True, cfg=cfg)
start = int(PRE * SR)
ev = [_event_dict(e, start, r.latency, SR) for e in r.events]
ev, _ = split_cyber([e for e in ev if 0 <= e['t'] < SECS])
n_on = sum(1 for e in ev if e['kind'] == 'onset' and e.get('voice') != 'tone')
n_hits = sum(1 for n in meta['notes'] if n['kind'] != 'tone')
print(f"events: {n_on} note starts (notes.json: {n_hits}), {sum(1 for e in ev if e['kind'] == 'step')} steps")

L = lambda x: loudness(x, SR, SR // 10)['integrated']
chip = np.load(D / 'chip_dry_stems.npy').astype(np.float64)
N = chip.shape[1]
ref = {i: L(chip[i]) for i in range(len(NAMES)) if np.abs(chip[i]).max() > 0}


def stems_of(name):
    if name == 'chip_dry':
        return {NAMES[i]: chip[i] for i in ref}
    _, x = wavfile.read(D / f'{name}_raw.wav'); x = x.astype(np.float64)
    x = np.vstack([x, np.zeros((max(0, N - len(x)), x.shape[1]))])[:N]
    out = {}
    for i in ref:
        st = x[:, 2 * i:2 * i + 2]
        if np.abs(st).max() > 0:
            out[NAMES[i]] = st * 10 ** ((ref[i] - L(st)) / 20)      # as mix_sets.py matched it
    return out


def engine_view(E):
    """Everything the engine column says, to compare across sets."""
    return json.dumps({r: {b: [c['family'], c['motif'], c['rel']] for b, c in sorted(cs.items())}
                       for r, cs in E['cells'].items()}, sort_keys=True) + json.dumps(
        [(f['bar'], f['role'], f['what']) for f in E['changes']])


def main():
    rows, views = {}, {}
    for name in ['chip_dry'] + [f'set{i:02d}' for i in range(1, 15)]:
        _, mix = wavfile.read(D / f'{name}.wav'); mix = mix.astype(np.float64)[:N]
        E = motifs.analyse(ev, mix, SR, stems_of(name))
        Em = motifs.analyse(ev, mix, SR, None)
        (OUT / f'{name}.md').write_text(motifs.report(E, f'{name} (with stems)'))
        (OUT / f'{name}_mixonly.md').write_text(motifs.report(Em, f'{name} (mix only)'))
        views[name] = engine_view(E)
        per = {}
        for E_, tag in ((E, 'stem'), (Em, 'mix')):
            for role, cs in E_['cells'].items():
                v = [a['verdict'] for c_ in cs.values() for a in c_['audio']]
                chk = [x for x in v if x != 'not checked']
                per[(role, tag)] = (sum(x == 'supported' for x in chk), len(chk))
            # the returns of each pitched motif: supported notes in bars where it comes back
            ret = [a['verdict'] for role in ('melody', 'bass') for c_ in E_['cells'].get(role, {}).values()
                   if c_['family'] != 'first statement' for a in c_['audio']]
            per[('returns', tag)] = (sum(x == 'supported' for x in ret), sum(x != 'not checked' for x in ret))
        rows[name] = per
        print(name, 'done')

    same = len(set(views.values())) == 1
    print('\nengine column identical across all 15:', same)
    E0 = motifs.analyse(ev, mix, SR, None)
    fam = {}
    for role, cs in E0['cells'].items():
        for c_ in cs.values():
            fam[(role, c_['family'])] = fam.get((role, c_['family']), 0) + 1
    print('engine: bars', len(E0['bars']), {f"{r}:{f}": n for (r, f), n in sorted(fam.items())})
    print('changes', [(f['bar'] + 1, f['role'], f['what']) for f in E0['changes']][:20])
    like = {'set02', 'set04', 'set12'}
    roles = ['melody', 'bass', 'texture', 'pulse', 'returns']
    print('\n% of checked notes supported (stem margin | mix salience)')
    print(f"{'':10s}" + ''.join(f"{r:>16s}" for r in roles))
    for name, per in rows.items():
        cells = []
        for r in roles:
            s, n = per.get((r, 'stem'), (0, 0)); sm, nm = per.get((r, 'mix'), (0, 0))
            cells.append(f"{(100 * s / n if n else float('nan')):6.0f} |{(100 * sm / nm if nm else float('nan')):5.0f}  ")
        print(f"{name:9s}{'*' if name in like else ' '}" + ''.join(f"{x:>16s}" for x in cells))
    json.dump({k: {f"{a}|{b}": v for (a, b), v in per.items()} for k, per in rows.items()}, open(OUT / 'support.json', 'w'), indent=1)


if __name__ == '__main__':
    main()
