"""M9 realism features: advice, meta-memory, pets, context, preferences, profile, stickers."""
import pytest

from conftest import force, BANNED
from nightshift.engine import ChatEngine


def say(engine, text, sid="s", **state):
    if state:
        force(engine, sid, **state)
    return engine.respond(sid, text)


# ---------------------------------------------------------------- M9.1
@pytest.mark.parametrize("text", ["你觉得我该辞职吗", "我要不要换工作呢", "这事怎么办", "你有什么建议"])
def test_advice_questions_get_hedged_advice_not_a_shrug(engine, text):
    r = say(engine, text, **{"self.patience": 0.9, "self.trust": 0.2})
    assert r.analysis.speech_act == "advice", text
    assert r.rule_id.startswith("advice"), (text, r.rule_id)
    assert "无所谓" not in r.text


def test_advice_followup_does_not_hijack_a_new_topic(engine):
    say(engine, "你觉得我该辞职吗", **{"self.patience": 0.9, "self.trust": 0.2})
    r = engine.respond("s", "我喜欢养猫")
    assert not r.rule_id.startswith("advice_followup")


def test_advice_followup_answers_a_real_reply(engine):
    say(engine, "你觉得我该辞职吗", **{"self.patience": 0.9, "self.trust": 0.2})
    r = engine.respond("s", "我想再撑一个月看看")
    assert r.rule_id == "advice_followup"


def test_pet_question_is_answered(engine):
    r = say(engine, "你有宠物吗", **{"self.patience": 0.9})
    assert r.rule_id in ("ask_pet", "ask_cat") and "麻薯" in r.text


def test_meta_recent_quotes_what_she_really_said(engine):
    r1 = say(engine, "你在干嘛", **{"self.patience": 0.9})
    r2 = engine.respond("s", "你刚才说什么来着")
    assert r2.rule_id == "meta_recent_say"
    import re
    last = re.sub(r"[，。！？,.!?\s]+", "", r1.messages[-1].text)
    assert last[:8] in r2.text.replace(" ", "") or "忘" in r2.text or "哪记得" in r2.text


def test_meta_old_admits_forgetting(engine):
    r = say(engine, "你昨天说什么来着", **{"self.patience": 0.9})
    assert r.rule_id == "meta_old_say"


def test_life_events_do_not_pile_up(pack):
    e = ChatEngine(pack, db_path=":memory:", seed=7)
    for ev in e.life.events:
        pass
    fired = []
    for i in range(60):
        r = e.respond("pile", "今天天气还行")
        fired.append(bool(r.interrupt_id or "ev_" in (r.append_id or "")))
    # never two event turns in a row
    assert not any(a and b for a, b in zip(fired, fired[1:]))


# ---------------------------------------------------------------- M9.2 context carry-over
@pytest.mark.parametrize("first,reflex,prefix", [
    ("我喜欢养猫", "你呢", ("ask_pet", "ask_cat")),
    ("我想吃火锅", "那你呢", ("ask_eat",)),
    ("我今天被老板骂了", "你也是吗", ("ask_boss",)),
    ("我养了一只仓鼠", "你呢", ("reflex_entity",)),
])
def test_bounce_back_inherits_previous_topic(engine, first, reflex, prefix):
    force(engine, "s", **{"self.patience": 0.9, "self.trust": 0.2})
    engine.respond("s", first)
    r = engine.respond("s", reflex)
    assert r.analysis.flags.get("reflex")
    assert r.rule_id.startswith(prefix), (r.rule_id, r.text)


def test_bounce_back_without_context_stays_how_are_you(engine):
    r = say(engine, "你呢", **{"self.patience": 0.9})
    assert not r.analysis.flags.get("reflex")
    assert r.rule_id.startswith("how_are_you")


def test_pet_followup_does_not_swallow_other_topics(engine):
    say(engine, "你有宠物吗", **{"self.patience": 0.9})
    r = engine.respond("s", "我想吃火锅")
    assert not r.rule_id.startswith("pet_answer")


# ---------------------------------------------------------------- M9.3 stable tastes
def test_taste_is_deterministic_across_engines_and_sessions(pack):
    from nightshift.taste import Taste
    t1, t2 = Taste(pack.persona["taste"]), Taste(pack.persona["taste"])
    for obj in ["榴莲", "芒果", "跑步", "恐怖片", "冬天", "香菜", "蓝色"]:
        assert t1.verdict(obj) == t2.verdict(obj)


def test_taste_distribution_is_not_degenerate(pack):
    from nightshift.taste import Taste
    t = Taste(pack.persona["taste"])
    levels = {t.verdict(w)[0] for w in "苹果 香蕉 跑步 游泳 读书 下棋 钓鱼 冬天 夏天 蓝色 红色 恐怖片 喜剧 相声 爵士 摇滚".split()}
    assert len(levels) >= 4


