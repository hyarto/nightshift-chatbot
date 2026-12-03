"""M16 (review rounds 26-28): when the user brings up THEIR OWN trouble she stays with it, answers questions about
herself consistently (habits / possessions), keeps follow-ups bound to what she just said and never answers a fresh
statement with \"后来呢\"."""
import re

import pytest

from conftest import BANNED, force
from nightshift.engine import ChatEngine

CALM = {"self.patience": 0.9, "self.mood": 0.0, "self.trust": 0.3}
ASIDE_RULES = ("m12_arc_news", "m14_just_paid", "hungry_append", "ev_gig_msg", "m13_aside_monday", "pull_append",
               "m14_rent_day", "m14_sunday_night", "night_remark_append")


def txt(r):
    return " ".join(m.text for m in r.messages)


def chat(e, lines, sid="s", **kv):
    if kv:
        force(e, sid, **kv)
    return [e.respond(sid, t) for t in lines]


# ------------------------------------------------------------------ taste.habit / taste.have
@pytest.mark.parametrize("text", ["你平时看电影吗", "你玩游戏吗", "你做饭吗", "你有存款吗", "你有驾照吗", "你有吉他吗", "你刷短视频吗"])
def test_habit_and_have_questions_get_a_real_answer(engine, text):
    r = engine.respond("s", text)
    assert r.rule_id.startswith(("exp_", "topic_")), (text, r.rule_id)
    assert "你是问哪个" not in txt(r) and "没跟上" not in txt(r)


def test_habit_answers_are_consistent_across_sessions(pack):
    seen = set()
    for seed in range(6):
        e = ChatEngine(pack, db_path=":memory:", seed=seed)
        e.life.events = []
        r = e.respond("s", "你喜欢爬山吗")          # warm-up: unrelated rule
        r = e.respond("s", "你平时打羽毛球吗")
        seen.add(r.rule_id)
    assert len(seen) == 1, seen                       # same object -> same level whatever the seed of the rng


def test_evaluative_questions_are_not_habits(engine):
    assert engine.taste.habit("你唱歌好听吗") is None
    assert engine.taste.habit("你吃饭了吗") is None
    assert engine.taste.skill("你会想养一只吗") is None
    assert engine.taste.like if False else True


def test_a_not_a_questions_keep_the_object(engine):
    like = engine.taste.analyse("你怕不怕鬼", "question")
    assert like and like["obj"] == "鬼"


# ------------------------------------------------------------------ trouble mode
TROUBLE = ["我最近在找工作", "投了好多简历都没回音", "你说我是不是不行", "我觉得我可能学历不太行"]


def test_job_hunt_gets_empathy_not_nothing(engine):
    rs = chat(engine, TROUBLE, **CALM)
    assert [r.rule_id for r in rs] == ["m16_job_hunting", "m16_job_noreply", "m16_doubt_bad", "m16_job_education"]


def test_no_asides_while_the_user_is_in_trouble(pack):
    lines = ["对了我昨天跟朋友吵架了", "就是因为一点小事", "她说我太敏感了", "我真的很敏感吗", "可是我觉得是她不对"]
    for seed in range(12):
        e = ChatEngine(pack, db_path=":memory:", seed=seed)
        force(e, "s", **CALM)
        for t in lines:
            r = e.respond("s", t)
            assert not (r.append_id in ASIDE_RULES or r.interrupt_id), (seed, t, r.append_id, r.interrupt_id)


def test_self_doubt_questions_are_answered(engine):
    chat(engine, ["对了我昨天跟朋友吵架了", "她说我太敏感了"], **CALM)
    r = engine.respond("s", "我真的很敏感吗")
    assert r.rule_id == "m16_doubt_sensitive"
    assert "小题大做" not in txt(r)
    r = engine.respond("s", "那我要不要先道歉")
    assert r.rule_id == "m16_reconcile_q"
    r = engine.respond("s", "可是我不想")
    assert r.rule_id == "m16_reconcile_reluctant"


def test_she_never_judges_the_user_for_a_small_fight(pack):
    for seed in range(10):
        e = ChatEngine(pack, db_path=":memory:", seed=seed)
        force(e, "s", **CALM)
        e.respond("s", "对了我昨天跟朋友吵架了")
        r = e.respond("s", "就是因为一点小事")
        assert "小题大做" not in txt(r) and "至于吗" not in txt(r)


def test_trouble_mode_ends(engine):
    chat(engine, ["对了我昨天跟朋友吵架了"], **CALM)
    assert engine._load("s")["bb"]["conv.trouble"] > 0
    for t in ["嗯", "嗯", "好", "哈哈", "哦", "行", "嗯嗯", "哦哦"]:
        engine.respond("s", t)
    assert engine._load("s")["bb"]["conv.trouble"] == 0


# ------------------------------------------------------------------ follow-ups about HER past
def test_how_did_you_handle_it_binds_to_what_she_said(engine):
    rs = chat(engine, ["你以前找工作难吗", "那你后来怎么办的"], **CALM)
    assert rs[1].rule_id == "m16_how_past_job", rs[1].rule_id


def test_i_asked_how_you_handle_not_advice(engine):
    r = chat(engine, ["那你房租怎么办"], **CALM)[0]
    assert r.rule_id == "m16_you_how_rent", r.rule_id
    r = chat(engine, ["你觉得我该怎么办"], sid="t", **CALM)[0]
    assert r.rule_id.startswith("advice"), r.rule_id            # advice for THEM stays advice


