"""Ears feature extraction: what the sound is, measured from the audio itself.

Everything works on long captures in chunks (memory stays bounded). Time series
are reported at SERIES_HZ; onsets, partials, cuts and boundaries as lists.
"""
from __future__ import annotations

import math

import numpy as np
from scipy import signal

SERIES_HZ = 10                          # time-series resolution in features.json
FINE_HOP_S = 0.010                      # analysis hop (10 ms)
BANDS = (("sub", 20, 60), ("low", 60, 250), ("mid", 250, 2000), ("high", 2000, 14000), ("ultra", 14000, 24000))
SILENCE_DB = -60.0
EPS = 1e-12


def db(x):
    return 10 * np.log10(np.maximum(x, EPS))


# --- loudness (ITU-R BS.1770 K-weighting) ---------------------------------------------
def k_weight(x: np.ndarray, sr: int) -> np.ndarray:
    G, Q, fc = 3.999843853973347, 0.7071752369554196, 1681.974450955533
    K = math.tan(math.pi * fc / sr)
    Vh, Vb = 10 ** (G / 20), (10 ** (G / 20)) ** 0.4996667741545416
    a0 = 1 + K / Q + K * K
    b1 = [(Vh + Vb * K / Q + K * K) / a0, 2 * (K * K - Vh) / a0, (Vh - Vb * K / Q + K * K) / a0]
    a1 = [1.0, 2 * (K * K - 1) / a0, (1 - K / Q + K * K) / a0]
    fc2, Q2 = 38.13547087602444, 0.5003270373238773
    K = math.tan(math.pi * fc2 / sr)
    a0 = 1 + K / Q2 + K * K
    b2 = [1.0, -2.0, 1.0]
    a2 = [1.0, 2 * (K * K - 1) / a0, (1 - K / Q2 + K * K) / a0]
    y = signal.lfilter(b1, a1, x, axis=0)
    return signal.lfilter(b2, a2, y, axis=0)


