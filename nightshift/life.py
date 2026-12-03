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
        self.arcs: List[Dict[str, Any]] = self.cfg.get("arcs", [])
        self.arc_cfg = {"min_gap_turns": 8, "chance": 0.3, "day_chance": 0.7, **self.cfg.get("arc_rates", {})}

    # ------------------------------------------------------------------ init
    def _pick_gig(self, weekday: Optional[int] = None) -> Dict[str, Any]:
        """Weighted draw; gigs may declare ``weekend_x`` / ``weekday_x`` multipliers (tutoring and mall promo are\n        weekend work, the warehouse is a weekday job)."""
        key = None if weekday is None else ("weekend_x" if weekday % 7 >= 5 else "weekday_x")
        weights = [float(g.get("weight", 1)) * (float(g.get(key, 1)) if key else 1.0) for g in self.gigs]
        return self.rng.choices(self.gigs, weights=weights, k=1)[0]

    def initial_state(self, weekday: Optional[int] = None) -> Dict[str, Any]:
        if not self.enabled:
            return {}
        g = self._pick_gig(weekday)
        lo, hi = self.cfg.get("battery_start", [35, 90])
        return {
            "life.gig": g["id"], "life.on_gig": False, "life.earned": 0.0,
            "life.battery": float(self.rng.randint(lo, hi)),
            "life.hunger": round(self.rng.uniform(0.1, 0.5), 3),
            "life.event": "none", "life.doing": "", "life.doing_period": "",
            "life.last_min": None, "life.ev_last": {},
            "life.day": 0, "life.arc": "", "life.arc_i": -1, "life.arc_turn": 0, "life.arc_done": [],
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
        self._arc_tick(bb, turn)

    # ------------------------------------------------------------------ arcs (her own ongoing little stories)
    def arc(self, bb: Blackboard) -> Optional[Dict[str, Any]]:
        aid = bb.get("life.arc")
        return next((a for a in self.arcs if a["id"] == aid), None) if aid else None

    def _arc_advance(self, bb: Blackboard, turn: int) -> bool:
        """Move the current story one stage on; a finished story is retired and the next one begins."""
        arc, i = self.arc(bb), int(bb.get("life.arc_i", -1))
        done = list(bb.get("life.arc_done") or [])
        if arc is not None and 0 <= i + 1 < len(arc["stages"]):
            bb.set("life.arc_i", i + 1)
            # M13.3: the user advised her about this very story -> this stage goes the way they suggested (once)
            took = arc.get("took") or []
            branch = bool(bb.get("life.advised") == arc["id"] and i + 1 < len(took) and took[i + 1])
            bb.set("life.arc_took", branch)
            if branch:
                bb.set("life.advised", "")
        else:
            bb.set("life.arc_took", False)
            if arc is not None and arc["id"] not in done:
                done.append(arc["id"])
                bb.set("life.arc_done", done)
            pool = [a for a in self.arcs if a["id"] not in done]
            if not pool:                      # she has lived through all of them: life repeats (rent comes every month)
                pool = [a for a in self.arcs if arc is None or a["id"] != arc["id"]] or self.arcs
                if not pool:
                    bb.update({"life.arc": "", "life.arc_i": -1})
                    return False
            bb.update({"life.arc": self.rng.choice(pool)["id"], "life.arc_i": 0})
        bb.set("life.arc_turn", turn)
        bb.set("mem.arc_new", True)
        bb.set("life.arc_pending", True)      # not lost if this turn has no room for an aside: told when she can
        return True

    def _arc_tick(self, bb: Blackboard, turn: int) -> None:
        if not self.arcs:
            return
        if self.arc(bb) is None and not bb.get("life.arc_done"):          # her life already has a storyline when you meet
            self._arc_advance(bb, turn)
            bb.update({"mem.arc_new": False, "life.arc_pending": False})
            return
        if turn - int(bb.get("life.arc_turn", 0)) >= int(self.arc_cfg["min_gap_turns"]) \
                and self.rng.random() < float(self.arc_cfg["chance"]):
            self._arc_advance(bb, turn)

    def arc_status(self, bb: Blackboard, text: str) -> str:
        """User asks \"后来呢\": which of her stories do they mean? generic (no keyword) | hit (the running one) |
        done (already resolved) | evergreen (always true: rent) | none (never happened: she says so instead of inventing it)."""
        hit = next((a for a in self.arcs if any(k in text for k in a.get("keys", []))), None)
        if hit is None:
            return "generic"
        if hit["id"] == bb.get("life.advice_told"):      # she already reported what happened after the user's advice
            return "advised"
        if hit["id"] == bb.get("life.arc"):
            return "hit"
        if hit.get("evergreen"):
            return "evergreen"
        return "done" if hit["id"] in (bb.get("life.arc_done") or []) else "none"

    def arc_relates(self, bb: Blackboard, topics: List[str]) -> bool:
        """Does what the user is talking about touch her current story? (then she can say \"我这边也有类似的\")"""
        arc = self.arc(bb)
        return bool(arc and set(arc.get("relate", [])) & set(topics) and self.arc_text(bb))

    def advice_target(self, bb: Blackboard, text: str) -> bool:
        """\"你该跟房东谈谈\": if the advice is about her running story (or the evergreen rent one) she keeps it in mind and\n        the next stage of that story follows the advice (see ``took`` in life.yaml). True = she took it on board."""
        hit = next((a for a in self.arcs if any(k in text for k in a.get("keys", []))), None)
        if hit is None or not (hit["id"] == bb.get("life.arc") or hit.get("evergreen")) or not hit.get("took"):
            return False
        bb.set("life.advised", hit["id"])
        return True

    def arc_text(self, bb: Blackboard) -> str:
        arc, i = self.arc(bb), int(bb.get("life.arc_i", -1))
        if arc is None or not (0 <= i < len(arc["stages"])):
            return ""
        took = arc.get("took") or []
        if bb.get("life.arc_took") and i < len(took) and took[i]:
            return took[i]
        st = arc["stages"][i]
        return st if isinstance(st, str) else st.get("say", "")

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

    _KEEP = ("life.ev_last", "life.day", "life.arc", "life.arc_i", "life.arc_turn", "life.arc_done")

    def close_day(self, bb: Blackboard) -> Optional[Dict[str, Any]]:
        """Summary of the day that is ending (kept in the diary so \"你昨天干嘛了\" has a consistent answer)."""
        g = self.gig(bb) if self.enabled else None
        if g is None:
            return None
        out = {"gig": g["id"], "earned": int(float(bb.get("life.earned", 0.0) or 0.0))}
        if bb.get("time.weekday") is not None:
            out["wd"] = int(bb.get("time.weekday"))
        return out

    def new_day(self, bb: Blackboard) -> None:
        """She comes back after many hours: a different day, a different gig, a fresh phone."""
        if self.enabled:
            day = int(bb.get("life.day", 0)) + 1
            wd = (int(bb.get("time.weekday", 0) if bb.get("time.weekday") is not None else 0) + 1) % 7
            bb.update({"time.weekday": wd, "time.weekend": wd >= 5, "time.tomorrow_weekend": (wd + 1) % 7 >= 5})
            if bb.get("time.ord") is not None:                  # M14.4 the calendar date moves with the weekday
                bb.set("time.ord", int(bb.get("time.ord")) + 1)
            bb.update({k: v for k, v in self.initial_state(wd).items() if k not in self._KEEP})
            bb.set("life.day", day)
            if self.arcs and self.rng.random() < float(self.arc_cfg["day_chance"]):   # a night went by: her story moved on
                self._arc_advance(bb, int(bb.get("conv.turn", 0)))

    # ------------------------------------------------------------------ diary
    def past_entry(self, diary: Dict[str, Any], day: int, offset: int,
                   weekday: Optional[int] = None) -> Optional[Dict[str, Any]]:
        """What she did ``offset`` days ago. Real days come from the diary; days before the first chat are\n        invented once and then kept (so she never contradicts herself)."""
        if not self.enabled or offset < 1:
            return None
        key = str(day - offset)
        if key not in diary:
            diary[key] = self._invent_day(None if weekday is None else (weekday - offset) % 7)
        return diary[key]

    def _invent_day(self, weekday: Optional[int] = None) -> Dict[str, Any]:
        g = self._pick_gig(weekday)
        rate = g.get("rate")
        earned = int(self.rng.uniform(*rate) * self.rng.uniform(4, 8)) if rate else 0
        out = {"gig": g["id"], "earned": earned}
        if weekday is not None:
            out["wd"] = weekday
        return out

    def weekend_entry(self, diary: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if not self.enabled:
            return None
        if "weekend" not in diary:
            diary["weekend"] = self._invent_day(self.rng.choice((5, 6)))
        return diary["weekend"]

    def past_slots(self, entry: Optional[Dict[str, Any]], prefix: str) -> Dict[str, str]:
        if not entry:
            return {}
        g = next((x for x in self.gigs if x["id"] == entry.get("gig")), None)
        out: Dict[str, str] = {}
        if g:
            out[f"{prefix}_gig"] = g.get("label", "")
            if entry.get("earned", 0) >= 10:
                out[f"{prefix}_earned"] = money_text(entry["earned"])
        return {k: v for k, v in out.items() if v}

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
        s["arc_text"] = self.arc_text(bb)
        return {k: v for k, v in s.items() if v}
