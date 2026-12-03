"""M12: review round 14 regressions - being corrected, diary (yesterday / day before), arcs, nickname, small games."""
import pytest

from conftest import force, BANNED
from nightshift.blackboard import Blackboard
from nightshift.engine import ChatEngine
from nightshift.interfaces import Analysis

CALM = {"self.patience": 0.9, "self.mood": 0.0, "self.trust": 0.3}


def say(engine, text, sid="s", **state):
    if state:
        force(engine, sid, **state)
    return engine.respond(sid, text)


def txt(r):
    return " ".join(m.text for m in r.messages)


def age(e, sid, hours):
    e.storage.db.execute("UPDATE turns SET ts=ts-? WHERE session_id=?", (hours * 3600, sid))
    st = e._load(sid)
    for s in st.get("stories", []):
        s["ts"] -= hours * 3600
    e.storage.save_session(sid, st)


def slots_for(e, sid, *topics):
    st = e._load(sid)
    a = Analysis(text="")
    a.topics = list(topics)
    out = e._slots(Blackboard(st["bb"]), a, st, 1)
    e.storage.save_session(sid, st)                # the engine saves the diary at the end of every turn
    return out


# ---------------------------------------------------------------- rule routing
@pytest.mark.parametrize("text,rule", [
    ("不是 我说的是我不是你", "m12_correct_plain"),
    ("你记错了吧", "m12_correct_plain"),
    ("我刚才说的不是这个", "m12_correct_plain"),
    ("你今天干嘛了", "m12_day_today"),
    ("你给我讲讲你的一天吧", "m12_day_story"),
    ("你昨天干嘛了", "m12_past_yday"),
    ("前天呢", "m12_past_2day"),
    ("你上周末干嘛了", "m12_past_weekend"),
    ("你昨天是不是也这么说", "m12_said_before"),
    ("给我起个外号吧", "m12_nickname"),
    ("我们打个赌吧", "m12_bet"),
    ("你会不会突然消失", "m12_vanish_unknown"),
    ("那你早点睡", "m12_care_sleep_day"),
    ("笑死我了", "m12_lol_big"),
    ("你好可爱", "m12_cute_low"),
    ("你有没有觉得自己很幸运", "m12_lucky_q"),
])
def test_round14_inputs(engine, text, rule):
    r = say(engine, text, **CALM)
    assert r.rule_id == rule, (text, r.rule_id)
    assert not any(b in txt(r) for b in BANNED)


def test_nickname_request_is_not_stolen_from_call_me_anything(engine):
    assert say(engine, "你叫我什么都行", **CALM).rule_id == "call_me_say"


def test_correction_with_known_facts_quotes_only_what_she_was_told(engine):
    say(engine, "我养了一只仓鼠", **CALM)
    r = say(engine, "你记错了吧")
    assert r.rule_id == "m12_correct_facts" and "仓鼠" in txt(r) and "程序员" not in txt(r)


def test_correction_does_not_get_a_random_aside_after_it(engine):
    for _ in range(5):
        r = say(engine, "你记错了吧", sid="c%d" % _, **CALM)
        assert r.append_id is None, txt(r)


def test_vanish_is_honest_once_she_admitted_being_a_program(engine):
    r = say(engine, "你会不会突然消失", **CALM, **{"flag.bot_known": True})
    assert r.rule_id == "m12_vanish_known" and "程序" in txt(r)


def test_guess_game_flow(engine):
    assert say(engine, "你猜我今天吃了什么", **CALM).rule_id == "m12_guess_me"
    assert say(engine, "猜错了 哈哈").rule_id == "m12_guess_wrong"
    say(engine, "你猜我今天吃了什么", sid="g2", **CALM)
    assert say(engine, "对了 你好准", sid="g2").rule_id == "m12_guess_right"


def test_sleep_advice_at_night_is_different(engine):
    r = say(engine, "那你早点睡", **CALM, **{"time.minutes": 23.5 * 60})
    assert r.rule_id == "m12_care_sleep_night"


