"""LineageExt: sonic-bin's evolution as a sound space plus live data strips.

THE PICTURE (1920 x 1080)
  top (1920x720)   a 3D sound space. Every organism is a point at the sound it makes:
                   x = brightness, y = register, z = density (its Ears/genome traits); size =
                   fitness, shade = tempo + regularity, lightness = loudness. A line joins each
                   child to its parent. A newborn shoots out of its parent along its mutation; a
                   rejected one shoots out, flashes and collapses back. The 16 living are bright,
                   history is dim. The playing organism is a star, tethered to a live point that
                   moves where it sounds right now relative to its targets (brightness, loudness,
                   density), shakes with tension, flashes on every hit and jolts when a regulator
                   is rewired. The camera orbits the space, leaning toward the star.
  bottom (1920x360) scrolling data strips (about 13 s): the playing organism's hits per layer,
                   its five whole-mix sensors with their targets, tension, and two of the
                   parameters its controller is moving; full-height marks for rewiring (accent),
                   settling (dim) and a new organism (white); ticks for births and votes.
  text             a pixel-font HUD: who is playing, population counts, each birth's mutations.

SOURCES (custom parameter Source) all drive the same calls:
    Reset()  Birth(id, parent, parent2, gen, fitness, traits[6], status)  Death(id, status)
    Fitness(id, value)  Vote(id, +1|-1)
  test  the snapshot file at once     sim  the snapshot replayed in birth order
  osc   live from sonic-bin on Oscport (oscin_tree -> Osc()): /sonicbin/tree/... plus the playing
        organism's /sonicbin/sensor, target, effector, state, onset, stepchange, settle, piece, evo

Node cap (Nodecap): above it, dead leaves retract and fade, rejected first then the oldest.
Votes: + lights the organism and its ancestry; - dims it and its descendants.

Outputs: script_branches / script_tips (Script CHOPs -> instanced lines and points),
script_strip and script_hud (Script TOPs, pixel images), cam_main (set every frame).
Debug mirror: lineage_nodes (Table DAT, at most 1/s).
"""
import collections
import math

import numpy as np

TRAITS = ("register", "tempo", "brightness", "density", "regularity", "loudness")
SHORT = {"register": "REG", "tempo": "TEMPO", "brightness": "BRIT", "density": "DENS",
		 "regularity": "REGU", "loudness": "LOUD"}
AX = (2, 0, 3)          # trait index on x, y, z: brightness, register, density

# restrained palettes: (low, high) of the shade gradient, accent
PALETTES = {
	"signal": ((0.50, 0.52, 0.55), (1.0, 1.0, 1.0), (1.0, 0.13, 0.10)),
	"mono": ((0.42, 0.44, 0.46), (1.0, 1.0, 1.0), (1.0, 1.0, 1.0)),
	"ice": ((0.10, 0.30, 0.45), (0.86, 0.96, 1.0), (0.35, 0.85, 1.0)),
}
BRANCH_CHANS = ("tx", "ty", "tz", "rx", "rz", "sx", "sy", "r", "g", "b", "a")
TIP_CHANS = ("tx", "ty", "tz", "s", "r", "g", "b", "a")
POP_MAX = 16
LOOP_PAUSE_S = 8.0
VOTE_S, MUT_S, HIT_S, FLASH_S = 1.5, 2.5, 0.12, 0.6
HUD_LINES = 6
SENSORS = ("loudness", "density", "brightness", "roughness", "novelty")
ARRAYS = ("cur", "tpos", "col", "tcol", "alpha", "talpha", "size", "tsize", "growlin",
		  "main_i", "other_i", "flash", "mut", "retract")
# effector ranges (sonic_bin/evo/genome.py EFFECTOR_VOCAB), for drawing them 0-1; log = True
EFFECTORS = {"activity": (0.0, 1.5, False), "length": (0.25, 4.0, True), "register": (-12.0, 12.0, False),
			 "breath_rest": (0.05, 0.8, False), "voices": (1.0, 6.0, False), "cutoff": (300.0, 20000.0, True),
			 "delay_mix": (0.0, 0.7, False), "delay_feedback": (0.0, 0.85, False),
			 "delay_time": (0.05, 1.5, True), "bpm": (30.0, 220.0, False)}

