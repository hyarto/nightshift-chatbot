"""M17: debug / trace tooling. Tracing must be purely observational."""
import json
import pathlib

from nightshift import trace as T
from nightshift.engine import ChatEngine
from nightshift import tools, cli

SCRIPTS = pathlib.Path(__file__).parent / "scripts"
LINES = ["你好", "最近怎么样", "我最近在找工作", "投了好多简历都没回音", "你说我是不是不行", "为什么", "你喜欢看电影吗", "好看吗", "晚安"]


def _run(trace: bool, seed=7):
    e = ChatEngine(seed=seed)
    e.life.events = []
    out = [[m.text for m in e.opening("s").messages]]
    e.trace = trace
    for l in LINES:
        r = e.respond("s", l)
        out.append([m.text for m in r.messages] + [r.rule_id, r.append_id, r.interrupt_id])
    return out


def test_trace_does_not_change_the_conversation():
    assert _run(False) == _run(True)


def test_trace_record_shape():
    e = ChatEngine(seed=1)
    recs = T.play(e, LINES, sid="x")
    turns = [r for r in recs if r["kind"] == "turn"]
    assert len(turns) == len(LINES)
    r = turns[3]
    for key in ("nlu", "ctx", "main", "main_pick", "state", "state_delta", "bubbles", "bb", "append", "interrupt"):
        assert key in r, key
    assert r["main"]["cands"] and r["main"]["cands"][0][0] == r["main_pick"]["id"] or r["main_pick"]["id"] in [c[0] for c in r["main"]["cands"]]
    json.dumps(r, ensure_ascii=False, default=str)       # serialisable
    assert "ctx" in T.render_turn(r, 2) or "语境" in T.render_turn(r, 2)


def test_play_handles_script_commands():
    e = ChatEngine(seed=2)
    recs = T.play(e, ["你好", "/set time.minutes 1400", "/idle 60", "/burst 在吗 | 我跟你说 | 我被骂了", "# comment", "/age 30"], sid="c")
    kinds = [r["kind"] for r in recs]
    assert kinds[0] == "open" and "burst" in kinds and "age" in kinds
    assert e.trace is False                              # restored


def test_explain_is_pure_and_lists_blocked():
    e = ChatEngine(seed=3)
    T.play(e, ["你好", "你喜欢猫吗", "你喜欢猫吗"], sid="p")
    st = e.last_trace["p"]
    assert any(b[2].startswith(("cooldown", "once", "excluded", "not_in_only", "group")) for b in st["main"]["blocked"]) or st["main"]["cands"]


def test_why_explains_failing_criteria():
    e = ChatEngine(seed=4)
    recs = T.play(e, ["你好", "你喜欢猫吗"], sid="w")
    rec = [r for r in recs if r["kind"] == "turn"][-1]
    out = T.why(rec, "m13_asleep_day", e)
    assert "FAIL" in out or "lost" in out
    assert "unknown rule" in T.why(rec, "no_such_rule", e)


def _fake(turn, mid, **kw):
    ctx = {"focus": False, "telling": False, "listening": False, "trouble": False, "sad": False, "fu_kind": None, "fu_hit": False,
           "same_topic": False, "thread_age": 99, "thread_rule": ""}
    ctx.update(kw.pop("ctx", {}))
    nlu = {"act": "share", "sent": "neutral", "valence": 0, "topics": [], "entities": [], "ood": False, "question": False, "len": 10, "flags": {}}
    nlu.update(kw.pop("nlu", {}))
    rec = {"kind": "turn", "turn": turn, "user": "x", "nlu": nlu, "ctx": ctx, "main_pick": {"id": mid, "score": 1, "group": None},
           "append_id": kw.get("append_id"), "interrupt_id": kw.get("interrupt_id"), "bubbles": [{"kind": "normal", "text": t} for t in kw.get("bubbles", ["嗯"])],
           "append": kw.get("append", {})}
    return rec