# ---------------------------------------------------------------- diary
def test_yesterday_is_what_today_was(pack):
    e = ChatEngine(pack, db_path=":memory:", seed=11)
    e.life.events = []
    say(e, "你好", **CALM)
    gig_today = e.state("s")["life.gig"]
    age(e, "s", 30)
    e.opening("s")                                           # a new day starts (gig re-rolled, diary written)
    st = e._load("s")
    assert st["diary"]["0"]["gig"] == gig_today
    assert e.state("s")["life.day"] == 1
    label = next(g["label"] for g in e.life.gigs if g["id"] == gig_today)
    assert slots_for(e, "s", "past_yday")["yday_gig"] == label


def test_invented_past_is_kept_and_later_matches(pack):
    """She makes up 'the day before' once; a day later it is 'the day before yesterday' and must still be the same."""
    e = ChatEngine(pack, db_path=":memory:", seed=12)
    e.life.events = []
    say(e, "你好", **CALM)
    first = slots_for(e, "s", "past_yday")["yday_gig"]
    assert slots_for(e, "s", "past_yday")["yday_gig"] == first          # asking again never changes the answer
    age(e, "s", 30)
    e.opening("s")
    assert slots_for(e, "s", "past_2day")["d2_gig"] == first


def test_weekend_answer_is_stable(pack):
    e = ChatEngine(pack, db_path=":memory:", seed=13)
    say(e, "你好", **CALM)
    a = slots_for(e, "s", "past_weekend")["wk_gig"]
    assert all(slots_for(e, "s", "past_weekend")["wk_gig"] == a for _ in range(5))


def test_opening_after_a_day_may_mention_yesterday(pack):
    hit = 0
    for seed in range(40):
        e = ChatEngine(pack, db_path=":memory:", seed=seed)
        e.life.events = []
        say(e, "你好", **CALM)
        age(e, "s", 30)
        r = e.opening("s")
        hit += r.rule_id == "m12_open_yday"
    assert hit >= 1


# ---------------------------------------------------------------- arcs
def test_arcs_advance_in_order_and_finish_before_the_next(pack):
    e = ChatEngine(pack, db_path=":memory:", seed=3)
    e.life.arc_cfg.update(min_gap_turns=1, chance=1.0)
    bb = Blackboard(e.life.initial_state())
    seq = []
    for turn in range(1, 40):
        bb.clear_ephemeral()
        e.life.step(bb, turn)
        rec = (bb.get("life.arc"), bb.get("life.arc_i"))
        if not seq or seq[-1] != rec:
            seq.append(rec)
    arcs = {a["id"]: len(a["stages"]) for a in e.life.arcs}
    for (a1, i1), (a2, i2) in zip(seq, seq[1:]):
        if a1 == a2:
            assert i2 == i1 + 1
        else:
            assert i1 == arcs[a1] - 1 and i2 == 0
    assert len({a for a, _ in seq}) >= 2


def test_arc_survives_new_day_and_counts_days(pack):
    e = ChatEngine(pack, db_path=":memory:", seed=4)
    bb = Blackboard(e.life.initial_state())
    e.life.step(bb, 1)
    arc = bb.get("life.arc")
    assert arc
    e.life.new_day(bb)
    assert bb.get("life.day") == 1 and bb.get("life.arc")        # a new gig, the same storyline


def test_arc_news_is_announced_when_it_moves(pack):
    e = ChatEngine(pack, db_path=":memory:", seed=5)
    e.life.events = []
    e.life.arc_cfg.update(min_gap_turns=1, chance=1.0)
    seen = []
    chat = ["今天天气不错", "我刚吃完饭", "晚上打算追个剧", "最近在学做饭", "周末想去爬山", "我买了个新杯子",
            "楼下新开了家店", "我今天去了趟超市", "昨晚睡得挺好", "我在看一本书"]
    for i in range(len(chat)):
        r = e.respond("s", chat[i])
        if r.append_id == "m12_arc_news":
            seen.append(txt(r))
    assert seen, "arc updates should surface as asides"
    assert not any(b in " ".join(seen) for b in BANNED)


def _arc_state(pack, arc_id, i, done=()):
    e = ChatEngine(pack, db_path=":memory:", seed=6)
    e.life.events = []
    force(e, "s", **CALM, **{"life.arc": arc_id, "life.arc_i": i, "life.arc_turn": 99, "life.arc_done": list(done)})
    return e