# --- 5x7 pixel font ----------------------------------------------------------------------
_F = {
	"0": "01110 10001 10011 10101 11001 10001 01110", "1": "00100 01100 00100 00100 00100 00100 01110",
	"2": "01110 10001 00001 00010 00100 01000 11111", "3": "11110 00001 00001 01110 00001 00001 11110",
	"4": "00010 00110 01010 10010 11111 00010 00010", "5": "11111 10000 11110 00001 00001 10001 01110",
	"6": "00110 01000 10000 11110 10001 10001 01110", "7": "11111 00001 00010 00100 01000 01000 01000",
	"8": "01110 10001 10001 01110 10001 10001 01110", "9": "01110 10001 10001 01111 00001 00010 01100",
	"A": "01110 10001 10001 11111 10001 10001 10001", "B": "11110 10001 10001 11110 10001 10001 11110",
	"C": "01110 10001 10000 10000 10000 10001 01110", "D": "11110 10001 10001 10001 10001 10001 11110",
	"E": "11111 10000 10000 11110 10000 10000 11111", "F": "11111 10000 10000 11110 10000 10000 10000",
	"G": "01110 10001 10000 10111 10001 10001 01111", "H": "10001 10001 10001 11111 10001 10001 10001",
	"I": "01110 00100 00100 00100 00100 00100 01110", "J": "00111 00010 00010 00010 00010 10010 01100",
	"K": "10001 10010 10100 11000 10100 10010 10001", "L": "10000 10000 10000 10000 10000 10000 11111",
	"M": "10001 11011 10101 10101 10001 10001 10001", "N": "10001 10001 11001 10101 10011 10001 10001",
	"O": "01110 10001 10001 10001 10001 10001 01110", "P": "11110 10001 10001 11110 10000 10000 10000",
	"Q": "01110 10001 10001 10001 10101 10010 01101", "R": "11110 10001 10001 11110 10100 10010 10001",
	"S": "01111 10000 10000 01110 00001 00001 11110", "T": "11111 00100 00100 00100 00100 00100 00100",
	"U": "10001 10001 10001 10001 10001 10001 01110", "V": "10001 10001 10001 10001 10001 01010 00100",
	"W": "10001 10001 10001 10101 10101 10101 01010", "X": "10001 10001 01010 00100 01010 10001 10001",
	"Y": "10001 10001 01010 00100 00100 00100 00100", "Z": "11111 00001 00010 00100 01000 10000 11111",
	".": "00000 00000 00000 00000 00000 01100 01100", "-": "00000 00000 00000 11111 00000 00000 00000",
	"+": "00000 00100 00100 11111 00100 00100 00000", ":": "00000 01100 01100 00000 01100 01100 00000",
	"/": "00001 00010 00010 00100 01000 01000 10000", "<": "00010 00100 01000 10000 01000 00100 00010",
	">": "01000 00100 00010 00001 00010 00100 01000", "_": "00000 00000 00000 00000 00000 00000 11111",
	"%": "11001 11010 00010 00100 01000 01011 10011", "=": "00000 00000 11111 00000 11111 00000 00000",
	" ": "00000 00000 00000 00000 00000 00000 00000",
}
GLYPH = {c: np.array([[ch == "1" for ch in row] for row in s.split()], dtype=bool) for c, s in _F.items()}


def text(img, x, y, s, color):
	"""Pixel text, top-left at (x, y) in a top-down RGBA uint8 image; 6 px per character."""
	h, w = img.shape[:2]
	for ch in str(s).upper():
		g = GLYPH.get(ch, GLYPH[" "])
		if 0 <= x and x + 5 <= w and 0 <= y and y + 7 <= h:
			img[y:y + 7, x:x + 5][g] = color
		x += 6
	return x


# --- data strip geometry (960 x 180, shown at 2x) ------------------------------------------
SW, SH = 960, 180
PX0, PX1 = 84, 880                        # scrolling plot columns
HIT_Y, HIT_H = 4, 7                       # 8 lanes
ROW_Y = {"loudness": 64, "density": 78, "brightness": 92, "roughness": 106, "novelty": 120,
		 "tension": 134, "eff0": 148, "eff1": 162}
ROW_H = 14
HW, HH = 960, 360                         # HUD over the 3D view (shown at 2x)


