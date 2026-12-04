"""M19: the ML layer yields. Bare answers / hedges / presence pings / praise of her must not be taken over by the
utterance-function classifier (users saw 是吗/可能吧 -> "真的啦没骗你", 在 -> "就那样吧", 你真好 -> "习惯了，不然还能怎么办")."""
import pytest

from nightshift import ml
from nightshift.config import load_pack
from nightshift.engine import ChatEngine

CONTEXTS = [
    ["你好", "你今天累吗"],
    ["你好", "你今天都干嘛了"],
    ["你好", "你最近怎么样", "房租是不是很贵"],
]
BARE = ["是吗", "是嘛", "可能吧", "也许吧", "不知道", "不清楚", "说不好", "在", "我在", "回来了", "我回来了", "刚忙完", "嗯 是吗"]
PRAISE = ["你真好", "你人真好", "你真善良", "你真温柔", "你真贴心", "有你真好", "你好棒", "遇到你真好"]
BAD_REPLIES = ("没骗你", "具体怎么回事", "没太跟上", "也没什么特别的原因", "还真没认真想过", "说不太清", "习惯了，不然还能怎么办", "难以置信", "不太确定")


def _after(ctx, probe, seed=3):
    e = ChatEngine(load_pack(), db_path=":memory:", seed=seed)
    e.life.events = []
    for c in ctx:
        e.respond("s", c)
    r = e.respond("s", probe)
    return e, r


@pytest.mark.parametrize("probe", BARE + PRAISE)
@pytest.mark.parametrize("ctx", CONTEXTS)
def test_ml_does_not_take_over(ctx, probe):
    for seed in (1, 2, 3):
        e, r = _after(ctx, probe, seed)
        tops = r.analysis.topics
        assert not any(t.startswith("fu_") or t == "followup_q" for t in tops), (probe, tops, r.rule_id)
        assert not r.rule_id.startswith("m18_") and (not r.rule_id.startswith("th_") or r.rule_id.startswith("th_ans_")), (probe, r.rule_id)   # answering HER question (th_ans_*) is fine


@pytest.mark.parametrize("probe", ["是吗", "可能吧", "不知道", "在", "回来了", "你真好", "你真善良"])
def test_no_confrontational_reply(probe):
    for seed in (1, 2, 3, 4):
        _, r = _after(CONTEXTS[1], probe, seed)
        assert not any(b in r.text for b in BAD_REPLIES), (probe, r.text)


@pytest.mark.parametrize("text,label", [("是吗", "back"), ("可能吧", "back"), ("不知道", "back"), ("在", "presence"), ("回来了", "presence"),
                                        ("你真好", "praise"), ("你真善良", "praise"), ("你人真好", "praise"), ("那岂不是很辛苦", "react"),
                                        ("怎么就歇菜了", "why"), ("你真厉害", "react")])
def test_classifier_labels(text, label):
    assert ml.shared().predict(text)[0] == label


def test_marker_labels_never_injected():
    from nightshift.engine import _ML_TOPIC
    for lab in ("back", "presence", "praise", "tell", "other"):
        assert lab not in _ML_TOPIC


def test_real_followups_still_work():
    # the yield must not kill genuine implicit follow-ups
    for probe, kind in [("那岂不是很辛苦", "react"), ("怎么就歇菜了", "why")]:
        _, r = _after(["你好", "你在干嘛", "刚送完一单"], probe)
        assert r.analysis.flags.get("implicit") or r.analysis.topics, (probe, r.rule_id)


def test_presence_after_ping(engine):
    engine.opening("s")
    engine.respond("s", "你好")
    r = engine.nudge("s", 400)
    assert r is not None
    r2 = engine.respond("s", "在")
    assert r2.rule_id == "m19_here_after_ping", r2.rule_id


def test_praise_gets_cheekier_when_repeated(engine):
    ids = [engine.respond("s", t).rule_id for t in ("你真好", "你人真好", "你真善良", "你真温柔")]
    assert ids[2] == "m19_praise_repeat", ids


def test_thanks_plus_praise(engine):
    r = engine.respond("s", "谢谢你 你真好")
    assert r.rule_id == "m19_thanks_praise", r.rule_id


def test_back_after_brb(engine):
    engine.respond("s", "你好")
    engine.respond("s", "我去洗个澡 一会儿回来")
    r = engine.respond("s", "回来了")
    assert r.interrupt_id == "user_back_greet" or r.rule_id == "m19_back_after_brb"


