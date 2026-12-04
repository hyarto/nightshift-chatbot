"""Regression tests born from reading real transcripts (see git log 'tune:').
Each case is a sentence that once fell through to the generic out-of-domain shrug or was answered wrongly."""
import pytest

from conftest import force
from nightshift.engine import ChatEngine


def reply(engine, text, sid="s", **state):
    if state:
        force(engine, sid, **state)
    return engine.respond(sid, text)


@pytest.mark.parametrize("text,prefix", [
    ("最近怎么样啊", "how_are_you"),
    ("你们这行是不是很累", "gig_tired"),
    ("会不会很不稳定", "income_q"),
    ("你爸妈怎么看", "parents_pressure"),
    ("你周末一般干嘛", "m13_weekend_q"),      # M13: more specific than ask_hobby
    ("你妈催你找工作吗", "parents_pressure"),
    ("你住哪个小区", "ask_address"),
    ("你有对象吗", "m17_has_partner"),
    ("你养猫吗", ("ask_cat", "ask_pet")),
    ("在吗", "zaima"),
    ("你好烦", "blamed"),
    ("发张自拍看看", "ask_selfie"),
    ("我妈天天催我结婚", "me_too_pushed"),
])
def test_phrases_hit_the_intended_rule(engine, text, prefix):
    r = reply(engine, text, **{"self.patience": 0.9, "self.trust": 0.2})
    assert r.rule_id.startswith(prefix), (text, r.rule_id, r.analysis.topics)


def test_invite_with_trailing_ask_is_an_invite(engine):
    r = reply(engine, "我周末想去爬山，你要不要一起")
    assert r.analysis.speech_act == "invite" and r.rule_id.startswith("invite")


def test_pronouns_are_flipped_when_she_talks_about_your_stuff(engine):
    for sid, text in enumerate(["我妈最近老骂我", "我的室友太吵了"]):
        r = reply(engine, text, sid=f"p{sid}")
        assert "我妈" not in r.text and "我室友" not in r.text and "我的室友" not in r.text, r.text


def test_polite_acts_are_not_hijacked_by_a_pending_callback_question(engine):
    for t in ["谢谢", "晚安", "再见"]:
        e = engine
        force(e, "x", **{"self.trust": 0.1})
        st = e._load("x")
        st["expect"] = "callback_answer"
        e.storage.save_session("x", st)
        r = e.respond("x", t)
        assert not r.rule_id.startswith("cb_answer"), (t, r.rule_id)
        engine.storage.db.execute("DELETE FROM sessions WHERE id='x'")


def test_bot_followup_does_not_swallow_a_complaint(engine):
    reply(engine, "你是机器人吗")
    r = reply(engine, "你好烦")
    assert r.rule_id != "bot_followup"


def test_apology_then_okay_is_not_answered_with_what_happened(engine):
    reply(engine, "对不起我刚才说话太冲了")
    r = reply(engine, "没事")
    assert r.rule_id == "after_apology_ack"


def test_interrupt_turn_is_not_overloaded_with_an_append(pack):
    """When she walks away and comes back, the reply must not also get a callback/pull bubble."""
    for seed in range(30):
        e = ChatEngine(pack, seed=seed)
        e.life._roll_event = lambda bb, turn: "order_ping"
        for t in ["我的论文好烦", "唉", "我家的猫生病了", "嗯", "你好"]:
            r = e.respond("s", t)
            if r.interrupt_id and r.interrupt_id.startswith("ev_"):
                assert r.append_id is None
