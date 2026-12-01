"""Learning your taste from + / - votes.

Each vote is a training example: the organism's Ears description (how loud,
bright, dense, silent, noisy, wide, repetitive, formed and structured it is)
labelled like / dislike. A small logistic regression (strongly regularised, so a
few votes cannot make it overconfident) predicts P(you like it) for any organism.

  no votes          -> 0.5 for everything: no influence at all
  votes             -> selection leans toward predicted likes: factor 1 + weight * (p - 0.5)
  explain()         -> what it thinks you like, in words (evo/taste.md)
"""
from __future__ import annotations

import math

import numpy as np

FEATURES = ["loud", "bright", "dense", "silent", "noisy", "wide", "repetitive", "formed", "structured", "sounding"]
WORDS = {"loud": ("louder", "quieter"), "bright": ("brighter", "darker"), "dense": ("denser", "sparser"),
         "silent": ("more silence", "less silence"), "noisy": ("noisier", "more tonal"),
         "wide": ("wider stereo", "narrower stereo"), "repetitive": ("more repetitive", "more varied"),
         "formed": ("clearer sections and form", "less form"), "structured": ("more structure", "less structure"),
         "sounding": ("fuller, breathing, developing sound", "thinner, static sound")}


def features(pop, gid: str):
    d = pop.descriptor(gid)
    if d is None:
        return None
    L = pop.lineage.get(gid, {})
    comp = next((f.get("components", {}) for f in L.get("fitness", []) if f["kind"] == "prelisten"), {})
    pre = [f for f in L.get("fitness", []) if f["kind"] == "prelisten"]
    snd = pre[-1].get("components", {}).get("sound", 0.5) if pre else 0.5      # latest rules
    return list(d) + [float(comp.get("form", 0.2)), float(comp.get("structure", 0.5)), float(snd)]


class TasteModel:
    def __init__(self, l2: float = 2.0):
        self.l2 = l2
        self.w = None
        self.b = 0.0
        self.mu = None
        self.sd = None
        self.n = 0

    def fit(self, X, y):
        X, y = np.asarray(X, float), np.asarray(y, float)
        self.n = len(y)
        if self.n == 0:
            self.w = None
            return self
        self.mu = X.mean(0)
        self.sd = X.std(0) + 0.05
        Z = (X - self.mu) / self.sd
        w = np.zeros(Z.shape[1])
        b = 0.0
        for _ in range(50):                                   # Newton steps on the regularised log-loss
            p = 1 / (1 + np.exp(-(Z @ w + b)))
            g_w = Z.T @ (p - y) + self.l2 * w
            g_b = float(np.sum(p - y)) + self.l2 * b
            W = p * (1 - p)
            H = Z.T @ (Z * W[:, None]) + self.l2 * np.eye(len(w))
            Hb = float(W.sum()) + self.l2
            w -= np.linalg.solve(H, g_w)
            b -= g_b / Hb
        self.w, self.b = w, b
        return self

    def predict(self, x) -> float:
        if self.w is None or x is None:
            return 0.5
        z = (np.asarray(x, float) - self.mu) / self.sd
        return float(1 / (1 + math.exp(-(z @ self.w + self.b))))

    def explain(self, threshold: float = 0.25) -> str:
        if self.w is None:
            return "no votes yet: taste has no influence"
        likes, dislikes = [], []
        for name, wt in sorted(zip(FEATURES, self.w), key=lambda kv: -abs(kv[1])):
            if abs(wt) < threshold:
                continue
            up, down = WORDS[name]
            likes.append(up if wt > 0 else down)
        if not likes:
            return f"{self.n} votes so far: no clear pattern yet"
        return f"from {self.n} votes: the votes favour " + ", ".join(likes[:4])


def votes(pop):
    """Every vote as a (features, label) example."""
    X, y, ids = [], [], []
    for gid, L in pop.lineage.items():
        x = features(pop, gid)
        if x is None:
            continue
        for f in L.get("fitness", []):
            if f["kind"] == "vote" and f.get("value"):
                X.append(x)
                y.append(1.0 if f["value"] > 0 else 0.0)
                ids.append(gid)
    return X, y, ids


def leave_one_out(X, y, l2=2.0) -> float | None:
    if len(y) < 6 or len(set(y)) < 2:
        return None
    hits = 0
    for i in range(len(y)):
        m = TasteModel(l2).fit([x for j, x in enumerate(X) if j != i], [v for j, v in enumerate(y) if j != i])
        hits += int((m.predict(X[i]) >= 0.5) == (y[i] >= 0.5))
    return hits / len(y)


def refresh(pop, weight: float = 0.8) -> dict:
    """Refit from all votes, predict every living organism, write the summary."""
    X, y, _ = votes(pop)
    m = TasteModel().fit(X, y)
    pred = {g: round(m.predict(features(pop, g)), 4) for g in pop.state["living"]}
    info = {"votes": len(y), "summary": m.explain(), "pred": pred, "weight": weight,
            "loo_accuracy": leave_one_out(X, y)}
    pop.state["taste"] = info
    pop.taste_model = m
    try:
        (pop.root / "taste.md").write_text(
            "# What sonic-bin thinks you like\n\n" + info["summary"] + "\n\n"
            + (f"Checked by leaving each vote out in turn: {info['loo_accuracy']:.0%} predicted correctly "
               f"(chance is about 50 %).\n" if info["loo_accuracy"] is not None else
               "Needs at least 6 votes, both likes and dislikes, before it can be checked.\n"))
    except OSError:
        pass
    return info


def factor(pop, gid: str) -> float:
    """Selection multiplier from predicted taste: 1.0 with no votes."""
    t = pop.state.get("taste") or {}
    p = t.get("pred", {}).get(gid)
    if p is None:
        m = getattr(pop, "taste_model", None)
        p = m.predict(features(pop, gid)) if m is not None else 0.5
    return 1.0 + t.get("weight", 0.8) * (p - 0.5)