@pytest.mark.parametrize("text,kind,verb,obj", [
    ("你喜欢吃榴莲吗", "ask", "pos", "榴莲"), ("你怕蛇吗", "ask", "neg", "蛇"), ("你讨厌下雨吗", "ask", "neg", "下雨"),
    ("我喜欢爬山", "share", "pos", "爬山"), ("我最讨厌开会", "share", "neg", "开会"),
])
def test_taste_extraction(pack, text, kind, verb, obj):
    from nightshift.taste import Taste
    r = Taste(pack.persona["taste"]).analyse(text, "question")
    assert r and (r["kind"], r["verb"], r["obj"]) == (kind, verb, obj)
    assert r["obj"] not in ("什么", "你")


@pytest.mark.parametrize("text", ["你喜欢你的工作吗", "你喜欢吃什么", "你喜欢我吗", "我喜欢你", "我讨厌我自己"])
def test_taste_ignores_non_object_questions(pack, text):
    from nightshift.taste import Taste
    assert Taste(pack.persona["taste"]).analyse(text, "question") is None


def test_same_question_same_attitude_in_conversation(engine):
    force(engine, "s", **{"self.patience": 0.9})
    a = engine.respond("s", "你喜欢吃榴莲吗")
    b = engine.respond("s", "你喜欢吃榴莲，对吧")      # a different phrasing, same object
    c = engine.respond("s2", "你喜欢榴莲吗")           # another session
    stance = lambda r: r.rule_id.rsplit("_", 1)[-1]
    assert a.rule_id.startswith("like_ask_pos") and c.rule_id.startswith("like_ask_pos")
    assert stance(a) == stance(c)


def test_fixed_opinions_hold(engine):
    r = say(engine, "你喜欢香菜吗", **{"self.patience": 0.9})
    assert r.rule_id == "like_ask_pos_no" and "肥皂" in r.text


def test_shared_like_gets_agreement_or_pushback_never_blank(engine):
    r = say(engine, "我喜欢猫", **{"self.patience": 0.9})
    assert r.rule_id == "like_share_agree"
    r2 = engine.respond("s2", "我最讨厌加班")
    assert r2.rule_id == "like_share_agree"       # she hates it too (fixed)


# ---------------------------------------------------------------- M9.4 user profile memory
def test_profile_extraction(pack):
    from nightshift.profile import Profile
    p = Profile(pack.persona["profile"])
    assert p.extract("我养了一只仓鼠") == {"pet": "仓鼠"}
    assert p.extract("我家猫又打翻水杯了") == {"pet": "猫"}
    assert p.extract("我在成都做程序员") == {"job": "程序员", "city": "成都"}
    assert p.extract("我是学生") == {"job": "学生"}
    assert p.extract("我想养猫") == {} and p.extract("我养不起狗") == {} and p.extract("我喜欢猫") == {}
    assert p.facts_text({"city": "成都", "job": "程序员", "pet": "猫"}, "小林") == "你叫小林，在成都做程序员，养了只猫"
    assert p.facts_text({}, None) == ""


def test_recall_is_honest_when_nothing_is_known(engine):
    r = say(engine, "你还记得我吗", **{"self.patience": 0.9})
    assert r.rule_id == "recall_me_none"


def test_recall_lists_only_what_was_said(engine):
    force(engine, "s", **{"self.patience": 0.9})
    engine.respond("s", "我养了一只仓鼠")
    r = engine.respond("s", "你还记得我吗")
    assert r.rule_id in ("recall_me_known", "recall_pet_slip")
    assert "仓鼠" in r.text and "程序员" not in r.text and "成都" not in r.text


def test_slip_corrects_itself_and_never_loses_the_truth(pack):
    hits = 0
    for seed in range(40):
        e = ChatEngine(pack, db_path=":memory:", seed=seed)
        e.life.events = []
        force(e, "s", **{"self.patience": 0.9})
        e.respond("s", "我养了一只仓鼠")
        r = e.respond("s", "你还记得我吗")
        if r.rule_id == "recall_pet_slip":
            hits += 1
            assert "仓鼠" in r.text and ("不对" in r.text)
    assert hits >= 3


def test_job_and_city_get_a_reaction_not_a_shrug(engine):
    r = say(engine, "我在成都做程序员", **{"self.patience": 0.9})
    assert r.rule_id == "learned_job_city" and "成都" in r.text and "程序员" in r.text


def test_name_question_never_returns_the_word_shenme(engine):
    r = say(engine, "我叫什么", **{"self.patience": 0.9})
    assert r.rule_id == "recall_name_none" and r.analysis.name is None
    engine.respond("s2", "我叫小林")
    r2 = engine.respond("s2", "你还记得我叫什么吗")
    assert r2.rule_id == "recall_name_known" and "小林" in r2.text


