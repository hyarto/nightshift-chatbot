"""Maintenance helpers for data packs.

    python -m nightshift.tools coverage [--pack DIR] [--turns N]
        Replays a mixed corpus through the engine and lists rules that never fired,
        so dead / shadowed rules in the YAML are easy to spot.

    python -m nightshift.tools trace SCRIPT [--seed N] [--level 0|1|2] [--jsonl out.jsonl] [--flagged]
        Replay a review script with the full per-turn trace (NLU, conversation-state flags, competing rules, gating, deltas).

    python -m nightshift.tools lint [SCRIPT...] [--seeds 1,2,3] [--quiet] [--fail-over N]
        Coherence lint (topic jumps / shallow answers / unbound follow-ups / repeats) over tests/scripts/*.txt.

    python -m nightshift.tools why SCRIPT TURN RULE_ID
        Why did RULE_ID not win on that turn? (failing criteria, cooldown, group gating)

    python -m nightshift.tools probe FILE [--seeds 1,2] [--only-ml]
        Probe sentences against a context (FILE: `== title` starts a block; plain lines = context turns replayed first;
        `>> text` = one probe, each run on a fresh engine after the context). Prints [rule] ML-reading -> reply.
        Anything where `ml=` shows a label and the reply is a generic follow-up is a takeover suspect.

    python -m nightshift.tools mlcheck TEXT [TEXT...]
        Class probabilities of the utterance-function classifier (ml.py) for the given sentences.

    python -m nightshift.tools repeats [--pack DIR] [--turns N] [--sessions K]
        Long conversations (N turns each, K seeds): which exact bubbles / rules come back too often?
        (the \"口头禅过拟合\" detector; nightshift/tests use repeat_stats() with thresholds)
"""
from __future__ import annotations

import argparse
import random
from collections import Counter

from .engine import ChatEngine

CORPUS = [
    "你好", "在吗", "嗯", "哦", "哈哈哈哈", "我叫阿强", "你叫什么", "你几岁", "你是做什么的", "你住哪", "你怎么样",
    "几点了", "你今天几点收工", "你吃饭了吗", "你在干嘛", "你一个月赚多少", "为什么不找个正经工作", "你妈催你找工作吗",
    "你以后打算怎么办", "你平时喜欢干嘛", "房租贵吗", "跑外卖累不累", "发张自拍看看", "手机没电了吗", "你撤回了什么",
    "周末要不要出来见个面", "外面下雨了吗", "你是机器人吗", "你能帮我吗", "你喜欢我吗", "你真可爱", "傻逼", "谢谢",
    "对不起", "再见", "我先走了", "今天老板又让我加班好烦", "我失眠好几天了", "工资好低", "我失恋了好难受",
    "我妈催我结婚", "我崩溃了真的撑不下去", "我刚升职了", "我今天去逛公园", "我家的猫生病了", "我的电脑坏了",
    "我室友太吵了", "我想吃火锅", "我去医院看病", "人生有什么意义", "听歌吗", "你玩游戏吗", "他还不让我说",
    "后来就没下文了", "那个人真奇怪", "今天又被老板骂了好烦", "我失眠了好烦", "房租又涨了钱不够好烦", "我想打游戏",
    "我爸妈来了", "我的猫呢", "我今天好开心", "我被分手了好难受", "好累啊", "嗯嗯", "好吧", "呵呵真棒", "无聊",
    "量子纠缠是什么", "黎曼猜想怎么样", "比特币会涨吗", "hello there", "", "这是一段很长的话" * 12,
]


def _review_lines() -> list:
    """Every line of the review scripts (tests/scripts/*.txt) joins the corpus: real conversations > hand-picked probes."""
    import pathlib
    d = pathlib.Path(__file__).resolve().parent.parent / "tests" / "scripts"
    out = []
    for f in sorted(d.glob("*.txt")) if d.is_dir() else []:
        out += [l.strip() for l in f.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("/")]
    return out


CORPUS = CORPUS + _review_lines()


def coverage(pack=None, turns: int = 4000, seed: int = 0) -> int:
    rng = random.Random(seed)
    eng = ChatEngine(pack, seed=seed)
    fired: Counter = Counter()
    for i in range(turns):
        sid = f"cov{i // 12}"
        if i % 12 == 0:
            eng.opening(sid)
        r = eng.respond(sid, rng.choice(CORPUS))
        fired[r.rule_id] += 1
        if r.append_id:
            fired[r.append_id] += 1
    dead = [r for r in eng.rules.rules if r.channel != "open" and fired[r.id] == 0]
    print(f"{len(eng.rules.rules)} rules, {len(eng.rules.rules) - len(dead)} fired in {turns} turns")
    for r in dead:
        print(f"  never fired: {r.id:28s} ({r.source}, specificity={r.specificity:.1f})")
    return 0


