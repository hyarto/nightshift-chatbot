"""M13: review round 17 regressions - weekday awareness, presence checks, advice to her (-> her storyline),
二选一 game, guess reveal, pets, "算了 好困"."""
import re

import pytest

from conftest import force, BANNED
from nightshift.agenda import WEEKDAYS, weekday_claim
from nightshift.engine import ChatEngine

CALM = {"self.patience": 0.9, "self.mood": 0.0, "self.trust": 0.3}


def say(engine, text, sid="s", **state):
    if state:
        force(engine, sid, **state)
    return engine.respond(sid, text)


def txt(r):
    return " ".join(m.text for m in r.messages)


def test_topic_names_are_unique():
    """A duplicate <topic name> silently overwrites the earlier one (happened with want_pet): forbid it."""
    from pathlib import Path
    import nightshift
    xml = (Path(nightshift.__file__).parent / "data" / "lexicon.xml").read_text(encoding="utf-8")
    names = re.findall(r'<topic name="([^"]+)"', xml)
    dup = {n for n in names if names.count(n) > 1}
    assert not dup, dup


# ---------------------------------------------------------------- weekday
@pytest.mark.parametrize("text,which,claim", [
    ("今天周几来着", "today", "none"),
    ("今天是不是周五了", "today", "yes"),
    ("明天周几", "tomorrow", "none"),
    ("明天是周六吗", "tomorrow", "yes"),
    ("今天是周一吧", "today", "no"),
    ("明天是礼拜天吗", "tomorrow", "no"),
    ("后天周几", "other", "none"),
])
def test_weekday_claim_parsing(text, which, claim):
    r = weekday_claim(text, 4)               # today = Friday
    assert (r["which"], r["claim"]) == (which, claim)


def test_weekday_answer_names_the_real_day(engine):
    for wd in range(7):
        sid = f"wd{wd}"
        say(engine, "你好", sid, **CALM)
        r = say(engine, "今天周几来着", sid, **{"time.weekday": wd, "time.weekend": wd >= 5})
        assert r.rule_id == "m13_wd_today", (wd, r.rule_id)
        assert WEEKDAYS[wd] in txt(r), (wd, txt(r))
    r = say(engine, "明天周几", "wd2", **{"time.weekday": 2})
    assert r.rule_id == "m13_wd_tomorrow" and "周四" in txt(r), txt(r)


def test_weekday_yes_and_no(engine):
    say(engine, "你好", "w", **CALM)
    wd = 2                                        # Wednesday
    r = say(engine, "今天是不是周五了", "w", **{"time.weekday": wd})
    assert r.rule_id == "m13_wd_no_today" and "周三" in txt(r), txt(r)
    r = say(engine, "今天是不是周三了", "w", **{"time.weekday": wd})
    assert r.rule_id == "m13_wd_yes_today", (r.rule_id, txt(r))
    r = say(engine, "明天是周四吗", "w", **{"time.weekday": wd})
    assert r.rule_id == "m13_wd_yes_tomorrow", (r.rule_id, txt(r))


def test_work_tomorrow_depends_on_weekend(engine):
    say(engine, "你好", "w", **CALM)
    r = say(engine, "那你明天要上班吗", "w", **{"time.weekday": 4, "time.tomorrow_weekend": True})
    assert r.rule_id == "m13_work_tmr_weekend", r.rule_id
    r = say(engine, "那你明天要上班吗", "w", **{"time.weekday": 1, "time.tomorrow_weekend": False})
    assert r.rule_id == "m13_work_tmr_weekday", r.rule_id
    r = say(engine, "你周末要上班吗", "w", **{"time.weekday": 1, "time.tomorrow_weekend": False})
    assert r.rule_id == "m13_work_weekend_word", r.rule_id


def test_weekday_advances_with_midnight_and_new_day(engine):
    say(engine, "你好", "d", **CALM, **{"time.weekday": 2, "time.minutes": 1430.0})
    for _ in range(6):                            # a few turns carry the virtual clock past midnight
        engine.respond("d", "嗯")
    assert engine.state("d")["time.weekday"] == 3
    engine.skip_time("d", 30)                      # the user comes back much later: it is the next day
    engine.opening("d")
    bb = engine.state("d")
    assert bb["time.weekday"] == 4
    assert bb["time.weekend"] is False and bb["time.tomorrow_weekend"] is True      # Friday: tomorrow is Saturday
    force(engine, "d", **{"time.weekday": 5})
    engine.skip_time("d", 30)
    engine.opening("d")
    bb = engine.state("d")
    assert bb["time.weekday"] == 6 and bb["time.weekend"] is True


