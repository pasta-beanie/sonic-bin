"""Learning your taste from + / - votes.

Each vote is a training example: the organism's Ears description (s4, 5 Dec: how bright,
wide, swelling, noisy, changing and loud it is, and how warm, drifting and calm the critic
found it) labelled like / dislike. A small logistic regression (strongly regularised, so a
few votes cannot make it overconfident) predicts P(you like it) for any organism.

  no votes          -> 0.5 for everything: no influence at all
  votes             -> selection leans toward predicted likes: factor 1 + weight * (p - 0.5)
  explain()         -> what it thinks you like, in words (evo/taste.md)

The gate: the model steers nothing until it has earned it. It needs at least MIN_VOTES
votes and a leave-one-out accuracy above MIN_ACCURACY; above that the weight grows with the
accuracy, up to MAX_WEIGHT at 100 %. Your votes count fully; Claude's (`by: claude`) count
CLAUDE_WEIGHT, in training and in the accuracy check;
visitors' on the bnsh.io radio (`by: visitor`) VISITOR_WEIGHT.
"""
from __future__ import annotations

import math

import numpy as np

FEATURES = ["bright", "wide", "swelling", "noisy", "changing", "loud", "warm", "drifting", "calm"]
WORDS = {"bright": ("brighter", "darker"), "wide": ("wider stereo", "narrower stereo"),
         "swelling": ("loudness that swells more", "steadier loudness"), "noisy": ("noisier", "more tonal"),
         "changing": ("a spectrum that changes faster", "a spectrum that changes slower"),
         "loud": ("louder", "quieter"), "warm": ("warmer", "cooler"),
         "drifting": ("timbre that travels further", "timbre that stays put"),
         "calm": ("calmer, fewer note starts", "busier, more note starts")}


def features(pop, gid: str):
    """The descriptor's six axes (Population.descriptor) and three of the critic's dimensions."""
    d = pop.descriptor(gid)
    if d is None:
        return None
    comp = pop.latest_prelisten(gid).get("components", {})
    return list(d) + [float(comp.get("warmth", 0.5)), float(comp.get("drift", 0.5)), float(comp.get("calm", 0.5))]


MIN_VOTES = 12
MIN_ACCURACY = 0.60
MAX_WEIGHT = 0.8
CLAUDE_WEIGHT = 0.5
KICKED_WHY = "kicked out"  # how a kick-out's vote begins its why (evo/verdicts.py)
KICK_WEIGHT = 3.0           # a kick-out on the habitat page (6 Dec): a strong dislike, three votes' worth
VISITOR_WEIGHT = 0.5        # a bnsh.io radio visitor's vote (7 Dec, evo/radio.py): counted, but it's Ben's taste
                            # the model learns; all visitors are one voter, so only the first visitor vote on an
                            # organism trains it (taste call, IDEAS)


def gate(n_votes: int, accuracy) -> float:
    """How much taste may steer selection: 0 until it predicts votes better than chance."""
    if n_votes < MIN_VOTES or accuracy is None or accuracy <= MIN_ACCURACY:
        return 0.0
    return round(MAX_WEIGHT * (accuracy - MIN_ACCURACY) / (1 - MIN_ACCURACY), 4)


class TasteModel:
    def __init__(self, l2: float = 2.0):
        self.l2 = l2
        self.w = None
        self.b = 0.0
        self.mu = None
        self.sd = None
        self.n = 0

    def fit(self, X, y, sw=None):
        X, y = np.asarray(X, float), np.asarray(y, float)
        sw = np.ones(len(y)) if sw is None else np.asarray(sw, float)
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
            g_w = Z.T @ (sw * (p - y)) + self.l2 * w
            g_b = float(np.sum(sw * (p - y))) + self.l2 * b
            W = sw * p * (1 - p)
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
        likes = []
        for name, wt in sorted(zip(FEATURES, self.w), key=lambda kv: -abs(kv[1])):
            if abs(wt) < threshold:
                continue
            up, down = WORDS[name]
            likes.append(up if wt > 0 else down)
        if not likes:
            return f"{self.n} votes so far: no clear pattern yet"
        return f"from {self.n} votes: the votes favour " + ", ".join(likes[:4])


def votes(pop):
    """(X, y, weights, ids): see examples(), which also says who gave each vote."""
    return examples(pop)[:4]


