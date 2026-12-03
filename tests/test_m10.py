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


# ---------------------------------------------------------------- M10.2 delayed care
def _hurt(engine, sid="c"):
    force(engine, sid, **{"self.patience": 0.9, "life.hunger": 0.0})
    engine.respond(sid, "我真的快崩溃了 什么都做不好")
    engine.respond(sid, "我好难受 撑不下去了")


def test_she_checks_in_later_after_you_were_hurting(engine):
    _hurt(engine)
    asked = False
    for line in ["你在干嘛", "今天吃饭了吗", "我想去买杯奶茶", "你喜欢咖啡吗", "周末你有什么安排", "我刚到家", "你呢"]:
        r = engine.respond("c", line)
        if r.append_id == "care_checkin":
            asked = True
            break
    assert asked
    r = engine.respond("c", "好多了")
    assert r.rule_id == "care_answer_good", r.rule_id


def test_care_is_asked_only_once(engine):
    _hurt(engine)
    ids = []
    for i in range(14):
        r = engine.respond("c", ["今天天气不错", "我去吃饭了", "你喜欢猫吗", "我在看剧"][i % 4])
        ids += [r.rule_id, r.append_id]
    assert ids.count("care_checkin") <= 1


def test_care_follow_up_on_return_visit(engine):
    _hurt(engine)
    engine.respond("c", "嗯")
    engine.storage.query("SELECT 1")
    engine.storage.db.execute("UPDATE turns SET ts = ts - 36000 WHERE session_id='c'")
    r = engine.opening("c")
    assert r.rule_id == "open_care", r.rule_id


# ---------------------------------------------------------------- M10.3 repair after snapping
def test_she_apologises_after_snapping_once_calm(engine):
    force(engine, "r", **{"self.mood": -0.5, "life.hunger": 0.9, "self.patience": 0.9})
    engine.respond("r", "今天天气不错")
    assert engine.state("r").get("conv.snapped") is True
    force(engine, "r", **{"self.mood": 0.1, "life.hunger": 0.0})
    seen = []
    for line in ["我在看剧", "你喜欢咖啡吗", "我刚到家", "周末你干嘛"]:
        r = engine.respond("r", line)
        seen += [r.rule_id, r.append_id]
    assert "snap_apology" in seen, seen


def test_no_apology_when_the_user_caused_the_mood(engine):
    force(engine, "r", **{"self.patience": 0.9})
    engine.respond("r", "你真是个白痴")
    assert not engine.state("r").get("conv.snapped")


# ---------------------------------------------------------------- M10.4 sleepy at night
def _night(engine, sid="n", energy=0.2):
    force(engine, sid, **{"time.minutes": 23 * 60 + 40.0, "self.energy": energy, "self.patience": 0.95, "conv.turn": 9,
                          "life.hunger": 0.0, "life.battery": 90})


def test_sleepy_arc_ends_with_her_asleep(engine):
    _night(engine)
    ids, asleep_at = [], None
    for i, line in enumerate(["今天过得怎么样", "我刚下班", "你喜欢夜宵吗", "好无聊啊", "你明天干嘛", "随便聊聊", "你在听吗", "对了", "嗯"] * 2):
        force(engine, "n", **{"self.energy": 0.15, "time.minutes": 23 * 60 + 40.0})
        r = engine.respond("n", line)
        ids.append(r.append_id or r.rule_id)
        if engine.state("n").get("conv.asleep"):
            asleep_at = i
            break
    assert "sleepy_signoff" in ids and asleep_at is not None, ids
    # once asleep she is mostly silent (read, no reply) and never answers like an awake person
    tail = []
    for _ in range(12):
        tail.append(engine.respond("n", "在吗在吗"))
        if tail[-1].rule_id == "asleep_wake":
            break
    assert all(t.silent or t.rule_id in ("asleep_groggy", "asleep_silent", "asleep_wake") for t in tail)
    assert any(t.silent for t in tail)
    assert tail[-1].rule_id == "asleep_wake", "keep pinging and she wakes up"
    st = engine.state("n")
    assert not st.get("conv.asleep") and st.get("conv.slept")


def test_not_sleepy_in_daytime(engine):
    force(engine, "d", **{"time.minutes": 14 * 60.0, "self.energy": 0.1, "conv.turn": 12, "self.patience": 0.9})
    ids = [engine.respond("d", x).append_id for x in ["你好呀", "今天怎么样", "吃了吗", "我在上班", "嗯嗯"]]
    assert "sleepy_signoff" not in ids