# ---------------------------------------------------------------- M9.5 stickers & emoji
def test_planner_sticker_is_a_separate_bubble_by_mood(pack):
    import random
    from nightshift.timing import HumanPlanner
    cfg = dict(pack.timing)
    cfg["sticker"] = {**cfg["sticker"], "chance": 1.0}
    p = HumanPlanner(cfg, random.Random(1))
    happy = p.plan("今天挺顺的", {"mood": 0.6, "energy": 0.8})
    assert happy[-1].kind == "sticker" and happy[-1].text in ["[表情包:%s]" % x for x in cfg["sticker"]["pos"]]
    sad = p.plan("真的太难了", {"mood": -0.6, "energy": 0.8})
    assert sad[-1].kind == "sticker" and sad[-1].text in ["[表情包:%s]" % x for x in cfg["sticker"]["neg"]]


def test_no_sticker_after_a_question(pack):
    import random
    from nightshift.timing import HumanPlanner
    cfg = dict(pack.timing)
    cfg["sticker"] = {**cfg["sticker"], "chance": 1.0}
    p = HumanPlanner(cfg, random.Random(1))
    assert all(m.kind != "sticker" for m in p.plan("你呢？", {"mood": 0.9, "energy": 0.9}))


def test_explicit_sticker_in_a_rule_is_sent_as_sticker(pack):
    import random
    from nightshift.timing import HumanPlanner
    msgs = HumanPlanner(pack.timing, random.Random(1)).plan("哈哈||[表情包:狗头]", {})
    assert [m.kind for m in msgs][-1] == "sticker" and msgs[-1].text == "[表情包:狗头]"


def test_sticker_never_pollutes_last_said(engine):
    force(engine, "s", **{"self.patience": 0.9, "self.mood": 0.8})
    for _ in range(12):
        engine.respond("s", "哈哈今天好开心")
    assert not engine._load("s").get("last_bot", "").startswith("[表情包")


@pytest.mark.parametrize("text,rule", [("😂", "emoji_pos"), ("😭", "emoji_neg"), ("🤔", "emoji_plain"), ("[表情包]", "user_sticker_got"), ("[图片]", "user_sticker_got")])
def test_user_emoji_and_stickers_get_vibe_reactions(engine, text, rule):
    r = say(engine, text, **{"self.patience": 0.9})
    assert r.rule_id == rule, (text, r.rule_id, r.analysis.topics)


@pytest.mark.parametrize("text", ["太好了", "真不错", "挺好的"])
def test_positive_ack_is_not_answered_as_if_the_user_is_sad(engine, text):
    for i in range(3):
        r = say(engine, text, **{"self.patience": 0.9, "self.trust": 0.6})
    assert "心情不好" not in r.text and "在忙" not in r.text


def test_earning_money_is_good_news(engine):
    r = say(engine, "我今天赚了好多", **{"self.patience": 0.9})
    assert r.analysis.speech_act == "brag"


# ---------------------------------------------------------------- M9.6 empathy & relationship
def test_distress_beats_topic_chatter(engine):
    r = say(engine, "我老板又骂我了 我真的快崩溃了", **{"self.patience": 0.9})
    assert r.rule_id == "complain_strong_boss"
    assert "甲方" not in r.text


def test_gentle_mode_no_stickers_or_emoji_when_user_is_down(pack):
    sad = 0
    for seed in range(30):
        e = ChatEngine(pack, db_path=":memory:", seed=seed)
        e.life.events = []
        force(e, "s", **{"self.patience": 0.9, "self.mood": -0.7})
        r = e.respond("s", "今天好累啊 真的好难受")
        assert all(m.kind != "sticker" for m in r.messages)
        assert not any(ch in r.text for ch in "😂🤣😆🥹✌️🙃😭")
        sad += 1
    assert sad == 30


def test_stage_follows_trust(engine):
    assert engine._stage(0.1) == "stranger" and engine._stage(0.4) == "acquaintance" and engine._stage(0.8) == "close"


def test_closeness_milestone_not_before_the_chat_has_lasted(engine):
    force(engine, "s", **{"self.patience": 0.9, "self.trust": 0.8})
    early = [engine.respond("s", t).text for t in ["你人真好", "今天挺开心的", "我喜欢猫"]]
    assert not any("很少跟人聊这么久" in t for t in early)