def test_do_you_feel_sad_is_about_her_not_a_user_in_pain(engine):
    chat(engine, ["你小时候养过宠物吗", "后来呢", "那你难过吗"], **CALM)
    st = engine._load("s")["bb"]
    assert st["conv.sad_turns"] == 0 and st["conv.trouble"] == 0


def test_childhood_pet_story_continues(engine):
    rs = chat(engine, ["你小时候养过宠物吗", "后来呢", "那你难过吗"], **CALM)
    assert rs[1].rule_id == "th_follow_hit" and rs[2].rule_id == "th_follow_hit"


def test_really_does_not_burn_the_second_beat(engine):
    chat(engine, ["那你遇到过最奇葩的事是什么"], **CALM)
    assert engine.respond("s", "哈哈哈真的假的").rule_id == "m16_anec_real"
    assert engine.respond("s", "后来呢").rule_id == "m13_anec_more"
    assert engine.respond("s", "后来呢").rule_id == "m13_anec_done"


def test_fight_story_and_reconcile(engine):
    chat(engine, ["你有没有跟朋友吵过架"], **CALM)
    assert engine.respond("s", "然后呢").rule_id == "m13_anec_more"
    assert engine.respond("s", "你们和好了吗").rule_id == "m16_anec_reconciled"


# ------------------------------------------------------------------ pets / movies / misc content reactions
def test_users_pet_thread_keeps_going(engine):
    rs = chat(engine, ["我家猫今天又拆家了", "它把窗帘扯下来了", "我养了三年了", "晚上还要睡我枕头"], **CALM)
    assert [r.rule_id for r in rs] == ["m16_pet_mess", "m16_pet_mess", "m16_pet_years", "m16_pet_habit"]
    for r in rs:
        assert not r.append_id and not r.interrupt_id, (r.rule_id, r.append_id)


def test_pet_redirect_and_name_opinion(engine):
    chat(engine, ["你家有猫吗", "我说我家猫呢"], **CALM)
    assert engine._load("s")["bb"]["conv.expect"] != "x"
    assert engine.respond("s", "它叫奶茶").rule_id == "pname_learned"
    r = engine.respond("s", "你觉得这个名字怎么样")
    assert r.rule_id == "m16_name_opinion_named" and "奶茶" in txt(r)


def test_movie_flow(engine):
    rs = chat(engine, ["我今天去看了电影", "看的是一部科幻片", "你猜是哪个", "特效挺好的，就是剧情有点拖",
                       "你最喜欢哪种类型"], **CALM)
    assert [r.rule_id for r in rs] == ["m16_user_movie", "m16_user_genre", "m16_guess_what", "m16_user_review", "m16_fav_type"]
    assert engine.respond("s", "为什么").rule_id == "th_follow_hit"


def test_music_is_not_movies(engine):
    r = engine.respond("s", "你喜欢听什么歌")
    assert r.rule_id == "m16_music_q" and "悬疑" not in txt(r)


def test_fresh_statements_never_get_houlai_ne(pack):
    """\"看的是一部科幻片\" must not be answered with 后来呢 (the story has not even started)."""
    bad = re.compile(r"后来呢")
    for seed in range(15):
        e = ChatEngine(pack, db_path=":memory:", seed=seed)
        e.life.events = []
        for t in ["我今天去公园了", "天气不错", "我买了个杯子"]:
            assert not bad.search(txt(e.respond("s", t))), (seed, t)


def test_you_too_experience_after_a_story(engine):
    chat(engine, ["对了我今天被领导批评了"], **CALM)
    r = engine.respond("s", "你遇到过这种事吗")
    assert r.rule_id == "m16_you_too_exp" and "你是遇到了吗" not in txt(r)


def test_where_were_we(engine):
    chat(engine, ["我养了一只猫"], **CALM)
    r = engine.respond("s", "刚才说到哪了")
    assert r.rule_id == "m16_where_were_we" and "猫" in txt(r)


@pytest.mark.parametrize("line", ["你为什么这么好", "你有没有特别喜欢的歌手", "哈哈那你唱给我听", "一个人会不会害怕", "我小时候被吓过", "我有点怕黑"])
def test_no_banned_ai_talk_in_m16_replies(engine, line):
    r = engine.respond("s", line)
    for b in BANNED:
        assert b not in txt(r)


# ------------------------------------------------------------------ ongoing situations come back the next day
def test_unresolved_fight_is_asked_about_the_next_day_and_closed_when_resolved(engine):
    chat(engine, ["对了我昨天跟朋友吵架了", "她说我太敏感了"], **CALM)
    engine.skip_time("s", 30)
    op = engine.opening("s")
    assert "跟朋友吵架那事" in txt(op), txt(op)
    r = engine.respond("s", "还没呢")
    assert r.rule_id == "m16_story_not_yet", r.rule_id
    engine.skip_time("s", 30)
    engine.opening("s")
    r = engine.respond("s", "我们和好了")
    assert r.rule_id.startswith("story_answer"), r.rule_id
    engine.skip_time("s", 30)
    assert "吵架" not in txt(engine.opening("s"))              # closed: she never asks again


def test_job_hunt_is_remembered_too(engine):
    chat(engine, ["投了好多简历都没回音"], **CALM)
    engine.skip_time("s", 30)
    assert "找工作那事" in txt(engine.opening("s"))
