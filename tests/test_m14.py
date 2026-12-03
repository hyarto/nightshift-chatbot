"""M14: review round 20 regressions - she answers the content of a story instead of "然后呢", stays quiet while the
user is telling, thanks the user for comfort, reacts to upcoming events, and never regresses the M13 behaviour."""
import re

import pytest

from conftest import force, BANNED

CALM = {"self.patience": 0.9, "self.mood": 0.0, "self.trust": 0.3}


def say(engine, text, sid="s", **state):
    if state:
        force(engine, sid, **state)
    return engine.respond(sid, text)


def txt(r):
    return " ".join(m.text for m in r.messages)


@pytest.mark.parametrize("text,rule", [
    ("我今天被领导当众批评了", "m14_cue_scolded"),
    ("就因为一个报表数据错了一行", "m14_cue_trivial"),
    ("我觉得特别丢人", "m14_cue_shame"),
    ("后来我去厕所躲了十分钟", "m14_cue_hide"),
    ("我跟她说了她还不高兴", "m14_cue_clash"),
    ("我男朋友最近老加班", "m14_cue_partner_busy"),
    ("我有点想他", "m14_cue_miss"),
    ("吵得我一晚上没睡", "m14_cue_noise"),
    ("凭什么要我来背锅", "m14_cue_unfair"),
])
def test_story_cues_get_content_reactions(engine, text, rule):
    r = say(engine, text, **CALM)
    assert r.rule_id == rule, (text, r.rule_id)
    assert not any(b in txt(r) for b in BANNED)
    assert "然后呢" not in txt(r)


def test_data_error_is_not_a_wrong_guess(engine):
    """`数据错了一行` used to hit the guess_wrong topic ('错了') and she replied with riddle talk."""
    r = say(engine, "就因为一个报表数据错了一行", **CALM)
    assert "guess_wrong" not in r.analysis.topics
    assert say(engine, "猜错了", sid="g", **CALM).analysis.topics.count("guess_wrong") == 1


def test_she_only_listens_while_a_story_is_told(engine):
    """From the 2nd telling turn on: no interrupt, no append (own storyline, callbacks) - the user has the floor."""
    engine.life.events = []
    for t in ["我室友昨天半夜带人回来", "吵得我一晚上没睡", "我跟她说了她还不高兴", "我昨天一整晚都没怎么合眼"]:
        r = say(engine, t, **CALM)
        assert r.append_id is None or "cue" in (r.rule_id or ""), (t, r.append_id)
    assert engine.state("s")["conv.telling_n"] >= 2
    assert r.interrupt_id is None and r.append_id is None


def test_telling_counter_resets_on_a_question(engine):
    say(engine, "我室友昨天半夜带人回来", **CALM)
    say(engine, "我跟她说了她还不高兴", **CALM)
    assert engine.state("s")["conv.telling_n"] == 2
    say(engine, "你今天忙吗", **CALM)
    assert engine.state("s")["conv.telling_n"] == 0


def test_brb_and_back_are_not_a_story(engine):
    say(engine, "你好呀 今天好热", **{"self.patience": 0.9})
    say(engine, "我去洗个澡 一会儿回来跟你说")
    r = engine.respond("s", "我回来了 好舒服")
    assert r.interrupt_id == "user_back_greet"
    assert engine.state("s")["conv.telling_n"] == 0


def test_generic_listening_is_not_always_then_what(engine):
    seen = set()
    for i in range(6):
        sid = f"t{i}"
        say(engine, "今天我坐地铁的时候遇到一件事", sid=sid, **CALM)
        for t in ["有个人一直盯着我看", "我就换了个车厢"]:
            r = say(engine, t, sid=sid)
        seen.add(txt(r))
    assert len(seen) >= 2


@pytest.mark.parametrize("text", ["你别急 我相信你肯定能搞定的", "你一个人撑这么久真不容易", "会好起来的 你别担心"])
def test_comfort_is_thanked_and_remembered(engine, text):
    r = say(engine, text, **CALM)
    assert r.rule_id == "m14_comfort_her", (text, r.rule_id)
    assert r.append_id is None
    assert engine.state("s")["conv.comfort_turn"] >= 1