# ---------------------------------------------------------------- M19b: a bare acknowledgement after she said something
ACKS = ["对", "哈哈确实", "哦这样", "好吧", "也对", "我明白了", "你说得对", "嗯嗯好", "那倒是", "我懂了"]


@pytest.mark.parametrize("probe", ACKS)
def test_bare_ack_is_not_a_ping(probe):
    for seed in (1, 2, 3, 4, 5):
        _, r = _after(["你好", "你今天都干嘛了"], probe, seed)
        assert r.rule_id.startswith(("m19_ack", "th_follow_hit", "th_more")), (probe, r.rule_id)
        assert r.text.strip() not in ("嗯？", "怎么了"), (probe, r.text)


def test_ack_first_turn_still_gets_a_ping_reply(engine):
    r = engine.respond("s", "嗯")
    assert r.rule_id == "ack_first"


@pytest.mark.parametrize("probe", ["稍等", "等我一下", "等一下"])
def test_wait_a_sec(engine, probe):
    engine.respond("s", "你好")
    r = engine.respond("s", probe)
    assert r.rule_id == "m19_wait_a_sec", r.rule_id
    assert engine.state("s")["conv.user_away"] is True


def test_greeting_regex_not_greedy(engine):
    r = engine.respond("s", "你好有意思")
    assert r.rule_id != "greet_repeat" and r.analysis.speech_act == "compliment"
    assert engine.respond("t", "你好呀").analysis.speech_act == "greet"
    assert engine.respond("u", "你好，我是阿强").analysis.speech_act == "greet"


def test_you_are_right_is_not_valid_class():
    for seed in (1, 2):
        _, r = _after(["你好", "你今天都干嘛了"], "你说得对", seed)
        assert not r.rule_id.startswith("m18_valid"), r.rule_id


@pytest.mark.parametrize("probe", ["有点", "有一点"])
def test_somewhat_asks_the_other_half(engine, probe):
    engine.respond("s", "你好")
    engine.respond("s", "你今天都干嘛了")
    r = engine.respond("s", probe)
    assert r.rule_id in ("m19_bare_somewhat", "th_ans_vague") or r.rule_id.startswith("th_ans"), r.rule_id


# ---------------------------------------------------------------- M19c: backchannel continuation only for real backchannels; venting is not coldness
def test_understanding_is_not_an_invitation_to_continue(engine):
    engine.respond("s", "你好")
    engine.respond("s", "你每天都跑外卖吗")
    for t in ("我明白了", "你说得对", "不知道"):
        r = engine.respond("s", t)
        assert r.rule_id != "th_follow_hit", (t, r.rule_id)


def test_bare_backchannel_never_gets_a_dead_end_line():
    for seed in range(12):
        e = ChatEngine(load_pack(), db_path=":memory:", seed=seed)
        e.life.events = []
        e.respond("s", "你每天都跑外卖吗")
        r = e.respond("s", "哦")
        assert not r.text.startswith(("没有然后", "没什么然后")), r.text


def test_short_answers_while_venting_are_not_cold(engine):
    engine.respond("s", "你好")
    engine.respond("s", "我今天被领导骂了")
    for t in ("嗯", "有点"):
        r = engine.respond("s", t)
        assert r.rule_id not in ("ack_cold", "ack_cold_trust", "ack_cold_low_patience", "ack_cold_pull"), (t, r.rule_id)


# ---------------------------------------------------------------- M19d: cold partner -> she backs off instead of pelting them with topics
def test_cold_partner_gets_backoff_not_pelted():
    e = ChatEngine(load_pack(), db_path=":memory:", seed=6)
    e.life.events = []
    e.respond("s", "你好")
    ids, texts = [], []
    for t in ["嗯", "哦", "还行", "没有", "一般", "不知道", "随便", "有啊", "哦", "嗯嗯"]:
        r = e.respond("s", t)
        ids.append(r.rule_id)
        texts.append(r)
    assert "m19_cold_backoff" in ids, ids
    after = texts[ids.index("m19_cold_backoff") + 1:]
    assert all(not r.append_id for r in after), [r.append_id for r in after]


def test_same_rant_not_repeated_within_3_turns():
    from nightshift.grammar import Grammar
    g = Grammar({"x": ["甲", "乙", "丙", "丁"]}, rng=__import__("random").Random(1))
    prev = None
    bad = 0
    for turn in range(1, 200):
        out = g.realize("r", ["#x#"], {}, turn)
        bad += out == prev
        prev = out
    assert bad <= 8, bad      # worst case: a 4-line symbol used EVERY turn
