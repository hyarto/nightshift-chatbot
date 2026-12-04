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