def examples(pop):
    """(X, y, weights, ids, who). Each voter's FIRST vote on each organism as a (features, label, weight) example; Claude's
    votes weigh CLAUDE_WEIGHT. Later votes on the same organism are left out: the user's own words
    (2 December), a second-hearing dislike means "heard it enough", not "bad", so it would teach
    the model that one organism is both liked and disliked. (59 % -> 63 % predicted correctly.)
    who: "user", "claude" or "visitor" for each example."""
    X, y, sw, ids, who = [], [], [], [], []
    for gid, L in pop.lineage.items():
        x = features(pop, gid)
        if x is None:
            continue
        voted = set()
        for f in L.get("fitness", []):
            if f["kind"] == "vote" and f.get("value"):
                by = f.get("by", "user")
                if by in voted:
                    continue
                voted.add(by)
                X.append(x)
                y.append(1.0 if f["value"] > 0 else 0.0)
                sw.append(CLAUDE_WEIGHT if f.get("by") == "claude"
                          else VISITOR_WEIGHT if f.get("by") == "visitor"
                          else KICK_WEIGHT if str(f.get("why", "")).startswith(KICKED_WHY) else 1.0)
                ids.append(gid)
                who.append(by if by in ("claude", "visitor") else "user")
    return X, y, sw, ids, who


def leave_one_out(X, y, sw=None, l2=2.0) -> float | None:
    """Weighted share of votes predicted correctly by a model trained without them."""
    if len(y) < 6 or len(set(y)) < 2:
        return None
    sw = [1.0] * len(y) if sw is None else list(sw)
    hits = 0.0
    for i in range(len(y)):
        keep = [j for j in range(len(y)) if j != i]
        m = TasteModel(l2).fit([X[j] for j in keep], [y[j] for j in keep], [sw[j] for j in keep])
        hits += sw[i] * int((m.predict(X[i]) >= 0.5) == (y[i] >= 0.5))
    return hits / sum(sw)


def refresh(pop) -> dict:
    """Refit from all votes, predict every living organism, gate the influence, write the summary."""
    X, y, sw, _, who = examples(pop)
    m = TasteModel().fit(X, y, sw)
    pred = {g: round(m.predict(features(pop, g)), 4) for g in pop.state["living"]}
    acc = leave_one_out(X, y, sw)
    weight = gate(len(y), acc)
    ours, theirs = who.count("claude"), who.count("visitor")     # by who voted, not by weight (the two weigh the same)
    info = {"votes": len(y), "votes_yours": who.count("user"), "votes_claude": ours, "votes_visitors": theirs,
            "summary": m.explain(),
            "pred": pred, "weight": weight, "loo_accuracy": acc}
    pop.state["taste"] = info
    pop.taste_model = m
    if acc is None:
        check = "Needs at least 6 votes, both likes and dislikes, before it can be checked."
    else:
        check = f"Checked by leaving each vote out in turn: {acc:.0%} predicted correctly (chance is about 50 %)."
    if weight > 0:
        effect = f"Influence on breeding: weight {weight:.2f} (of {MAX_WEIGHT})."
    else:
        effect = (f"Influence on breeding: none. It needs at least {MIN_VOTES} votes and more than "
                  f"{MIN_ACCURACY:.0%} predicted correctly before it can steer anything.")
    try:
        (pop.root / "taste.md").write_text(
            "# What sonic-bin thinks you like\n\n" + info["summary"] + "\n\n"
            + f"Votes: {info['votes_yours']} yours (full weight), {ours} Claude's (weight {CLAUDE_WEIGHT}), "
              f"{theirs} radio visitors' (weight {VISITOR_WEIGHT}).\n\n"
            + check + "\n\n" + effect + "\n")
    except OSError:
        pass
    return info


def factor(pop, gid: str) -> float:
    """Selection multiplier from predicted taste: 1.0 until the gate opens."""
    t = pop.state.get("taste") or {}
    w = t.get("weight", 0.0)
    if not w:
        return 1.0
    p = t.get("pred", {}).get(gid)
    if p is None:
        m = getattr(pop, "taste_model", None)
        p = m.predict(features(pop, gid)) if m is not None else 0.5
    return 1.0 + w * (p - 0.5)
