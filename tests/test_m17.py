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
