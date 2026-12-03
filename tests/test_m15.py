"""M15: conversation THREADS (review rounds 23/24). Short follow-ups are about what she just said; while the user
is on a topic she never changes it (no asides / pulls / phone pings / callbacks) and never shrugs with
\"我就是个打零工的\" about something she obviously knows."""
import pytest

from conftest import BANNED
from nightshift.engine import ChatEngine

SHRUGS = ["我真回答不了", "我就是个打零工的", "我真不懂", "你问我我问谁"]


def txt(r):
    return " ".join(m.text for m in r.messages)


def chat(e, lines, sid="s"):
    return [e.respond(sid, t) for t in lines]


# ------------------------------------------------------------------ lexicon
@pytest.mark.parametrize("text,topic", [
    ("为什么", "fu_why"), ("为什么不养", "fu_why"), ("怎么会这样", "fu_why"),
    ("好看吗", "fu_eval"), ("你推荐吗", "fu_eval"), ("你说的那个有用吗", "fu_eval"),
    ("是讲什么的", "fu_what"), ("做什么好呢", "fu_what"),
    ("结局呢", "fu_end"), ("一单多少钱", "fu_howmuch"), ("那一天能跑多少单", "fu_howmuch"), ("一共多少集", "fu_howmuch"),
    ("这么少啊", "fu_react"), ("我没看过", "fu_try"), ("我也想试试", "fu_try"),
    ("然后呢", "followup_q"), ("今天忙吗", "busy_today"),
    ("什么都做不好", "self_blame"), ("不知道该怎么办", "lost_user"), ("你怎么调节的", "cope_q"),
    ("它很调皮", "pet_trait"), ("它把我拖鞋咬坏了", "pet_mess"), ("我当时气死了", "user_angry"),
])
def test_follow_up_topics_are_recognised(engine, text, topic):
    assert topic in engine.analyzer.analyze(text).topics, (text, engine.analyzer.analyze(text).topics)


@pytest.mark.parametrize("text", ["你为什么不回我", "那你为什么不找个正经工作", "下次一起去吧", "这事怎么办"])
def test_follow_up_topics_do_not_steal_other_questions(engine, text):
    t = engine.analyzer.analyze(text).topics
    assert not (t and t[0] in ("fu_why", "fu_try")), (text, t)


# ------------------------------------------------------------------ follow-ups are about HER last answer
def test_show_thread_stays_on_the_show(pack):
    for seed in range(12):
        e = ChatEngine(pack, db_path=":memory:", seed=seed)
        e.life.events = []
        rs = chat(e, ["你最近看了什么", "是讲什么的", "好看吗", "结局呢", "我没看过"])
        assert "雾港" in txt(rs[0])
        assert all(r.rule_id == "th_follow_hit" for r in rs[1:]), [r.rule_id for r in rs]
        assert "沉船" in txt(rs[1])
        assert not any(s in txt(r) for r in rs for s in SHRUGS)
        assert not any(r.append_id or r.interrupt_id for r in rs[1:]), [(r.append_id, r.interrupt_id) for r in rs]


def test_why_after_her_answer_is_answered_from_that_rule(engine):
    r1 = engine.respond("s", "那你为什么不找个正经工作")
    assert r1.rule_id.startswith("why_no_job")
    r2 = engine.respond("s", "为什么")
    assert r2.rule_id == "th_follow_hit"
    assert not any(s in txt(r2) for s in SHRUGS)


def test_follow_lines_rotate_and_repeat_with_a_prefix(engine):
    engine.respond("s", "你最近看了什么")
    first = engine.respond("s", "结局呢")
    assert first.rule_id == "th_follow_hit"
    lines = engine.pack.rules and next(r for r in engine.pack.rules if r.id == "shows_q_say").follow["end"]
    seen = [txt(first)]
    for _ in range(len(lines)):                       # every line gets used once before anything repeats
        seen.append(txt(engine.respond("s", "结局呢")))
    assert len({x for x in seen[:len(lines)]}) == len(lines), seen
    assert any(p in seen[-1] for p in engine.pack.persona["repeat"]["prefixes"]), seen[-1]


def test_taste_why_uses_the_stored_reason(engine):
    r1 = engine.respond("s", "你喜欢火锅吗")
    r2 = engine.respond("s", "为什么")
    assert r2.rule_id == "th_follow_hit"
    assert "太贵" in txt(r2)


def test_pet_why_not_keep_one(engine):
    engine.respond("s", "你养猫吗")
    r = engine.respond("s", "为什么不养")
    assert r.rule_id == "th_follow_hit" and ("房东" in txt(r) or "养不起" in txt(r))


def test_gig_howmuch_is_not_a_shrug(engine):
    engine.respond("s", "送外卖累不累")
    for t in ["一单多少钱", "那一天能跑多少单", "这么少啊"]:
        r = engine.respond("s", t)
        assert not any(s in txt(r) for s in SHRUGS), (t, txt(r))
        assert r.rule_id.startswith("th_"), (t, r.rule_id)


# ------------------------------------------------------------------ no context / cannot place -> ask, don't shrug or switch
def test_follow_up_with_nothing_to_follow_asks_what_they_mean(engine):
    r = engine.respond("s", "为什么")
    assert r.rule_id == "th_fu_nocontext" and "?" not in r.rule_id


