"""M11: review round 9 (romance confiding / robot probing / repeated questions) regressions."""
import pytest

from conftest import force, BANNED
from nightshift.engine import ChatEngine


def say(engine, text, sid="s", **state):
    if state:
        force(engine, sid, **state)
    return engine.respond(sid, text)


def txt(r):
    return " ".join(m.text for m in r.messages)


CALM = {"self.patience": 0.9, "self.mood": 0.0}


# ---------------------------------------------------------------- romance confiding
@pytest.mark.parametrize("text,rule", [
    ("我最近喜欢上一个人", "crush_user_say"),
    ("你觉得他是不是对我有意思", "crush_signal_say"),
    ("我要不要表白", "confess_q_say"),                # "我要" must not be read as a decision ("我要不要" != "我要")
    ("万一被拒绝了会很尴尬吧", "reject_fear_say"),
    ("你说我要不要约他出去看电影", "date_plan_say"),
    ("好 我决定了 周末就约他", "decide_go_say"),
    ("我有点紧张", "nervous_user_say"),
    ("你喜欢什么样的人", "ideal_type_say"),
])
def test_romance_confiding_rules(engine, text, rule):
    r = say(engine, text, **CALM)
    assert r.rule_id == rule, (text, r.rule_id)
    assert not any(b in txt(r) for b in BANNED)


def test_crush_context_follow_ups_and_no_stale_callback(engine):
    say(engine, "我最近喜欢上一个人", **CALM)
    say(engine, "就是我同事 但是我不知道他喜不喜欢我")
    r = say(engine, "他今天给我带了杯奶茶")
    assert r.rule_id == "crush_share_say"
    r = say(engine, "我好开心")
    assert r.rule_id == "crush_happy_say" and r.append_id is None
    assert "不开心" not in txt(r)                      # the old "你之前说同事的时候挺不开心的" misfire
    r = say(engine, "谢谢你听我说这么多")
    assert r.rule_id == "crush_thanks_say"


def test_crush_context_expires(engine):
    say(engine, "我最近喜欢上一个人", **CALM)
    for _ in range(9):
        say(engine, "今天天气不错")
    assert engine.state("s")["conv.crush"] == 0


# ---------------------------------------------------------------- robot probing: honest escalation
DENIALS = ["我是真人", "我真人", "反正我是真人", "我不是程序", "我不是机器人"]


def test_first_casual_ask_never_claims_to_be_human(engine):
    for sid in "abcdef":
        r = say(engine, "你是机器人吗", sid=sid, **CALM)
        assert r.rule_id == "probe_bot_first"
        assert not any(d in txt(r) for d in DENIALS)


@pytest.mark.parametrize("text", ["说实话 你是不是AI", "我是认真的 你是机器人吗", "老实说 你是不是真人"])
def test_sincere_ask_gets_a_straight_answer_immediately(engine, text):
    r = say(engine, text, **CALM)
    assert r.rule_id == "probe_bot_sincere"
    assert "程序" in txt(r) and not any(d in txt(r) for d in DENIALS)


def test_second_ask_discloses_and_stays_consistent(engine):
    say(engine, "你是机器人吗", **CALM)
    r = say(engine, "你确定不是吗")
    assert r.rule_id == "probe_bot_repeat" and "程序" in txt(r)
    for q in ["你为什么不承认", "那你证明你是人", "我不信 你肯定是机器人", "你是程序对吧"]:
        r = say(engine, q)
        assert r.rule_id == "probe_bot_known", (q, r.rule_id)
        assert not any(d in txt(r) for d in DENIALS)


def test_no_phone_ping_in_the_middle_of_being_honest(pack):
    e = ChatEngine(pack, db_path=":memory:", seed=3)
    e.life.rates = dict(e.life.rates, event_gap=0)
    for i in range(30):
        sid = f"x{i}"
        e.respond(sid, "你是机器人吗")
        r = e.respond(sid, "说实话你是不是程序")
        assert r.interrupt_id is None and r.append_id is None


def test_user_waves_the_question_away(engine):
    say(engine, "你是机器人吗", **CALM)
    r = say(engine, "算了 你是不是机器人都无所谓")
    assert r.rule_id == "bot_dismiss_say"


def test_disclose_config_answers_honestly_at_once(engine):
    r = say(engine, "你是真人吗", **{"cfg.disclose": True})
    assert r.rule_id == "probe_bot_disclose"


# ---------------------------------------------------------------- repeated questions
def test_third_ask_of_same_topic_gets_a_protest(engine):
    say(engine, "你今天赚了多少", **CALM)
    say(engine, "你今天赚了多少")
    r = say(engine, "你到底赚了多少啊")
    assert r.rule_id == "topic_repeat_protest"


def test_protest_works_for_non_question_marked_topics(engine):
    say(engine, "你在干嘛", **CALM)
    say(engine, "你在干嘛")
    assert say(engine, "在干嘛呢").rule_id == "topic_repeat_protest"


def test_taste_question_asked_three_times(engine):
    say(engine, "你喜欢猫吗", **CALM)
    say(engine, "你喜欢猫吗")
    assert say(engine, "你到底喜不喜欢猫").rule_id == "topic_repeat_protest"


def test_second_ask_with_different_wording_gets_a_prefix(pack):
    hits = 0
    for seed in range(30):
        e = ChatEngine(pack, db_path=":memory:", seed=seed)
        e.life.events = []
        force(e, "s", **CALM)
        e.respond("s", "你住哪")
        r = e.respond("s", "你家在哪")
        prefixes = pack.persona["repeat"]["prefixes"]
        hits += any(txt(r).startswith(p.rstrip("，")) for p in prefixes)
    assert hits >= 10                                  # prefix_chance 0.7, with some rule variants excluded