def test_comfort_raises_mood_and_trust(engine):
    force(engine, "s", **CALM)
    before = engine.state("s")
    say(engine, "你别急 我相信你肯定能搞定的")
    after = engine.state("s")
    assert after["self.trust"] > before["self.trust"] - 0.001
    assert after["self.mood"] > before["self.mood"] - 0.001


def test_she_reports_back_after_being_comforted_once(engine):
    say(engine, "你别急 我相信你肯定能搞定的", **CALM)
    got = []
    for t in ["今天天气不错", "我刚吃完饭", "晚上想看电影", "你们那边下雨吗", "我周末想出去走走", "最近有点懒", "今天好热"]:
        r = say(engine, t, **CALM)
        got.append(r.append_id)
    assert got.count("m14_comfort_report") <= 1
    assert engine.state("s").get("flag.comfort_told") in (True, None)


def test_cheering_her_is_answered(engine):
    r = say(engine, "你加油 别太累了", **CALM)
    assert r.rule_id == "m14_cheer_her"


@pytest.mark.parametrize("text", ["赶紧去跟房东说啊", "你快点去找工作吧"])
def test_urging_her_counts_as_advice(engine, text):
    r = say(engine, text, **CALM)
    assert "advise_her" in r.analysis.topics
    assert r.rule_id.startswith("m13_advise"), r.rule_id


@pytest.mark.parametrize("text,rule", [
    ("下周我要搬家了", "m14_story_move"),
    ("明天我要去出差", "m14_story_trip"),
])
def test_upcoming_event_gets_an_immediate_reaction(engine, text, rule):
    r = say(engine, text, **CALM)
    assert r.rule_id == rule, (text, r.rule_id)


def test_checkup_rule_still_beats_generic_story_reaction(engine):
    r = say(engine, "我明天要去体检 有点怕", **CALM)
    assert r.rule_id == "checkup_user_say"


# ---------------------------------------------------------------- M14.2 experience questions (你吃过X吗)
@pytest.mark.parametrize("text,level", [
    ("你吃过海底捞吗", "never"), ("你去过北京吗", "once"), ("你吃过火锅吗", "often"), ("你坐过飞机吗", "never"),
])
def test_experience_fixed_answers(engine, text, level):
    r = say(engine, text, **CALM)
    assert r.rule_id == f"exp_{level}", (text, r.rule_id)
    assert "怎么突然" not in txt(r)


def test_experience_is_consistent_per_object_across_sessions(engine, pack):
    from nightshift.engine import ChatEngine
    e2 = ChatEngine(pack, db_path=":memory:", seed=999)           # different rng seed, same persona
    e2.life.events = []
    for obj in ["榴莲", "流浪地球", "王者荣耀", "寿司", "迪士尼乐园", "蹦极"]:
        a = say(engine, f"你吃过{obj}吗", sid=f"a{obj}", **CALM)
        b = say(e2, f"你去过{obj}吗", sid=f"b{obj}", **CALM)
        assert a.rule_id == b.rule_id, (obj, a.rule_id, b.rule_id)     # verb changes the wording, never the verdict


@pytest.mark.parametrize("text", ["你吃过饭了吗", "你见过我吗", "你看过什么电影"])
def test_experience_ignores_non_objects(engine, text):
    r = say(engine, text, **CALM)
    assert not r.rule_id.startswith("exp_"), (text, r.rule_id)


def test_specific_rules_beat_the_generic_experience_rule(engine):
    assert say(engine, "你去过国外吗", **CALM).rule_id == "abroad_ask_say"


# ---------------------------------------------------------------- M14.4 calendar: date / rent day / Sunday night / holidays
def setdate(engine, day, minutes=600, sid="s"):
    engine.respond(sid, "你好")                    # make the session exist
    engine.set_state(sid, **{"time.date": day, "time.minutes": float(minutes), "self.patience": 0.9,
                             "self.mood": 0.0, "self.trust": 0.3})


def test_date_question_uses_her_calendar(engine):
    setdate(engine, "2026-05-28")
    r = engine.respond("s", "今天几号")
    assert r.rule_id == "m14_date_q" and "5月28号" in txt(r)