def repeat_stats(pack=None, turns: int = 60, sessions: int = 6, window: int = 12, seed: int = 0) -> dict:
    """Run ``sessions`` long chats of ``turns`` turns; count how often she says the same thing again."""
    rng = random.Random(seed)
    per_text: Counter = Counter()      # bubble text -> times said across all sessions
    near: Counter = Counter()          # bubble text -> times repeated within `window` turns of itself (same session)
    rules: Counter = Counter()
    total = 0
    for k in range(sessions):
        eng = ChatEngine(pack, seed=seed * 100 + k)
        sid = f"rep{k}"
        eng.opening(sid)
        last: dict = {}
        order = [c for c in CORPUS if c and len(c) < 40]
        rng.shuffle(order)
        for i in range(turns):
            line = order[i % len(order)]
            r = eng.respond(sid, line)
            rules[r.rule_id] += 1
            for m in r.messages:
                if m.kind != "normal" or len(m.text) < 6:
                    continue
                total += 1
                per_text[m.text] += 1
                if m.text in last and i - last[m.text] <= window:
                    near[m.text] += 1
                last[m.text] = i
    return {"bubbles": total, "near_repeats": sum(near.values()), "near": near, "per_text": per_text, "rules": rules,
            "turns": turns * sessions}


def repeats(pack=None, turns: int = 60, sessions: int = 6) -> int:
    st = repeat_stats(pack, turns, sessions)
    print(f"{st['turns']} turns, {st['bubbles']} bubbles, near-repeats (same bubble within 12 turns): {st['near_repeats']}")
    print("most repeated bubbles:")
    for t, n in st["per_text"].most_common(8):
        print(f"  x{n:<3d} {t}")
    print("busiest rules:")
    for rid, n in st["rules"].most_common(8):
        print(f"  {n:4d} {rid}")
    return 0


def _scripts(paths):
    import glob
    import pathlib
    files = []
    for p in paths or [str(pathlib.Path(__file__).resolve().parent.parent / "tests" / "scripts" / "*.txt")]:
        files += sorted(glob.glob(p)) or [p]
    return files


def run_script(path: str, seed: int = 5, pack=None):
    """Replay one review script with tracing on; returns (engine, records) with lint findings attached."""
    from . import trace as T
    eng = ChatEngine(pack, seed=seed)
    recs = T.play(eng, open(path, encoding="utf-8").read().splitlines(), sid="t")
    T.lint(recs)
    return eng, recs


def trace_cmd(path: str, seed: int, level: int, out_jsonl, pack=None, only_flagged: bool = False) -> int:
    from . import trace as T
    eng, recs = run_script(path, seed, pack)
    for r in recs:
        if only_flagged and not r.get("findings"):
            continue
        print(T.render_turn(r, level)); print()
    if out_jsonl:
        T.dump_jsonl(recs, out_jsonl)
        print(f"[trace -> {out_jsonl}: {len(recs)} records]")
    print("findings:", dict(T.summarize([f for r in recs for f in r.get("findings", [])])) or "none")
    return 0


def lint_cmd(paths, seeds, pack=None, verbose: bool = True, fail_over=None) -> int:
    """Coherence lint across review scripts x seeds. Prints a per-code table, worst scripts and (verbose) every finding."""
    from . import trace as T
    total, per_script, all_f = Counter(), Counter(), []
    turns = 0
    for path in _scripts(paths):
        for sd in seeds:
            _, recs = run_script(path, sd, pack)
            fs = [dict(f, script=path.split("/")[-1], seed=sd) for r in recs for f in r.get("findings", [])]
            turns += sum(1 for r in recs if r.get("kind") in ("turn", "burst"))
            total.update(f["code"] for f in fs)
            per_script[path.split("/")[-1]] += len(fs)
            all_f += fs
    print(f"{turns} turns linted, {sum(total.values())} findings ({sum(total.values()) / max(1, turns) * 100:.1f} per 100 turns)")
    for code, n in total.most_common():
        print(f"  {code:26s} {n}")
    print("worst scripts:", ", ".join(f"{k}:{v}" for k, v in per_script.most_common(6)))
    if verbose:
        for f in all_f:
            print(f"  [{f['script']} s{f['seed']} T{f['turn']}] {f['code']}: 「{f['user'][:22]}」 {f['msg']}")
    if fail_over is not None and sum(total.values()) > fail_over:
        return 1
    return 0


def parse_probe_file(path: str):
    blocks, cur = [], None
    for raw in open(path, encoding="utf-8").read().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("=="):
            cur = {"title": line[2:].strip(), "ctx": [], "probes": []}
            blocks.append(cur)
        elif cur is None:
            continue
        elif line.startswith(">>"):
            cur["probes"].append(line[2:].strip())
        else:
            cur["ctx"].append(line)
    return blocks