def test_diary_records_weekday_and_gigs_follow_weekend(engine):
    say(engine, "你好", "g", **CALM, **{"time.weekday": 5})
    engine.skip_time("g", 30)
    engine.opening("g")
    diary = engine._load("g")["diary"]
    assert diary["0"]["wd"] == 5                   # the day that ended was a Saturday
    import random
    from nightshift.life import Life
    life = Life(engine.pack.life, random.Random(1))
    weekend = sum(life._pick_gig(5)["id"] in ("promo", "tutor") for _ in range(400))
    weekday = sum(life._pick_gig(2)["id"] in ("promo", "tutor") for _ in range(400))
    assert weekend > weekday * 1.5, (weekend, weekday)


# ---------------------------------------------------------------- presence & small topics
@pytest.mark.parametrize("text,rule", [
    ("你在听吗", "m13_listening"),
    ("你有没有在听", "m13_listening"),
    ("哈哈你好慢", "m13_slow_reply"),
    ("你怎么才回我", "m13_slow_reply"),
    ("你有没有被人放过鸽子", "m13_anec_tell"),
    ("你有没有遇到过奇葩客户", "m13_anec_tell"),
    ("你有没有遇到过鬼", "m13_exp_generic"),
    ("我想养只猫", "m13_wish_pet"),
    ("你觉得养猫麻烦吗", "m13_pet_hassle"),
    ("算了 好困", "m13_drop_sleepy"),
    ("你周末一般干嘛", "m13_weekend_q"),
])
def test_round17_routing(engine, text, rule):
    r = say(engine, text, **CALM)
    assert r.rule_id == rule, (text, r.rule_id, txt(r))


def test_are_you_busy_is_about_what_she_is_doing(engine):
    r = say(engine, "你是不是在忙", **CALM)
    assert "doing_now" in r.analysis.topics and not r.analysis.ood, (r.rule_id, r.analysis.topics)


def test_slow_reply_is_not_treated_as_a_joke(engine):
    r = say(engine, "哈哈你好慢", **CALM)
    assert r.rule_id != "laugh_reply" and "一笑" not in txt(r)


def test_wish_pet_followup_does_not_become_you_have_a_cat(engine):
    say(engine, "我想养只猫", **CALM)
    r = engine.respond("s", "橘猫吧")
    assert r.rule_id == "m13_wish_pet_follow", (r.rule_id, txt(r))
    assert "你家有猫" not in txt(r)


def test_existing_want_pet_topic_survives(engine):
    r = say(engine, "你想不想养一只", **CALM)
    assert r.rule_id == "want_pet_say", r.rule_id          # (a duplicate topic once overwrote it)


# ---------------------------------------------------------------- advice to her -> her storyline
def _arc_state(arc, i=0):
    return {"life.arc": arc, "life.arc_i": i, "life.arc_turn": 0, "life.arc_pending": False}


def test_advice_about_rent_is_taken_and_changes_story(engine):
    from nightshift.blackboard import Blackboard
    say(engine, "你好", "a", **CALM, **_arc_state("rent_gap"))
    r = say(engine, "我觉得你该跟房东谈谈", "a")
    assert r.rule_id == "m13_advise_took", (r.rule_id, txt(r))
    assert engine.state("a")["life.advised"] == "rent_gap"
    b = Blackboard(dict(engine.state("a")))
    engine.life._arc_advance(b, 30)                       # the story moves on: this stage follows the advice
    text = engine.life.arc_text(b)
    assert b.get("life.arc_took") is True
    assert "你" in text and "房东" in text, text
    assert b.get("life.advised") == ""                    # used up


def test_advice_without_story_is_acknowledged_but_not_stored(engine):
    r = say(engine, "我觉得你该多喝点水", **CALM)
    assert r.rule_id == "m13_advise_general", (r.rule_id, txt(r))
    assert not engine.state("s").get("life.advised")


def test_unadvised_story_has_plain_text(engine):
    from nightshift.blackboard import Blackboard
    say(engine, "你好", "a", **CALM, **_arc_state("client_revise"))
    b = Blackboard(dict(engine.state("a")))
    engine.life._arc_advance(b, 30)
    assert b.get("life.arc_took") is False
    assert "照你说" not in engine.life.arc_text(b)


def test_did_you_do_it_question(engine):
    say(engine, "你好", "a", **CALM, **_arc_state("rent_gap"))
    say(engine, "你该跟房东商量一下", "a")
    r = say(engine, "你谈了吗", "a")
    assert r.rule_id == "m13_did_advised", (r.rule_id, txt(r))
    r2 = say(engine, "你谈了吗", "b", **CALM)
    assert r2.rule_id == "m13_did_plain", r2.rule_id


