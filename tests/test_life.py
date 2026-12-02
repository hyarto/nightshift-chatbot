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


# ------------------------------------------------------------------ proactive nudges (M8.6)
def test_nudge_escalates_then_she_walks_away_and_greets_your_return(pack):
    e = ChatEngine(pack, seed=2)
    e.life.events = []
    e.planner.recall_chance = 0
    e.opening("s")
    say(e, "s", "你好")
    assert e.nudge("s", 5) is None                       # too early: people do not poke after 5 seconds
    n1 = e.nudge("s", 60)
    assert n1 and n1.rule_id.startswith("idle_1")
    assert e.nudge("s", 60) is None                      # level 2 needs a longer silence
    n2 = e.nudge("s", 200)
    assert n2 and n2.rule_id.startswith("idle_2")
    n3 = e.nudge("s", 500)
    assert n3 and n3.rule_id.startswith("idle_3")
    assert e.nudge("s", 5000) is None                    # she already left: no more pestering
    back = say(e, "s", "我回来了，你叫什么")
    assert back.interrupt_id == "idle_user_back"         # she notices you are back ...
    assert back.rule_id == "ask_name"                    # ... and still answers


def test_nudge_resets_when_user_speaks_and_time_passes(pack):
    e = ChatEngine(pack, seed=2)
    e.life.events = []
    e.opening("s")
    say(e, "s", "你好")
    t0 = e.state("s")["time.minutes"]
    assert e.nudge("s", 60)
    assert e.state("s")["conv.nudges"] == 1
    assert e.state("s")["time.minutes"] != t0            # a minute went by in her world
    say(e, "s", "在的")
    assert e.state("s")["conv.nudges"] == 0
    assert e.nudge("s", 60).rule_id.startswith("idle_1")  # a new silence starts from level 1 again


def test_nudge_asks_for_the_name_she_is_waiting_for(pack):
    e = ChatEngine(pack, seed=4)
    e.life.events = []
    e.planner.recall_chance = 0
    say(e, "s", "你叫什么名字")                            # she answers and asks "你呢"
    n = e.nudge("s", 60)
    assert n.rule_id == "idle_1_expect_name"


def test_nudge_unknown_session_and_http(pack):
    import json
    import threading
    import urllib.request
    from nightshift.server import serve
    e = ChatEngine(pack, seed=1)
    assert e.nudge("nobody", 999) is None
    e.opening("h")
    e.respond("h", "你好")
    srv = serve(e, port=0)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        def post(path, body):
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", json.dumps(body).encode(),
                                         {"Content-Type": "application/json"})
            return json.loads(urllib.request.urlopen(req).read())
        assert post("/idle", {"session": "h", "idle_s": 1})["nudged"] is False
        out = post("/idle", {"session": "h", "idle_s": 90})
        assert out["nudged"] is True and out["messages"]
    finally:
        srv.shutdown()


# ------------------------------------------------------------------ coming back to an old chat (M8.8)
def test_returning_user_gets_a_callback_and_new_day(tmp_path, pack):
    db = str(tmp_path / "r.sqlite")
    e1 = ChatEngine(pack, db_path=db, seed=1)
    e1.life.events = []
    e1.opening("u")
    for t in ["我的论文被导师打回来了好烦", "唉真的好累", "好烦"]:
        say(e1, "u", t)
    e1.storage.db.execute("UPDATE turns SET ts = ts - 30 * 3600 WHERE session_id='u'")   # 30 hours ago
    e1.storage.db.commit()
    e1.storage.close()

    seen_callback, seen_gigs = False, set()
    for seed in range(12):
        import shutil
        db2 = str(tmp_path / f"r{seed}.sqlite")
        shutil.copy(db, db2)
        e2 = ChatEngine(pack, db_path=db2, seed=seed)
        r = e2.opening("u")
        assert r.messages and r.rule_id.startswith("open_return")
        seen_callback |= r.rule_id == "open_return_callback"
        seen_gigs.add(e2.state("u")["life.gig"])
        assert e2.state("u")["life.earned"] == 0.0 or e2.state("u")["life.on_gig"]   # a fresh day
        assert "mem.returning" not in e2.state("u")                                    # ephemeral
    assert seen_callback                       # "上次你说的论文，后来怎么样了"
    assert len(seen_gigs) > 1                  # 30h later it is another day: not always the same gig as before
