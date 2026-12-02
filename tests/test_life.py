"""Life layer (life.py), interruptions (`interrupt` channel) and the `@@` away marker."""
import random

import yaml

from conftest import force
from nightshift.engine import ChatEngine
from nightshift.timing import HumanPlanner


def say(e, sid, text):
    return e.respond(sid, text)


def test_life_yaml_gigs_are_really_active_sometimes(pack):
    """Regression: YAML 1.1 parses the key `on` as boolean True; gigs must use `active`."""
    gigs = pack.life["gigs"]
    assert all(True not in g for g in gigs)
    assert any(g.get("active") for g in gigs)


def test_gig_is_stable_for_the_whole_session(pack):
    e = ChatEngine(pack, seed=3)
    e.opening("s")
    gig = e.state("s")["life.gig"]
    for t in ["你好", "几点了", "嗯", "好累啊", "你在干嘛"]:
        say(e, "s", t)
        assert e.state("s")["life.gig"] == gig


def test_battery_drains_and_earnings_never_decrease(pack):
    e = ChatEngine(pack, seed=8)
    e.opening("s")
    force(e, "s", **{"life.gig": "delivery", "time.minutes": 12 * 60.0})
    b0, earned = e.state("s")["life.battery"], 0.0
    for _ in range(8):
        say(e, "s", "嗯嗯")
        st = e.state("s")
        assert st["life.earned"] >= earned
        earned = st["life.earned"]
    assert e.state("s")["life.battery"] < b0 or e.state("s")["life.battery"] <= 3
    assert earned > 0


def test_interruption_goes_away_then_still_answers(pack):
    e = ChatEngine(pack, seed=5)
    e.life._roll_event = lambda bb, turn: "mom_call"
    r = say(e, "s", "你叫什么")
    assert r.interrupt_id == "ev_mom_call"
    kinds = [m.kind for m in r.messages]
    assert "away_return" in kinds
    i = kinds.index("away_return")
    assert r.messages[i].delay_ms >= 20000            # she was really gone for a while
    assert i >= 1 and i < len(kinds) - 1              # said "wait", left, came back, THEN answered
    assert "hyato" in r.messages[-1].text or "hyato" in r.text
    assert all("@@" not in m.text for m in r.messages)


def test_no_interruption_on_goodbye_or_insult(pack):
    e = ChatEngine(pack, seed=5)
    e.life._roll_event = lambda bb, turn: "order_ping"
    assert say(e, "a", "再见").interrupt_id is None
    assert say(e, "b", "你个傻逼").interrupt_id is None


def test_planner_away_marker_and_busy_slowdown():
    p = HumanPlanner({"away_ms": [30000, 30000], "busy_factor": 2.0}, random.Random(1))
    msgs = p.plan("等下来单了@@回来了||接着说", {"energy": 0.7, "user_len": 4})
    assert [m.kind for m in msgs] == ["normal", "away_return", "normal"]
    assert msgs[1].delay_ms >= 20000
    calm = HumanPlanner({}, random.Random(2)).plan("在的", {"energy": 0.7, "user_len": 2})[0].delay_ms
    busy = HumanPlanner({}, random.Random(2)).plan("在的", {"energy": 0.7, "user_len": 2, "busy": True})[0].delay_ms
    assert busy > calm


def test_real_clock_mode_uses_wall_time(pack):
    import datetime
    e = ChatEngine(pack, seed=1, realtime=True)
    e.opening("s")
    now = datetime.datetime.now()
    assert abs(e.state("s")["time.minutes"] - (now.hour * 60 + now.minute)) <= 2


def test_period_table():
    from nightshift.agenda import period_of
    assert period_of(3) == "late_night" and period_of(6) == "dawn" and period_of(12) == "noon"
    assert period_of(18) == "rush_eve" and period_of(23) == "late_night"


# ------------------------------------------------------------------ recall (撤回) + voice style
def test_recall_bubble_and_follow_up(pack):
    p = HumanPlanner({"recall_chance": 1.0, "recall_min_len": 4}, random.Random(3))
    msgs = p.plan("我觉得今天还可以吧", {"energy": 0.7, "user_len": 3})
    assert [m.kind for m in msgs] == ["recall", "normal"]
    assert msgs[0].text == "撤回了一条消息" and msgs[0].typing_ms > 0


def test_user_asking_about_recall_gets_a_matching_answer(pack):
    e = ChatEngine(pack, seed=1)
    e.life.events = []
    e.planner.recall_chance = 1.0
    e.planner.recall_min_len = 2
    e.opening("s")
    r = say(e, "s", "你叫什么名字")
    assert any(m.kind == "recall" for m in r.messages)
    r2 = say(e, "s", "你刚才撤回了什么")
    assert r2.rule_id.startswith("recall_ask_yes")
    e2 = ChatEngine(pack, seed=1)
    e2.life.events = []
    r3 = say(e2, "t", "你刚才撤回了什么")      # nothing was recalled: she denies it
    assert r3.rule_id == "recall_ask_no"


def test_style_is_state_dependent():
    cfg = {"style": {"emoji_chance": 1.0, "tilde_chance": 0.0, "stretch_chance": 0.0,
                     "emoji_pos": ["😂"], "emoji_neg": ["🙃"], "emoji_tired": ["😴"]}}
    happy = HumanPlanner(cfg, random.Random(1)).plan("今天挺顺的", {"mood": 0.8, "energy": 0.8, "trust": 0.2})
    sad = HumanPlanner(cfg, random.Random(1)).plan("今天挺烦的", {"mood": -0.8, "energy": 0.8, "trust": 0.2})
    tired_runs = [HumanPlanner(cfg, random.Random(i)).plan("好困啊。", {"mood": 0.0, "energy": 0.1, "trust": 0.2})
                  for i in range(30)]
    flat = HumanPlanner(cfg, random.Random(1)).plan("行吧", {"mood": 0.0, "energy": 0.8, "trust": 0.2})
    assert happy[-1].text.endswith("😂") and sad[-1].text.endswith("🙃")
    assert any(r[-1].text.endswith("😴") for r in tired_runs)       # too tired: sometimes just an emoji
    assert all(not r[-1].text.endswith("。") for r in tired_runs)    # ... and never bothers with a full stop
    assert flat[-1].text == "行吧"                        # neutral state: no decoration
    q = HumanPlanner(cfg, random.Random(1)).plan("真的吗？", {"mood": 0.8, "energy": 0.8})
    assert q[-1].text == "真的吗？"                       # never decorate a question