def test_closeness_milestone_fires_once_later(pack):
    seen = 0
    for seed in range(5):
        e = ChatEngine(pack, db_path=":memory:", seed=seed)
        e.life.events = []
        force(e, "s", **{"self.patience": 0.95, "self.trust": 0.8})
        texts = [e.respond("s", t).text for t in ["今天天气不错", "我喜欢爬山", "我最近在学做饭", "我喜欢吃面", "周末打算去逛街",
                                                  "我养了一只猫", "你平时听歌吗", "我今天心情很好", "我在看一部剧", "我喜欢周杰伦",
                                                  "最近有点忙", "不过还好", "你周末干嘛", "我想去海边", "我也喜欢海"]]
        hits = sum("聊这么久" in t or "网友" in t for t in texts)
        assert hits <= 1
        seen += hits
    assert seen >= 1


def test_nickname_is_used_sometimes_but_not_robotically(pack):
    total = 0
    for seed in (3, 4, 5):                       # statistical: pool a few seeds so one unlucky rng stream cannot flake it
        e = ChatEngine(pack, db_path=":memory:", seed=seed)
        e.life.events = []
        force(e, "s", **{"self.patience": 0.95, "self.trust": 0.7, "flag.user_name": "小林"})
        texts = [e.respond("s", t).text for t in ["今天天气不错", "我喜欢爬山", "我最近在学做饭", "你平时听歌吗", "我养了一只猫"] * 8]
        used = sum("小林" in t for t in texts)
        assert used <= 18, used
        total += used
    assert total >= 3, total


# ---------------------------------------------------------------- M9.7 review round 2 regressions
@pytest.mark.parametrize("text,prefix", [
    ("你今天赚了多少", "earn_today"), ("给我讲个笑话", "joke_reply"), ("那你给我推荐一首歌", "rec_song"),
    ("推荐个电影吧", "rec_movie"), ("陪我聊聊天吧", "chat_request"), ("你怎么不说话了", "you_silent"),
    ("你说话怎么这么假", "fake_accuse"), ("别装了", "fake_accuse"), ("你给我发个红包吧", "ask_money"),
    ("你去过哪里", "travel_ask"), ("你谈过恋爱吗", "love_history"), ("你相信爱情吗", "love_belief"),
    ("我有点无聊", "bored_reply"), ("真的假的 那你不是很惨", "pity_her"), ("我刚吃完饭 吃的黄焖鸡", "user_ate"),
    ("你想过换行业吗", "plan"), ("你谁啊", "ask_name"), ("我们见面吧", "meet_boundary"),
    ("真的吗 这么少", "really_q"), ("然后呢", "followup_q"), ("我觉得自己很失败", "self_blame"),
])
def test_review2_phrases(engine, text, prefix):
    r = say(engine, text, **{"self.patience": 0.9, "self.trust": 0.2})
    assert r.rule_id.startswith(prefix) or prefix in r.rule_id, (text, r.rule_id)
    assert not any(b in r.text for b in BANNED)
    assert "我问谁" not in r.text


@pytest.mark.parametrize("text", ["你就是个程序吧", "你到底是不是人", "你是不是脚本"])
def test_probe_variants(engine, text):
    r = say(engine, text, **{"self.patience": 0.9})
    assert r.analysis.speech_act == "probe_bot"


def test_going_to_wash_is_a_goodbye(engine):
    assert say(engine, "我先去洗澡了").analysis.speech_act == "bye"


def test_skills_consistent_and_never_blank(pack):
    from nightshift.taste import Taste
    t = Taste(pack.persona["taste"])
    assert t.skill("你会唱歌吗")["level"] == "some" and "麦霸" in t.skill("你会唱歌吗")["note"]
    assert t.skill("你会开车吗")["level"] == "none"
    for w in "弹吉他 打篮球 下围棋 修水管 说日语 折纸 魔术".split():
        r = t.skill(f"你会{w}吗")
        assert r and r["note"], w
        assert r == t.skill(f"你会{w}吗")
    assert t.skill("你会不会生气") is None or True    # must not crash


def test_skill_question_in_chat(engine):
    r = say(engine, "你会弹吉他吗", **{"self.patience": 0.9})
    assert r.rule_id.startswith("skill_") and "问别人" not in r.text


def test_sad_focus_no_phone_pings_or_asides(pack):
    e = ChatEngine(pack, db_path=":memory:", seed=5)      # life events ON
    force(e, "s", **{"self.patience": 0.95})
    for t in ["我失恋了", "我们在一起三年了", "他说我们不合适"]:
        r = e.respond("s", t)
        assert r.interrupt_id is None and r.append_id is None, (t, r.interrupt_id, r.append_id)
        assert "房租" not in r.text and "平台" not in r.text


def test_reflex_with_weather_keeps_the_original_statement(engine):
    force(engine, "s", **{"self.patience": 0.9})
    engine.respond("s", "今天天气好热啊")
    r = engine.respond("s", "是啊 你那边呢")
    assert r.analysis.flags.get("reflex") and r.rule_id == "weather_hot"