def test_arc_question_running_story_gets_current_stage(pack):
    e = _arc_state(pack, "rent_gap", 1)
    stage = e.life.arcs[0]["stages"][1]
    outs = {txt(say(e, "你房租后来怎么样了", sid="s")) for _ in range(1)}
    r = say(e, "你房租后来怎么样了")
    assert r.rule_id in ("m12_arc_ask",)
    assert any(stage in o for o in outs) or "凑到一半" in txt(r) or "提醒" in txt(r) or "还记得" in txt(r)


def test_arc_question_about_finished_or_never_started_story_is_honest(pack):
    e = _arc_state(pack, "roommate_noise", 0, done=["client_revise"])
    assert say(e, "你甲方后来怎么样了").rule_id == "m12_arc_done"
    assert say(e, "你简历后来怎么样了", sid="s").rule_id == "m12_arc_none"      # formal_job never happened: she says so


def test_rent_question_never_gets_i_never_mentioned_it(pack):
    """Rent is on her mind all the time (obsession lines say so), so she must not claim she never brought it up."""
    e = _arc_state(pack, "client_revise", 0)
    assert say(e, "你房租后来怎么样了").rule_id == "m12_arc_evergreen"


def test_news_and_troubles_questions_use_her_storyline(pack):
    e = _arc_state(pack, "roommate_noise", 0)
    r = say(e, "你有什么新鲜事吗")
    assert r.rule_id == "m12_news_arc" and "室友" in txt(r)
    e2 = _arc_state(pack, "phone_screen", 1)
    r2 = say(e2, "你最近有什么烦心事")
    assert r2.rule_id == "m12_vent_arc" and "手机" in txt(r2)


@pytest.mark.parametrize("text,rule", [
    ("我今天被辞退了", "m12_fired"),
    ("你怎么还不睡", "m12_still_up_day"),
    ("我昨天面试 还行吧 感觉有戏", "m12_interview_done_pos"),
    ("我面试完了 感觉发挥得很差", "m12_interview_done_neg"),
])
def test_round16_inputs(engine, text, rule):
    r = say(engine, text, **CALM)
    assert r.rule_id == rule, (text, r.rule_id)


def test_stage_texts_stand_alone(pack):
    """Overnight an arc may jump a stage she never told: every stage must name its subject (no bare 'she said sorry')."""
    for arc in pack.life["arcs"]:
        for st in arc["stages"]:
            assert not st.startswith(("她", "他", "跟她", "然后", "后来")), st


# ---------------------------------------------------------------- the user volunteers a result: the calendar closes the story
def test_volunteered_result_closes_the_story_and_she_never_asks_again(pack):
    e = ChatEngine(pack, db_path=":memory:", seed=21)
    e.life.events = []
    say(e, "你好", **CALM)
    say(e, "我明天要去面试 有点紧张")
    age(e, "s", 30)
    op = e.opening("s")
    assert op.rule_id == "story_followup_open"
    r = say(e, "我昨天面试 还行吧 感觉有戏")
    assert r.rule_id.startswith("story_answer"), r.rule_id
    assert e._load("s")["stories"][0].get("closed")
    age(e, "s", 30)
    assert e.opening("s").rule_id != "story_followup_open"


def test_result_reported_before_being_asked_also_closes(pack):
    e = ChatEngine(pack, db_path=":memory:", seed=22)
    e.life.events = []
    say(e, "你好", **CALM)
    say(e, "我明天要去面试")
    age(e, "s", 30)
    r = say(e, "对了我昨天面试 没过")                 # she had not asked yet
    assert r.rule_id.startswith("story_answer")
    assert e.stories.due(e._load("s")) is None


# ---------------------------------------------------------------- nickname
def test_nickname_is_stable_and_used_later(pack):
    e = ChatEngine(pack, db_path=":memory:", seed=8)
    e.life.events = []
    first = txt(say(e, "给我起个外号吧", **CALM))
    nick = e._load("s")["nick"]
    assert nick in first
    again = txt(say(e, "你叫我什么来着"))
    assert nick in again


def test_nickname_prefers_facts_the_user_really_told(pack):
    hits = 0
    for seed in range(30):
        e = ChatEngine(pack, db_path=":memory:", seed=seed)
        say(e, "我养了一只仓鼠", **CALM)
        say(e, "给我起个外号吧")
        hits += e._load("s")["nick"] == "仓鼠家长"
    assert hits >= 10


