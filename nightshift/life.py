"""Daily-life layer: what hyato is physically doing while she chats.

A person is never just "a chat endpoint": she is on a delivery run, her phone
is dying, she is hungry, a gig-group message pings. This module keeps that small
world consistent for the whole session and exposes it to the rule engine:

    blackboard keys   life.gig  life.on_gig  life.earned  life.battery  life.hunger
                      life.doing  life.event (the interruption of *this* turn, or "none")
    grammar slots     {gig_label} {doing} {earned_text} {battery_pct} {gig_pay}

Everything is declared in ``data/life.yaml`` (gigs, what she does per part of the
day, random events). Python only executes it. All randomness goes through the
injected ``random.Random`` so transcripts stay reproducible.
"""
from __future__ import annotations

import random
from typing import Any, Dict, List, Optional, Tuple

from .agenda import num2cn
from .blackboard import Blackboard
from .rules import Criterion, matches, parse_criteria


def money_text(x: float) -> str:
    """Vague spoken amount: 六十来块 / 一百多块 / 两百多块."""
    x = int(x)
    if x < 10:
        return "几块钱"
    if x < 100:
        return f"{num2cn(x // 10 * 10)}来块"
    h = x // 100
    return f"{'两' if h == 2 else num2cn(h)}百多块"


def battery_text(b: float) -> str:
    return f"百分之{num2cn(max(1, int(b)))}"


class Life:
    def __init__(self, cfg: Optional[Dict[str, Any]], rng: Optional[random.Random] = None) -> None:
        self.cfg = cfg or {}
        self.rng = rng or random.Random()
        self.gigs: List[Dict[str, Any]] = self.cfg.get("gigs", [])
        self.idle: Dict[str, List[str]] = self.cfg.get("idle_doing", {})
        self.rates = {"hunger_per_turn": 0.025, "battery_drop": [1, 3], "battery_drop_on_gig": [2, 4],
                      "max_gap_min": 45, "event_gap": 4, **self.cfg.get("rates", {})}
        self.events: List[Tuple[str, List[Criterion], float, int]] = [
            (e["id"], parse_criteria(e.get("when"), f"life.event:{e['id']}"),
             float(e.get("chance", 0.1)), int(e.get("cooldown", 8)))
            for e in self.cfg.get("events", [])]
        self.enabled = bool(self.gigs)

    # ------------------------------------------------------------------ init
    def _pick_gig(self) -> Dict[str, Any]:
        weights = [float(g.get("weight", 1)) for g in self.gigs]
        return self.rng.choices(self.gigs, weights=weights, k=1)[0]

    def initial_state(self) -> Dict[str, Any]:
        if not self.enabled:
            return {}
        g = self._pick_gig()
        lo, hi = self.cfg.get("battery_start", [35, 90])
        return {
            "life.gig": g["id"], "life.on_gig": False, "life.earned": 0.0,
            "life.battery": float(self.rng.randint(lo, hi)),
            "life.hunger": round(self.rng.uniform(0.1, 0.5), 3),
            "life.event": "none", "life.doing": "", "life.doing_period": "",
            "life.last_min": None, "life.ev_last": {},
        }

    def gig(self, bb: Blackboard) -> Optional[Dict[str, Any]]:
        gid = bb.get("life.gig")
        return next((g for g in self.gigs if g["id"] == gid), None)

    # ------------------------------------------------------------------ step
    def step(self, bb: Blackboard, turn: int) -> None:
        """Advance the little world by one user turn (call after the clock moved)."""
        if not self.enabled:
            return
        gig = self.gig(bb)
        if gig is None:
            return
        period = bb.get("time.period", "afternoon")
        minutes = float(bb.get("time.minutes", 0.0))
        last = bb.get("life.last_min")
        gap = 0.0 if last is None else (minutes - float(last)) % 1440
        gap = min(gap, float(self.rates["max_gap_min"]))
        bb.set("life.last_min", minutes)

        on = period in gig.get("active", [])
        bb.set("life.on_gig", on)
        if on and gig.get("rate"):
            lo, hi = gig["rate"]
            bb.add("life.earned", round(self.rng.uniform(lo, hi) * gap / 60.0, 2))

        bb.add("life.hunger", float(self.rates["hunger_per_turn"]))
        d = self.rates["battery_drop_on_gig" if on else "battery_drop"]
        bb.add("life.battery", -self.rng.randint(int(d[0]), int(d[1])))

        # what she is doing right now: stable inside a period, occasionally re-rolled
        if bb.get("life.doing_period") != period or not bb.get("life.doing") or self.rng.random() < 0.2:
            pool = (gig.get("doing", {}) if on else self.idle).get(period) or self.idle.get(period) or ["在忙点事"]
            bb.set("life.doing", self.rng.choice(pool))
            bb.set("life.doing_period", period)

        bb.set("life.event", self._roll_event(bb, turn))

    def _roll_event(self, bb: Blackboard, turn: int) -> str:
        last: Dict[str, int] = dict(bb.get("life.ev_last") or {})
        any_last = bb.get("life.ev_any")
        if any_last is not None and turn - int(any_last) <= int(self.rates["event_gap"]):
            return "none"          # one thing at a time: no battery + hunger + order ping pile-up
        for eid, crit, chance, cooldown in self.events:
            if eid in last and turn - last[eid] <= cooldown:
                continue
            if not matches(crit, bb):
                continue
            if chance < 1.0 and self.rng.random() >= chance:
                continue
            last[eid] = turn
            bb.set("life.ev_last", last)
            bb.set("life.ev_any", turn)
            return eid
        return "none"

    def new_day(self, bb: Blackboard) -> None:
        """She comes back after many hours: a different day, a different gig, a fresh phone."""
        if self.enabled:
            bb.update({k: v for k, v in self.initial_state().items() if k != "life.ev_last"})

    # ----------------------------------------------------------------- slots
    def slots(self, bb: Blackboard) -> Dict[str, str]:
        if not self.enabled:
            return {}
        gig = self.gig(bb)
        s: Dict[str, str] = {}
        if gig:
            s["gig_label"] = gig.get("label", "")
            if gig.get("pay"):
                s["gig_pay"] = gig["pay"]
        s["doing"] = bb.get("life.doing", "") or ""
        s["battery_pct"] = battery_text(bb.get("life.battery", 50))
        earned = bb.get("life.earned", 0.0)
        if earned >= 10:
            s["earned_text"] = money_text(earned)
        return {k: v for k, v in s.items() if v}
