import random

import pytest

from nightshift.blackboard import Blackboard
from nightshift.rules import (RuleEngine, RuleError, UsageState, parse_criteria, rule_from_dict)


def R(id, when=None, **kw):
    kw.setdefault("say", ["x"])
    return rule_from_dict({"id": id, "when": when or {}, **kw})


def bb(**kv):
    b = Blackboard()
    for k, v in kv.items():
        b.set(k.replace("__", "."), v)
    return b


def test_operators():
    b = bb(user__act="greet", self__patience=0.3, user__topics=["a", "b"], user__text="hello")
    ok = lambda w: all(c.test(b) for c in parse_criteria(w))
    assert ok({"user.act": "greet"})
    assert ok({"user.act": ["greet", "bye"]})
    assert not ok({"user.act": "bye"})
    assert ok({"self.patience": {"lt": 0.5}}) and not ok({"self.patience": {"gt": 0.5}})
    assert ok({"self.patience": {"between": [0.2, 0.4]}})
    assert ok({"user.topics": {"contains": "a"}})
    assert ok({"user.act": {"ne": "bye"}}) and ok({"missing.key": {"ne": "x"}})
    assert ok({"user.text": {"regex": "^he"}})
    assert ok({"user.act": {"exists": True}}) and ok({"missing.key": {"exists": False}})
    assert not ok({"missing.key": "x"})  # missing keys never satisfy positive criteria


def test_bad_operator_rejected():
    with pytest.raises(RuleError):
        parse_criteria({"a": {"nope": 1}})
    with pytest.raises(RuleError):
        rule_from_dict({"id": "r", "say": ["x"], "bogus": 1})


def test_most_specific_wins():
    rules = [R("generic", {"user.act": "greet"}),
             R("specific", {"user.act": "greet", "self.trust": {"gt": 0.5}}),
             R("catch", {})]
    eng = RuleEngine(rules, random.Random(1))
    b = bb(user__act="greet", self__trust=0.9)
    assert eng.select(b, "main", UsageState(), 1).rule.id == "specific"
    b2 = bb(user__act="greet", self__trust=0.1)
    assert eng.select(b2, "main", UsageState(), 1).rule.id == "generic"


def test_cooldown_and_once_and_group():
    a = R("a", {"user.act": "x"}, cooldown=2, group="g", group_cooldown=3)
    b_ = R("b", {"user.act": "x"}, once=True)
    fallback = R("fb", {})
    eng = RuleEngine([a, b_, fallback], random.Random(0))
    u = UsageState()
    board = bb(user__act="x")
    u.touch(a, 5)
    assert a.id not in [r.id for r in eng.candidates(board, "main", u, 6)]
    assert a.id not in [r.id for r in eng.candidates(board, "main", u, 8)]  # group cooldown
    assert a.id in [r.id for r in eng.candidates(board, "main", u, 9)]
    u.touch(b_, 1)
    assert b_.id not in [r.id for r in eng.candidates(board, "main", u, 50)]


def test_priority_breaks_tie_then_random():
    lo = R("lo", {"user.act": "x"}, priority=0)
    hi = R("hi", {"user.act": "x"}, priority=5)
    eng = RuleEngine([lo, hi], random.Random(0))
    assert eng.select(bb(user__act="x"), "main", UsageState(), 1).rule.id == "hi"
    t1, t2 = R("t1", {"user.act": "x"}), R("t2", {"user.act": "x"})
    eng = RuleEngine([t1, t2], random.Random(3))
    seen = {eng.select(bb(user__act="x"), "main", UsageState(), i).rule.id for i in range(40)}
    assert seen == {"t1", "t2"}


def test_chance_and_channels():
    r = R("c", {}, chance=0.0, channel="append")
    eng = RuleEngine([r], random.Random(0))
    assert eng.select(bb(), "append", UsageState(), 1) is None
    assert eng.select(bb(), "main", UsageState(), 1) is None


def test_duplicate_ids():
    with pytest.raises(RuleError):
        RuleEngine([R("a"), R("a")])


def test_blackboard_bounds_and_ephemeral():
    b = Blackboard(bounds={"self.patience": (0, 1)})
    b.set("self.patience", 5)
    assert b.get("self.patience") == 1
    b.add("self.patience", -3)
    assert b.get("self.patience") == 0
    b.set("user.act", "x"); b.set("flag.k", 1)
    b.clear_ephemeral()
    assert "user.act" not in b and b.get("flag.k") == 1
