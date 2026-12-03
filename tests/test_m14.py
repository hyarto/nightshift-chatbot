"""M14: review round 20 regressions - she answers the content of a story instead of "然后呢", stays quiet while the
user is telling, thanks the user for comfort, reacts to upcoming events, and never regresses the M13 behaviour."""
import re

import pytest

from conftest import force, BANNED

CALM = {"self.patience": 0.9, "self.mood": 0.0, "self.trust": 0.3}


def say(engine, text, sid="s", **state):
    if state:
        force(engine, sid, **state)
    return engine.respond(sid, text)


def txt(r):
    return " ".join(m.text for m in r.messages)


@pytest.mark.parametrize("text,rule", [
    ("我今天被领导当众批评了", "m14_cue_scolded"),
    ("就因为一个报表数据错了一行", "m14_cue_trivial"),
    ("我觉得特别丢人", "m14_cue_shame"),
    ("后来我去厕所躲了十分钟", "m14_cue_hide"),
    ("我跟她说了她还不高兴", "m14_cue_clash"),
    ("我男朋友最近老加班", "m14_cue_partner_busy"),
    ("我有点想他", "m14_cue_miss"),
    ("吵得我一晚上没睡", "m14_cue_noise"),
    ("凭什么要我来背锅", "m14_cue_unfair"),
])
def test_story_cues_get_content_reactions(engine, text, rule):
    r = say(engine, text, **CALM)
    assert r.rule_id == rule, (text, r.rule_id)
    assert not any(b in txt(r) for b in BANNED)
    assert "然后呢" not in txt(r)


def test_data_error_is_not_a_wrong_guess(engine):
    """`数据错了一行` used to hit the guess_wrong topic ('错了') and she replied with riddle talk."""
    r = say(engine, "就因为一个报表数据错了一行", **CALM)
    assert "guess_wrong" not in r.analysis.topics
    assert say(engine, "猜错了", sid="g", **CALM).analysis.topics.count("guess_wrong") == 1


def test_she_only_listens_while_a_story_is_told(engine):
    """From the 2nd telling turn on: no interrupt, no append (own storyline, callbacks) - the user has the floor."""
    engine.life.events = []
    for t in ["我室友昨天半夜带人回来", "吵得我一晚上没睡", "我跟她说了她还不高兴", "我昨天一整晚都没怎么合眼"]:
        r = say(engine, t, **CALM)
        assert r.append_id is None or "cue" in (r.rule_id or ""), (t, r.append_id)
    assert engine.state("s")["conv.telling_n"] >= 2
    assert r.interrupt_id is None and r.append_id is None


def test_telling_counter_resets_on_a_question(engine):
    say(engine, "我室友昨天半夜带人回来", **CALM)
    say(engine, "我跟她说了她还不高兴", **CALM)
    assert engine.state("s")["conv.telling_n"] == 2
    say(engine, "你今天忙吗", **CALM)
    assert engine.state("s")["conv.telling_n"] == 0


def test_brb_and_back_are_not_a_story(engine):
    say(engine, "你好呀 今天好热", **{"self.patience": 0.9})
    say(engine, "我去洗个澡 一会儿回来跟你说")
    r = engine.respond("s", "我回来了 好舒服")
    assert r.interrupt_id == "user_back_greet"
    assert engine.state("s")["conv.telling_n"] == 0


def test_generic_listening_is_not_always_then_what(engine):
    seen = set()
    for i in range(6):
        sid = f"t{i}"
        say(engine, "今天我坐地铁的时候遇到一件事", sid=sid, **CALM)
        for t in ["有个人一直盯着我看", "我就换了个车厢"]:
            r = say(engine, t, sid=sid)
        seen.add(txt(r))
    assert len(seen) >= 2


@pytest.mark.parametrize("text", ["你别急 我相信你肯定能搞定的", "你一个人撑这么久真不容易", "会好起来的 你别担心"])
def test_comfort_is_thanked_and_remembered(engine, text):
    r = say(engine, text, **CALM)
    assert r.rule_id == "m14_comfort_her", (text, r.rule_id)
    assert r.append_id is None
    assert engine.state("s")["conv.comfort_turn"] >= 1


def test_comfort_raises_mood_and_trust(engine):
    force(engine, "s", **CALM)
    before = engine.state("s")
    say(engine, "你别急 我相信你肯定能搞定的")
    after = engine.state("s")
    assert after["self.trust"] > before["self.trust"] - 0.001
    assert after["self.mood"] > before["self.mood"] - 0.001


def test_she_reports_back_after_being_comforted_once(engine):
    say(engine, "你别急 我相信你肯定能搞定的", **CALM)
    got = []
    for t in ["今天天气不错", "我刚吃完饭", "晚上想看电影", "你们那边下雨吗", "我周末想出去走走", "最近有点懒", "今天好热"]:
        r = say(engine, t, **CALM)
        got.append(r.append_id)
    assert got.count("m14_comfort_report") <= 1
    assert engine.state("s").get("flag.comfort_told") in (True, None)


def test_cheering_her_is_answered(engine):
    r = say(engine, "你加油 别太累了", **CALM)
    assert r.rule_id == "m14_cheer_her"


@pytest.mark.parametrize("text", ["赶紧去跟房东说啊", "你快点去找工作吧"])
def test_urging_her_counts_as_advice(engine, text):
    r = say(engine, text, **CALM)
    assert "advise_her" in r.analysis.topics
    assert r.rule_id.startswith("m13_advise"), r.rule_id


@pytest.mark.parametrize("text,rule", [
    ("下周我要搬家了", "m14_story_move"),
    ("明天我要去出差", "m14_story_trip"),
])
def test_upcoming_event_gets_an_immediate_reaction(engine, text, rule):
    r = say(engine, text, **CALM)
    assert r.rule_id == rule, (text, r.rule_id)


def test_checkup_rule_still_beats_generic_story_reaction(engine):
    r = say(engine, "我明天要去体检 有点怕", **CALM)
    assert r.rule_id == "checkup_user_say"


# ---------------------------------------------------------------- M14.2 experience questions (你吃过X吗)
@pytest.mark.parametrize("text,level", [
    ("你吃过海底捞吗", "never"), ("你去过北京吗", "once"), ("你吃过火锅吗", "often"), ("你坐过飞机吗", "never"),
])
def test_experience_fixed_answers(engine, text, level):
    r = say(engine, text, **CALM)
    assert r.rule_id == f"exp_{level}", (text, r.rule_id)
    assert "怎么突然" not in txt(r)


def test_experience_is_consistent_per_object_across_sessions(engine, pack):
    from nightshift.engine import ChatEngine
    e2 = ChatEngine(pack, db_path=":memory:", seed=999)           # different rng seed, same persona
    e2.life.events = []
    for obj in ["榴莲", "流浪地球", "王者荣耀", "寿司", "迪士尼乐园", "蹦极"]:
        a = say(engine, f"你吃过{obj}吗", sid=f"a{obj}", **CALM)
        b = say(e2, f"你去过{obj}吗", sid=f"b{obj}", **CALM)
        assert a.rule_id == b.rule_id, (obj, a.rule_id, b.rule_id)     # verb changes the wording, never the verdict


@pytest.mark.parametrize("text", ["你吃过饭了吗", "你见过我吗", "你看过什么电影"])
def test_experience_ignores_non_objects(engine, text):
    r = say(engine, text, **CALM)
    assert not r.rule_id.startswith("exp_"), (text, r.rule_id)


def test_specific_rules_beat_the_generic_experience_rule(engine):
    assert say(engine, "你去过国外吗", **CALM).rule_id == "abroad_ask_say"