def test_lint_catches_synthetic_problems():
    recs = [
        _fake(1, "entity_work", append_id="aside_rent", ctx={"focus": True}, append={"cands": [["aside_rent", 1, "aside", ""]]}),
        _fake(2, "catchall", nlu={"topics": ["movie"]}),
        _fake(3, "x_rule", nlu={"question": True}, ctx={"fu_kind": "why", "thread_age": 1, "thread_rule": "r"}),
        _fake(4, "ood_general", nlu={"question": True}),
        _fake(5, "a", bubbles=["这是一句挺长的重复台词"]),
        _fake(6, "a", bubbles=["这是一句挺长的重复台词"]),
        _fake(7, "x", interrupt_id="phone_ping", ctx={"focus": True}),
    ]
    codes = {f["code"] for f in T.lint(recs)}
    assert {"ASIDE_WHILE_ENGAGED", "SHALLOW_ON_CONTENT", "FU_UNBOUND", "OOD_ON_QUESTION", "REPEAT_BUBBLE", "INTERRUPT_IN_FOCUS"} <= codes


def test_cli_debug_and_trace_file(tmp_path, capsys):
    script = tmp_path / "s.txt"
    script.write_text("你好\n我最近在找工作\n", encoding="utf-8")
    tf = tmp_path / "t.jsonl"
    assert cli.main(["--fast", "--debug", "2", "--seed", "1", "--db", ":memory:", "--script", str(script), "--trace", str(tf)]) == 0
    out = capsys.readouterr().out
    assert "理解:" in out and "候选:" in out
    rows = [json.loads(l) for l in tf.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 2 and rows[1]["user"] == "我最近在找工作"


def test_tools_trace_lint_why_run(tmp_path, capsys):
    s = str(SCRIPTS / "review_r26_coherence_a.txt")
    assert tools.main(["trace", s, "--level", "1", "--jsonl", str(tmp_path / "o.jsonl")]) == 0
    assert tools.main(["lint", s, "--quiet"]) == 0
    assert tools.main(["why", s, "3", "entity_work"]) == 0
    out = capsys.readouterr().out
    assert "findings" in out and "turns linted" in out and "entity_work" in out


# ------------------------------------------------------------------ M17 coherence regressions (r29 / r30 chains)
import pytest


def _chain(engine, lines):
    r = None
    for l in lines:
        r = engine.respond("c", l)
    return r


def _t(r):
    return "".join(m.text for m in r.messages)


@pytest.mark.parametrize("lines,rule", [
    (["我最近迷上摄影了"], "m17_new_hobby"),
    (["我最近迷上摄影了", "主要拍街上的猫"], "m17_street_cat"),
    (["你周末干嘛", "一个人吗"], "th_yn_elliptic"),
    (["你周末干嘛", "那挺无聊的"], "th_eval_her"),
    (["我拍了二十多张", "你想看吗"], "m17_offer_show"),
    (["我拍了二十多张", "算了发不了"], "m17_cant_send"),
    (["他当着全组人的面骂的"], "m17_public_scold"),
    (["我当时脸都红了"], "m17_embarrassed"),
    (["他就是喜欢拿我开刀"], "m17_picked_on"),
    (["可是房租还没着落"], "m17_user_rent_trouble"),
    (["我存款只有两万"], "m17_savings_user"),
    (["其实我就是想找个人说说"], "m17_want_talk"),
    (["点外卖吧"], "m17_order_takeout"),
    (["那吃面吧"], "m17_decide_food"),
    (["太油了"], "m17_too_x"),
    (["你喜欢猫吗", "那你为什么不养一只"], "m17_why_not_pet"),
])
def test_r29_r30_content_reactions(engine, lines, rule):
    assert _chain(engine, lines).rule_id == rule


def test_street_cat_is_not_read_as_owning_a_cat(engine):
    r = _chain(engine, ["昨天拍到一只特别胖的橘猫"])
    assert "你家有" not in _t(r)


def test_ni_ne_prefix_with_a_real_question(engine):
    r = _chain(engine, ["我存款只有两万", "你呢你有存款吗"])
    assert r.rule_id.startswith("exp_") and "饿" not in _t(r)


def test_no_unrelated_callback_in_the_middle_of_a_thread(engine):
    for seed in range(6):
        e = ChatEngine(seed=seed)
        e.life.events = []
        for l in ["我最近在养一只猫", "你喜欢猫吗", "为什么", "哈哈"]:
            r = e.respond("z", l)
            assert not (r.rule_id or "").startswith("cb_") and not (r.append_id or "").startswith("cb_"), (seed, l, r.rule_id, r.append_id)


def test_callback_after_answering_a_question_needs_a_qa_pingpong(engine):
    # a single question never drags an old topic back in ...
    _chain(engine, ["今天老板又让我加班，好烦"] + ["几点了"] * 0)
    r = engine.respond("c", "你叫什么名字")
    assert not (r.append_id or "").startswith("cb_")


def test_bare_ack_continues_her_topic_instead_of_switching(engine):
    hits = 0
    for seed in range(10):
        e = ChatEngine(seed=seed)
        e.life.events = []
        e.respond("b", "你喜欢猫吗")
        r = e.respond("b", "嗯")
        hits += r.rule_id == "th_follow_hit"
        assert not (r.rule_id or "").startswith("cb_")
    assert hits >= 4


def test_no_interrupt_right_after_the_user_was_hurting(engine):
    for seed in range(8):
        e = ChatEngine(seed=seed)
        for l in ["我今天被老板骂了", "就因为一个小数点", "他当着全组人的面骂的", "我真的很难受", "嗯", "其实我就是想找个人说说"]:
            r = e.respond("h", l)
            assert not r.interrupt_id, (seed, l, r.interrupt_id)


# ------------------------------------------------------------------ r32: interrogation about herself, chained
R32 = [
    ("哪里人", "m17_hometown"), ("有兄弟姐妹吗", "m17_siblings"), ("你爸妈做什么的", "m17_parents_job"),
    ("他们知道你现在干什么吗", "m17_parents_know"), ("他们怎么说", "m17_parents_react"),
    ("你有对象吗", "m17_has_partner"), ("以前谈过吗", "love_history_reply"), ("为什么分手", "m17_why_breakup"),
    ("还会想他吗", "m17_miss_ex"), ("最好的朋友是谁", "m17_best_friend"), ("室友人怎么样", "m17_roommate"),
]


@pytest.mark.parametrize("text,rule", R32)
def test_persona_questions_have_real_answers(engine, text, rule):
    assert engine.respond("p", text).rule_id == rule


def test_persona_chain_is_consistent_and_never_asks_what_you_mean(engine):
    out = []
    for text in ["家里几口人", "有兄弟姐妹吗", "你爸妈做什么的", "他们怎么说", "那你怎么想的", "你有对象吗", "为什么分手", "还会想他吗",
                 "最好的朋友是谁", "你们怎么认识的", "你平时住哪", "和谁一起住", "室友人怎么样", "你们吵过架吗"]:
        r = engine.respond("q", text)
        out.append((text, r.rule_id, _t(r)))
        assert r.rule_id not in ("th_ood_clarify", "catchall", "_safety"), out[-1]
        assert "没太跟上" not in _t(r) and "你指的是" not in _t(r), out[-1]
    joined = " ".join(x[2] for x in out)
    assert "独生" in joined and "小雨" in joined and "小周" in joined


def test_users_question_about_her_breakup_is_not_the_user_hurting(engine):
    engine.respond("a", "你有对象吗")
    engine.respond("a", "为什么分手")
    for l in ["你平时住哪", "你喜欢猫吗", "几点了", "你吃饭了吗", "你累不累", "你在干嘛"]:
        r = engine.respond("a", l)
        assert r.append_id != "care_checkin", l


def test_different_questions_on_the_same_subject_are_not_flagged_as_repeats(engine):
    engine.respond("r", "你爸妈做什么的")
    r = engine.respond("r", "他们知道你现在干什么吗")
    assert "刚答过" not in _t(r) and "怎么又问" not in _t(r)


# ------------------------------------------------------------------ r33 / r34
@pytest.mark.parametrize("lines,rule", [
    (["今天跑了十几个小时"], "m17_long_hours"),
    (["就是那种夜班"], "m17_night_shift"),
    (["吃了个饭团"], "m17_user_ate"),
    (["哈哈你也太省了"], "m17_tease_thrifty"),
    (["我周末要去看我外婆"], "m17_visit_family"),
    (["她住院了"], "m17_hospital"),
    (["你外婆还在吗"], "m17_grandma_alive"),
    (["行 我听你的 再等两天"], "m17_take_advice"),
    (["他最后说回去等通知"], "m17_wait_notice"),
    (["还是再等等"], "m17_decision_wait"),
    (["那你喜欢什么动物"], "m17_fav_animal"),
])
def test_r33_r34_reactions(engine, lines, rule):
    assert _chain(engine, lines).rule_id == rule


def test_dui_le_question_is_answered_by_a_pet_rule(engine):
    assert _chain(engine, ["对了你养猫吗"]).rule_id in ("ask_cat", "ask_pet")


def test_dui_le_question_is_not_an_acknowledgement(engine):
    r = _chain(engine, ["我今天面试了", "感觉不太好", "对了你养猫吗"])
    assert not r.rule_id.startswith("cb_") and "面试" not in _t(r)


def test_laugh_with_content_is_not_answered_with_what_are_you_laughing_at(engine):
    assert "你笑啥" not in _t(_chain(engine, ["哈哈你也太省了"]))


def test_no_sticker_while_user_confides_something_heavy():
    for seed in range(12):
        e = ChatEngine(seed=seed)
        e.life.events = []
        for l in ["我周末要去看我外婆", "她住院了", "不严重 就是老毛病"]:
            r = e.respond("s", l)
        assert all(m.kind != "sticker" for m in r.messages), seed


def test_hospital_news_stays_quiet_no_asides_after(engine):
    for l in ["我周末要去看我外婆", "她住院了", "不严重 就是老毛病", "谢谢你关心"]:
        r = engine.respond("h", l)
    assert not (r.append_id or "").startswith(("m12_arc", "pull", "hungry", "m14_just"))


def test_in_thread_question_about_own_situation_is_not_clarified_away(engine):
    r = _chain(engine, ["我今天面试了", "他最后说回去等通知", "那我要不要再投别家"])
    assert r.rule_id not in ("th_ood_clarify",) and "没太跟上" not in _t(r)


def test_ni_ne_prefix_without_ni_means_you_eat_what(engine):
    r = _chain(engine, ["你晚饭吃了吗", "吃了个饭团", "你呢 吃的什么"])
    assert r.rule_id == "ask_ate_what"


# ------------------------------------------------------------------ owed question (she asked, the user skipped it)
def _owed_run(seed, tail):
    e = ChatEngine(seed=seed)
    e.life.events = []
    r1 = e.respond("o", "我最近迷上摄影了")
    out = [r1]
    for l in ["你几岁"] + tail:
        out.append(e.respond("o", l))
    return e, out


def test_owed_question_is_tracked_and_comes_back_once():
    came_back = 0
    for seed in range(12):
        e, out = _owed_run(seed, ["嗯", "哦", "嗯", "好的", "嗯嗯", "哦", "嗯"])
        ids = [r.append_id for r in out]
        n = ids.count("m17_owed_return")
        assert n <= 1, (seed, ids)
        if n:
            came_back += 1
            txt = "".join(m.text for m in out[ids.index("m17_owed_return")].messages)
            assert "你刚才" in txt or "我刚才问你" in txt or "我之前问你" in txt
    assert came_back >= 1


def test_owed_question_is_dropped_when_the_user_answers():
    for seed in range(8):
        e = ChatEngine(seed=seed)
        e.life.events = []
        e.respond("o", "我最近迷上摄影了")
        e.respond("o", "你几岁")
        e.respond("o", "我就是拿手机随便拍着玩的")      # answers it (statement)
        out = [e.respond("o", l) for l in ["嗯", "哦", "嗯", "好的"]]
        assert all(r.append_id != "m17_owed_return" for r in out), seed


def test_owed_never_interrupts_a_story():
    for seed in range(8):
        e, _ = _owed_run(seed, [])
        r = e.respond("o", "我昨天拍到一只特别胖的橘猫趴在窗台上")
        assert r.append_id != "m17_owed_return"
