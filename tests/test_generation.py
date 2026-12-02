import random
from collections import Counter

from nightshift.agenda import clock_text, clock_vague, duration_text
from nightshift.grammar import Grammar, clean
from nightshift.timing import HumanPlanner


def G(symbols, seed=0, **kw):
    return Grammar(symbols, random.Random(seed), **kw)


def test_nested_symbols_and_slots():
    g = G({"a": ["你好#b#"], "b": ["，{who}"]})
    assert g.expand("#a#", {"who": "小明"}, 1) == "你好，小明"


def test_alternative_needing_missing_slot_is_skipped():
    g = G({"echo": [{"t": "确实{adj}"}, {"t": "嗯"}]})
    outs = {g.expand("#echo#", {}, i) for i in range(30)}
    assert outs == {"嗯"}
    outs = {g.expand("#echo#", {"adj": "累"}, i) for i in range(60)}
    assert outs == {"确实累", "嗯"}


def test_dynamic_symbol_name():
    g = G({"obs_cat": ["猫"], "obs_dog": ["狗"], "pull": ["#obs_{o}#"]})
    assert g.expand("#pull#", {"o": "cat"}, 1) == "猫"
    assert g.expand("#pull#", {"o": "dog"}, 1) == "狗"


def test_repetition_penalty_rotates_wording():
    g = G({"s": ["甲", "乙", "丙", "丁"]}, seed=5, penalty=0.05, window=20)
    seq = [g.expand("#s#", {}, t) for t in range(8)]
    counts = Counter(seq[:4])
    assert len(counts) >= 3, seq  # first four draws almost never repeat


def test_history_export_import():
    g = G({"s": ["甲", "乙"]})
    g.expand("#s#", {}, 3)
    st = g.export_state()
    g2 = G({"s": ["甲", "乙"]}); g2.load_state(st)
    assert g2.history == g.history


def test_realize_rule_templates_and_clean():
    g = G({"x": [""]})
    assert g.realize("r", ["，，你好，，。#x#"], {}, 1) == "你好。"
    assert g.realize("r2", ["{missing}"], {}, 1) == ""
    assert clean("啊 啊 | |") is not None


def test_planner_splits_long_text_and_strips_period():
    p = HumanPlanner({"split": {"chance": 1.0, "max_len": 10}, "strip_period_chance": 1.0}, random.Random(1))
    msgs = p.plan("这个点还不睡的都不是一般人，你是不是也睡不着，我反正是醒着的。", {"user_len": 5})
    assert 2 <= len(msgs) <= 3
    assert not msgs[-1].text.endswith("。")
    assert all(m.typing_ms > 0 for m in msgs)


def test_planner_explicit_bubbles_and_repair():
    p = HumanPlanner({"split": {"chance": 0}}, random.Random(1))
    msgs = p.plan("我觉得你其实…~~算了，当我没说||对了", {"user_len": 0})
    assert [m.kind for m in msgs] == ["normal", "repair", "normal"]
    assert msgs[1].delay_ms >= 1400  # a real pause before the repair
    assert msgs[0].text == "我觉得你其实…"


def test_planner_delay_scales_with_length():
    p = HumanPlanner({"split": {"chance": 0}, "typing": {"jitter": 0}}, random.Random(1))
    short = p.plan("好", {})[0].typing_ms
    long = p.plan("这是一句稍微长一些的话，用来测试打字时长", {})[0].typing_ms
    assert long > short


def test_planner_typo_then_correction():
    p = HumanPlanner({"split": {"chance": 0}, "typo_chance": 1.0, "typos": {"觉得": "觉的"}}, random.Random(1))
    msgs = p.plan("我觉得不行", {})
    assert msgs[0].text == "我觉的不行" and msgs[1].text == "*觉得" and msgs[1].kind == "correction"


def test_clock_text():
    assert clock_text(2 * 60 + 40) == "两点四十"
    assert clock_text(3 * 60) == "三点整"
    assert clock_text(1 * 60 + 5) == "一点零五"
    assert clock_vague(2 * 60 + 55) == "快三点了"
    assert clock_vague(2 * 60 + 5) == "刚过两点"
    assert duration_text(150) == "两个半小时"
    assert duration_text(40) == "四十分钟"