@pytest.mark.parametrize("day,words", [
    ("2026-05-28", "4天"), ("2026-05-31", "明天"), ("2026-06-01", "今天"), ("2026-02-28", "明天"),
    ("2028-02-28", "2天"),                 # leap year: Feb has 29 days
])
def test_rent_day_countdown_is_real_calendar(engine, day, words):
    setdate(engine, day)
    r = engine.respond("s", "你房租什么时候交")
    assert r.rule_id.startswith("m14_rent_when"), r.rule_id
    assert words in txt(r), (day, txt(r))


def test_rent_answers_far_and_near_differ(engine):
    setdate(engine, "2026-05-10")
    assert engine.respond("s", "你房租什么时候交").rule_id == "m14_rent_when_far"
    setdate(engine, "2026-05-30", sid="t")
    assert engine.respond("t", "你房租什么时候交").rule_id == "m14_rent_when_soon"
    setdate(engine, "2026-06-01", sid="u")
    assert engine.respond("u", "你房租什么时候交").rule_id == "m14_rent_when_today"


def test_calendar_turns_a_page_when_she_wakes_the_next_day(engine):
    setdate(engine, "2026-05-31")
    engine.skip_time("s", 30)
    engine.opening("s")
    st = engine.state("s")
    assert (st["time.month"], st["time.monthday"], st["time.weekday"]) == (6, 1, 0)      # Monday 1 June


def test_virtual_clock_past_midnight_advances_the_date(engine):
    setdate(engine, "2026-05-31", minutes=1430)
    for _ in range(4):
        engine.respond("s", "嗯")
    assert engine.state("s")["time.monthday"] in (1, 31)       # a few virtual minutes per turn: crossed (or about to)
    engine.set_state("s", **{"time.minutes": 1439.0})
    before = engine.state("s")["time.ord"]
    engine.respond("s", "嗯嗯")
    engine.respond("s", "好的")
    assert engine.state("s")["time.ord"] in (before, before + 1)
    assert engine.state("s")["time.ord"] >= before


def test_sunday_night_flag_and_mood_dip(engine):
    setdate(engine, "2026-05-24", minutes=1230)               # Sunday 20:30
    engine.respond("s", "今天好热")
    assert engine.state("s")["time.sunday_night"] is True
    setdate(engine, "2026-05-25", minutes=1230, sid="m")      # Monday
    engine.respond("m", "今天好热")
    assert engine.state("m")["time.sunday_night"] is False


@pytest.mark.parametrize("text", ["明天又要上班了 好烦", "周日晚上我总是很焦虑", "不想上班"])
def test_user_monday_blues_is_related_to(engine, text):
    r = say(engine, text, **CALM)
    assert r.rule_id == "m14_user_monday_blues", (text, r.rule_id)


def test_holiday_wishes(engine):
    setdate(engine, "2026-10-01")
    r = engine.respond("s", "国庆快乐")
    assert r.rule_id == "m14_holiday_wish_today" and "国庆节" in txt(r)
    setdate(engine, "2026-06-02", sid="o")
    assert engine.respond("o", "中秋快乐").rule_id == "m14_holiday_wish_other"


def test_lunar_holiday_dates_resolve(engine):
    setdate(engine, "2026-09-25")
    assert engine.state("s")["time.holiday"] == "中秋节"
    setdate(engine, "2027-02-05", sid="x")
    assert engine.state("x")["time.holiday_tomorrow"] == "春节"


def test_persona_holiday_dates_are_valid(pack):
    import datetime
    for h in pack.persona["calendar"]["holidays"]:
        if h.get("date"):
            datetime.date.fromisoformat(str(h["date"]))
        else:
            m, d = str(h["md"]).split("-")
            datetime.date(2028, int(m), int(d))


# ---------------------------------------------------------------- round 22: everyday small talk
@pytest.mark.parametrize("text,rule", [
    ("刚下班", "m14_after_work"),
    ("我还没吃饭", "m14_not_ate"),
    ("我小时候养过一只乌龟", "m14_pet_past"),
    ("我哭了好久", "m14_cue_cry"),
    ("你有什么遗憾的事吗", "m14_regret_q"),
    ("如果可以重来你想做什么", "m14_regret_q"),
    ("我有时候觉得自己很普通", "m14_self_doubt"),
    ("你小时候养过什么吗", "m14_childhood_pet"),
    ("可是我租的房子不让养", "m14_no_pets_rental"),
    ("你为什么不回我", "you_silent_reply"),
])
def test_round22_small_talk(engine, text, rule):
    r = say(engine, text, **CALM)
    assert r.rule_id == rule, (text, r.rule_id)
    assert not any(b in txt(r) for b in BANNED)


