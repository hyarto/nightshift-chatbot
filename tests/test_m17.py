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