def test_every_arc_has_a_took_branch_per_stage():
    from nightshift.config import load_pack
    for arc in load_pack().life["arcs"]:
        took = arc.get("took")
        assert took and len(took) == len(arc["stages"]), arc["id"]
        assert took[0] is None
        assert all(t and "你" in t for t in took[1:]), arc["id"]        # she reports back what *they* suggested


# ---------------------------------------------------------------- the 二选一 game
def test_game_flow_start_answer_end(engine):
    r = say(engine, "我们来玩个游戏吧", **CALM)
    assert r.rule_id == "m13_game_start", (r.rule_id, txt(r))
    assert "？" in txt(r)
    seen = []
    for _ in range(engine.games.max_rounds):
        r = engine.respond("s", "第一个吧")
        seen.append(r.rule_id)
        assert "我选" in txt(r) or "吧" in txt(r), txt(r)
    assert seen[:-1] == ["m13_game_next"] * (engine.games.max_rounds - 1), seen
    assert seen[-1] == "m13_game_end", seen
    assert engine.respond("s", "第一个吧").rule_id != "m13_game_next"       # the game is over


def test_game_never_repeats_a_question_in_one_session(engine):
    r = say(engine, "来玩个游戏", **CALM)
    qs = [m.group(1) for m in [re.search(r"[：:]([^：:]+？)", txt(r))] if m]
    for _ in range(engine.games.max_rounds - 1):
        r = engine.respond("s", "第二个")
        m = re.search(r"[：:]([^：:]+？)", txt(r))
        if m:
            qs.append(m.group(1))
    assert len(qs) >= 3 and len(qs) == len(set(qs)), qs


def test_game_stop_and_real_question_not_eaten(engine):
    say(engine, "来玩个游戏吧", **CALM)
    r = engine.respond("s", "不玩了")
    assert r.rule_id == "m13_game_stop", r.rule_id
    say(engine, "来玩个游戏吧", "t", **CALM)
    r = engine.respond("t", "你现在几点了")                 # a real question: she answers it, the game does not eat it
    assert r.rule_id != "m13_game_next"


def test_game_questions_have_no_comma(engine):
    for it in engine.games.items:
        assert "，" not in it["q"], it                        # the planner would split a question into two bubbles


def test_asking_about_her_gaming_is_not_a_game_invite(engine):
    r = say(engine, "你玩游戏吗", **CALM)
    assert r.rule_id != "m13_game_start"


# ---------------------------------------------------------------- guessing: the answer after "答案是什么"
def test_guess_reveal_is_not_ignored(engine):
    say(engine, "你猜我今天吃了什么", **CALM)
    r = engine.respond("s", "猜错了")
    assert r.rule_id == "m12_guess_wrong"
    r = engine.respond("s", "是火锅")
    assert r.rule_id == "m13_guess_reveal", (r.rule_id, txt(r))
    assert r.append_id is None                               # no random storyline news right after


# ---------------------------------------------------------------- quality gates
def test_new_rules_have_no_ai_voice(pack):
    for r in pack.rules:
        if r.source != "m13.yaml":
            continue
        for line in r.say:
            assert not any(b in line for b in BANNED), (r.id, line)


# ---------------------------------------------------------------- M13.1 reply-to quotes
def test_burst_answer_quotes_the_question_line(engine):
    say(engine, "你好", "b", **CALM)
    r = engine.respond_burst("b", ["在吗", "我跟你说个事", "你今天赚了多少钱呀"])
    assert r.messages[0].quote == "你今天赚了多少钱呀", [m.to_dict() for m in r.messages]
    assert all(not m.quote for m in r.messages[1:])           # only the first answer bubble carries it


def test_burst_without_question_has_no_quote(engine):
    say(engine, "你好", "b", **CALM)
    r = engine.respond_burst("b", ["在吗", "我今天好累", "真的不想干活"])
    assert all(not m.quote for m in r.messages)


def test_plain_reply_has_no_quote(engine):
    r = say(engine, "你今天赚了多少钱呀", **CALM)
    assert all(not m.quote for m in r.messages)


