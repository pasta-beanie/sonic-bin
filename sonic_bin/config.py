"""Settings: the one way code reads config.toml and this machine's config.local.toml (GLOSSARY).

Every setting and its default is in DEFAULTS below, once. Nobody else writes a fallback.

  load()                 the defaults, then config.toml, then config.local.toml, checked: a section or
                         a name it doesn't know, or a value of the wrong kind, raises SettingsError
                         with one plain line (ranges are not checked)
  use(settings)          this run's settings (the app, once the command line is laid over them)
  current()              this run's settings if use() was called, else load()
  section(name, s)       one section, complete, from whole settings (None: current())
  filled(name, block)    one section, complete, from its own table (None or partial: the defaults fill it);
                         it never reads a file, so a test's table stays a test's
  population_root(s)     where the population lives ([nursery] root, in the repo)
  pi_breeds(s)           True when the Pi breeds it ([nodes] breeder = "pi")
  complete(s)            whole settings with every section filled from the defaults (no file read)
  defaults()             a copy of DEFAULTS

A world's own table ([nodes.styles.<world>]) is checked by the world (styles/base.py Style.from_block),
which follows the same rule: a name it doesn't know is an error.
"""
from __future__ import annotations

import copy
import difflib
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.toml"
LOCAL_PATH = ROOT / "config.local.toml"    # this machine's private settings (the ntfy topic): not in git,
                                           # because the repo is public; it wins over config.toml


class SettingsError(ValueError):
    """config.toml or config.local.toml holds something Settings doesn't know: one plain line."""


DEFAULTS: dict = {
    "audio": {"device": "", "samplerate": 48000, "blocksize": 512, "latency": "low"},
    "safety": {
        "limiter_ceiling_db": -1.0,
        "limiter_lookahead_ms": 1.0,
        "limiter_release_ms": 50.0,
        "extreme_freq_gain_db": -12.0,
        "high_freq_limit": 16000.0,
        "low_freq_limit": 30.0,
        "runaway_peak": 4.0,
        "startup_fade_ms": 50.0,
        "panic_fade_ms": 20.0,
        "volume_ramp_ms": 50.0,
    },
    "osc": {"enabled": True, "host": "127.0.0.1", "port": 7000, "visual_offset_ms": 0.0,
            "level_rate_hz": 60.0, "state_resend_s": 2.0, "chop_mirror": True, "chop_port": 7002, "pulse_ms": 20.0,
            "verbose": False},
    # the room and the echo (engine/depth.py plays them; a world's Space is laid over these)
    "depth": {
        "enabled": True,
        "events_db": 0.0,                   # the dry sound, as it is
        "delay_send": {"events": 0.18},     # how much of the sound goes to the delay (0-1) ...
        "reverb_send": {"events": 0.22},    # ... and to the reverb. A piece that names its parts (DEPTH_PARTS:
                                            # layer -> part) sends each part its own amount ({"drone": 0.05, ...});
                                            # "events" is everything else
        "delay_beats": 0.75,                # delay time in beats of the playing piece (0.75 = a dotted eighth),
                                            #   or (left, right) beats: an asymmetric echo
        "delay_pingpong": True,             # the echoes cross sides on each repeat
        "delay_to_reverb": 0.0,             # > 0: the echoes also go on into the reverb (echo then room, in series)
        "reverb_hpf_hz": 0.0,               # > 0: the reverb's and the echo's inputs are high-passed here (no mud
                                            # in the tail; and the low end stays the dry, mono one: Ears s4, 5 Dec)
        "delay_feedback": 0.4,              # echo regeneration (0 = one echo, 0.85 = many)
        "reverb_seconds": 3.0,              # decay time (T60)
        "delay_db": 0.0,                    # return levels
        "reverb_db": 0.0,
    },
    "td": {"enabled": True, "port": 7001, "coupling": 0.5, "loop_on": False, "wires": []},
    # the four nodes. breeder and evolution_rate: config.toml's values (8 Dec: the code's own fallbacks said
    # "local" and 0.5). gains_db and styles: None = nothing laid over the world
    "nodes": {"style": "ambient", "seed": 1, "donors": {}, "opening": "population", "gains_db": None,
              "evolution_rate": 0.7, "evolve": True, "breeder": "pi", "pull_min": 10.0, "combo_votes": 2,
              "styles": None},
    # the breeder (evo/breeder.py). prelisten_s and quick_s: config.toml's values (8 Dec: three places
    # in the code said 40 / 70 / 70 and 8 / 10 / 8)
    "evolution": {"population": 16, "workers": 2, "duty": 0.5,
                  "max_disk_mb": 300.0, "min_fitness": 0.3, "interval_s": 2.0, "crossover": 0.35, "tournament": 3,
                  "seed": 1, "prelisten_s": 70.0, "quick_s": 10.0, "fresh_blood_every": 50,
                  "adaptive_mutation": True, "curious_every": 0},
    "web": {"port": 8765, "open_browser": True, "quit_when_closed": True},
    "steward": {"mode": "off", "seed": 1, "homeostat": False},
    # votes as weather (evo/nutrients.py): a dry run only; every number is a proposal until Ben's yes
    "nutrients": {"mode": "off", "weights": {"user": 1.0, "visitor": 0.5, "claude": 0.0}, "visitor_cap": 2.0,
                  "half_life_d": 3.0, "ration": 1.0, "kin": 0.85, "reach": 24, "dislike_spread": 0.5,
                  "dormant_below": 0.25, "wake_above": 0.5},
    "nursery": {"root": "evo/styles/ambient", "workers": 2, "duty": 0.5, "checkpoint_h": 24.0, "pause_c": 80.0,
                "resume_c": 70.0, "min_free_gb": 4.0, "max_disk_mb": 20000.0, "ntfy_topic": "", "host": "bencpi@raspberrypi.local",
                "path": "~/sonic-bin"},
    "clips": {"port": 8770},                # the Pi pages' port (the section's name is from the clip page, gone 7 Dec)
    "dreams": {"page": "renders/dreams-page"},
    # the bnsh.io radio (evo/radio.py, ADR 0002). origins: [] = the radio's own list (radio.ORIGINS)
    "radio": {"host": "127.0.0.1", "port": 8771, "page": "renders/radio", "target": 10, "per_run": 1, "origins": []},
}

