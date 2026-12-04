"""Response-Rules engine (Left 4 Dead style).

A rule is *not* attached to a dialogue node. It declares a set of criteria
over the blackboard. Each turn every rule whose criteria all hold (and that is
not cooling down) is a candidate; the one with the highest **specificity**
wins. Equal specificity -> higher priority -> random (seeded) choice.
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

from .blackboard import Blackboard

# How much each kind of criterion contributes to specificity.
OP_WEIGHTS: Dict[str, float] = {
    "eq": 1.0, "in": 0.9, "between": 1.0, "gt": 0.8, "gte": 0.8, "lt": 0.8, "lte": 0.8,
    "ne": 0.3, "nin": 0.3, "exists": 0.4, "contains": 1.0, "regex": 1.0,
}


FOLLOW_KINDS = {"selfq", "valid", "check", "doubt", "agree", "ellip", "why", "more", "eval", "what", "end", "howmuch", "real", "react", "try", "how", "feel"}


class RuleError(ValueError):
    pass


def _num(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


_TESTS: Dict[str, Callable[[Any, Any], bool]] = {
    "eq": lambda v, a: v == a,
    "ne": lambda v, a: v != a,
    "in": lambda v, a: v in a,
    "nin": lambda v, a: v not in a,
    "gt": lambda v, a: _num(v) and v > a,
    "gte": lambda v, a: _num(v) and v >= a,
    "lt": lambda v, a: _num(v) and v < a,
    "lte": lambda v, a: _num(v) and v <= a,
    "between": lambda v, a: _num(v) and a[0] <= v <= a[1],
    "contains": lambda v, a: v is not None and not _num(v) and a in v,
    "regex": lambda v, a: isinstance(v, str) and re.search(a, v) is not None,
    "exists": lambda v, a: (v not in (None, "", "none")) == bool(a),
}


@dataclass(frozen=True)
class Criterion:
    key: str
    op: str
    arg: Any

    @property
    def weight(self) -> float:
        return OP_WEIGHTS[self.op]

    def test(self, bb: Blackboard) -> bool:
        v = bb.get(self.key)
        if v is None and self.op not in ("ne", "nin", "exists"):
            return False
        return _TESTS[self.op](v, self.arg)

    def __str__(self) -> str:
        arg = list(self.arg) if isinstance(self.arg, tuple) else self.arg
        return f"{self.key} {self.op} {arg!r}"


def parse_criteria(when: Optional[Dict[str, Any]], where: str = "") -> List[Criterion]:
    out: List[Criterion] = []
    for key, spec in (when or {}).items():
        if isinstance(spec, dict):
            for op, arg in spec.items():
                if op not in _TESTS:
                    raise RuleError(f"{where}: unknown operator '{op}' on '{key}'")
                if op == "between" and (not isinstance(arg, (list, tuple)) or len(arg) != 2):
                    raise RuleError(f"{where}: 'between' on '{key}' needs [lo, hi]")
                out.append(Criterion(key, op, arg))
        elif isinstance(spec, list):
            out.append(Criterion(key, "in", tuple(spec)))
        else:
            out.append(Criterion(key, "eq", spec))
    return out


def matches(criteria: Iterable[Criterion], bb: Blackboard) -> bool:
    return all(c.test(bb) for c in criteria)


def apply_effects(bb: Blackboard, set_: Dict[str, Any], add: Dict[str, float]) -> None:
    for k, v in (set_ or {}).items():
        bb.set(k, v)
    for k, v in (add or {}).items():
        bb.add(k, v)


# ------------------------------------------------------------------ rules
@dataclass
class Rule:
    id: str
    when: List[Criterion]
    say: List[str] = field(default_factory=list)
    channel: str = "main"  # main | append | open
    priority: int = 0
    bonus: float = 0.0
    cooldown: int = 0  # turns during which this rule can not fire again
    group: Optional[str] = None
    group_cooldown: int = 0
    once: bool = False
    chance: float = 1.0
    set: Dict[str, Any] = field(default_factory=dict)
    add: Dict[str, float] = field(default_factory=dict)
    expect: Optional[str] = None  # sets conv.expect for the *next* turn
    silent: bool = False
    no_append: bool = False
    callback: bool = False  # delivering this rule consumes the pending callback
    # M15: what she says if the user's very next message is a short follow-up about *this* answer:
    # {why|more|eval|what|end|howmuch|real|react: [lines]} (see engine._FU_KIND). Plain text, optional {slots}.
    follow: Dict[str, List[str]] = field(default_factory=dict)
    source: str = ""

    @property
    def specificity(self) -> float:
        return sum(c.weight for c in self.when) + self.bonus

    def matches(self, bb: Blackboard) -> bool:
        return matches(self.when, bb)

    def failing(self, bb: Blackboard) -> List[str]:
        """Debug: the criteria that do NOT hold, as ``"user.topic eq 'pet'  (was 'none')"`` strings."""
        return [f"{c}  (was {bb.get(c.key)!r})" for c in self.when if not c.test(bb)]


_ALLOWED = {f for f in Rule.__dataclass_fields__} | {"when"}


def rule_from_dict(d: Dict[str, Any], source: str = "") -> Rule:
    where = f"{source}:{d.get('id', '?')}"
    if "id" not in d:
        raise RuleError(f"{where}: rule without id")
    unknown = set(d) - _ALLOWED
    if unknown:
        raise RuleError(f"{where}: unknown fields {sorted(unknown)}")
    say = d.get("say", [])
    if isinstance(say, str):
        say = [say]
    if not say and not d.get("silent"):
        raise RuleError(f"{where}: rule has neither 'say' nor 'silent'")
    bad = set(d.get("follow") or {}) - FOLLOW_KINDS
    if bad:
        raise RuleError(f"{where}: unknown follow kinds {sorted(bad)}")
    kw = {k: v for k, v in d.items() if k not in ("when", "say")}
    return Rule(when=parse_criteria(d.get("when"), where), say=list(say), source=source, **kw)


@dataclass
class UsageState:
    """Per-session record of when each rule / group last fired."""
    last: Dict[str, int] = field(default_factory=dict)
    count: Dict[str, int] = field(default_factory=dict)

    def touch(self, rule: Rule, turn: int) -> None:
        for key in [rule.id] + ([f"g:{rule.group}"] if rule.group else []):
            self.last[key] = turn
            self.count[key] = self.count.get(key, 0) + 1


@dataclass
class Match:
    rule: Rule
    score: float
    runners_up: List[str] = field(default_factory=list)


class RuleEngine:
    def __init__(self, rules: Sequence[Rule], rng: Optional[random.Random] = None) -> None:
        ids = [r.id for r in rules]
        dup = {i for i in ids if ids.count(i) > 1}
        if dup:
            raise RuleError(f"duplicate rule ids: {sorted(dup)}")
        self.rules: List[Rule] = list(rules)
        self.by_id: Dict[str, Rule] = {r.id: r for r in rules}
        self.rng = rng or random.Random()

    def _blocked(self, r: Rule, usage: UsageState, turn: int) -> bool:
        if r.once and r.id in usage.count:
            return True
        last = usage.last.get(r.id)
        if r.cooldown and last is not None and turn - last <= r.cooldown:
            return True
        if r.group and r.group_cooldown:
            g = usage.last.get(f"g:{r.group}")
            if g is not None and turn - g <= r.group_cooldown:
                return True
        return False

    def candidates(self, bb: Blackboard, channel: str, usage: UsageState, turn: int,
                   exclude_groups: Iterable[str] = (), only_groups: Optional[Iterable[str]] = None) -> List[Rule]:
        ex = set(exclude_groups)
        only = None if only_groups is None else set(only_groups)
        out = []
        for r in self.rules:
            if r.channel != channel or (r.group and r.group in ex):
                continue
            if only is not None and r.group not in only:      # e.g. while the user is telling a story: milestones only
                continue
            if not r.matches(bb) or self._blocked(r, usage, turn):
                continue
            if r.chance < 1.0 and self.rng.random() >= r.chance:
                continue
            out.append(r)
        return out

    def select(self, bb: Blackboard, channel: str, usage: UsageState, turn: int,
               exclude_groups: Iterable[str] = (), only_groups: Optional[Iterable[str]] = None) -> Optional[Match]:
        cands = self.candidates(bb, channel, usage, turn, exclude_groups, only_groups)
        if not cands:
            return None
        ranked = sorted(cands, key=lambda r: (r.specificity, r.priority), reverse=True)
        top = ranked[0]
        ties = [r for r in ranked if (r.specificity, r.priority) == (top.specificity, top.priority)]
        pick = self.rng.choice(ties)
        return Match(pick, pick.specificity, [r.id for r in ranked if r is not pick][:4])

    # ------------------------------------------------------------ debug / trace (never touches the rng)
    def block_reason(self, r: Rule, usage: UsageState, turn: int) -> Optional[str]:
        if r.once and r.id in usage.count:
            return "once(used)"
        last = usage.last.get(r.id)
        if r.cooldown and last is not None and turn - last <= r.cooldown:
            return f"cooldown({turn - last}/{r.cooldown})"
        if r.group and r.group_cooldown:
            g = usage.last.get(f"g:{r.group}")
            if g is not None and turn - g <= r.group_cooldown:
                return f"group_cooldown({r.group},{turn - g}/{r.group_cooldown})"
        return None

    def explain(self, bb: Blackboard, channel: str, usage: UsageState, turn: int,
                exclude_groups: Iterable[str] = (), only_groups: Optional[Iterable[str]] = None,
                top: int = 6, near: int = 4) -> Dict[str, Any]:
        """Why did (or didn't) a rule win? Pure function of blackboard + usage: it never rolls ``chance`` dice, so
        calling it can not change a seeded conversation.

        * ``cands``   - rules whose criteria hold, best first: ``[id, score, group, flags]`` (flags: chance<1, ...)
        * ``blocked`` - criteria hold but cooldown / once / group-cooldown / excluded group / only_groups said no
        * ``near``    - rules that failed by exactly one criterion (the usual \"why did X not fire\" suspects)
        """
        ex = set(exclude_groups)
        only = None if only_groups is None else set(only_groups)
        cands, blocked, nears = [], [], []
        for r in self.rules:
            if r.channel != channel:
                continue
            bad = [c for c in r.when if not c.test(bb)]
            if bad:
                if len(bad) == 1 and r.when and len(r.when) > 1:
                    nears.append((len(r.when), r.specificity, r.id, f"{bad[0]} (was {bb.get(bad[0].key)!r})"))
                continue
            why = None
            if r.group and r.group in ex:
                why = f"excluded_group({r.group})"
            elif only is not None and r.group not in only:
                why = f"not_in_only_groups({r.group})"
            else:
                why = self.block_reason(r, usage, turn)
            if why:
                blocked.append([r.id, round(r.specificity, 2), why])
                continue
            flags = f"chance={r.chance}" if r.chance < 1.0 else ""
            cands.append((r.specificity, r.priority, r.id, r.group, flags))
        cands.sort(key=lambda x: (x[0], x[1]), reverse=True)
        nears.sort(reverse=True)
        return {"channel": channel,
                "cands": [[i, round(sp, 2), g, f] for sp, _, i, g, f in cands[:top]],
                "n_cands": len(cands),
                "blocked": sorted(blocked, key=lambda x: -x[1])[:top],
                "near": [[i, round(sp, 2), c] for _n, sp, i, c in nears[:near]]}