def test_quote_after_she_stepped_away_and_is_in_to_dict(pack):
    e = ChatEngine(pack, db_path=":memory:", seed=3)
    e.respond("i", "你好")
    q = "你今天一共赚了多少钱呀你说说看"
    for _ in range(60):
        force(e, "i", **{"life.ev_any": -99, "life.ev_last": {}, "self.patience": 0.9})
        r = e.respond("i", q)
        if r.interrupt_id and any(m.kind == "away_return" for m in r.messages):
            quoted = [m for m in r.messages if m.quote]
            assert len(quoted) == 1
            i_back = max(i for i, m in enumerate(r.messages) if m.kind == "away_return")
            assert r.messages.index(quoted[0]) > i_back         # the quote sits on the answer, not on the "等下"
            assert quoted[0].quote.startswith("你今天一共赚了多少钱")
            assert r.to_dict()["messages"][r.messages.index(quoted[0])]["quote"] == quoted[0].quote
            return
    pytest.fail("no interruption in 60 tries")


def test_cli_renders_quote(pack):
    import io
    from nightshift.cli import render
    from nightshift.interfaces import Message, Reply
    out = io.StringIO()
    render(Reply([Message("还行吧", quote="你今天赚了多少")]), fast=True, out=out)
    assert "回复你：「你今天赚了多少」" in out.getvalue() and "hyato: 还行吧" in out.getvalue()


# ---------------------------------------------------------------- round 18: anecdotes and short sentences
def test_anecdote_tell_then_continue_then_done(engine):
    r = say(engine, "你有没有遇到过特别奇葩的客户", **CALM)
    assert r.rule_id == "m13_anec_tell", (r.rule_id, txt(r))
    st = engine._load("s")
    told = engine.anec.data["customer"][st["anec"]["i"]]
    assert re.sub(r"[，。,.\s]", "", told["tell"])[:6] in re.sub(r"[，。,.\s]", "", txt(r))
    r = engine.respond("s", "后来呢")
    flat = lambda t: re.sub(r"[，。,.\s]", "", t)
    assert r.rule_id == "m13_anec_more" and flat(told["then"])[:6] in flat(txt(r)), (r.rule_id, txt(r))
    r = engine.respond("s", "那你当时怎么办的")                 # asked again: no invented third part
    assert r.rule_id == "m13_anec_done", (r.rule_id, txt(r))


def test_anecdote_really_and_laugh(engine):
    say(engine, "你有没有遇到过奇葩客户", **CALM)
    r = engine.respond("s", "真的假的")
    assert r.rule_id == "m16_anec_real", (r.rule_id, txt(r))           # M16: a reaction, the second beat is still unused
    r = engine.respond("s", "后来呢")
    assert r.rule_id == "m13_anec_more", (r.rule_id, txt(r))
    say(engine, "你有没有遇到过奇葩客户", "t", **CALM)
    r = engine.respond("t", "哈哈哈哈哈")
    assert r.rule_id == "m13_anec_laugh", (r.rule_id, txt(r))


def test_anecdote_not_repeated_until_pool_is_exhausted(engine):
    seen, again = [], 0
    for i in range(len(engine.anec.data["stood_up"]) + 1):
        r = say(engine, "你有没有被人放过鸽子", **CALM)
        seen.append(engine._load("s")["anec"]["i"])
        again += r.rule_id == "m13_anec_again"
    n = len(engine.anec.data["stood_up"])
    assert len(set(seen[:n])) == n, seen                        # all different first
    assert again == 1 and seen[-1] in seen[:-1]                  # then, honestly, "这个我好像讲过"


def test_followup_without_a_story_is_not_invented(engine):
    r = say(engine, "后来呢", **CALM)
    assert r.rule_id not in ("m13_anec_more", "m13_anec_done")
    assert "anec" not in engine._load("s") or not engine._load("s").get("anec")


def test_every_anecdote_is_two_clean_beats(pack):
    for kind, items in pack.persona["anecdotes"].items():
        assert items, kind
        for it in items:
            assert it["tell"] and it["then"], (kind, it)
            assert not any(b in it["tell"] + it["then"] for b in BANNED)


@pytest.mark.parametrize("text,rule", [
    ("你睡了吗", "m13_asleep_day"),
    ("我想问你个问题", "m13_ask_perm"),
    ("不是认真的啦 开玩笑", "m13_joking"),
    ("我随便问问", "m13_just_asking"),
    ("我话好多", "m13_talkative_me"),
    ("我有点羡慕你", "m13_envy_her"),
    ("你们这种打零工的是不是特别自由", "m13_gig_free"),
    ("你喜欢吃辣吗", "m13_spicy"),
    ("你呢 明天要早起吗", "m13_wake_early"),
    ("你那边冷吗", "m13_weather_you_cold"),
    ("你那边热吗", "m13_weather_you_hot"),
])
def test_round18_routing(engine, text, rule):
    r = say(engine, text, **CALM, **{"time.is_night": False})
    assert r.rule_id == rule, (text, r.rule_id, txt(r))


