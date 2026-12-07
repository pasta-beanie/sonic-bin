"""Liner notes for a four (7 Dec): one plain line saying what four organisms play together, written
from their genes alone.

No audio is read and nothing is rendered or measured: it costs the Pi nothing (no Ears run, no
heat). Each organism speaks only for the part it plays: the drone organism's key and drone genes, the
pad organism's pad genes, and so on. Plain and short: what is there, no praise.

  line(genomes, silent)   genomes: part -> the genome of the organism playing it; silent: part ->
                          what plays in its place if the part makes no sound in the world (it is
                          then left out of the line). Returns one sentence, at most MAX characters.

    "A low, warm drone in lydian, a soft, slow pad, reversed shimmering clouds and now and then
     a bell."
"""
from __future__ import annotations

MAX = 160
ROLES = ("drone", "pad", "texture", "accents")


def _f(d: dict, key: str, default: float = 0.0) -> float:
    try:
        return float(d.get(key, default))
    except (TypeError, ValueError):
        return default


def _join(words: list) -> str:
    return ", ".join(w for w in words if w)


def drone(g: dict) -> str:
    t, d = g.get("tuning", {}) or {}, g.get("drone", {}) or {}
    hz = _f(t, "root_hz") * (2 if int(_f(d, "octave")) >= 1 else 1)
    words = ["deep" if hz and hz < 55 else "low" if hz < 90 else "higher"]
    if _f(d, "warmth") >= 0.5:
        words.append("warm")
    if _f(d, "drift_cents") >= 10:
        words.append("slowly drifting")
    out = f"a {_join(words)} drone"
    if t.get("mode"):
        out += f" in {t['mode']}"
    return out


def pad(g: dict) -> str:
    p = g.get("pad", {}) or {}
    src = (g.get("source") or {}).get("kind") if isinstance(g.get("source"), dict) else None
    tone = {"saw": "bright-edged", "triangle": "hollow", "sine": "soft"}.get(p.get("wave"), "")
    if src:
        tone = ""                                   # a newer pad voice: its wave gene does not say how it sounds
    if tone == "bright-edged" and _f(p, "bright", 0.5) < 0.25:
        tone = "muted"
    words = [tone, "slow" if _f(p, "attack_s") >= 8 else "", "wide" if _f(p, "width") >= 0.8 and not tone == "soft" else ""]
    words = [w for w in words if w][:2]
    return f"a {_join(words)} pad" if words else "a pad"


def texture(g: dict) -> str:
    x = g.get("texture", {}) or {}
    grain = _f(x, "grain_ms", 120)
    words = ["reversed" if x.get("reverse") else "",
             "shimmering" if _f(x, "shimmer") >= 0.5 else "",
             "fine-grained" if grain < 70 else "long-grained" if grain > 220 else ""]
    words = [w for w in words if w][:2]
    out = " ".join(words) + " clouds" if words else "grain clouds"
    if x.get("field") and _f(x, "field_level") > 0:     # the recording's name stays private: it is Ben's file name
        out += " over a field recording"
    return out


def accents(g: dict) -> str:
    a = g.get("accents", {}) or {}
    per = _f(a, "per_min")
    one = {"bell": "a bell", "pluck": "a plucked note", "swell": "a soft swell"}.get(a.get("timbre"), "a note")
    many = {"bell": "bells", "pluck": "plucked notes", "swell": "soft swells"}.get(a.get("timbre"), "notes")
    if per <= 0 or _f(a, "level", 0.1) <= 0:
        return ""
    if per < 1.0:
        return f"now and then {one}"
    if per < 3.0:
        return f"sparse {many}"
    return f"frequent {many}"


WORDS = {"drone": drone, "pad": pad, "texture": texture, "accents": accents}


def line(genomes: dict, silent: dict | None = None) -> str:
    """One sentence for the four. A part with no genome, or that makes no sound here, is left out."""
    silent = silent or {}
    bits = []
    for role in ROLES:
        g = genomes.get(role)
        if not g or silent.get(role):
            continue
        try:
            w = WORDS[role](g)
        except Exception:                           # an odd genome never stops a four from going on air
            w = ""
        if w:
            bits.append(w)
    if not bits:
        return ""
    text = bits[0] if len(bits) == 1 else ", ".join(bits[:-1]) + " and " + bits[-1]
    text = text[0].upper() + text[1:] + "."
    if len(text) > MAX:                             # too long: drop the detail after each part's first words
        text = text[:MAX - 1].rsplit(",", 1)[0].rstrip() + "."
    return text