# kinds a default can't say by itself
KINDS: dict = {
    ("audio", "latency"): (str, int, float),            # "low", "high" or seconds
    ("depth", "delay_beats"): (int, float, list),       # beats, or [left, right]
    ("nodes", "gains_db"): (dict,),
    ("nodes", "styles"): (dict,),
}
CHOICES: dict = {
    ("nodes", "breeder"): ("pi", "local"),
    ("nodes", "opening"): ("population", "donors"),
    ("steward", "mode"): ("off", "shadow", "act"),
    ("nutrients", "mode"): ("off",),            # "on" does not exist yet: the nursery uses the field only on Ben's yes
}
_WORDS = {bool: "true or false", int: "a whole number", float: "a number", str: "text", dict: "a table", list: "a list"}

_used: dict | None = None


def _kinds(section: str, name: str) -> tuple:
    if (section, name) in KINDS:
        return KINDS[(section, name)]
    d = DEFAULTS[section][name]
    return (int, float) if isinstance(d, float) else (type(d),)


def _near(word: str, among) -> str:
    close = difflib.get_close_matches(word, list(among), n=1)
    return f' (did you mean "{close[0]}"?)' if close else ""


def check(user: dict, where: str = "config.toml") -> None:
    """Raise SettingsError for the first thing in a settings file that Settings doesn't know."""
    for section, values in user.items():
        if section not in DEFAULTS:
            raise SettingsError(f"{where}: there is no section [{section}]{_near(section, DEFAULTS)}")
        if not isinstance(values, dict):
            raise SettingsError(f"{where}: [{section}] must be a section, not a single value")
        for name, v in values.items():
            if name not in DEFAULTS[section]:
                raise SettingsError(f'{where}: [{section}] has no setting "{name}"{_near(name, DEFAULTS[section])}')
            kinds = _kinds(section, name)
            if not isinstance(v, kinds) or (isinstance(v, bool) and bool not in kinds):
                want = " or ".join(dict.fromkeys(_WORDS[k] for k in kinds if not (k is int and float in kinds)))
                raise SettingsError(f"{where}: [{section}] {name} must be {want}, not {v!r}")
            among = CHOICES.get((section, name))
            if among and v not in among:
                raise SettingsError(f"{where}: [{section}] {name} must be "
                                    + " or ".join(f'"{a}"' for a in among) + f", not {v!r}")


def load(path: Path | None = None, local: Path | None = None) -> dict:
    """The defaults, then config.toml, then config.local.toml (by default only with config.toml), checked."""
    cfg = copy.deepcopy(DEFAULTS)
    if local is None and path is None:
        local = LOCAL_PATH
    for p in (path or CONFIG_PATH, local):
        if p is None or not p.exists():
            continue
        with open(p, "rb") as f:
            user = tomllib.load(f)
        check(user, Path(p).name)
        for section, values in user.items():
            cfg[section].update(values)
    return cfg


def defaults() -> dict:
    return copy.deepcopy(DEFAULTS)


def use(settings: dict | None) -> None:
    """This run's settings, for everything that asks from here on (None: back to the files)."""
    global _used
    _used = settings


def current() -> dict:
    return _used if _used is not None else load()


def filled(name: str, block: dict | None = None) -> dict:
    """The section `name`, complete: its defaults with `block` (the section's own table) laid over them."""
    return {**copy.deepcopy(DEFAULTS[name]), **(block or {})}


def complete(settings: dict | None) -> dict:
    """Whole settings with every section filled (a test's partial settings stay its own: no file is read)."""
    return {name: filled(name, (settings or {}).get(name)) for name in DEFAULTS}


def section(name: str, settings: dict | None = None) -> dict:
    """The section `name`, complete, of whole settings (None: this run's)."""
    return filled(name, (current() if settings is None else settings).get(name))


def population_root(settings: dict | None = None) -> Path:
    """Where the population lives: the one every world plays from and the Pi breeds ([nursery] root)."""
    return ROOT / Path(section("nursery", settings)["root"]).expanduser()


def pi_breeds(settings: dict | None = None) -> bool:
    """Who breeds: True when the Pi does ([nodes] breeder = "pi"), False when this machine does."""
    return section("nodes", settings)["breeder"] == "pi"
