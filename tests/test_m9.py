"""M9 realism features: advice, meta-memory, pets, context, preferences, profile, stickers."""
import pytest

from conftest import force, BANNED
from nightshift.engine import ChatEngine


def say(engine, text, sid="s", **state):
    if state:
        force(engine, sid, **state)
    return engine.respond(sid, text)


# ---------------------------------------------------------------- M9.1
@pytest.mark.parametrize("text", ["你觉得我该辞职吗", "我要不要换工作呢", "这事怎么办", "你有什么建议"])
def test_advice_questions_get_hedged_advice_not_a_shrug(engine, text):
    r = say(engine, text, **{"self.patience": 0.9, "self.trust": 0.2})
    assert r.analysis.speech_act == "advice", text
    assert r.rule_id.startswith("advice"), (text, r.rule_id)
    assert "无所谓" not in r.text


def test_advice_followup_does_not_hijack_a_new_topic(engine):
    say(engine, "你觉得我该辞职吗", **{"self.patience": 0.9, "self.trust": 0.2})
    r = engine.respond("s", "我喜欢养猫")
    assert not r.rule_id.startswith("advice_followup")


def test_advice_followup_answers_a_real_reply(engine):
    say(engine, "你觉得我该辞职吗", **{"self.patience": 0.9, "self.trust": 0.2})
    r = engine.respond("s", "我想再撑一个月看看")
    assert r.rule_id == "advice_followup"


def test_pet_question_is_answered(engine):
    r = say(engine, "你有宠物吗", **{"self.patience": 0.9})
    assert r.rule_id in ("ask_pet", "ask_cat") and "麻薯" in r.text


def test_meta_recent_quotes_what_she_really_said(engine):
    r1 = say(engine, "你在干嘛", **{"self.patience": 0.9})
    r2 = engine.respond("s", "你刚才说什么来着")
    assert r2.rule_id == "meta_recent_say"
    last = r1.messages[-1].text.rstrip("。！～~")
    assert last[:10] in r2.text or "忘" in r2.text or "哪记得" in r2.text


def test_meta_old_admits_forgetting(engine):
    r = say(engine, "你昨天说什么来着", **{"self.patience": 0.9})
    assert r.rule_id == "meta_old_say"


def test_life_events_do_not_pile_up(pack):
    e = ChatEngine(pack, db_path=":memory:", seed=7)
    for ev in e.life.events:
        pass
    fired = []
    for i in range(60):
        r = e.respond("pile", "今天天气还行")
        fired.append(bool(r.interrupt_id or "ev_" in (r.append_id or "")))
    # never two event turns in a row
    assert not any(a and b for a, b in zip(fired, fired[1:]))


# ---------------------------------------------------------------- M9.2 context carry-over
@pytest.mark.parametrize("first,reflex,prefix", [
    ("我喜欢养猫", "你呢", ("ask_pet", "ask_cat")),
    ("我想吃火锅", "那你呢", ("ask_eat",)),
    ("我今天被老板骂了", "你也是吗", ("ask_boss",)),
    ("我养了一只仓鼠", "你呢", ("reflex_entity",)),
])
def test_bounce_back_inherits_previous_topic(engine, first, reflex, prefix):
    force(engine, "s", **{"self.patience": 0.9, "self.trust": 0.2})
    engine.respond("s", first)
    r = engine.respond("s", reflex)
    assert r.analysis.flags.get("reflex")
    assert r.rule_id.startswith(prefix), (r.rule_id, r.text)


def test_bounce_back_without_context_stays_how_are_you(engine):
    r = say(engine, "你呢", **{"self.patience": 0.9})
    assert not r.analysis.flags.get("reflex")
    assert r.rule_id.startswith("how_are_you")


def test_pet_followup_does_not_swallow_other_topics(engine):
    say(engine, "你有宠物吗", **{"self.patience": 0.9})
    r = engine.respond("s", "我想吃火锅")
    assert not r.rule_id.startswith("pet_answer")
