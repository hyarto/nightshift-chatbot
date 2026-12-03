"""M11.5: 'typing... stops ... later the message really comes' (Message.hesitate_ms)."""
import io
import random

from conftest import force
from nightshift import cli
from nightshift.engine import ChatEngine
from nightshift.interfaces import Message, Reply
from nightshift.timing import HumanPlanner


def planner(chance, seed=1, **kw):
    cfg = {"hesitate": {"chance": chance, **kw}, "recall_chance": 0.0, "typo_chance": 0.0}
    return HumanPlanner(cfg, random.Random(seed))


def test_off_by_default_and_when_chance_zero():
    p = HumanPlanner({}, random.Random(1))
    assert all(m.hesitate_ms == 0 for _ in range(50) for m in p.plan("你好呀，今天过得怎么样", {}))
    assert all(m.hesitate_ms == 0 for _ in range(50) for m in planner(0).plan("你好呀，今天过得怎么样", {}))


def test_always_on_marks_exactly_one_real_bubble():
    p = planner(1.0)
    for i in range(30):
        msgs = p.plan("嗯，我是觉得吧||这个事情你自己决定最好||别太纠结了", {})
        marked = [m for m in msgs if m.hesitate_ms]
        assert len(marked) == 1 and marked[0].kind in ("normal", "repair") and marked[0].text
        assert marked[0].hesitate_gap_ms > 0


def test_never_combined_with_recall_or_on_stickers():
    p = HumanPlanner({"hesitate": {"chance": 1.0}, "recall_chance": 1.0, "recall_min_len": 2}, random.Random(3))
    for _ in range(30):
        msgs = p.plan("这个我想了想觉得还是不说了||好吧", {})
        if any(m.kind == "recall" for m in msgs):
            assert not any(m.hesitate_ms for m in msgs)
    msgs = planner(1.0).plan("[表情包:狗头]", {})
    assert all(m.hesitate_ms == 0 for m in msgs if m.kind == "sticker")


def test_weighty_moments_hesitate_more_often():
    def rate(weighty):
        p = planner(0.06, seed=9, weighty_factor=4.0)
        n = sum(any(m.hesitate_ms for m in p.plan("嗯，我在听，你慢慢说", {"weighty": weighty})) for _ in range(2000))
        return n / 2000
    base, heavy = rate(False), rate(True)
    assert 0.03 < base < 0.10 and heavy > base * 2.5


def test_engine_flags_weighty_moments(pack):
    """Hurting user -> weighty ctx -> the planner sees it (checked through the hesitation rate over many sessions)."""
    def rate(first, second):
        n = 0
        for seed in range(150):
            e = ChatEngine(pack, db_path=":memory:", seed=seed)
            e.life.events = []
            e.planner.hesitate["chance"] = 0.1
            force(e, "s", **{"self.patience": 0.9})
            e.respond("s", first)
            r = e.respond("s", second)
            n += any(m.hesitate_ms for m in r.messages)
        return n / 150
    assert rate("我分手了", "我真的好难过 感觉撑不住了") > rate("今天天气不错", "你吃饭了吗")


def test_message_dict_carries_the_fields():
    d = Message("嗯", 100, 900, "normal", hesitate_ms=1500, hesitate_gap_ms=2000).to_dict()
    assert d["hesitate_ms"] == 1500 and d["hesitate_gap_ms"] == 2000


def test_cli_shows_typing_stop_then_start(monkeypatch):
    sleeps = []
    monkeypatch.setattr(cli.time, "sleep", lambda s: sleeps.append(round(s, 2)))
    out = io.StringIO()
    cli.render(Reply([Message("好吧，那我说", 1000, 2000, "normal", hesitate_ms=1500, hesitate_gap_ms=3000)]), fast=False, out=out)
    assert out.getvalue().count("对方正在输入") == 2 and "hyato: 好吧，那我说" in out.getvalue()
    assert sleeps[:4] == [1.0, 1.5, 3.0, 2.0]                      # delay, typing shown, gap, real typing
