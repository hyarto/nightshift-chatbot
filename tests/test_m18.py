"""M18: implicit questions / comments (ML utterance-function layer) + conversation continuity regressions."""
import pathlib

import pytest

from nightshift import ml
from nightshift.engine import ChatEngine

DATA = pathlib.Path(__file__).parent / "data"


def _chat(lines, seed=4, opening=True):
    e = ChatEngine(seed=seed)
    e.life.events = []
    if opening:
        e.opening("s")
    out = []
    for l in lines:
        r = e.respond("s", l)
        out.append((" ".join(m.text for m in r.messages if m.kind not in ("sticker",)), r))
    return out


# ------------------------------------------------------------------ the classifier itself
def test_classifier_heldout_accuracy():
    acc, bad = ml.evaluate(DATA / "func_eval.tsv")
    assert acc >= 0.88, bad


@pytest.mark.parametrize("text,label", [
    ("如此！那岂不是很辛苦", "react"), ("hhhh，怎么就歇菜了", "why"), ("你是不是又没吃饭", "check"),
    ("展开讲讲", "more"), ("我今天被领导骂了", "tell"), ("嗯嗯", "back"), ("你喜欢吃辣吗", "other"),
])
def test_classifier_key_examples(text, label):
    assert ml.shared().predict(text)[0] == label


def test_classifier_is_fast_and_deterministic():
    a = ml.FuncClassifier().predict("那岂不是很辛苦")
    b = ml.FuncClassifier().predict("那岂不是很辛苦")
    assert a[0] == b[0] and abs(a[1] - b[1]) < 1e-12


# ------------------------------------------------------------------ the user's real conversation (r35)
BAD_AFTER_COMMENT = ("具体怎么回事", "你接着说", "说说看", "这个问题", "超纲", "我就是个打零工的哪懂")


@pytest.mark.parametrize("seed", range(1, 9))
def test_r35_real_dialogue(seed):
    out = _chat(["hhhh，怎么就歇菜了", "什么零工", "如此！那岂不是很辛苦"], seed=seed)
    why, _, hard = out[0][0], out[1][0], out[2][0]
    assert "我就是个打零工的" not in why and "超纲" not in why
    assert not any(b in hard for b in BAD_AFTER_COMMENT)
    assert any(k in hard for k in ("累", "辛苦", "习惯", "还行", "没保障", "一天赚一天", "坐办公室")), hard


def test_implicit_comment_routes_to_m18_rule():
    e = ChatEngine(seed=3)
    e.life.events = []
    e.opening("s")
    r = e.respond("s", "那岂不是很辛苦")
    assert r.rule_id.startswith("m18_react"), r.rule_id


# ------------------------------------------------------------------ probes: implicit forms after "今天跑了一天外卖"
CTX = ["你在干嘛", "今天跑了一天外卖"]


@pytest.mark.parametrize("probe,prefix", [
    ("谁不是呢", "m18_agree"), ("可不是嘛", "m18_agree"),
    ("至于吗", "m18_doubt_excess"), ("有这么夸张吗", "m18_doubt_excess"),
    ("不是吧", "m18_doubt_real"), ("你确定", "m18_doubt_real"), ("你认真的", "m18_doubt_real"), ("你是认真的吗", "m18_doubt_real"),
    ("不然呢", "m18_doubt_shrug"),
    ("多久了", "m18_ellip_howlong"), ("在哪", "m18_ellip_where"), ("哪家", "m18_ellip_which"),
    ("你不累吗", "m18_neg_q_tired"), ("你不怕吗", "m18_neg_q_fear"),
    ("那咋整", "th_"),
])
def test_implicit_probes(probe, prefix):
    for seed in (1, 2, 3):
        e = ChatEngine(seed=seed)
        e.life.events = []
        e.opening("s")
        for c in CTX:
            e.respond("s", c)
        r = e.respond("s", probe)
        assert r.rule_id.startswith(prefix), (seed, probe, r.rule_id)
        assert "你是在问我刚才说的那个吗" not in " ".join(m.text for m in r.messages)


def test_family_is_not_you_silent():
    out = _chat(["我先去忙了", "好吧 那你家人呢"])
    assert "不是不理你" not in out[1][0]
    assert out[1][1].rule_id != "you_silent_reply"


# ------------------------------------------------------------------ user told something, then asks her to side with them
@pytest.mark.parametrize("probe,prefix", [
    ("你说它是不是故意的", "m18_valid_intent"), ("换你你气不气", "m18_valid_hyp"), ("换作是你呢", "m18_valid_hyp"),
    ("你肯定懂我", "m18_valid_understand"), ("你应该能理解吧", "m18_valid_understand"),
    ("这谁受得了", "m18_valid_angry"), ("你说气不气人", "m18_valid_angry"),
    ("你觉得呢", "m18_valid"), ("你说呢", "m18_valid"), ("对吧", "m18_valid_bare"),
    ("你会骂它吗", "m18_valid_would"),
])
def test_user_story_then_side_with_me(probe, prefix):
    for seed in (1, 2, 3):
        e = ChatEngine(seed=seed)
        e.life.events = []
        e.opening("s")
        e.respond("s", "我家猫昨晚又把花瓶打碎了")
        r = e.respond("s", probe)
        assert r.rule_id.startswith(prefix), (seed, probe, r.rule_id)


def test_ml_yields_to_exact_rules():
    # skill / pet-question content questions keep their own rules; the classifier must not hijack them
    e = ChatEngine(seed=42)
    e.life.events = []
    assert e.respond("s", "你会弹吉他吗").rule_id.startswith("skill_")


# ------------------------------------------------------------------ r37 / r38 (venting + hopping, real-style)
@pytest.mark.parametrize("ctx,probe,prefix", [
    (["今天真的烦死了", "被老板当众骂了一顿", "就因为一个小数点"], "你说至于吗", "m18_doubt_excess"),
    (["被老板当众骂了一顿", "你说我是不是该走了"], "可是走了去哪呢", "m18_selfq"),
    (["我有点想哭"], "你会不会觉得我很没用", "m18_judge_me_sad"),
    (["今天真的烦死了", "我有点想哭"], "你不会是在哄我吧", "m18_doubt_comfort"),
    (["我吃的泡面"], "你是不是也经常吃这个", "m18_check_habit"),
    (["哈哈开玩笑的"], "你别生气啊", "m18_dont_mind"),
    (["那我请你喝奶茶"], "你想喝什么", "m18_ask_drink"),
    (["算了我不会真请的"], "你不会当真了吧", "m18_check_took_serious"),
    (["我猜你肯定没怎么好好吃饭"], "不对吗", "m18_check_wrong"),
    ([], "没朋友吗", "m18_no_friends"),
])
def test_r37_r38_turns(ctx, probe, prefix):
    for seed in (1, 4, 6):
        e = ChatEngine(seed=seed)
        e.life.events = []
        e.opening("s")
        for c in ctx:
            e.respond("s", c)
        r = e.respond("s", probe)
        assert r.rule_id.startswith(prefix), (seed, probe, r.rule_id)


def test_self_question_needs_a_question_word():
    e = ChatEngine(seed=3)
    e.life.events = []
    e.opening("s")
    assert e.respond("s", "可是我不想").rule_id != "m18_selfq"
