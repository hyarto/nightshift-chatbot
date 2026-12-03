"""M10: review round 4 (long conversation) regressions + new realism mechanisms."""
import pytest

from conftest import force, BANNED
from nightshift.engine import ChatEngine


def say(engine, text, sid="s", **state):
    if state:
        force(engine, sid, **state)
    return engine.respond(sid, text)


def txt(r):
    return " ".join(m.text for m in r.messages)


# ---------------------------------------------------------------- M10.1 gaps found in a 43-turn run
@pytest.mark.parametrize("text,rule", [
    ("你一个人住吗", "live_alone_q"), ("你房租多少啊", "rent_amount_q"), ("你以前做过什么工作", "past_job_q"),
    ("你小时候是什么样的", "childhood_q"), ("你怕什么", "fear_q_say"), ("你生气的时候会怎么样", "anger_q_say"),
    ("你会不会觉得我很烦", "annoy_q_say"), ("算了 不聊这个", "drop_topic_accept"),
    ("你刚才不是说过了吗", "already_told_say"),
])
def test_everyday_questions_have_real_answers(engine, text, rule):
    r = say(engine, text, **{"self.patience": 0.9, "self.mood": 0.0})
    assert r.rule_id == rule, (text, r.rule_id)
    assert not any(b in txt(r) for b in BANNED)


def test_rent_amount_is_consistent_with_persona(engine):
    assert "一千二" in txt(say(engine, "你房租多少"))


def test_judge_me_depends_on_closeness(engine):
    r = say(engine, "你觉得我是个什么样的人", conv_stage_dummy=0, **{"conv.stage": "stranger"})
    # stage is recomputed from trust each turn; with default trust she is a stranger
    assert r.rule_id == "judge_me_stranger"
    r = say(engine, "你觉得我是个什么样的人", sid="b", **{"self.trust": 0.8})
    assert r.rule_id == "judge_me_acq"


@pytest.mark.parametrize("text", ["我要去睡了", "我得去洗澡了", "那我先去忙了", "我要睡了"])
def test_leaving_phrases_are_goodbyes(engine, text):
    assert say(engine, text).analysis.speech_act == "bye", text


def test_lonely_gets_empathy_not_a_shrug(engine):
    r = say(engine, "我也是一个人住 有点孤单")
    assert r.rule_id == "lonely_empathy", r.rule_id


# ---------------------------------------------------------------- pet name memory
def test_pet_name_is_learned_recalled_and_recognised(engine):
    r = say(engine, "我养了一只猫 叫团团")
    assert r.rule_id == "pname_learned" and "团团" in txt(r)
    assert say(engine, "你记得我的猫叫什么吗").rule_id == "recall_pet_name_known"
    r = say(engine, "团团昨天把我杯子打碎了")
    assert r.rule_id == "pname_mention" and "团团" in txt(r)
    r = say(engine, "团团今天生病了 好难过")
    assert r.rule_id == "pname_bad_news"


def test_pet_name_unknown_asks_instead_of_inventing(engine):
    say(engine, "我养了一只猫")
    r = say(engine, "你记得我的猫叫什么吗")
    assert r.rule_id == "recall_pet_name_unknown" and "团团" not in txt(r)
    r = say(engine, "它叫豆豆")
    assert r.rule_id == "pet_name_answer_ack" and "豆豆" in txt(r)


def test_user_name_is_not_taken_as_pet_name(engine):
    say(engine, "我养了一只猫")
    say(engine, "我叫小明")
    assert "pname" not in engine.state("s") and engine._load("s")["profile"].get("pname") is None


def test_job_unknown_is_admitted(engine):
    r = say(engine, "你记得我是做什么的吗")
    assert r.rule_id == "recall_job_unknown"
    say(engine, "我是程序员", sid="b")
    assert say(engine, "你记得我是做什么的吗", sid="b").rule_id == "recall_job_known"


# ---------------------------------------------------------------- venting: she stays put
def test_no_interruptions_or_asides_while_user_vents():
    e = ChatEngine(db_path=":memory:", seed=3)
    for i, line in enumerate(["我今天被老板骂了", "他说我方案做得太烂", "我真的很烦", "你说我该不该辞职"]):
        force(e, "v", **{"life.hunger": 0.95, "life.battery": 5, "self.patience": 0.9})
        r = e.respond("v", line)
        assert r.interrupt_id is None and r.append_id is None, (line, r.interrupt_id, r.append_id)
        assert all(m.kind != "away_return" for m in r.messages)


# ---------------------------------------------------------------- quoting: the typo she fixed is not quoted
def test_quote_uses_corrected_text(engine):
    from nightshift.interfaces import Message
    engine.planner.typos = {"但是": "但时"}
    msgs = [Message("我假装没看见，但时他@我了", 0, 0, "normal"), Message("*但是", 0, 0, "correction")]
    assert engine._said(msgs) == ["我假装没看见，但是他@我了"]