def probe_cmd(path: str, seeds, pack=None, only_ml: bool = False) -> int:
    from .config import load_pack
    pk = load_pack(pack) if isinstance(pack, str) or pack is None else pack
    for blk in parse_probe_file(path):
        print(f"\n== {blk['title']}")
        for q in blk["probes"]:
            for sd in seeds:
                e = ChatEngine(pk, db_path=":memory:", seed=sd)
                e.life.events = []
                last = None
                for c in blk["ctx"]:
                    last = e.respond("p", c)
                if last is not None and q == blk["probes"][0] and sd == seeds[0]:
                    print("  (她上一句: " + " / ".join(m.text for m in last.messages if m.kind != "sticker")[:60] + ")")
                r = e.respond("p", q)
                lab, pr = getattr(e, "_ml", ("none", 0.0))
                a = r.analysis
                if only_ml and lab == "none":
                    continue
                inj = bool(a and any(t.startswith("fu_") or t == "followup_q" for t in a.topics)) and lab != "none"
                reply = " / ".join(m.text for m in r.messages if m.kind not in ("sticker",)) or ("(已读不回)" if r.silent else "")
                print(f"  [{sd}] 「{q}」 [{r.rule_id}] ml={lab}:{pr:.2f}{' TAKEOVER' if inj else ''} -> {reply}")
    return 0


def mlcheck_cmd(texts) -> int:
    from . import ml
    clf = ml.shared()
    for t in texts:
        lab, p, probs = clf.predict(t)
        top = sorted(probs.items(), key=lambda kv: -kv[1])[:3]
        print(f"「{t}」 -> {lab} {p:.2f}   " + "  ".join(f"{k}:{v:.2f}" for k, v in top))
    return 0


def why_cmd(path: str, turn: int, rule_id: str, seed: int, pack=None) -> int:
    from . import trace as T
    eng, recs = run_script(path, seed, pack)
    rec = next((r for r in recs if r.get("turn") == turn and "bb" in r), None)
    if rec is None:
        print(f"no traced turn {turn} in {path}")
        return 1
    print(T.render_turn(rec, 2)); print()
    print(T.why(rec, rule_id, eng))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="nightshift.tools")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("coverage")
    c.add_argument("--pack"); c.add_argument("--turns", type=int, default=4000)
    r = sub.add_parser("repeats")
    r.add_argument("--pack"); r.add_argument("--turns", type=int, default=60); r.add_argument("--sessions", type=int, default=6)
    t = sub.add_parser("trace", help="replay a script with the full per-turn trace")
    t.add_argument("script"); t.add_argument("--seed", type=int, default=5); t.add_argument("--level", type=int, default=2)
    t.add_argument("--jsonl"); t.add_argument("--pack"); t.add_argument("--flagged", action="store_true", help="only turns with lint findings")
    li = sub.add_parser("lint", help="coherence lint over review scripts (topic jumps, shallow answers, unbound follow-ups...)")
    li.add_argument("scripts", nargs="*"); li.add_argument("--seeds", default="5"); li.add_argument("--pack")
    li.add_argument("--quiet", action="store_true"); li.add_argument("--fail-over", type=int, default=None)
    w = sub.add_parser("why", help="why did rule X not fire on turn N of a script?")
    w.add_argument("script"); w.add_argument("turn", type=int); w.add_argument("rule"); w.add_argument("--seed", type=int, default=5); w.add_argument("--pack")
    pr = sub.add_parser("probe", help="probe sentences against a replayed context (ML takeover check)")
    pr.add_argument("file"); pr.add_argument("--seeds", default="5"); pr.add_argument("--pack"); pr.add_argument("--only-ml", action="store_true")
    mc = sub.add_parser("mlcheck", help="utterance-function classifier probabilities")
    mc.add_argument("texts", nargs="+")
    a = ap.parse_args(argv)
    if a.cmd == "probe":
        return probe_cmd(a.file, [int(x) for x in a.seeds.split(",")], a.pack, a.only_ml)
    if a.cmd == "mlcheck":
        return mlcheck_cmd(a.texts)
    if a.cmd == "trace":
        return trace_cmd(a.script, a.seed, a.level, a.jsonl, a.pack, a.flagged)
    if a.cmd == "lint":
        return lint_cmd(a.scripts, [int(x) for x in a.seeds.split(",")], a.pack, not a.quiet, a.fail_over)
    if a.cmd == "why":
        return why_cmd(a.script, a.turn, a.rule, a.seed, a.pack)
    if a.cmd == "repeats":
        return repeats(a.pack, a.turns, a.sessions)
    return coverage(a.pack, a.turns)


if __name__ == "__main__":
    raise SystemExit(main())
