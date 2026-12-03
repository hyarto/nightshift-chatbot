"""Maintenance helpers for data packs.

    python -m nightshift.tools coverage [--pack DIR] [--turns N]
        Replays a mixed corpus through the engine and lists rules that never fired,
        so dead / shadowed rules in the YAML are easy to spot.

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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="nightshift.tools")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("coverage")
    c.add_argument("--pack"); c.add_argument("--turns", type=int, default=4000)
    r = sub.add_parser("repeats")
    r.add_argument("--pack"); r.add_argument("--turns", type=int, default=60); r.add_argument("--sessions", type=int, default=6)
    a = ap.parse_args(argv)
    if a.cmd == "repeats":
        return repeats(a.pack, a.turns, a.sessions)
    return coverage(a.pack, a.turns)


if __name__ == "__main__":
    raise SystemExit(main())