def test_asleep_question_at_night(engine):
    r = say(engine, "你睡了吗", **CALM, **{"time.is_night": True, "time.minutes": 1400.0})
    assert r.rule_id == "m13_asleep_night", (r.rule_id, txt(r))


def test_happy_today_follows_mood_and_why(engine):
    for mood, tag in ((0.5, "pos"), (0.0, "neu"), (-0.6, "neg")):
        sid = f"h{tag}"
        r = say(engine, "你今天开心吗", sid, **{**CALM, "self.mood": mood})
        assert r.rule_id == f"m13_happy_{tag}", (mood, r.rule_id)
        force(engine, sid, **{"self.mood": mood})
        r = engine.respond(sid, "为什么")
        assert r.rule_id == f"m13_mood_why_{tag}", (mood, r.rule_id, txt(r))


def test_laughing_user_is_not_treated_as_sad(engine):
    say(engine, "我今天被辞退了真的好难受", **CALM)
    r = engine.respond("s", "哈哈 是吗")
    assert r.rule_id != "listen_sad", r.rule_id


def test_tired_is_not_heavy_distress(engine):
    r = say(engine, "我刚下班 累死了", **CALM)
    assert r.rule_id != "complain_strong", r.rule_id


# ---------------------------------------------------------------- multi-day continuity (round 19)
def _advised_then_next_day(pack, seed):
    e = ChatEngine(pack, db_path=":memory:", seed=seed)
    e.life.events = []
    e.respond("m", "你好")
    force(e, "m", **CALM, **_arc_state("rent_gap"))
    r = e.respond("m", "我觉得你该跟房东谈谈房租的事")
    assert r.rule_id == "m13_advise_took"
    return e


def test_advice_is_not_turned_around_into_a_callback_question(pack):
    e = _advised_then_next_day(pack, 2)
    for _ in range(3):
        e.respond("m", "嗯")
    e.skip_time("m", 30)
    r = e.opening("m")
    assert "房东那事，有进展吗" not in txt(r) and "后来怎么样了" not in txt(r), txt(r)


def test_she_reports_back_next_day_and_stays_consistent(pack):
    reported = 0
    for seed in range(1, 21):
        e = _advised_then_next_day(pack, seed)
        e.skip_time("m", 30)
        r = e.opening("m")
        if "照你说" in txt(r) and "房东" in txt(r):
            reported += 1
            assert not e.state("m").get("life.advice_pending")          # told once, not again
            r2 = e.respond("m", "你房租后来怎么样了")
            assert "没跟你提过" not in txt(r2), txt(r2)                  # never contradicts what she just reported
            if e.state("m").get("life.advice_told"):                     # the "overnight report" path
                assert r2.rule_id == "m13_arc_q_advised", (r2.rule_id, txt(r2))
                assert "照你说" in txt(r2) or "宽限" in txt(r2), txt(r2)
    assert reported >= 10, reported                                      # ~80% of the days she reports back


def test_greeting_after_she_welcomed_you_back_is_not_a_repeat(pack):
    e = ChatEngine(pack, db_path=":memory:", seed=4)
    e.life.events = []
    e.respond("g", "你好")
    for _ in range(3):
        e.respond("g", "嗯")
    e.skip_time("g", 30)
    e.opening("g")
    r = e.respond("g", "你好呀")
    assert r.rule_id == "m13_greet_reopen", (r.rule_id, txt(r))
    assert "打过招呼" not in txt(r)
    r = e.respond("g", "你好呀")                       # a real repeat is still a repeat
    assert r.rule_id != "m13_greet_reopen"


def test_new_day_clears_the_same_question_window(pack):
    e = ChatEngine(pack, db_path=":memory:", seed=6)
    e.life.events = []
    e.respond("t", "你好")
    force(e, "t", **CALM)
    e.respond("t", "你今天赚了多少钱")
    e.skip_time("t", 30)
    e.opening("t")
    r = e.respond("t", "你今天赚了多少钱")
    assert not txt(r).startswith(("刚说过", "不是说了嘛")), txt(r)


@pytest.mark.parametrize("text,topic", [("你前天呢", "past_2day"), ("你昨天呢", "past_yday")])
def test_short_past_day_questions(engine, text, topic):
    r = say(engine, text, **CALM)
    assert topic in r.analysis.topics, r.analysis.topics