def loudness(x: np.ndarray, sr: int, hop: int) -> dict:
    kw = k_weight(x.astype(np.float64), sr)
    ms = (kw ** 2)                                   # per-sample, per-channel mean-square contributions
    cs = np.vstack([np.zeros((1, 2)), np.cumsum(ms, axis=0)])

    def window_lufs(win):
        n = len(x)
        centers = np.arange(0, n, hop)
        a = np.clip(centers - win // 2, 0, n)
        b = np.clip(centers + win // 2, 0, n)
        z = (cs[b] - cs[a]) / np.maximum(b - a, 1)[:, None]
        return -0.691 + 10 * np.log10(np.maximum(z.sum(axis=1), EPS))

    lufs_m = window_lufs(int(0.4 * sr))
    lufs_s = window_lufs(int(3.0 * sr))
    # integrated loudness with the two-stage gate (400 ms blocks, 75 % overlap)
    blk, step = int(0.4 * sr), int(0.1 * sr)
    starts = np.arange(0, max(1, len(x) - blk + 1), step)
    z = (cs[starts + min(blk, len(x))] - cs[starts]) / min(blk, len(x))
    lb = -0.691 + 10 * np.log10(np.maximum(z.sum(axis=1), EPS))
    keep = lb > -70
    integrated = None
    if keep.any():
        rel = -0.691 + 10 * np.log10(z[keep].sum(axis=1).mean()) - 10
        keep2 = keep & (lb > rel)
        if keep2.any():
            integrated = float(-0.691 + 10 * np.log10(z[keep2].sum(axis=1).mean()))
    return {"lufs_m": lufs_m, "lufs_s": lufs_s, "integrated": integrated}


# --- framed basics (10 ms) ------------------------------------------------------------
def framed(x: np.ndarray, sr: int, hop: int):
    n = len(x)
    nf = max(1, int(math.ceil(n / hop)))
    pad = np.zeros((nf * hop - n, 2), x.dtype)
    xx = np.vstack([x, pad]).reshape(nf, hop, 2).astype(np.float64)
    L, R = xx[:, :, 0], xx[:, :, 1]
    eL, eR = (L ** 2).mean(1), (R ** 2).mean(1)
    lr = (L * R).mean(1)
    M, S = (L + R) / 2, (L - R) / 2
    eM, eS = (M ** 2).mean(1), (S ** 2).mean(1)
    peak = np.abs(xx).max(axis=(1, 2))
    zero = ~np.any(xx != 0, axis=(1, 2))
    with np.errstate(invalid="ignore", divide="ignore"):
        corr = np.where((eL > 1e-14) & (eR > 1e-14), lr / np.sqrt(eL * eR), np.nan)
        pan = np.where(eL + eR > 1e-14, (eR - eL) / (eR + eL), np.nan)
        width = np.where(eM + eS > 1e-14, eS / (eM + eS), np.nan)
    return {"rms_db": db((eL + eR) / 2), "peak": peak, "corr": corr, "pan": pan, "width": width,
            "energy": (eL + eR) / 2, "zero": zero}


# --- spectrum (chunked STFT) ----------------------------------------------------------
def spectral(mono: np.ndarray, sr: int, hop: int, nfft: int = 4096, n_logbins: int = 240):
    win = np.hanning(nfft)
    f = np.fft.rfftfreq(nfft, 1 / sr)
    band = (f >= 30) & (f <= min(20000, sr / 2))
    edges = np.geomspace(20, sr / 2, n_logbins + 1)
    lb = np.clip(np.searchsorted(f, edges), 1, len(f) - 1)
    ssm_edges = np.geomspace(30, min(20000, sr / 2), 25)
    sb = np.clip(np.searchsorted(f, ssm_edges), 1, len(f) - 1)
    band_idx = [(name, (f >= lo) & (f < hi)) for name, lo, hi in BANDS]
    padded = np.concatenate([np.zeros(nfft // 2), mono, np.zeros(nfft)])
    nf = int(math.ceil(len(mono) / hop))
    out = {k: np.full(nf, np.nan) for k in ("centroid", "spread", "flatness", "rolloff", "flux")}
    out["bands"] = {name: np.zeros(nf) for name, _ in band_idx}
    logspec = np.zeros((n_logbins, nf), np.float32)
    ssm_feat = np.zeros((24, nf), np.float32)
    prev = None
    chunk = 512
    for c0 in range(0, nf, chunk):
        c1 = min(nf, c0 + chunk)
        idx = (np.arange(c0, c1) * hop)[:, None] + np.arange(nfft)[None, :]
        fr = padded[idx] * win
        mag = np.abs(np.fft.rfft(fr, axis=1)) * (2 / win.sum())
        P = mag ** 2
        Pb = P[:, band]
        fb = f[band]
        tot = Pb.sum(1)
        ok = tot > 1e-13
        with np.errstate(invalid="ignore", divide="ignore"):
            cen = (Pb * fb).sum(1) / tot
            spr = np.sqrt(np.maximum((Pb * (fb[None, :] - cen[:, None]) ** 2).sum(1) / tot, 0))
            flat = np.exp(np.log(Pb + 1e-20).mean(1)) / (Pb.mean(1) + 1e-30)
            cum = np.cumsum(Pb, 1)
            roll = fb[np.minimum((cum < 0.85 * tot[:, None]).sum(1), len(fb) - 1)]
        m = np.sqrt(Pb)
        if prev is None:
            dm = np.vstack([np.zeros((1, m.shape[1])), np.diff(m, axis=0)])
        else:
            dm = np.diff(np.vstack([prev[None, :], m]), axis=0)
        flux = np.maximum(dm, 0).sum(1) / (m.sum(1) + 1e-12)
        prev = m[-1]
        sl = slice(c0, c1)
        for k, v in (("centroid", cen), ("spread", spr), ("flatness", flat), ("rolloff", roll), ("flux", flux)):
            out[k][sl] = np.where(ok, v, np.nan)
        for name, bi in band_idx:
            out["bands"][name][sl] = P[:, bi].sum(1)
        cs = np.hstack([np.zeros((P.shape[0], 1)), np.cumsum(P, 1)])
        wide = (lb[1:] - lb[:-1]) >= 2
        mean_bins = (np.maximum(cs[:, lb[1:]] - cs[:, lb[:-1]], 0) / np.maximum(lb[1:] - lb[:-1], 1))
        # low frequencies: log bins are narrower than FFT bins, so interpolate instead
        # (averaging there paints false horizontal lines)
        centres = np.sqrt(edges[1:] * edges[:-1])
        interp = np.stack([np.interp(centres, f, row) for row in P])
        logspec[:, sl] = np.where(wide[None, :], mean_bins, interp).T
        ssm_feat[:, sl] = np.log10(np.maximum(cs[:, sb[1:]] - cs[:, sb[:-1]], 1e-14)).T
    # low frequencies again with 4x finer frequency resolution (sub sines a few Hz apart)
    centres = np.sqrt(edges[1:] * edges[:-1])
    low = centres < 250
    if low.any():
        nfl = nfft * 4
        wl = np.hanning(nfl)
        fl = np.fft.rfftfreq(nfl, 1 / sr)
        hl = hop * 2
        padl = np.concatenate([np.zeros(nfl // 2), mono, np.zeros(nfl)])
        nfl_frames = int(math.ceil(len(mono) / hl))
        kmax = int(np.searchsorted(fl, 300)) + 2
        for c0 in range(0, nfl_frames, 128):
            c1 = min(nfl_frames, c0 + 128)
            idx = (np.arange(c0, c1) * hl)[:, None] + np.arange(nfl)[None, :]
            ml = np.abs(np.fft.rfft(padl[idx] * wl, axis=1)[:, :kmax]) * (2 / wl.sum())
            PL = ml ** 2
            vals = np.stack([np.interp(centres[low], fl[:kmax], row) for row in PL])     # (frames, nlow)
            for j in range(c1 - c0):
                t0 = (c0 + j) * 2
                logspec[np.flatnonzero(low)[:, None], np.arange(t0, min(t0 + 2, nf))[None, :]] = vals[j][:, None]
    out["logspec"] = logspec
    out["logspec_freqs"] = centres
    out["ssm_feat"] = ssm_feat
    return out


# --- onsets ---------------------------------------------------------------------------------
def whiten(mono: np.ndarray, order: int = 24, block: int = 2400) -> np.ndarray:
    """Prediction residual: what the recent past could NOT predict. Sustained sines
    vanish from it; clicks and the starts of new sounds remain."""
    from scipy.linalg import solve_toeplitz
    n = len(mono)
    res = np.zeros(n)
    prev = np.zeros(order)
    for b0 in range(0, n, block):
        seg = mono[b0:b0 + block]
        if len(seg) <= order * 2 or not np.any(seg):
            res[b0:b0 + len(seg)] = seg
            prev = np.concatenate([prev, seg])[-order:]
            continue
        ctx = np.concatenate([prev, seg])
        r = np.correlate(ctx, ctx, "full")[len(ctx) - 1:len(ctx) + order]
        r[0] *= 1.0 + 1e-6
        try:
            a = solve_toeplitz(r[:order], r[1:order + 1])
        except Exception:
            a = np.zeros(order)
        pred = signal.lfilter(np.concatenate([[0], a]), [1.0], ctx)[order:]
        res[b0:b0 + len(seg)] = seg - pred
        prev = ctx[-order:]
    return res


def detect_onsets(x: np.ndarray, sr: int) -> np.ndarray:
    """Onset sample positions from two detectors:
    impulses in the prediction residual (single-sample clicks, even under loud
    sustained tones; also the first sample of noise bursts), and energy jumps on
    2.5 ms frames (tones, swells). Impulse positions are exact; energy onsets are
    refined to 0.5 ms."""
    mono = x.astype(np.float64).mean(axis=1)
    n = len(mono)
    hop = 120
    nf = n // hop
    if nf < 8:
        return np.array([], np.int64)
    # 1. impulses in the residual
    r = whiten(mono)
    r2 = r ** 2
    w = int(0.004 * sr)
    cs = np.concatenate([[0], np.cumsum(r2)])
    idx = np.arange(n)
    lo = np.clip(idx - w, 0, n)
    local = (cs[idx] - cs[lo]) / np.maximum(idx - lo, 1)           # the 4 ms BEFORE each sample
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = r2 / (local + 1e-14)
    imp = np.flatnonzero((ratio > 40) & (np.abs(r) > 3e-3))
    # an onset adds energy; a sound that stops is just as unpredictable, so drop the ends
    if len(imp):
        # compared above 300 Hz, so slow swells of low tones don't hide clicks
        hp = signal.sosfilt(signal.butter(2, 300, btype="highpass", fs=sr, output="sos"), mono)
        e2 = np.concatenate([[0], np.cumsum(hp ** 2)])
        k = 48
        before = e2[imp] - e2[np.clip(imp - k, 0, n)]
        after = e2[np.clip(imp + k, 0, n)] - e2[imp]
        # the energy must rise by a good part of the impulse itself (a stopping sound falls instead)
        imp = imp[(after - before) > 0.25 * r2[imp]]
    # 2. energy jumps, judged two ways so a sustained chord (whose summed waveform swells
    #    periodically) is never mistaken for attacks:
    #    above 1 kHz on 2.5 ms frames against the previous 10 ms, and
    #    broadband on 10 ms frames against the previous 80 ms
    hp = signal.sosfilt(signal.butter(4, 1000, btype="highpass", fs=sr, output="sos"), mono)
    eh = db((hp[: nf * hop].reshape(nf, hop) ** 2).mean(1))
    past_h = np.full(nf, -200.0)
    for k in range(1, 5):
        past_h[k:] = np.maximum(past_h[k:], eh[:-k])
    cand_h = np.flatnonzero(((eh - past_h) > 9) & (eh > -62))
    nb = n // 480
    eb = db((mono[: nb * 480].reshape(nb, 480) ** 2).mean(1))
    past_b = np.full(nb, -200.0)
    for k in range(1, 9):
        past_b[k:] = np.maximum(past_b[k:], eb[:-k])
    cand_b = np.flatnonzero(((eb - past_b) > 10) & (eb > -60)) * 4
    cand = np.unique(np.concatenate([cand_h, cand_b]))
    en = []
    sub = 24
    for c in cand:
        a0, a1 = max(0, (c - 5) * hop), min(n, (c + 5) * hop)       # look back one 10 ms frame
        seg = mono[a0:a1]
        k = len(seg) // sub
        if k < 2:
            continue
        ee = db((seg[: k * sub].reshape(k, sub) ** 2).mean(1))
        pre_lv = float(ee[:2].mean())
        mid = (max(pre_lv, -120) + ee.max()) / 2
        p = a0 + int(np.argmax(ee > mid)) * sub
        # an onset makes the sound louder; the end of a sound (which also sprays a little
        # high-frequency energy) makes it quieter
        before = float((mono[max(0, p - 480):p] ** 2).mean()) if p > 0 else 0.0
        after = float((mono[p:p + 480] ** 2).mean())
        if after > 1.2 * before:
            en.append(p)
    # merge: within 12 ms keep one onset, preferring an exact impulse position
    allp = sorted([(int(p), 0) for p in imp] + [(int(p), 1) for p in en])
    out = []
    gap = int(0.012 * sr)
    for p, kind in allp:
        if out and p - out[-1][0] <= gap:
            if kind == 0 and out[-1][1] == 1:
                out[-1] = (p, 0)
            continue
        out.append((p, kind))
    return np.array([p for p, _ in out], np.int64)


def classify_onsets(x: np.ndarray, sr: int, pos: np.ndarray) -> list[dict]:
    """Describe each onset by what it ADDS to what was already sounding (like an ear
    separating a new event from its background): kind (click / noise / tone),
    length, pitch, noisiness, pan and level."""
    xx = x.astype(np.float64)
    n = len(xx)
    W = int(0.02 * sr)                      # comparison window before / after the onset
    nfft = 8192
    w = np.hanning(W)
    f = np.fft.rfftfreq(nfft, 1 / sr)
    band = (f >= 30) & (f <= 20000)
    hop = max(1, sr // 1000)                # 1 ms envelope
    out = []
    for i, p in enumerate(pos):
        p = int(p)
        pre = xx[max(0, p - W):p]
        if len(pre) < W:
            pre = np.vstack([np.zeros((W - len(pre), 2)), pre])
        nxt = int(pos[i + 1]) if i + 1 < len(pos) else n
        post = xx[p:min(n, p + W)]
        post = np.vstack([post, np.zeros((W - len(post), 2))])
        # spectrum of what was added (skipping the first samples, where a click would sit)
        post_r = xx[min(n, p + 6):min(n, p + 6 + W)]
        post_r = np.vstack([post_r, np.zeros((W - len(post_r), 2))])
        sp_post = np.abs(np.fft.rfft(post_r.mean(1) * w, nfft)) ** 2
        sp_pre = np.abs(np.fft.rfft(pre.mean(1) * w, nfft)) ** 2
        add = np.maximum(sp_post - sp_pre, 0)[band]
        flat = float(np.exp(np.log(add + 1e-20).mean()) / (add.mean() + 1e-30)) if add.sum() > 0 else 0.0
        hz = float(f[band][np.argmax(add)]) if add.sum() > 0 else None
        # excess energy envelope (1 ms) after the onset, until the next onset or 0.5 s
        bg = (pre ** 2).mean()
        seg = xx[p:min(nxt, p + int(0.5 * sr))]
        k = max(1, len(seg) // hop)
        env = (seg[: k * hop].reshape(k, -1, 2) ** 2).mean(axis=(1, 2)) - bg if len(seg) >= hop else np.array([0.0])
        env = np.maximum(env, 0)
        pk = int(np.argmax(env)) if env.size else 0
        top = env[pk] if env.size else 0.0
        tail = np.flatnonzero(env[pk:] < 0.01 * top) if top > 0 else np.array([0])
        length = ((pk + tail[0]) * hop if len(tail) else len(seg)) / sr
        # single-sample click: the waveform's sample-to-sample jump (which smooth tones never
        # have) is concentrated in the first few samples
        m = xx.mean(1)
        d_pre = np.diff(m[max(0, p - W):p + 1])
        d_post = np.diff(m[max(0, p - 1):p + 64])
        bgd = float((d_pre ** 2).mean()) if len(d_pre) else 0.0
        ex = d_post ** 2 - 3 * bgd
        conc = float(np.maximum(ex[:4], 0).sum() / (np.maximum(ex, 0).sum() + 1e-30)) if len(ex) else 0.0
        # pan of the added energy (first 5 ms)
        a5 = xx[p:p + int(0.005 * sr)]
        b5 = pre[-int(0.005 * sr):]
        eL = max(0.0, (a5[:, 0] ** 2).sum() - (b5[:, 0] ** 2).sum())
        eR = max(0.0, (a5[:, 1] ** 2).sum() - (b5[:, 1] ** 2).sum())
        pan = (eR - eL) / (eR + eL) if eR + eL > 0 else 0.0
        if conc > 0.6 and p > 0:
            # a click's side: its own jump in each channel
            jL = float(np.abs(np.diff(xx[p - 1:p + 3, 0])).max()) ** 2
            jR = float(np.abs(np.diff(xx[p - 1:p + 3, 1])).max()) ** 2
            pan = (jR - jL) / (jR + jL) if jR + jL > 0 else 0.0
        peak = float(np.abs(xx[p:p + max(1, int(0.03 * sr))]).max())
        # does something besides a click start here? (added energy after the first 2 ms)
        later = env[2:] if len(env) > 2 else np.array([0.0])
        rest = float(later.max()) if later.size else 0.0
        has_rest = add.sum() > 0 and rest > 0.002 * max(top, 1e-12) and rest > 1e-7
        body = ("noise" if flat > 0.12 else "tone") if has_rest else None
        if conc > 0.6:
            kind = "click" if body is None else "click+" + body
        else:
            kind = body or ("noise" if flat > 0.12 else "tone")
        out.append({"t": round(p / sr, 5), "sample": p, "kind": kind, "length_ms": round(1000 * length, 1),
                    "hz": round(hz, 1) if (kind.endswith("tone") and hz) else None, "flatness": round(flat, 3),
                    "pan": round(float(pan), 3), "peak_db": round(20 * math.log10(max(peak, 1e-9)), 1)})
    return out


def group_partials(parts: list[dict]) -> list[dict]:
    """Merge partial tracks at the same frequency (within 2 %) into one entry with a count."""
    groups = []
    for p in sorted(parts, key=lambda d: d["hz"]):
        g = groups[-1] if groups else None
        if g and abs(p["hz"] - g["hz"]) <= 0.02 * g["hz"]:
            g["count"] += 1
            g["total_s"] += p["end_s"] - p["start_s"]
            g["level_db"] = max(g["level_db"], p["level_db"])
            g["first_s"] = min(g["first_s"], p["start_s"])
        else:
            groups.append({"hz": p["hz"], "count": 1, "total_s": p["end_s"] - p["start_s"],
                           "level_db": p["level_db"], "first_s": p["start_s"]})
    for g in groups:
        g["total_s"] = round(g["total_s"], 2)
    groups.sort(key=lambda g: -g["total_s"] * 10 ** (g["level_db"] / 20))
    return groups


def fuse_trains(on: list[dict], max_ioi: float = 0.05, min_count: int = 4) -> list[dict]:
    """Onsets closer than 50 ms in a regular run fuse perceptually (above ~20/s a click
    train is heard as one buzzing event with a pitch). Replace each such run by one
    'train' onset: rate in hz, length = its span."""
    out = []
    i = 0
    n = len(on)
    while i < n:
        j = i
        while j + 1 < n and on[j + 1]["t"] - on[j]["t"] <= max_ioi:
            j += 1
        run = on[i:j + 1]
        if len(run) >= min_count:
            ioi = np.diff([o["t"] for o in run])
            if np.std(ioi) / (np.mean(ioi) + 1e-12) < 0.35:
                first = dict(run[0])
                first.update(kind="train", hz=round(1 / float(np.median(ioi)), 1),
                             length_ms=round(1000 * (run[-1]["t"] - run[0]["t"] + np.median(ioi)), 1),
                             members=len(run))
                out.append(first)
                i = j + 1
                continue
        out.extend(run)
        i = j + 1
    return out


def rhythm(onset_t: np.ndarray, duration: float) -> dict:
    res = 0.005
    nb = int(duration / res) + 1
    train = np.zeros(nb)
    if len(onset_t):
        train[np.clip((onset_t / res).astype(int), 0, nb - 1)] = 1.0
    ioi = np.diff(onset_t) if len(onset_t) > 1 else np.array([])
    out = {"count": int(len(onset_t)), "per_second": len(onset_t) / max(duration, 1e-9)}
    if len(ioi):
        out["ioi_median_ms"] = float(1000 * np.median(ioi))
        out["ioi_cv"] = float(np.std(ioi) / (np.mean(ioi) + 1e-12))
        bins = np.geomspace(0.005, 8.0, 49)
        h, _ = np.histogram(ioi, bins)
        out["ioi_hist"] = {"edges_s": bins.tolist(), "counts": h.tolist()}
        p = h / max(h.sum(), 1)
        ent = -(p[p > 0] * np.log(p[p > 0])).sum() / math.log(len(bins) - 1)
        out["ioi_entropy"] = float(ent)
    # periodicity: autocorrelation of the onset train (smoothed by 10 ms)
    if len(onset_t) > 3:
        tr = np.convolve(train, np.hanning(5), mode="same") - train.mean()
        F = np.fft.rfft(tr, 2 * nb)
        ac = np.fft.irfft(F * np.conj(F))[:nb]
        ac = ac / (ac[0] + 1e-12)
        lags = np.arange(nb) * res
        m = (lags >= 0.05) & (lags <= min(4.0, duration / 2))
        if m.any():
            idx = np.flatnonzero(m)
            pk, _ = signal.find_peaks(ac[idx], distance=4)
            pk = idx[pk]
            pk = pk[np.argsort(ac[pk])[::-1]][:5]
            out["periods"] = [{"lag_s": round(float(lags[k]), 4), "strength": round(float(ac[k]), 3),
                               "per_minute": round(60 / lags[k], 1)} for k in pk]
            out["regularity"] = float(max(0.0, ac[pk[0]])) if len(pk) else 0.0
            ac_t = np.arange(0, min(4.0, duration / 2), 0.02)
            out["autocorr"] = {"lag_s": ac_t.tolist(), "value": np.interp(ac_t, lags, ac).tolist()}
    density_t = np.arange(0, duration, 1 / SERIES_HZ)
    out["density_series"] = (np.searchsorted(onset_t, density_t + 0.5) - np.searchsorted(onset_t, density_t - 0.5)
                             ).astype(float).tolist() if len(onset_t) else [0.0] * len(density_t)
    return out


# --- pitch -----------------------------------------------------------------------------------
def partials(mono: np.ndarray, sr: int, nfft: int = 16384, hop: int = 2400, max_peaks: int = 12) -> list[dict]:
    """Sinusoidal partial tracking: steady sine content as tracks with frequency and level."""
    win = np.hanning(nfft)
    f_res = sr / nfft
    padded = np.concatenate([np.zeros(nfft // 2), mono, np.zeros(nfft)])
    nf = int(math.ceil(len(mono) / hop))
    tracks, active = [], []
    for c0 in range(0, nf, 64):
        c1 = min(nf, c0 + 64)
        idx = (np.arange(c0, c1) * hop)[:, None] + np.arange(nfft)[None, :]
        mag = np.abs(np.fft.rfft(padded[idx] * win, axis=1)) * (2 / win.sum())
        mdb = 20 * np.log10(np.maximum(mag, 1e-10))
        for r in range(mdb.shape[0]):
            fi = c0 + r
            row = mdb[r]
            top = row.max()
            pk, _ = signal.find_peaks(row, height=max(top - 50, -90), distance=3)
            if len(pk):
                med = signal.medfilt(row, 65)[pk] if len(row) > 65 else np.median(row)
                pk = pk[row[pk] > med + 18]
                pk = pk[np.argsort(row[pk])[::-1][:max_peaks]]
            peaks = []
            for k in pk:
                if 1 <= k < len(row) - 1:
                    a, b, c = row[k - 1], row[k], row[k + 1]
                    d = 0.5 * (a - c) / (a - 2 * b + c + 1e-12)
                    peaks.append(((k + d) * f_res, b - 0.25 * (a - c) * d))
            used = set()
            for tr in active:
                best, bd = None, None
                for j, (hz, lv) in enumerate(peaks):
                    if j in used:
                        continue
                    dist = abs(hz - tr["f"][-1])
                    if dist <= max(6.0, 0.015 * hz) and (bd is None or dist < bd):
                        best, bd = j, dist
                if best is not None:
                    used.add(best)
                    tr["f"].append(peaks[best][0])
                    tr["db"].append(peaks[best][1])
                    tr["last"] = fi
            for j, (hz, lv) in enumerate(peaks):
                if j not in used and 20 <= hz <= sr / 2:
                    active.append({"start": fi, "last": fi, "f": [hz], "db": [lv]})
            still = []
            for tr in active:
                (still if fi - tr["last"] <= 1 else tracks).append(tr)
            active = still
    tracks += active
    out = []
    for tr in tracks:
        if len(tr["f"]) >= 3:
            fz = np.array(tr["f"])
            out.append({"hz": round(float(np.median(fz)), 2), "start_s": round(tr["start"] * hop / sr, 3),
                        "end_s": round((tr["last"] + 1) * hop / sr, 3), "level_db": round(float(np.max(tr["db"])), 1),
                        "glide_hz": round(float(fz[-1] - fz[0]), 2), "frames": len(fz)})
    out.sort(key=lambda d: (-(d["end_s"] - d["start_s"]) * 10 ** (d["level_db"] / 20)))
    return out


def beating(mono: np.ndarray, sr: int, hz: float, t0: float = 0.0, t1: float | None = None) -> dict:
    """Amplitude modulation (beating) of the content around hz, measured only while
    that tone is sounding [t0, t1]: rate (Hz), depth (0-1), and whether the pulse is
    a clear regular peak (not just a tone coming and going)."""
    a = int(t0 * sr)
    b = int((t1 if t1 is not None else len(mono) / sr) * sr)
    seg = mono[a:b]
    bw = max(10.0, 0.03 * hz)
    lo, hi = max(5.0, hz - bw), min(sr / 2 * 0.98, hz + bw)
    sos = signal.butter(4, [lo, hi], btype="bandpass", fs=sr, output="sos")
    q = sr // 100
    if len(seg) < 3 * sr:
        return {"hz": round(hz, 1), "rate": None, "depth": 0.0, "clear": False}
    env = np.abs(signal.hilbert(signal.sosfiltfilt(sos, seg)))
    k = len(env) // q
    env = env[: k * q].reshape(k, q).mean(1)[20:-20]
    depth = float((np.percentile(env, 98) - np.percentile(env, 2)) / (np.percentile(env, 98) + 1e-12))
    e = env - env.mean()
    spec = np.abs(np.fft.rfft(e * np.hanning(len(e)), 8 * len(e)))
    fr = np.fft.rfftfreq(8 * len(e), 0.01)
    m = (fr > 0.3) & (fr < 20)
    j = int(np.argmax(spec[m]))
    rate = float(fr[m][j])
    clear = bool(spec[m][j] > 6 * np.median(spec[m]) and rate * (len(seg) / sr) >= 1.5 and depth >= 0.15)
    return {"hz": round(hz, 1), "rate": round(rate, 3), "depth": round(depth, 3), "clear": clear}


# --- silence ---------------------------------------------------------------------------------
def silences(x: np.ndarray, sr: int, rms_db: np.ndarray, hop: int) -> dict:
    nz = np.any(x != 0, axis=1)
    d = np.diff(np.concatenate([[1], nz.astype(np.int8), [1]]))
    starts, ends = np.flatnonzero(d == -1), np.flatnonzero(d == 1)
    cuts = [{"t": round(s / sr, 4), "ms": round(1000 * (e - s) / sr, 2)} for s, e in zip(starts, ends)
            if e - s >= int(0.005 * sr) and s > 0 and e < len(x)]
    quiet = rms_db < SILENCE_DB
    dq = np.diff(np.concatenate([[0], quiet.astype(np.int8), [0]]))
    qs, qe = np.flatnonzero(dq == 1), np.flatnonzero(dq == -1)
    gaps = [{"t": round(a * hop / sr, 3), "ms": round(1000 * (b - a) * hop / sr, 1)} for a, b in zip(qs, qe)
            if (b - a) * hop / sr >= 0.1]
    return {"ratio": float(quiet.mean()), "digital_silence_ratio": float((~nz).mean()), "cuts": cuts, "gaps": gaps}


# --- structure ---------------------------------------------------------------------------------
def structure(ssm_feat: np.ndarray, onset_t: np.ndarray, hop_s: float, duration: float, step_s: float = 0.25):
    """Self-similarity of 0.25 s frames (spectral shape + onset density): novelty,
    boundaries, repetition, and the lags at which the sound repeats."""
    per = max(1, int(round(step_s / hop_s)))
    nf = ssm_feat.shape[1] // per
    if nf < 8:
        return {"ssm": [], "novelty": [], "boundaries": [], "repetition": None, "repeat_lags": []}
    F = ssm_feat[:, : nf * per].reshape(24, nf, per).mean(2)
    dens = np.histogram(onset_t, bins=nf, range=(0, nf * step_s))[0].astype(float)
    F = np.vstack([F, np.log1p(dens)[None, :] * 2])
    F = (F - F.mean(1, keepdims=True)) / (F.std(1, keepdims=True) + 1e-6)
    Fn = F / (np.linalg.norm(F, axis=0, keepdims=True) + 1e-9)
    S = Fn.T @ Fn
    # smooth along the diagonals (1 s): repeated passages show as clean lines, not speckle
    L = 4
    Sd = np.zeros_like(S)
    cnt = np.zeros_like(S)
    for d in range(L):
        Sd[: nf - d, : nf - d] += S[d:, d:]
        cnt[: nf - d, : nf - d] += 1
    S = Sd / np.maximum(cnt, 1)
    kw = 8
    g = np.outer(signal.windows.gaussian(2 * kw, kw / 2), signal.windows.gaussian(2 * kw, kw / 2))
    chk = np.sign(np.outer(np.r_[-np.ones(kw), np.ones(kw)], np.r_[-np.ones(kw), np.ones(kw)])) * g
    Sp = np.pad(S, kw, mode="edge")
    nov = np.array([(Sp[i:i + 2 * kw, i:i + 2 * kw] * chk).sum() for i in range(nf)])
    nov = np.maximum(nov, 0)
    nov[:kw // 2] = 0                                   # edges: padding, not real change
    nov[nf - kw // 2:] = 0
    nov = nov / (nov.max() + 1e-9)
    pk, _ = signal.find_peaks(nov, height=max(0.3, nov.mean() + 1.5 * nov.std()), distance=int(2 / step_s))
    edge = int(round(1.0 / step_s))
    pk = pk[(pk >= edge) & (pk < nf - edge)]          # the start and end of a capture are not changes
    far = int(round(2.0 / step_s))
    rep = []
    for i in range(nf):
        mask = np.abs(np.arange(nf) - i) >= far
        if mask.any():
            rep.append(S[i, mask].max())
    lag_profile = np.array([np.diag(S, k).mean() for k in range(1, nf // 2)]) if nf > 6 else np.array([])
    lags = []
    if len(lag_profile) > 3:
        lp, _ = signal.find_peaks(lag_profile, distance=2)
        lp = lp[np.argsort(lag_profile[lp])[::-1]][:4]
        lags = [{"lag_s": round((k + 1) * step_s, 2), "similarity": round(float(lag_profile[k]), 3)} for k in lp]
    return {"ssm": S.astype(np.float32), "step_s": step_s, "novelty": nov, "boundaries": [round(p * step_s, 2) for p in pk],
            "repetition": float(np.mean(rep)) if rep else None, "repeat_lags": lags,
            "lag_profile": lag_profile.tolist()}


# --- everything --------------------------------------------------------------------------------
def analyse(x: np.ndarray, sr: int, events: list | None = None) -> dict:
    x = np.asarray(x, np.float32)
    n = len(x)
    dur = n / sr
    hop = int(round(FINE_HOP_S * sr))
    # long captures: coarser spectral hop so memory and time stay bounded
    spec_hop = hop * max(1, int(math.ceil(n / hop / 20000)))
    mono = x.astype(np.float64).mean(axis=1)

    fr = framed(x, sr, hop)
    # stereo image is judged above 120 Hz: hearing barely localises bass, and slow
    # bass swells would otherwise swamp the picture
    hpx = signal.sosfilt(signal.butter(2, 120, btype="highpass", fs=sr, output="sos"), x.astype(np.float64), axis=0)
    fr_hp = framed(hpx, sr, hop)
    for key in ("corr", "pan", "width"):
        fr[key] = fr_hp[key]
    fr["stereo_energy"] = fr_hp["energy"]
    ld = loudness(x, sr, hop)
    sp = spectral(mono, sr, spec_hop)
    on_pos = detect_onsets(x, sr)
    raw_on = classify_onsets(x, sr, on_pos)
    on = fuse_trains(raw_on)
    on_t = np.array([o["t"] for o in on])
    raw_t = on_pos / sr
    rh = rhythm(on_t, dur)
    parts = partials(mono, sr)
    beats = []
    for p in sorted(parts, key=lambda d: -(d["end_s"] - d["start_s"]))[:8]:
        if p["end_s"] - p["start_s"] >= 3.0 and p["level_db"] > -60:
            if all(abs(p["hz"] - b["hz"]) > max(10, 0.03 * p["hz"]) for b in beats):
                bt = beating(mono, sr, p["hz"], p["start_s"], p["end_s"])
                if bt["clear"]:
                    beats.append(bt)
    sil = silences(x, sr, fr["rms_db"], hop)
    st = structure(sp["ssm_feat"], on_t, spec_hop / sr, dur)

    # --- series at SERIES_HZ ---
    per = int(round(1 / SERIES_HZ / FINE_HOP_S))
    k = len(fr["rms_db"]) // per

    def ds_energy(e):
        return db(e[: k * per].reshape(k, per).mean(1))

    def ds_mean(v, weights=None):
        v = v[: k * per].reshape(k, per)
        if weights is None:
            return np.nanmean(np.where(np.isfinite(v), v, np.nan), axis=1) if np.isfinite(v).any() else np.full(k, np.nan)
        w = weights[: k * per].reshape(k, per)
        with np.errstate(invalid="ignore"):
            num = np.nansum(np.where(np.isfinite(v), v * w, 0), 1)
            den = np.nansum(np.where(np.isfinite(v), w, 0), 1)
            return np.where(den > 0, num / den, np.nan)

    t_series = np.arange(k) / SERIES_HZ
    e = fr["energy"]
    sp_t = np.arange(len(sp["centroid"])) * spec_hop / sr

    def sp_series(v):
        good = np.isfinite(v)
        if not good.any():
            return np.full(k, np.nan)
        out = np.interp(t_series, sp_t[good], v[good])
        silent = np.interp(t_series, np.arange(len(fr["rms_db"])) * FINE_HOP_S, fr["rms_db"]) < -80
        out[silent] = np.nan
        return out

    series = {
        "t": t_series,
        "rms_db": ds_energy(e),
        "peak_db": 20 * np.log10(np.maximum(fr["peak"][: k * per].reshape(k, per).max(1), 1e-9)),
        "lufs_m": ld["lufs_m"][: k * per : per][:k],
        "lufs_s": ld["lufs_s"][: k * per : per][:k],
        "centroid": sp_series(sp["centroid"]),
        "spread": sp_series(sp["spread"]),
        "flatness": sp_series(sp["flatness"]),
        "rolloff": sp_series(sp["rolloff"]),
        "flux": sp_series(sp["flux"]),
        "density": np.array(rh["density_series"][:k]),
        "width": ds_mean(fr["width"], fr["stereo_energy"]),
        "corr": ds_mean(fr["corr"], fr["stereo_energy"]),
        "pan": ds_mean(fr["pan"], fr["stereo_energy"]),
        "novelty": np.interp(t_series, np.arange(len(st["novelty"])) * st.get("step_s", 0.25), st["novelty"])
        if len(st["novelty"]) else np.zeros(k),
    }
    for name, _, _ in BANDS:
        b = sp["bands"][name]
        series["band_" + name] = np.interp(t_series, sp_t, db(b))

    # --- summary ---
    tot_e = float(e.mean())
    peak = float(np.abs(x).max()) if n else 0.0
    band_tot = {name: float(np.nansum(sp["bands"][name])) for name, _, _ in BANDS}
    bsum = sum(band_tot.values()) + 1e-30
    def wmean(v, weight=None):
        ww = e if weight is None else weight
        ww = ww / (ww.sum() + 1e-30)
        good = np.isfinite(v)
        return float((v[good] * ww[: len(v)][good]).sum() / (ww[: len(v)][good].sum() + 1e-30)) if good.any() else None

    # timbre is only judged while something is audible (not in near-silence between sounds)
    sp_rms = np.interp(sp_t, np.arange(len(fr["rms_db"])) * FINE_HOP_S + FINE_HOP_S / 2, fr["rms_db"])
    audible = sp_rms > SILENCE_DB

    def aud_median(v):
        g = np.isfinite(v) & audible
        return float(np.median(v[g])) if g.any() else None

    def aud_mean(v):
        g = np.isfinite(v) & audible
        return float(np.mean(v[g])) if g.any() else None

    # stereo flips: the stereo image changes and STAYS changed (1 s before vs 1 s after)
    c = np.nan_to_num(series["corr"], nan=1.0)
    pn = np.nan_to_num(series["pan"], nan=0.0)
    flips = []
    win = 2 * SERIES_HZ
    score = np.zeros(k)
    for i in range(win, k - win):
        dc = abs(c[i:i + win].mean() - c[i - win:i].mean())
        dp = abs(pn[i:i + win].mean() - pn[i - win:i].mean())
        score[i] = max(dc, dp)
    if k > 2 * win:
        pk, _ = signal.find_peaks(score, height=0.3, distance=win)
        flips = [round(float(t_series[i]), 2) for i in pk]

    summary = {
        "duration_s": dur,
        "loudness": {"rms_db": 10 * math.log10(max(tot_e, EPS)), "peak_db": 20 * math.log10(max(peak, 1e-9)),
                     "crest_db": 20 * math.log10(max(peak, 1e-9)) - 10 * math.log10(max(tot_e, EPS)),
                     "lufs_integrated": ld["integrated"],
                     "lufs_s_range": [float(np.nanpercentile(series["lufs_s"], 10)),
                                      float(np.nanpercentile(series["lufs_s"], 95))] if k else None},
        "spectrum": {"centroid_hz": wmean(np.interp(np.arange(len(e)) * FINE_HOP_S, sp_t, np.nan_to_num(sp["centroid"]))),
                     "centroid_median_hz": aud_median(sp["centroid"]),
                     "flatness_median": aud_median(sp["flatness"]),
                     "rolloff_median_hz": aud_median(sp["rolloff"]),
                     "flux_mean": aud_mean(sp["flux"]),
                     "audible_ratio": float(audible.mean()) if len(audible) else 0.0,
                     "bands_share": {name: band_tot[name] / bsum for name in band_tot}},
        "rhythm": {k2: v for k2, v in rh.items() if k2 not in ("density_series", "autocorr", "ioi_hist")},
        "onset_kinds": {kind: sum(1 for o in on if o["kind"] == kind)
                        for kind in ("click", "click+tone", "click+noise", "tone", "noise", "train")},
        "pitch": {"partials": group_partials(parts)[:12], "tracks": len(parts), "beating": beats},
        "stereo": {"width": wmean(fr["width"], fr["stereo_energy"]), "correlation": wmean(fr["corr"], fr["stereo_energy"]),
                   "pan": wmean(fr["pan"], fr["stereo_energy"]),
                   "onset_pans": {"left": sum(1 for o in on if o["pan"] < -0.6),
                                  "centre": sum(1 for o in on if -0.6 <= o["pan"] <= 0.6),
                                  "right": sum(1 for o in on if o["pan"] > 0.6)},
                   "flips": flips},
        "silence": sil,
        "structure": {"repetition": st["repetition"], "boundaries": st["boundaries"], "repeat_lags": st["repeat_lags"]},
    }
    summary["raw_onsets"] = len(raw_on)
    if events is not None:
        summary["cause_effect"] = cause_effect(events, raw_t)
    return {"summary": summary, "series": series, "onsets": on, "rhythm_detail": rh, "structure_detail": st,
            "logspec": sp["logspec"], "logspec_freqs": sp["logspec_freqs"], "logspec_hop_s": spec_hop / sr}


def cause_effect(events: list, onset_t: np.ndarray, tol: float = 0.015) -> dict:
    """Scheduled sounds vs heard onsets, per layer."""
    sched = [e for e in events if e["kind"] == "onset" and e.get("voice") != "tone"]
    per = {}
    heard_total = 0
    for e in sched:
        name = e.get("layer_name", str(e.get("layer")))
        d = per.setdefault(name, {"scheduled": 0, "heard": 0})
        d["scheduled"] += 1
        if len(onset_t):
            j = np.searchsorted(onset_t, e["t"])
            near = min(abs(onset_t[min(j, len(onset_t) - 1)] - e["t"]), abs(onset_t[max(j - 1, 0)] - e["t"]))
            if near <= tol:
                d["heard"] += 1
                heard_total += 1
    secs = [{"t": round(e["t"], 2), "name": e["name"]} for e in events if e["kind"] == "section"]
    pieces = [{"t": round(e["t"], 2), "name": e["name"], "seed": e["seed"], "bpm": e["bpm"]}
              for e in events if e["kind"] == "piece"]
    cuts = [round(e["t"], 3) for e in events if e["kind"] == "cut" and e.get("on") == 1]
    return {"scheduled": len(sched), "heard_as_onsets": heard_total, "per_layer": per, "sections": secs,
            "pieces": pieces, "scheduled_cuts": cuts}