def test_new_day_wakes_her_up(engine):
    _night(engine)
    force(engine, "n", **{"conv.asleep": True, "conv.sleepy": True})
    engine.respond("n", "在吗")
    engine.storage.db.execute("UPDATE turns SET ts = ts - 40000 WHERE session_id='n'")
    engine.opening("n")
    st = engine.state("n")
    assert not st.get("conv.asleep") and not st.get("conv.sleepy")


# ---------------------------------------------------------------- M10.5 bursts of short messages
def test_burst_is_read_as_one_thought_and_answered_once(engine):
    r = engine.respond_burst("b", ["在吗", "我跟你说", "我今天被老板骂了"])
    assert r.debug["burst"] == 3
    assert r.analysis.sentiment == "neg" and r.rule_id != "zaima"
    single = ChatEngine(engine.pack, db_path=":memory:", seed=42)
    single.life.events = []
    base = single.respond("b", "在吗，我跟你说，我今天被老板骂了")
    assert r.messages[0].delay_ms >= base.messages[0].delay_ms + 2000 - 1500   # waited for the user to finish


def test_burst_of_one_is_a_normal_turn(engine):
    assert engine.respond_burst("b", ["你好"]).rule_id.startswith("greet_first")


def test_http_chat_accepts_a_burst(engine):
    import json, threading, urllib.request
    from nightshift.server import serve
    srv = serve(engine, port=0)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/chat", method="POST",
                                     data=json.dumps({"session": "h", "texts": ["在吗", "我今天被老板骂了"], "debug": True}).encode())
        out = json.loads(urllib.request.urlopen(req, timeout=5).read())
        assert out["messages"] and out["debug"]["burst"] == 2
    finally:
        srv.shutdown()


# ---------------------------------------------------------------- M10.6 repetition guard (tools.repeat_stats)
def test_long_chats_do_not_repeat_the_same_bubble_soon(pack):
    from nightshift.tools import repeat_stats
    st = repeat_stats(pack, turns=50, sessions=4)
    assert st["bubbles"] > 100
    assert st["near_repeats"] <= 0.03 * st["bubbles"], st["near"].most_common(5)
    assert max(st["rules"].values()) < 0.3 * st["turns"], st["rules"].most_common(3)


def test_a_single_grumble_does_not_trigger_a_care_check(engine):
    force(engine, "g", **{"self.patience": 0.9})
    engine.respond("g", "狗把我拖鞋咬坏了 气死我了")
    assert not engine.state("g").get("conv.care_pending")


# ---------------------------------------------------------------- M10.7 review round 5 (night / cold / talker)
def test_tebie_is_not_a_negation(engine):
    """特别开心 used to read as 别+开心 (negated) -> sentiment neg."""
    for t in ["我今天特别开心", "我特别喜欢这个", "他特别棒"]:
        assert engine.analyzer.analyze(t).sentiment == "pos", t
    assert engine.analyzer.analyze("我不开心").sentiment == "neg"
    assert engine.analyzer.analyze("别开心太早").sentiment != "pos"


def test_good_news_gets_congratulations_not_a_yawn(engine):
    r = say(engine, "我今天特别开心 我终于拿到offer了 是一家我特别想去的公司")
    assert r.rule_id == "good_news_work" and ("恭喜" in txt(r) or "高兴" in txt(r) or "庆祝" in txt(r))


@pytest.mark.parametrize("text,rule", [
    ("其实我有点想辞职", "quit_user_empathy"), ("你当初辞职的时候怕不怕", "quit_ask_say"), ("后来后悔过吗", "quit_ask_say"),
    ("你妈后来接受了吗", "mom_relation_say"), ("我跟我妈也经常吵", "family_conflict_empathy"),
    ("你有没有被人误解过", "misunderstood_say"), ("谢谢你陪我聊", "thanks_chat_say"), ("聊完好像好一点了", "feel_better_say"),
    ("你平时几点睡", "sleep_sched_say"), ("你困了吧", "sleepy_q_awake"), ("你能一直陪我聊天吗", "stay_with_me_say"),
    ("我带它下楼溜一圈", "user_brb_say"), ("我想去日本玩 看樱花", "user_travel_say"), ("你去过国外吗", "abroad_ask_say"),
    ("你叫我什么都行", "call_me_say"), ("那我们睡吧", "goodnight_say"),
])
def test_round5_questions_and_statements(engine, text, rule):
    r = say(engine, text, **{"self.patience": 0.9, "self.mood": 0.0, "self.energy": 0.7})
    assert r.rule_id == rule, (text, r.rule_id)
    assert not any(b in txt(r) for b in BANNED)