def test_unplaceable_question_in_a_thread_is_clarified(engine):
    engine.respond("s", "你最近看了什么")
    r = engine.respond("s", "那个导演是谁来着你记得吗")
    assert r.rule_id == "th_ood_clarify", r.rule_id
    assert not any(s in txt(r) for s in SHRUGS)
    assert r.append_id is None and r.interrupt_id is None


def test_you_silent_is_not_a_follow_up(engine):
    engine.respond("s", "你最近看了什么")
    assert engine.respond("s", "你为什么不回我").rule_id.startswith("you_silent")


# ------------------------------------------------------------------ never change the subject while they are on one
def test_no_asides_pings_or_callbacks_mid_thread(pack):
    """With live life events and pending storyline news she still stays on the user's thread."""
    bad = []
    for seed in range(25):
        e = ChatEngine(pack, db_path=":memory:", seed=seed)
        e.life.arc_cfg.update(min_gap_turns=1, chance=1.0)
        e.respond("s", "今天老板又让我加班，好烦")
        e.respond("s", "你最近看了什么")
        for t in ["是讲什么的", "好看吗", "结局呢", "我没看过", "我也想看"]:
            r = e.respond("s", t)
            if r.interrupt_id or (r.append_id and not r.append_id.startswith(("stage_up", "care_", "snap_"))):
                bad.append((seed, t, r.interrupt_id, r.append_id))
    assert not bad, bad[:5]


def test_no_callback_while_the_user_is_telling_something(pack):
    for seed in range(20):
        e = ChatEngine(pack, db_path=":memory:", seed=seed)
        e.life.events = []
        e.respond("s", "今天老板又让我加班，好烦")
        for t in ["嗯", "哦", "我吃了火锅", "和同事一起去的", "有个同事特别能吃", "他一个人吃了三盘肉"]:
            r = e.respond("s", t)
            if t in ("和同事一起去的", "有个同事特别能吃", "他一个人吃了三盘肉"):
                assert not (r.append_id or "").startswith("cb_"), (seed, t, r.append_id)


def test_question_is_answered_without_her_own_storyline_news(pack):
    e = ChatEngine(pack, db_path=":memory:", seed=5)
    e.life.events = []
    e.life.arc_cfg.update(min_gap_turns=1, chance=1.0)
    for t in ["今天天气不错", "我刚吃完饭", "晚上打算追个剧", "最近在学做饭"]:
        e.respond("s", t)
    r = e.respond("s", "对了你养猫吗")
    assert r.append_id != "m12_arc_news"


# ------------------------------------------------------------------ the user's own pet
def test_user_pet_thread_stays_with_their_pet(pack):
    for seed in range(10):
        e = ChatEngine(pack, db_path=":memory:", seed=seed)
        e.life.events = []
        rs = chat(e, ["我家有只狗", "它叫豆豆", "它很调皮", "昨天它把我拖鞋咬坏了", "我当时气死了"])
        assert "豆豆" in txt(rs[2]) or "有个性" in txt(rs[2]) or "开心果" in txt(rs[2])
        assert rs[3].rule_id.startswith("th_pet_mess") and rs[4].rule_id == "th_user_angry_pet", [r.rule_id for r in rs]
        assert not any("麻薯" in txt(r) for r in rs[1:]), [txt(r) for r in rs]
        assert not any(b in txt(r) for r in rs for b in BANNED)
        assert not any(r.append_id for r in rs[2:])


# ------------------------------------------------------------------ everyday gaps found in round 24
def test_lost_and_self_blame_are_met_with_warmth(engine):
    r = engine.respond("s", "不知道该怎么办")
    assert r.rule_id == "m15_lost_user" and "建议" not in txt(r)
    r = engine.respond("s", "就是感觉什么都做不好")
    assert r.analysis.topics[0] == "self_blame"
    assert "大家都烦" not in txt(r)


def test_cope_question_and_its_follow_ups(engine):
    assert engine.respond("s", "你怎么调节的").rule_id == "m15_cope_q"
    assert engine.respond("s", "你说的那个有用吗").rule_id == "th_follow_hit"
    assert engine.respond("s", "我也想试试").rule_id.startswith("th_")


def test_meeting_talk_and_complaint_are_about_meetings(engine):
    r = engine.respond("s", "我今天开了一天的会")
    assert r.rule_id == "m15_meeting"
    r = engine.respond("s", "都是些没用的会 特别烦")
    assert r.rule_id == "m15_meeting_complain"
    r = engine.respond("s", "你们那种自由职业应该不用开会吧")
    assert r.rule_id != "m15_meeting"


def test_plan_to_go_out_is_followed_up_only_for_real_answers(engine):
    assert engine.respond("s", "我周末想去爬山").rule_id == "m15_plan_go"
    assert engine.respond("s", "和朋友一起").rule_id == "m15_plan_go_answer"
    engine.respond("t", "我周末想去爬山")
    assert engine.respond("t", "我买了个新杯子").rule_id != "m15_plan_go_answer"      # a new statement is not an answer


def test_busy_today_answer_is_about_her_day(engine):
    r = engine.respond("s", "今天忙吗")
    assert r.rule_id == "th_busy_today"