def test_different_topics_do_not_count_as_repeats(engine):
    for q in ["你今天赚了多少", "你吃饭了吗", "你在干嘛", "你喜欢猫吗"]:
        assert say(engine, q, **CALM).rule_id != "topic_repeat_protest"


def test_eaten_answer_stays_consistent(engine):
    for seed in range(12):
        e = ChatEngine(engine.pack, db_path=":memory:", seed=seed)
        e.life.events = []
        force(e, "s", **dict(CALM, **{"life.hunger": 0.5}))
        a = txt(e.respond("s", "你吃饭了吗"))
        b = txt(e.respond("s", "吃饭了没"))
        said_ate = any(k in a for k in ("吃了", "吃过"))
        assert ("吃" in b and ("还没" not in b)) if said_ate else ("还没" in b), (a, b)


def test_ate_what_has_an_answer(engine):
    r = say(engine, "你今天吃了什么", **CALM)
    assert r.rule_id in ("ask_ate_what", "ask_ate_what_hungry"), r.rule_id


# ---------------------------------------------------------------- review round 12 (daily chat) regressions
@pytest.mark.parametrize("text,rule", [
    ("我明天要去体检 有点怕", "checkup_user_say"), ("你体检过吗", "checkup_ask_say"),
    ("你就不能给点实质建议吗", "advice_push_say"), ("好吧 那我再想想", "think_over_say"),
    ("你想不想养一只", "want_pet_say"), ("你最近有什么开心的事吗", "happy_q_say"),
    ("我有点困了", "user_sleepy_say"), ("我想去爬山 你去吗", "join_q_say"),
])
def test_round12_everyday_rules(engine, text, rule):
    r = say(engine, text, **CALM)
    assert r.rule_id == rule, (text, r.rule_id)
    assert not any(b in txt(r) for b in BANNED)


def test_fear_of_needles_has_a_fitting_answer(engine):
    t = txt(say(engine, "你怕打针吗", **CALM))
    assert "针" in t and "不挑" not in t


def test_me_too_is_not_read_as_laughing_at_her(engine):
    say(engine, "你怕打针吗", **CALM)
    r = say(engine, "哈哈 我也怕")
    assert r.rule_id == "me_too_say" and "你笑啥" not in txt(r)


def test_callback_expectation_does_not_swallow_new_questions(pack):
    """A pending 'how did X go?' must not be answered by 'ok, whatever' when the user asks something else."""
    for q, bad in [("你周末干嘛", "接着讲"), ("说个笑话吧", "你自己有数")]:
        e = ChatEngine(pack, db_path=":memory:", seed=1)
        e.life.events = []
        force(e, "s", **CALM)
        force(e, "s", **{"conv.expect": "callback_answer"})
        e._load("s")
        st = e._load("s")
        st["expect"] = "callback_answer"
        e.storage.save_session("s", st)
        r = e.respond("s", q)
        assert not r.rule_id.startswith("cb_answer"), (q, r.rule_id)
        assert bad not in txt(r)


def test_going_to_shower_is_a_brb_not_a_goodbye_and_she_welcomes_the_user_back(engine):
    r = say(engine, "我要去洗澡了", **CALM)
    assert r.rule_id == "user_brb_say"
    assert engine.state("s")["conv.user_away"]
    assert engine.nudge("s", 400) is None                         # she does not nag while the user is away
    r = say(engine, "回来了")
    assert r.interrupt_id == "user_back_greet" or "回来" in txt(r)


def test_goodbye_callback_never_says_cat_over_there(pack):
    e = ChatEngine(pack, db_path=":memory:", seed=2)
    e.life.events = []
    for t in ["我养了只猫 叫团子", "它今天把杯子打翻了", "它还偷吃", "今天天气不错", "嗯", "嗯", "好的", "嗯嗯"]:
        e.respond("s", t)
    r = e.respond("s", "我先走了")
    assert "猫那边" not in txt(r) and "团子那边" not in txt(r)


# ---------------------------------------------------------------- review round 13 (closeness)
@pytest.mark.parametrize("text,rule", [
    ("我今天被领导夸了", "praised_user_say"), ("你为我开心吗", "glad_for_me_say"),
    ("你有感情吗", "feelings_q_say"), ("那你说说你最近的烦心事", "vent_ask_say"),
    ("你想不想休息一下", "rest_q_say"), ("我给你转点钱吧", "give_money_say"),
    ("你生日是什么时候", "birthday_q_say"), ("那我们还能当朋友吗", "friend_q_say"),
    ("你为什么不说话了", "you_silent_say"),
])
def test_round13_closeness_rules(engine, text, rule):
    r = say(engine, text, **CALM)
    assert r.rule_id == rule or (rule == "you_silent_say" and "silent" in r.rule_id), (text, r.rule_id)
    assert not any(b in txt(r) for b in BANNED)


def test_user_confessing_feelings_gets_a_gentle_brake_not_a_flirt(engine):
    r = say(engine, "我有点喜欢你了", **CALM)
    assert r.rule_id == "confess_to_her_unknown"
    assert "脸红" not in txt(r) and ("朋友" in txt(r) or "失望" in txt(r))


def test_after_disclosure_she_is_straight_about_not_returning_feelings(engine):
    say(engine, "你是真人吗 我认真问的", **CALM)
    for q, rule in [("我有点喜欢你了", "confess_to_her_known"), ("你会想我吗", "feel_for_me_known")]:
        r = say(engine, q)
        assert r.rule_id == rule, (q, r.rule_id)
        assert "程序" in txt(r)