# ---------------------------------------------------------------- planner context (M11.5 bug found in M12)
def test_weighty_is_really_passed_to_the_planner(pack):
    e = ChatEngine(pack, db_path=":memory:", seed=9)
    e.life.events = []
    seen = []
    orig = e.planner.plan
    e.planner.plan = lambda text, ctx: (seen.append(ctx.get("weighty")), orig(text, ctx))[1]
    say(e, "我分手了", **CALM)
    say(e, "我真的好难过 感觉撑不住了")
    assert seen and all(seen[-1:]), seen
    say(e, "你吃饭了吗", sid="calm", **CALM)
    assert seen[-1] is False


# ---------------------------------------------------------------- round 15: reciprocity & topic changes while she is "listening"
@pytest.mark.parametrize("text,rule", [
    ("我手机又快没电了", "m12_user_battery"),
    ("我最近在准备面试 有点紧张", "interview_user_say"),
])
def test_round15_inputs(engine, text, rule):
    assert say(engine, text, **CALM).rule_id == rule


def test_bounce_back_after_users_interview_is_about_her_own(engine):
    say(engine, "我最近在准备面试 有点紧张", **CALM)
    assert say(engine, "你呢").rule_id == "interview_ask_say"


def test_listening_mode_does_not_swallow_a_new_concrete_topic(engine):
    say(engine, "我分手了 真的好难过", **CALM)
    r = say(engine, "对了 我手机又快没电了")
    assert r.rule_id == "m12_user_battery", r.rule_id          # not "然后呢，你当时怎么想的"
    r2 = say(engine, "嗯", sid="s")                             # but a bare 嗯 is still answered by listening
    assert r2.rule_id in ("listen_sad", "ack_cold_1", "ack_default") or r2.rule_id.startswith(("ack", "listen"))


def test_she_relates_a_mild_gripe_to_her_own_storyline(pack):
    hit = 0
    for seed in range(40):
        e = ChatEngine(pack, db_path=":memory:", seed=seed)
        e.life.events = []
        force(e, "s", **CALM, **{"life.arc": "roommate_noise", "life.arc_i": 0, "life.arc_turn": 99, "life.arc_done": []})
        r = e.respond("s", "我室友天天半夜吵 睡不着")
        if r.rule_id == "m12_relate_vent":
            hit += 1
            assert "室友最近半夜在客厅打电话" in txt(r)
    assert hit >= 5


def test_relate_never_fires_for_a_different_topic(pack):
    for seed in range(20):
        e = ChatEngine(pack, db_path=":memory:", seed=seed)
        e.life.events = []
        force(e, "s", **CALM, **{"life.arc": "rent_gap", "life.arc_i": 0, "life.arc_turn": 99, "life.arc_done": []})
        r = e.respond("s", "我室友天天半夜吵 睡不着")
        assert r.rule_id != "m12_relate_vent" and r.append_id != "m12_relate_chat"


# ---------------------------------------------------------------- review-script helpers
def test_cli_script_supports_age_and_set(tmp_path, capsys):
    from nightshift import cli
    script = tmp_path / "s.txt"
    script.write_text("你好\n我明天要去面试\n/set time.minutes 1410\n/age 30\n你昨天干嘛了\n", encoding="utf-8")
    cli.main(["--fast", "--seed", "3", "--db", ":memory:", "--script", str(script)])
    out = capsys.readouterr().out
    assert "隔了一段时间" in out and "昨天" in out


def test_volunteered_result_beats_a_pending_unrelated_expectation(pack):
    e = ChatEngine(pack, db_path=":memory:", seed=23)
    e.life.events = []
    say(e, "你好", **CALM)
    say(e, "我明天要去面试")
    age(e, "s", 30)
    force(e, "s", **{"conv.turn": 5})
    st = e._load("s")
    st["expect"] = "callback_answer"               # she had just asked about something else (the cat ...)
    e.storage.save_session("s", st)
    r = say(e, "我昨天面试 还行吧 感觉有戏")
    assert r.rule_id.startswith("story_answer"), r.rule_id
    r2 = say(e, "对了你前天干嘛了")
    assert "面试" not in txt(r2)                    # no later \"面试那事有后续吗\"