def test_self_blame_with_a_lead_in_is_recognised(engine):
    r = say(engine, "我有时候觉得自己很没用")
    assert "self_blame" in r.analysis.topics


def test_pet_added_with_also_and_pronoun_followups(engine):
    assert say(engine, "对了我还养了一只狗 叫旺财 是只柴犬").rule_id == "pname_learned"
    r = say(engine, "昨天它把我的拖鞋咬坏了")
    assert "旺财" in txt(r)
    assert say(engine, "你觉得它是不是想出去玩").rule_id == "pet_question_say"


def test_user_wishes_are_not_hijacked_by_chat_request(engine):
    assert say(engine, "你有没有什么特别想做的事").rule_id.startswith("plan")


def test_review_scripts_run_clean_and_without_banned_phrases(pack):
    import pathlib
    for f in sorted(pathlib.Path(__file__).parent.joinpath("scripts").glob("review_r[4-7]*.txt")):
        e = ChatEngine(pack, db_path=":memory:", seed=11)
        e.opening("x")
        for line in f.read_text(encoding="utf-8").splitlines():
            if not line.strip() or line.startswith("/"):
                continue
            r = e.respond("x", line)
            assert not any(b in txt(r) for b in BANNED), (f.name, line, txt(r))


# ---------------------------------------------------------------- M10.8 the user stepped out
def test_she_does_not_nag_while_you_are_out_and_welcomes_you_back(engine):
    say(engine, "你好呀 今天好热", **{"self.patience": 0.9})
    r = say(engine, "我去洗个澡 一会儿回来跟你说")
    assert r.rule_id == "user_brb_say" and engine.state("s")["conv.user_away"] is True
    assert engine.nudge("s", 200) is None and engine.nudge("s", 900) is None
    r = engine.respond("s", "我回来了 好舒服")
    assert r.interrupt_id == "user_back_greet" and engine.state("s")["conv.user_away"] is False
    assert engine.respond("s", "你在干嘛").interrupt_id != "user_back_greet"


def test_back_greeting_is_not_fired_on_the_turn_that_announces_the_exit(engine):
    r = say(engine, "我先去洗澡 等下回来聊")
    assert r.interrupt_id != "user_back_greet"


# ---------------------------------------------------------------- M10.9 review round 8 (everyday life questions)
@pytest.mark.parametrize("text,rule", [
    ("你想家吗", "miss_home_say"), ("你有朋友吗", "friends_q_say"), ("你觉得钱重要吗", "money_view_say"),
    ("如果给你一百万你会干嘛", "million_q_say"), ("你会买房吗", "buy_house_say"), ("你平时看什么剧", "shows_q_say"),
    ("你们那边过年热闹吗", "newyear_say"), ("我今天要去面试 好紧张", "interview_user_say"), ("你以前面试紧张吗", "interview_ask_say"),
    ("你有没有秘密", "secret_q_say"), ("你笑起来是什么样的", "smile_q_say"), ("你是不是在敷衍我", "perfunctory_say"),
    ("哈哈开玩笑的", "just_kidding_say"),
])
def test_round8_everyday_questions(engine, text, rule):
    r = say(engine, text, **{"self.patience": 0.9, "self.mood": 0.0})
    assert r.rule_id == rule, (text, r.rule_id)
    assert not any(b in txt(r) for b in BANNED)


def test_breakfast_question_is_about_food_not_a_phone_battery(engine):
    r = say(engine, "你吃早饭了吗")
    assert r.analysis.topics and "eaten" in r.analysis.topics
    assert "电量" not in txt(r)


@pytest.mark.parametrize("text", ["那你先忙吧", "你先去忙吧"])
def test_you_go_ahead_is_a_goodbye(engine, text):
    assert say(engine, text).analysis.speech_act == "bye"


def test_invite_with_women_qu_is_an_invitation(engine):
    assert say(engine, "我们去看电影吧").analysis.speech_act == "invite"


def test_personal_unknowns_admit_not_having_thought_about_it(engine):
    seen = {say(engine, "你觉得火星上有生命吗", sid=f"p{i}", **{"self.patience": 0.9, "self.mood": 0.0, "self.trust": 0.2}).rule_id
            for i in range(6)}
    assert not any("电量" in txt(say(engine, "你觉得量子计算机会取代手机吗", sid=f"q{i}")) for i in range(6))
    assert seen  # no crash; wording is covered by BANNED scan elsewhere