class LineageExt:
	def __init__(self, ownerComp):
		self.ownerComp = ownerComp
		self.t = 0.0
		self.Playing = ""
		self.LastVote = None
		self.Count = 0
		self.accent = np.array(PALETTES["signal"][2])
		# live state of the playing organism
		self.live = {k: 0.5 for k in SENSORS}
		self.mean = dict(self.live)               # slow running mean, where no target is known
		self.targets = {}
		self.effectors = {}                       # name -> latest value
		self.eff_order = []                       # first two effectors seen for this organism
		self.tension = 0.0
		self.live_age = 99.0
		self.hit = 0.0
		self.lanes = np.zeros(8)                  # max hit velocity per layer since the last frame
		self.jolt = np.zeros(3)
		self.jolt_v = np.zeros(3)
		self.cubeflash = 0.0
		self.rewires = 0
		self.info = {"bpm": 0.0, "gen": 0, "fitness": 0.0}
		self.events = set()                       # strip marks for this frame
		self.rng = np.random.default_rng(7)
		self.hud = collections.deque(maxlen=HUD_LINES)
		self.seen_rejected = set()
		self.strip = np.zeros((SH, SW, 4), dtype=np.uint8)
		self.strip[..., 3] = 255
		self.hudimg = np.zeros((HH, HW, 4), dtype=np.uint8)
		self._hud_key = None
		self._labels_key = None
		self.cam_target = np.zeros(3)
		self.cam_radius = 10.0
		self.frame = 0
		self.replay = []
		self.Reset()
		self.Load()

	# --- the event API --------------------------------------------------------------------
	def Reset(self):
		self.nodes = {}
		self.ids = []
		self.kids = {}
		self.pruned = set()
		self.cur = np.zeros((0, 3))
		self.tpos = np.zeros((0, 3))
		self.col = np.zeros((0, 3))
		self.tcol = np.zeros((0, 3))
		for name in ("alpha", "talpha", "size", "tsize", "growlin", "flash", "mut"):
			setattr(self, name, np.zeros(0))
		self.main_i = np.zeros(0, dtype=int)
		self.other_i = np.zeros(0, dtype=int)
		self.retract = np.zeros(0, dtype=bool)
		self.static = np.zeros((0, len(BRANCH_CHANS)))
		self.branches = np.zeros((0, len(BRANCH_CHANS)), dtype=np.float32)
		self.tips = np.zeros((0, len(TIP_CHANS)), dtype=np.float32)
		self.dirty = True
		self.mirror_due = False
		self.mirror_wait = 0.0
		self.loading = False                     # a full resend is filling an empty tree: no birth flashes
		self.hud.clear()

	def Birth(self, id, parent="", parent2="", gen=0, fitness=0.5, traits=None, status="alive", instant=False):
		if id in self.nodes or id in self.pruned:
			return
		traits = list(traits or [0.5] * len(TRAITS))
		i = len(self.ids)
		n = {"id": id, "parent": parent or "", "parent2": parent2 or "", "gen": int(gen),
			 "status": status, "fitness": float(fitness), "traits": traits, "i": i,
			 "collapse": status == "rejected" and not instant}
		if status == "rejected":
			self.seen_rejected.add(id)
		self._link(n)
		self.nodes[id] = n
		self.ids.append(id)
		m = self.nodes[n["main"]]["i"] if n["main"] else -1
		start = self.cur[m] if m >= 0 else self._place(traits)          # shoots out of its parent
		scol = self.col[m] if m >= 0 else np.ones(3)
		self.cur = np.vstack([self.cur, start])
		self.tpos = np.vstack([self.tpos, start])
		self.col = np.vstack([self.col, scol])
		self.tcol = np.vstack([self.tcol, scol])
		for name in ("alpha", "talpha", "size", "tsize", "flash", "mut"):
			setattr(self, name, np.append(getattr(self, name), 0.0))
		self.growlin = np.append(self.growlin, 1.0 if instant else 0.0)
		self.main_i = np.append(self.main_i, -1)
		self.other_i = np.append(self.other_i, -1)
		self.retract = np.append(self.retract, False)
		if not instant and m >= 0 and not self.loading:
			self._mutation(n, self.nodes[n["main"]])
		self.dirty = True

	def _mutation(self, child, parent):
		d = [(TRAITS[k], child["traits"][k] - parent["traits"][k]) for k in range(len(TRAITS))]
		self.mut[child["i"]] = min(1.0, 0.3 + 3.0 * sum(abs(v) for _, v in d))
		big = sorted((x for x in d if abs(x[1]) >= 0.02), key=lambda x: -abs(x[1]))[:3]
		src = child["parent"] + (" X " + child["parent2"] if child["parent2"] else "")
		muts = "  ".join(f"{SHORT[name]} {v:+.2f}" for name, v in big) or "NO CHANGE"
		tag = "  REJECTED" if child["status"] == "rejected" else ""
		self.hud.append(f"{child['id']} < {src}  G{child['gen']}  {muts}{tag}")
		self.events.add("birth")

	def Death(self, id, status="archived"):
		n = self.nodes.get(id)
		if n is not None and n["status"] == "alive":
			n["status"] = status
			n["collapse"] = status == "rejected"
			if status == "rejected":
				self.seen_rejected.add(id)
			self.dirty = True

	def Fitness(self, id, value):
		n = self.nodes.get(id)
		if n is not None:
			n["fitness"] = float(value)
			self.dirty = True

	def Vote(self, id, d):
		n = self.nodes.get(id)
		if n is None:
			return
		self.LastVote = (id, int(d))
		self.events.add("vote+" if d > 0 else "vote-")
		if d > 0:
			k, q = 0, id
			while q:
				self.flash[self.nodes[q]["i"]] = max(self.flash[self.nodes[q]["i"]], 0.85 ** k)
				q, k = self.nodes[q]["main"], k + 1
		else:
			stack = [(id, 0)]
			while stack:
				q, k = stack.pop()
				self.flash[self.nodes[q]["i"]] = min(self.flash[self.nodes[q]["i"]], -(0.85 ** k))
				stack += [(c, k + 1) for c in self.kids.get(q, [])]

	def _link(self, n):
		"""A crossover child's line goes to its deeper parent; the other parent gets a faint thread."""
		ps = [q for q in (n["parent"], n["parent2"]) if q in self.nodes]
		ps.sort(key=lambda q: -self.nodes[q]["gen"])
		n["main"] = ps[0] if ps else ""
		n["other"] = ps[1] if len(ps) > 1 else ""

	# --- live source --------------------------------------------------------------------
	def Osc(self, address, args):
		try:
			if address == "/sonicbin/sensor":
				name = str(args[0])
				if name in self.live:                     # whole-mix sensors (per-layer ones have a dot)
					self.live[name] = float(args[1])
					self.live_age = 0.0
				return
			if address == "/sonicbin/state":
				self.tension = float(args[0])
				return
			if address == "/sonicbin/onset":
				k, v = int(args[0]), float(args[1])
				if 0 <= k < 8:
					self.lanes[k] = max(self.lanes[k], min(1.0, 0.3 + v))
				self.hit = max(self.hit, min(1.0, 0.35 + v))
				return
			if address == "/sonicbin/effector":
				name = str(args[0])
				self.effectors[name] = float(args[1])
				if name not in self.eff_order and len(self.eff_order) < 2:
					self.eff_order.append(name)
				return
			if address == "/sonicbin/target":
				self.targets[str(args[0])] = float(args[1])
				return
			if address == "/sonicbin/stepchange":
				v = self.rng.normal(size=3)
				self.jolt_v += v / (np.linalg.norm(v) + 1e-9) * 1.2 * float(self.ownerComp.par.Scale)
				self.cubeflash = 1.0
				self.rewires += 1
				self.events.add("rewire")
				return
			if address == "/sonicbin/settle":
				self.hit = max(self.hit, 0.6)
				self.events.add("settle")
				return
			if address == "/sonicbin/piece":
				self.info["bpm"] = float(args[2])
				return
			if address == "/sonicbin/evo":
				self.info["gen"], self.info["fitness"] = int(args[1]), float(args[2])
				return
			kind = address.rsplit("/", 1)[-1]
			if kind == "birth":
				gid, parent, parent2, gen, fit = args[0], args[1], args[2], int(args[3]), float(args[4])
				traits, status = [float(x) for x in args[5:5 + len(TRAITS)]], str(args[5 + len(TRAITS)])
				if gid in self.nodes:                     # a resend: bring status and fitness up to date
					if status != "alive":
						self.Death(gid, status)
					if abs(self.nodes[gid]["fitness"] - fit) > 1e-4:
						self.Fitness(gid, fit)
				else:
					self.Birth(gid, parent, parent2, gen, fit, traits, status=status)
				if self.loading and len(self.ids) + len(self.pruned) >= self.Count:
					self.loading = False
			elif kind == "death":
				self.Death(str(args[0]), str(args[1]))
			elif kind == "fitness":
				self.Fitness(str(args[0]), float(args[1]))
			elif kind == "playing":
				gid = str(args[0])
				if self.Playing != gid:
					self.Playing = gid
					self.targets, self.effectors, self.eff_order = {}, {}, []
					self.rewires = 0
					self.events.add("organism")
					self.dirty = True
			elif kind == "vote":
				self.Vote(str(args[0]), int(args[1]))
			elif kind == "count":
				self.Count = int(args[0])
				self.loading = len(self.ids) < 0.9 * self.Count
		except (IndexError, ValueError, TypeError) as ex:
			debug("Lineage: bad OSC message", address, args, ex)

	# --- file sources -------------------------------------------------------------------
	def _read_file(self):
		path = self.ownerComp.par.Testfile.eval()
		rows = []
		try:
			with open(path) as f:
				head = f.readline().rstrip("\n").split("\t")
				for line in f:
					v = dict(zip(head, line.rstrip("\n").split("\t")))
					rows.append({"id": v["id"], "parent": v["parent"], "parent2": v["parent2"],
								 "gen": int(v["gen"]), "born": float(v["born"]), "status": v["status"],
								 "fitness": float(v["fitness"]), "traits": [float(v[t]) for t in TRAITS]})
		except (OSError, KeyError, ValueError) as ex:
			debug("Lineage: cannot read test file", path, ex)
		rows.sort(key=lambda r: r["born"])
		return rows

	def Load(self):
		self.Reset()
		src = self.ownerComp.par.Source.eval()
		rows = self._read_file() if src in ("test", "sim") else []
		if src == "test":
			for r in rows:
				self.Birth(r["id"], r["parent"], r["parent2"], r["gen"], r["fitness"], r["traits"],
						   status=r["status"], instant=True)
			self._prune(instant=True)
			self.Layout()
			self._snap()
		self.replay = rows if src == "sim" else []
		self._final = {r["id"]: r["status"] for r in self.replay}
		self.replay_i = 0
		self.replay_acc = 0.0
		self.replay_hold = 0.0
		self.pending = []

	def _replay(self, dt):
		if not self.replay:
			return
		for p in self.pending:
			p[0] -= dt
		for p in [p for p in self.pending if p[0] <= 0]:
			self.Death(p[1], p[2])
			self.pending.remove(p)
		if self.replay_i >= len(self.replay):
			self.replay_hold += dt
			if self.replay_hold >= LOOP_PAUSE_S:
				self.Load()
			return
		self.replay_acc += dt * float(self.ownerComp.par.Replayrate)
		while self.replay_acc >= 1.0 and self.replay_i < len(self.replay):
			self.replay_acc -= 1.0
			r = self.replay[self.replay_i]
			self.replay_i += 1
			self.Birth(r["id"], r["parent"], r["parent2"], r["gen"], r["fitness"], r["traits"])
			if r["status"] == "rejected":
				self.pending.append([1.5, r["id"], "rejected"])
		living = [n for n in self.nodes.values() if n["status"] == "alive"
				  and not any(p[1] == n["id"] for p in self.pending)]
		while len(living) > POP_MAX:
			cands = [n for n in living if self._final.get(n["id"]) != "alive"] or living
			weakest = min(cands, key=lambda n: n["fitness"])
			self.Death(weakest["id"], "archived")
			living.remove(weakest)

	# --- node cap and collapse ------------------------------------------------------------
	def _take_out(self, n, instant=False):
		self.retract[n["i"]] = True
		self.talpha[n["i"]] = 0.0
		self.pruned.add(n["id"])
		if instant:
			self.growlin[n["i"]] = 0.0

	def _prune(self, instant=False):
		cap = int(self.ownerComp.par.Nodecap)
		while True:
			visible = [n for n in self.nodes.values() if not self.retract[n["i"]]]
			excess = len(visible) - cap
			if excess <= 0:
				return
			parents = {n["main"] for n in visible} | {n["other"] for n in visible}
			cands = [n for n in visible if n["status"] != "alive" and n["id"] != self.Playing
					 and n["id"] not in parents]
			if not cands:
				return
			cands.sort(key=lambda n: (n["status"] != "rejected", n["i"]))
			for n in cands[:excess]:
				self._take_out(n, instant)
			if not instant:
				return
			self._remove_retracted()

	def _collapse(self):
		ready = [n for n in self.nodes.values()
				 if n.get("collapse") and not self.retract[n["i"]] and self.growlin[n["i"]] >= 1.0]
		if ready:
			parents = {m["main"] for m in self.nodes.values()} | {m["other"] for m in self.nodes.values()}
			for n in ready:
				if n["id"] not in parents:
					self._take_out(n)

	def _remove_retracted(self):
		gone = self.retract & (self.growlin <= 0.0)
		if not gone.any():
			return
		keep = ~gone
		for i in np.nonzero(gone)[0]:
			del self.nodes[self.ids[i]]
		self.ids = [i for i, k in zip(self.ids, keep) if k]
		for name in ARRAYS:
			setattr(self, name, getattr(self, name)[keep])
		for k, i in enumerate(self.ids):
			self.nodes[i]["i"] = k
		self.dirty = True

	# --- layout -------------------------------------------------------------------------
	def _place(self, t):
		S = float(self.ownerComp.par.Scale)
		return np.array([(t[a] - 0.5) * 2 * S for a in AX])

	def Layout(self):
		p = self.ownerComp.par
		nodes = self.nodes
		lo, hi, accent = PALETTES.get(p.Palette.eval(), PALETTES["signal"])
		lo, hi = np.array(lo), np.array(hi)
		self.accent = np.array(accent)
		self.static = self._frame_segments()
		if not self.ids:
			self.dirty = False
			return
		kids = {}
		for n in nodes.values():
			self._link(n)
			self.main_i[n["i"]] = nodes[n["main"]]["i"] if n["main"] else -1
			self.other_i[n["i"]] = nodes[n["other"]]["i"] if n["other"] else -1
			if n["main"]:
				kids.setdefault(n["main"], []).append(n["id"])
		self.kids = kids
		ancestry = set()
		for n in nodes.values():
			if n["status"] == "alive":
				q = n["main"]
				while q and q not in ancestry:
					ancestry.add(q)
					q = nodes[q]["main"]
		dim = float(p.Historydim)
		thick = float(p.Thickness)
		for i in self.ids:
			n = nodes[i]
			k = n["i"]
			t = n["traits"]
			self.tpos[k] = self._place(t)
			shade = 0.5 * t[1] + 0.5 * t[4]
			self.tcol[k] = (lo + (hi - lo) * shade) * (0.6 + 0.4 * t[5])
			if n["status"] == "alive":
				a, s = 1.0, 1.25
			elif n["status"] == "rejected":
				a, s = 0.8, 1.0
			elif i in ancestry:
				a, s = 0.55, 1.0
			else:
				a, s = dim, 0.8
			self.talpha[k] = 0.0 if self.retract[k] else a
			self.tsize[k] = thick * s * (0.6 + 2.2 * n["fitness"])
		self.dirty = False
		self.mirror_due = True

	def _frame_segments(self):
		"""The space's frame: a cube, ticks along three edges and a floor grid (static rows)."""
		S = float(self.ownerComp.par.Scale)
		w = float(self.ownerComp.par.Thickness) * 0.18
		segs = []
		c = [np.array([x, y, z]) * S for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
		for a in range(8):
			for b in range(a + 1, 8):
				if np.sum(np.abs(c[a] - c[b]) > 0) == 1:
					segs.append((c[a], c[b], w, 0.35))
		for k in range(1, 8):                               # ticks every 1/8 on the three axes
			f = -S + 2 * S * k / 8
			L = S * 0.05
			segs.append((np.array([f, -S, -S]), np.array([f, -S - L, -S]), w, 0.5))
			segs.append((np.array([-S, f, -S]), np.array([-S - L, f, -S]), w, 0.5))
			segs.append((np.array([-S, -S, f]), np.array([-S - L, -S, f]), w, 0.5))
			segs.append((np.array([f, -S, -S]), np.array([f, -S, S]), w * 0.6, 0.08))   # floor grid
			segs.append((np.array([-S, -S, f]), np.array([S, -S, f]), w * 0.6, 0.08))
		a = np.array([s[0] for s in segs])
		b = np.array([s[1] for s in segs])
		width = np.array([s[2] for s in segs])
		alpha = np.array([s[3] for s in segs])
		col = np.ones((len(segs), 3))
		return self._segments(a, b, width, col, alpha)

	def _snap(self):
		self.cur[:] = self.tpos
		self.col[:] = self.tcol
		self.alpha[:] = self.talpha
		self.size[:] = self.tsize
		self._build()

	# --- per frame ----------------------------------------------------------------------
	def Step(self, dt):
		dt = min(max(dt, 0.0), 0.1)
		self.t += dt
		self.frame += 1
		self._replay(dt)
		if self.dirty:
			self._prune()
			self.Layout()
		self.mirror_wait -= dt
		if self.mirror_due and self.mirror_wait <= 0:
			self._mirror()
			self.mirror_due, self.mirror_wait = False, 1.0
		self._live(dt)
		if len(self.ids):
			k = 1.0 - math.exp(-dt * float(self.ownerComp.par.Ease))
			self.cur += (self.tpos - self.cur) * k
			self.col += (self.tcol - self.col) * k
			self.alpha += (self.talpha - self.alpha) * k
			self.size += (self.tsize - self.size) * k
			step = dt / max(0.05, float(self.ownerComp.par.Growtime))
			self.growlin = np.clip(np.where(self.retract, self.growlin - step, self.growlin + step), 0.0, 1.0)
			for name, tau in (("flash", VOTE_S), ("mut", MUT_S)):
				a = getattr(self, name)
				a *= math.exp(-dt / tau)
				a[np.abs(a) < 1e-3] = 0.0
			self._collapse()
			self._remove_retracted()
			if self.dirty:
				self._prune()
				self.Layout()
		self._build()
		self._camera()
		self._draw_strip()
		self._draw_hud()
		self.events = set()

	def _live(self, dt):
		self.live_age += dt
		for name in SENSORS:                                 # slow mean: the reference where no target is set
			self.mean[name] += (self.live[name] - self.mean[name]) * (1 - math.exp(-dt / 8.0))
		self.hit *= math.exp(-dt / HIT_S)
		self.cubeflash *= math.exp(-dt / FLASH_S)
		self.jolt_v += (-30.0 * self.jolt - 4.0 * self.jolt_v) * dt
		self.jolt += self.jolt_v * dt

	def _deviation(self):
		"""Where the playing organism sounds now, relative to where it is aiming: x brightness,
		y loudness, z density (live sensor minus its target, or minus its recent mean)."""
		if self.live_age > 2.0:
			return self.jolt.copy()
		d = [self.live[s] - self.targets.get(s, self.mean[s]) for s in ("brightness", "loudness", "density")]
		S = float(self.ownerComp.par.Scale) * float(self.ownerComp.par.Livemotion)
		shake = self.tension * 0.12 * S * np.array([math.sin(self.t * 23.0), math.sin(self.t * 17.0 + 1.3),
													math.sin(self.t * 29.0 + 2.1)])
		return np.array(d) * S * 1.4 + shake + self.jolt

	def _build(self):
		segs, tips = [self.static.copy()], []
		if len(self.static):
			segs[0][:, 10] *= 1.0 + 3.0 * self.cubeflash                         # rewiring flashes the frame
		if self.ids:
			g = self.growlin * self.growlin * (3.0 - 2.0 * self.growlin)
			up = np.clip(self.flash, 0.0, 1.0)[:, None]
			down = np.clip(-self.flash, 0.0, 1.0)[:, None]
			mut = self.mut[:, None]
			col = (self.col + (1.0 - self.col) * up * 0.95) * (1.0 - 0.8 * down)
			col = col + (self.accent - col) * mut * 0.8                          # mutations glow in the accent
			alpha = np.minimum(1.0, self.alpha * (1.0 - 0.7 * down[:, 0]) + 0.8 * mut[:, 0] + 0.6 * up[:, 0])
			base = np.where(self.main_i[:, None] >= 0, self.cur[np.maximum(self.main_i, 0)], self.cur)
			tip = base + (self.cur - base) * g[:, None]
			w = float(self.ownerComp.par.Thickness) * 0.22
			has = self.main_i >= 0
			segs.append(self._segments(base[has], tip[has], (w * (1 + 2 * up[:, 0] + 2 * mut[:, 0]))[has],
									   col[has], (alpha * 0.55)[has]))
			th = self.other_i >= 0
			if th.any():
				ob = self.cur[self.other_i[th]]
				segs.append(self._segments(ob, ob + (tip[th] - ob) * g[th, None], np.full(th.sum(), w * 0.4),
										   col[th], alpha[th] * 0.15))
			size = self.size * np.maximum(g, 0.0) * (1.0 + 1.5 * self.mut + 0.8 * up[:, 0])
			tips.append(np.column_stack([tip, size, np.minimum(1.0, col * 1.3), alpha]))
			pl = self.nodes[self.Playing]["i"] if self.Playing in self.nodes else -1
			if pl >= 0:                                                          # the star and its live point
				star = tip[pl]
				live = star + self._deviation()
				acc = self.accent
				s0 = float(self.ownerComp.par.Thickness)
				segs.append(self._segments(star[None], live[None], np.array([w * 1.6]), acc[None], np.array([0.9])))
				tips.append(np.array([[*star, s0 * (3.0 + 2.0 * self.hit), 1.0, 1.0, 1.0, 1.0],
									  [*live, s0 * (1.6 + 3.0 * self.hit), *np.minimum(1.0, acc + self.hit), 1.0]]))
		self.branches = np.vstack(segs).astype(np.float32)
		self.tips = (np.vstack(tips) if tips else np.zeros((0, len(TIP_CHANS)))).astype(np.float32)
		for name in ("script_branches", "script_tips"):
			o = self.ownerComp.op(name)
			if o is not None:
				o.cook(force=True)

	@staticmethod
	def _segments(a, b, width, col, alpha):
		d = b - a
		length = np.sqrt((d * d).sum(1))
		rx = np.degrees(np.arctan2(d[:, 2], np.hypot(d[:, 0], d[:, 1])))
		rz = np.degrees(np.arctan2(-d[:, 0], d[:, 1]))
		return np.column_stack([a, rx, rz, width, length, col, alpha])

	def _camera(self):
		"""Orbit the population at Orbit Speed (deg/s): framed on where the organisms are (most of
		them, not the empty corners of the space), leaning a quarter of the way toward the star."""
		cam = self.ownerComp.op("cam_main")
		if cam is None:
			return
		p = self.ownerComp.par
		S = float(p.Scale)
		vis = ~self.retract & (self.talpha >= 0.5)              # the living, their lineages, newborns
		if vis.sum() >= 3:
			pts = self.cur[vis]
			centre = np.median(pts, axis=0)
			radius = float(np.percentile(np.linalg.norm(pts - centre, axis=1), 92))
		else:
			centre, radius = np.zeros(3), S
		radius = max(radius, S * 0.25)
		if self.Playing in self.nodes:
			centre = centre + (self.cur[self.nodes[self.Playing]["i"]] - centre) * 0.25
		self.cam_target = self.cam_target + (centre - self.cam_target) * 0.02
		self.cam_radius += (radius - self.cam_radius) * 0.02
		yaw = math.radians(self.t * float(p.Orbitspeed))
		pitch = math.radians(16.0 + 8.0 * math.sin(self.t / 23.0))
		fov = float(cam.par.fov)
		vhalf = math.atan(math.tan(math.radians(fov / 2)) * 720 / 1920)
		d = self.cam_radius * 1.25 / math.tan(vhalf) * float(p.Zoom)
		cx, cy, cz = self.cam_target
		cam.par.tx = cx + d * math.sin(yaw) * math.cos(pitch)
		cam.par.ty = cy + d * math.sin(pitch)
		cam.par.tz = cz + d * math.cos(yaw) * math.cos(pitch)
		cam.par.rx = -math.degrees(pitch)
		cam.par.ry = math.degrees(yaw)

	# --- data strips (scrolling, 1 px per frame) ------------------------------------------------
	def _effector01(self, name):
		v = self.effectors.get(name)
		lo, hi, log = EFFECTORS.get(name.split(":")[-1], (0.0, 1.0, False))
		if v is None:
			return None
		if log:
			return (math.log(max(v, lo)) - math.log(lo)) / (math.log(hi) - math.log(lo))
		return (v - lo) / (hi - lo)

	def _draw_strip(self):
		img = self.strip
		acc = tuple(int(c * 255) for c in self.accent) + (255,)
		labels_key = (tuple(self.eff_order), acc)
		if labels_key != self._labels_key:                    # the label column
			self._labels_key = labels_key
			img[:, :PX0] = (0, 0, 0, 255)
			text(img, 4, HIT_Y + 4 * HIT_H - 4, "HITS L0-7", (170, 170, 170, 255))
			for name in SENSORS + ("tension",):
				text(img, 4, ROW_Y[name] + 4, name[:13], (170, 170, 170, 255))
			for j, name in enumerate(self.eff_order):
				text(img, 4, ROW_Y[f"eff{j}"] + 4, name.split(":")[-1][:12], (120, 120, 120, 255))
		img[:, PX0:PX1 - 1] = img[:, PX0 + 1:PX1]               # scroll left
		x = PX1 - 1
		col = img[:, x]
		col[:] = (0, 0, 0, 255)
		if self.frame % 4 == 0:                                   # dotted row guides
			for y in [ROW_Y[n] + ROW_H - 1 for n in ROW_Y]:
				col[y] = (40, 40, 40, 255)
		for k in range(8):                                        # hits
			v = self.lanes[k]
			if v > 0:
				c = int(70 + 185 * v)
				col[HIT_Y + k * HIT_H: HIT_Y + k * HIT_H + HIT_H - 1] = (c, c, c, 255)
		self.lanes[:] = 0.0
		live = self.live_age < 2.0

		def trace(name, v, target, prevkey, color):
			y0 = ROW_Y[name] + 1
			if target is not None and self.frame % 2 == 0:
				col[y0 + int(round((1 - min(1, max(0, target))) * 11))] = (acc[0] // 2, acc[1] // 2, acc[2] // 2, 255)
			if v is None:
				return
			y = y0 + int(round((1 - min(1, max(0, v))) * 11))
			py = getattr(self, prevkey, y)
			a, b = min(y, py), max(y, py)
			col[a:b + 1] = color
			setattr(self, prevkey, y)

		if live:
			for name in SENSORS:
				trace(name, self.live[name], self.targets.get(name), "_p_" + name, (235, 235, 235, 255))
			t = min(1.0, max(0.0, self.tension))
			h = int(round(t * 12))
			if h:
				shade = np.array([235, 235, 235]) * (1 - t) + np.array(acc[:3]) * t
				col[ROW_Y["tension"] + 13 - h: ROW_Y["tension"] + 13] = (*shade.astype(int), 255)
			for j, name in enumerate(self.eff_order):
				trace(f"eff{j}", self._effector01(name), None, f"_p_eff{j}", (150, 150, 150, 255))
		ev = self.events                                          # event marks
		if "organism" in ev:
			col[:] = np.maximum(col, (200, 200, 200, 255))
		if "rewire" in ev:
			col[:] = np.maximum(col, (int(acc[0] * 0.8), int(acc[1] * 0.8), int(acc[2] * 0.8), 255))
		if "settle" in ev:
			col[:] = np.maximum(col, (60, 60, 60, 255))
		if "birth" in ev:
			col[0:3] = acc
		if "vote+" in ev:
			col[SH - 3:SH] = (255, 255, 255, 255)
		if "vote-" in ev:
			col[SH - 3:SH] = acc
		img[:, PX1:] = (0, 0, 0, 255)                              # live values
		if live:
			for name in SENSORS:
				text(img, PX1 + 6, ROW_Y[name] + 4, f"{self.live[name]:.2f}", (235, 235, 235, 255))
			text(img, PX1 + 6, ROW_Y["tension"] + 4, f"{self.tension:.2f}",
				 acc if self.tension > 0.5 else (235, 235, 235, 255))
			for j, name in enumerate(self.eff_order):
				v = self.effectors.get(name)
				if v is not None:
					text(img, PX1 + 6, ROW_Y[f"eff{j}"] + 4, f"{v:.3g}"[:6], (150, 150, 150, 255))
		o = self.ownerComp.op("script_strip")
		if o is not None:
			o.cook(force=True)

	# --- HUD over the space -------------------------------------------------------------
	def _draw_hud(self):
		living = sum(1 for n in self.nodes.values() if n["status"] == "alive")
		born = max(self.Count, len(self.ids) + len(self.pruned))
		pl = self.nodes.get(self.Playing)
		lines_l = [
			"SONIC-BIN  LINEAGE  SOUND SPACE",
			"",
			(f"PLAYING {self.Playing}  G{pl['gen']}  FIT {pl['fitness']:.2f}  {self.info['bpm']:.0f} BPM"
			 if pl else "PLAYING -"),
			f"TENSION {self.tension:.2f}   REWIRES {self.rewires}",
			f"LIVING {living}   BORN {born}   REJECTED {len(self.seen_rejected)}   SHOWN {len(self.ids)}",
		]
		legend = "X BRIGHTNESS   Y REGISTER   Z DENSITY   SIZE FITNESS   SHADE TEMPO+REGULARITY   LINE PARENT"
		key = (tuple(lines_l), tuple(self.hud), legend, tuple(self.accent))
		if key == self._hud_key:
			return
		self._hud_key = key
		img = self.hudimg
		img[:] = 0
		acc = tuple(int(c * 255) for c in self.accent) + (255,)
		y = 10
		for j, s in enumerate(lines_l):
			c = (140, 140, 140, 255) if j == 0 else (acc if (j == 2 and pl) else (230, 230, 230, 255))
			text(img, 12, y, s, c)
			y += 11
		y = 10
		for j, s in enumerate(self.hud):
			fresh = j == len(self.hud) - 1
			c = acc if (fresh or "REJECTED" in s) else (200, 200, 200, 255)
			text(img, HW - 12 - 6 * len(s), y, s, c)
			y += 11
		text(img, 12, HH - 18, legend, (120, 120, 120, 255))
		o = self.ownerComp.op("script_hud")
		if o is not None:
			o.cook(force=True)

	# --- outputs -----------------------------------------------------------------------
	def Fill(self, scriptOp, which):
		data, names = (self.branches, BRANCH_CHANS) if which == "branches" else (self.tips, TIP_CHANS)
		scriptOp.clear()
		scriptOp.numSamples = max(1, len(data))
		for k, name in enumerate(names):
			c = scriptOp.appendChan(name)
			c.vals = data[:, k].tolist() if len(data) else [0.0]

	def Image(self, scriptOp, which):
		"""Script TOP onCook: the strip or the HUD (stored top-down; TD wants bottom-up)."""
		img = self.strip if which == "strip" else self.hudimg
		scriptOp.copyNumpyArray(np.ascontiguousarray(img[::-1]))

	def _mirror(self):
		t = self.ownerComp.op("lineage_nodes")
		if t is None:
			return
		t.clear()
		t.appendRow(["id", "parent", "parent2", "gen", "status", "fitness", "x", "y", "z"] + list(TRAITS))
		for i in self.ids:
			n = self.nodes[i]
			x, y, z = self.tpos[n["i"]]
			t.appendRow([i, n["parent"], n["parent2"], n["gen"], n["status"], n["fitness"],
						 round(x, 3), round(y, 3), round(z, 3)] + n["traits"])

	# --- parameter callbacks -------------------------------------------------------------
	def onParValueChange(self, par, prev):
		if par.name in ("Testfile", "Source"):
			self.Load()
		elif par.name in ("Palette", "Scale", "Thickness", "Nodecap", "Historydim"):
			self.dirty = True

	def onParPulse(self, par):
		if par.name == "Reload":
			self.Load()