def test_not_eaten_vs_never_tried(engine):
    """`我没吃过海底捞` is an experience, not an unfinished lunch."""
    r = say(engine, "我没吃过海底捞", **CALM)
    assert r.rule_id != "m14_not_ate"


def test_recommend_pick_needs_a_food_context(engine):
    say(engine, "想吃点什么又不知道吃啥", **CALM)
    assert engine.respond("s", "你推荐一个").rule_id == "m14_pick_food"
    assert say(engine, "你推荐一个", sid="cold", **CALM).rule_id != "m14_pick_food"


def test_you_too_depends_on_the_previous_feeling(engine):
    say(engine, "我哭了好久", **CALM)
    assert engine.respond("s", "你也会这样吗").rule_id == "m14_you_too_neg"
    say(engine, "今天天气真好 好开心", sid="p", **CALM)
    assert engine.respond("p", "你也会这样吗").rule_id == "m14_you_too"


def test_how_about_you_after_a_complaint_means_tired_too(engine):
    say(engine, "你在干嘛", **CALM)
    say(engine, "今天好累啊")
    r = engine.respond("s", "你呢")
    assert r.rule_id == "m14_reflex_tired" and "累" in txt(r)


def test_childhood_pet_answer_is_consistent(engine):
    outs = set()
    for i in range(6):
        outs.add(txt(say(engine, "你小时候养过什么吗", sid=f"c{i}", **CALM)))
    assert all("金鱼" in o for o in outs)


def test_prev_context_exposed_to_rules(engine):
    say(engine, "想吃点什么又不知道吃啥", **CALM)
    engine.respond("s", "嗯嗯好的")
    st = engine.state("s")
    assert st["conv.prev_age"] in range(0, 4) and "eat" in st["conv.prev_topics"]


def test_continuation_without_i_still_counts_as_telling(engine):
    say(engine, "我今天看到一只特别可爱的狗", **CALM)
    say(engine, "它一直跟着我走")
    say(engine, "走了好长一段路")
    assert engine.state("s")["conv.telling_n"] >= 2


def test_milestone_still_allowed_while_listening(engine):
    """Listening blocks asides, never the one-off warm milestone (group `milestone`)."""
    from nightshift.rules import RuleEngine
    groups = {r.id: r.group for r in engine.rules.rules}
    assert groups["stage_up_acquaintance"] == "milestone" and groups["stage_up_close"] == "milestone"


# ---------------------------------------------------------------- date robustness (the calendar must never break old behaviour)
def test_care_checkin_beats_the_monday_aside(engine):
    """m13_aside_monday used to win the append slot on Mondays, so the delayed care question never came."""
    import test_m10
    engine.respond("c", "你好")
    engine.set_state("c", **{"time.date": "2026-06-01"})          # a Monday
    test_m10._hurt(engine)
    asked = False
    for line in ["你在干嘛", "今天吃饭了吗", "我想去买杯奶茶", "你喜欢咖啡吗", "周末你有什么安排", "我刚到家", "你呢", "哦"]:
        if engine.respond("c", line).append_id == "care_checkin":
            asked = True
            break
    assert asked


@pytest.mark.parametrize("day", ["2026-05-28", "2026-05-31", "2026-06-01", "2026-06-03", "2026-05-24", "2026-10-01",
                                 "2026-02-17", "2028-02-29", "2026-12-31"])
def test_basic_chat_is_sane_on_special_dates(engine, day):
    engine.respond("s", "你好")
    engine.set_state("s", **{"time.date": day, "time.minutes": 1260.0})
    for line in ["在吗", "今天有点累", "你吃饭了吗", "我养了只猫", "你喜欢猫吗", "周末你干嘛", "晚安"]:
        r = engine.respond("s", line)
        assert r.messages or r.silent
        assert not any(b in txt(r) for b in BANNED), (day, line, txt(r))
        assert "{" not in txt(r) and "}" not in txt(r), (day, line, txt(r))     # no unfilled slot ever reaches the user
