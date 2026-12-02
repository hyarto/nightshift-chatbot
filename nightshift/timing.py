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
        self.away_ms = c.get("away_ms", [20000, 90000])        # how long she is gone ("@@")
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

    def plan(self, text: str, ctx: Dict[str, Any]) -> List[Message]:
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
        chunks = [(t, k) for t, k in chunks if t.strip()]
        chunks = self._typo(chunks)

        energy = float(ctx.get("energy", 0.7))
        speed = min(1.5, max(0.8, 1 + (0.6 - energy) * 0.5))  # tired -> a bit slower
        t = self.typing
        msgs: List[Message] = []
        for i, (txt, kind) in enumerate(chunks):
            txt = self._finish(txt, last=i == len(chunks) - 1)
            if not txt:
                continue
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
            if i == 0 and ctx.get("busy"):
                delay *= self.busy_factor
            msgs.append(Message(txt, int(delay * speed), int(max(t["min_ms"] if kind != "correction" else 300,
                                                                    min(t["max_ms"], typing))), kind))
        return msgs
