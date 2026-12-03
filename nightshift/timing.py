"""Imperfect rhythm: typing delays, bubble splitting, self-repair, tiny typos."""
from __future__ import annotations

import random
import re
from typing import Any, Dict, List, Optional, Tuple

from .interfaces import Message

_CLAUSE = re.compile(r"[^，。！？…、；]+[，。！？…、；]*")


def _rng_range(rng: random.Random, pair: Any) -> float:
    lo, hi = pair
    return rng.uniform(lo, hi)


class HumanPlanner:
    """Implements the ``Planner`` protocol. Pure function of (text, ctx, rng)."""

    def __init__(self, cfg: Optional[Dict[str, Any]] = None, rng: Optional[random.Random] = None) -> None:
        c = cfg or {}
        self.rng = rng or random.Random()
        self.typing = {"cps": 5.0, "jitter": 0.25, "min_ms": 600, "max_ms": 7000, **c.get("typing", {})}
        self.think = c.get("think_ms", [500, 1800])
        self.read_ms_per_char = c.get("read_ms_per_char", 18)
        self.between = c.get("between_ms", [350, 1300])
        self.split = {"max_len": 18, "min_chunk": 8, "max_parts": 3, "chance": 0.75, **c.get("split", {})}
        self.repair_pause = c.get("repair_pause_ms", [1400, 2600])
        self.correction_pause = c.get("correction_pause_ms", [500, 1100])
        self.typo_chance = c.get("typo_chance", 0.0)
        self.typos: Dict[str, str] = c.get("typos", {})
        self.strip_period = c.get("strip_period_chance", 0.85)
        self.recall_chance = float(c.get("recall_chance", 0.0))   # "hyato 撤回了一条消息"
        self.recall_min_len = int(c.get("recall_min_len", 6))
        self.style = {"emoji_chance": 0.0, "tilde_chance": 0.0, "stretch_chance": 0.0,
                      "emoji_pos": [], "emoji_neg": [], "emoji_tired": [], **c.get("style", {})}
        self.sticker = {"chance": 0.0, "neutral_factor": 0.35, "pos": [], "neg": [], "tired": [], "neutral": [], **c.get("sticker", {})}
        self.away_ms = c.get("away_ms", [20000, 90000])        # how long she is gone ("@@")
        self.burst_wait_ms = float(c.get("burst_wait_ms", 1200))   # per extra message in a burst: she waits for the user to finish
        self.hesitate = {"chance": 0.0, "weighty_factor": 3.0, "shown_ms": [1200, 3000], "gap_ms": [1500, 4000], **c.get("hesitate", {})}
        self.busy_factor = float(c.get("busy_factor", 1.6))    # slower replies while on a gig

    # -- text shaping
    def _auto_split(self, part: str) -> List[str]:
        s = self.split
        if len(part) <= s["max_len"] or self.rng.random() > s["chance"]:
            return [part]
        clauses = _CLAUSE.findall(part)
        if len(clauses) < 2:
            return [part]
        chunks: List[str] = []
        cur = ""
        for cl in clauses:
            cur += cl
            if len(cur) >= s["min_chunk"] and len(chunks) < s["max_parts"] - 1:
                chunks.append(cur)
                cur = ""
        if cur:
            if chunks and len(cur) < 4:
                chunks[-1] += cur
            else:
                chunks.append(cur)
        return chunks

    def _finish(self, chunk: str, last: bool) -> str:
        chunk = chunk.strip().rstrip("，、；")
        if chunk.endswith("。") and (not last or self.rng.random() < self.strip_period):
            chunk = chunk[:-1]
        return chunk

    def _typo(self, chunks: List[Tuple[str, str]]) -> List[Tuple[str, str]]:
        if not self.typos or self.rng.random() >= self.typo_chance:
            return chunks
        for i, (txt, kind) in enumerate(chunks):
            hits = [w for w in self.typos if w in txt]
            if hits and kind == "normal":
                w = self.rng.choice(hits)
                chunks = chunks[:i] + [(txt.replace(w, self.typos[w], 1), kind), ("*" + w, "correction")] + chunks[i + 1:]
                break
        return chunks

    # -- recall: she types something, thinks better of it, deletes it
    def _recall(self, chunks: List[Tuple[str, str]]) -> Tuple[List[Tuple[str, str]], bool]:
        if self.recall_chance <= 0 or self.rng.random() >= self.recall_chance:
            return chunks, False
        ok = [i for i, (t, k) in enumerate(chunks) if k == "normal" and len(t) >= self.recall_min_len]
        if not ok:
            return chunks, False
        i = self.rng.choice(ok)
        return chunks[:i] + [("撤回了一条消息", "recall")] + chunks[i:], True

    # -- voice: mood / energy / closeness change punctuation, stretching and emoji
    def _style(self, txt: str, ctx: Dict[str, Any]) -> str:
        st = self.style
        if ctx.get("gentle"):          # the user is down: no jokes in the voice, no emoji, no tilde
            return txt.rstrip("～~") if txt.endswith(("～", "~")) else txt
        mood, trust = float(ctx.get("mood", 0.0)), float(ctx.get("trust", 0.0))
        energy = float(ctx.get("energy", 0.7))
        if not any(st[k] for k in ("emoji_chance", "tilde_chance", "stretch_chance")):
            return txt
        if "哈哈" in txt and mood > 0.2 and self.rng.random() < st["stretch_chance"]:
            txt = txt.replace("哈哈哈", "哈哈", 1).replace("哈哈", "哈哈哈" + "哈" * self.rng.randint(0, 2), 1)
        if energy < 0.3:
            txt = txt.rstrip("。！～~")                      # too tired to punctuate
        if txt.endswith(("？", "?")) or any(ch in txt[-2:] for ch in "😂😭🥲🙃😮😴🥹"):
            return txt
        if trust > 0.45 and mood > 0.15 and self.rng.random() < st["tilde_chance"]:
            return txt.rstrip("。！") + "～"
        strength = min(1.0, 0.4 + abs(mood) * 1.5 + max(0.0, 0.3 - energy))
        if self.rng.random() < st["emoji_chance"] * strength:
            pool = st["emoji_pos"] if mood > 0.15 else st["emoji_tired"] if energy < 0.3 else st["emoji_neg"] if mood < -0.15 else []
            if pool:
                return txt.rstrip("。") + self.rng.choice(pool)
        return txt

    # -- sticker: a bubble of its own, picked by mood (never after a question: someone is waiting for an answer)
    def _sticker(self, msgs: List[Message], ctx: Dict[str, Any]) -> List[Message]:
        st = self.sticker
        if st["chance"] <= 0 or not msgs or msgs[-1].kind not in ("normal", "away_return") or ctx.get("no_sticker") or ctx.get("gentle"):
            return msgs
        last = msgs[-1].text
        if last.endswith(("？", "?")) or any(ch in last[-2:] for ch in "😂😭🥲🙃😮😴🥹🤣😆"):
            return msgs
        mood, energy = float(ctx.get("mood", 0.0)), float(ctx.get("energy", 0.7))
        pool, factor = ([], 1.0)
        if mood > 0.15:
            pool = st["pos"]
        elif mood < -0.15:
            pool = st["neg"]
        elif energy < 0.3:
            pool = st["tired"]
        else:
            pool, factor = st["neutral"], float(st["neutral_factor"])
        if not pool or self.rng.random() >= st["chance"] * factor * min(1.0, 0.5 + abs(mood) * 1.5):
            return msgs
        msgs.append(Message("[表情包:" + self.rng.choice(pool) + "]", int(_rng_range(self.rng, self.between)), 500, "sticker"))
        return msgs

    def _hesitate(self, msgs: List[Message], ctx: Dict[str, Any]) -> List[Message]:
        """M11.5: the typing indicator appears, stops, and only later does the real message come (she picked her words).
        More likely when the moment is weighty (the user is hurting / confiding, she is being straight with them)."""
        h = self.hesitate
        if h["chance"] <= 0 or any(m.kind == "recall" for m in msgs):
            return msgs
        p = h["chance"] * (h["weighty_factor"] if ctx.get("weighty") else 1.0)
        ok = [m for m in msgs if m.kind in ("normal", "repair") and m.text]
        if not ok or self.rng.random() >= p:
            return msgs
        m = ok[0] if self.rng.random() < 0.7 else self.rng.choice(ok)
        m.hesitate_ms = int(_rng_range(self.rng, h["shown_ms"]))
        m.hesitate_gap_ms = int(_rng_range(self.rng, h["gap_ms"]))
        return msgs

    def plan(self, text: str, ctx: Dict[str, Any]) -> List[Message]:
        return self._sticker(self._hesitate(self._plan(text, ctx), ctx), ctx)

    def _plan(self, text: str, ctx: Dict[str, Any]) -> List[Message]:
        raw = [p.strip() for p in text.split("||") if p.strip()]
        chunks: List[Tuple[str, str]] = []
        for part in raw:
            if "@@" in part:   # she walks away; the rest comes after a long pause
                a, b = part.split("@@", 1)
                chunks += [(c, "normal") for c in self._auto_split(a.strip())] if a.strip() else []
                chunks += [(b.strip(), "away_return")]
            elif "~~" in part:
                a, b = part.split("~~", 1)
                chunks += [(a.strip(), "normal"), (b.strip(), "repair")]
            else:
                chunks += [(c, "normal") for c in self._auto_split(part)]
        chunks = [(t, "sticker" if t.startswith("[表情包:") else k) for t, k in chunks if t.strip()]   # rules may send one explicitly
        chunks = self._typo(chunks)
        chunks, _ = self._recall(chunks)

        energy = float(ctx.get("energy", 0.7))
        speed = min(1.5, max(0.8, 1 + (0.6 - energy) * 0.5))  # tired -> a bit slower
        t = self.typing
        msgs: List[Message] = []
        for i, (txt, kind) in enumerate(chunks):
            if kind == "recall":
                # the typing bubble appears, then vanishes: count as a short message of its own
                delay = _rng_range(self.rng, self.think) if not msgs else _rng_range(self.rng, self.between)
                msgs.append(Message(txt, int(delay * speed), int(_rng_range(self.rng, [900, 2200]) * speed), "recall"))
                continue
            if kind == "sticker":
                delay = _rng_range(self.rng, self.think) if not msgs else _rng_range(self.rng, self.between)
                msgs.append(Message(txt.strip(), int(delay * speed), 500, "sticker"))
                continue
            txt = self._finish(txt, last=i == len(chunks) - 1)
            if not txt:
                continue
            if kind in ("normal", "away_return") and i == len(chunks) - 1:
                txt = self._style(txt, ctx)
            if not msgs:
                delay = _rng_range(self.rng, self.think) + int(ctx.get("user_len", 0)) * self.read_ms_per_char
            elif kind == "away_return":
                delay = _rng_range(self.rng, self.away_ms)
            elif kind == "repair":
                delay = _rng_range(self.rng, self.repair_pause)
            elif kind == "correction":
                delay = _rng_range(self.rng, self.correction_pause)
            else:
                delay = _rng_range(self.rng, self.between)
            jitter = self.rng.uniform(1 - t["jitter"], 1 + t["jitter"])
            typing = len(txt) / t["cps"] * 1000 * jitter * speed
            if kind == "correction":
                typing *= 0.5
            if not msgs and ctx.get("busy"):
                delay *= self.busy_factor
            msgs.append(Message(txt, int(delay if kind == "away_return" else delay * speed), int(max(t["min_ms"] if kind != "correction" else 300,
                                                                    min(t["max_ms"], typing))), kind))
        return msgs
