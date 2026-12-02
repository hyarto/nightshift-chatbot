"""The character's private state (idea #2): patience / trust / mood / energy,
a rotating obsession, and a virtual night-shift clock.

Everything numeric is declared in persona.yaml (``initial``, ``bounds``,
``baseline_per_turn``, ``dynamics``); this module only executes it.
"""
from __future__ import annotations

import random
from typing import Any, Dict, List, Optional

from .blackboard import Blackboard
from .rules import apply_effects, matches, parse_criteria

_CN = ["十二", "一", "二", "三", "四", "五", "六", "七", "八", "九", "十", "十一"]
_DIG = ["零", "一", "二", "三", "四", "五", "六", "七", "八", "九"]


def num2cn(n: int) -> str:
    if n < 10:
        return _DIG[n]
    if n < 20:
        return "十" + (_DIG[n - 10] if n > 10 else "")
    return _DIG[n // 10] + "十" + (_DIG[n % 10] if n % 10 else "")


def hour_cn(h: int) -> str:
    h12 = h % 12
    return "两" if h12 == 2 else _CN[h12]


def clock_text(minutes: float) -> str:
    h, m = int(minutes // 60) % 24, int(minutes % 60)
    if m == 0:
        return f"{hour_cn(h)}点整"
    if m == 30:
        return f"{hour_cn(h)}点半"
    return f"{hour_cn(h)}点{('零' + _DIG[m]) if m < 10 else num2cn(m)}"


def clock_vague(minutes: float) -> str:
    h, m = int(minutes // 60) % 24, int(minutes % 60)
    if m >= 50:
        return f"快{hour_cn((h + 1) % 24)}点了"
    if m <= 10:
        return f"刚过{hour_cn(h)}点"
    if 25 <= m <= 35:
        return f"{hour_cn(h)}点半左右"
    return f"{hour_cn(h)}点多"


def duration_text(mins: float) -> str:
    mins = int(mins)
    if mins < 5:
        return "几分钟"
    if mins < 60:
        return f"{num2cn(int(round(mins / 5) * 5) or 5)}分钟"
    h, rem = divmod(mins, 60)
    hc = "两" if h == 2 else num2cn(h)
    if rem < 20:
        return f"{hc}个多小时"
    if rem < 45:
        return f"{hc}个半小时"
    h += 1
    return f"{'两' if h == 2 else num2cn(h)}个小时左右"


class Agenda:
    def __init__(self, persona: Dict[str, Any], rng: Optional[random.Random] = None) -> None:
        self.p = persona
        self.rng = rng or random.Random()
        a = persona.get("agenda", {})
        self.obsessions: List[str] = [o["id"] for o in a.get("obsessions", [])]
        self.labels: Dict[str, str] = {o["id"]: o.get("label", o["id"]) for o in a.get("obsessions", [])}
        self.pull_limit = int(a.get("pulls_before_rotate", 3))
        self.baseline: Dict[str, float] = persona.get("baseline_per_turn", {})
        self.mood_regress = float(persona.get("mood_regress", 0.05))
        self.dyn = [(d.get("id", "?"), parse_criteria(d.get("when"), f"dynamics:{d.get('id')}"),
                     d.get("add", {}), d.get("set", {})) for d in persona.get("dynamics", [])]
        self.clock = persona.get("clock", {})

    @property
    def bounds(self) -> Dict[str, Any]:
        return {k: tuple(v) for k, v in self.p.get("bounds", {}).items()}

    def initial_state(self) -> Dict[str, Any]:
        st = dict(self.p.get("initial", {}))
        if self.obsessions:
            st["self.obsession"] = self.obsessions[0]
            st["self.obsession_pulls"] = 0
        lo, hi = self.clock.get("start_range", ["01:00", "03:00"])
        tm = lambda s: int(s.split(":")[0]) * 60 + int(s.split(":")[1])
        st["time.minutes"] = float(self.rng.randint(tm(lo), tm(hi)))
        st["time.off_minutes"] = float(tm(self.clock.get("off_work", "06:00")))
        st["conv.turn"] = 0
        st["conv.cold_streak"] = 0
        return st

    # -- per-turn update
    def step(self, bb: Blackboard) -> None:
        for k, d in self.baseline.items():
            bb.add(k, d)
        mood = bb.get("self.mood", 0.0)
        bb.set("self.mood", mood * (1 - self.mood_regress))
        fired = []
        for did, crit, add, set_ in self.dyn:
            if matches(crit, bb):
                apply_effects(bb, set_, add)
                fired.append(did)
        bb.set("agenda.fired", fired)
        self._advance_clock(bb)
        self._rotate(bb)

    def _advance_clock(self, bb: Blackboard) -> None:
        lo, hi = self.clock.get("minutes_per_turn", [2, 6])
        bb.add("time.minutes", self.rng.randint(lo, hi))
        m = bb.get("time.minutes", 0.0)
        off = bb.get("time.off_minutes", 360.0)
        bb.set("time.hour", int(m // 60) % 24)
        bb.set("time.period", "late_night" if m < 240 else "dawn" if m < off else "morning")
        bb.set("time.minutes_to_off", max(0, int(off - m)))
        bb.set("time.off_shift", m >= off)

    def _rotate(self, bb: Blackboard) -> None:
        if not self.obsessions:
            return
        if bb.get("self.obsession_pulls", 0) >= self.pull_limit:
            cur = bb.get("self.obsession")
            i = self.obsessions.index(cur) if cur in self.obsessions else -1
            bb.set("self.obsession", self.obsessions[(i + 1) % len(self.obsessions)])
            bb.set("self.obsession_pulls", 0)

    # -- slot helpers
    def time_slots(self, bb: Blackboard) -> Dict[str, str]:
        m = bb.get("time.minutes", 0.0)
        slots = {"time_text": clock_text(m), "time_vague": clock_vague(m)}
        left = bb.get("time.minutes_to_off", 0)
        if left > 0:
            slots["off_in"] = duration_text(left)
        return slots

    def obsession_slots(self, bb: Blackboard) -> Dict[str, str]:
        o = bb.get("self.obsession")
        return {"obsession": o, "obsession_label": self.labels.get(o, o)} if o else {}
