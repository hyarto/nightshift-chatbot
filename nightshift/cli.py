"""Interactive terminal client. Honours typing delays unless --fast."""
from __future__ import annotations

import argparse
import sys
import time
import uuid
from typing import List, Optional

from .engine import ChatEngine
from .interfaces import Reply


def render(reply: Reply, fast: bool = False, out=sys.stdout, name: str = "hyato", away_cap: float = 5.0) -> None:
    if reply.silent:
        out.write("  （对方已读，没回）\n")
        out.flush()
        return
    for m in reply.messages:
        if m.kind == "away_return":
            out.write(f"  （{name} 离开了一会儿…）\n")
            out.flush()
            if not fast:
                time.sleep(min(m.delay_ms / 1000, away_cap))   # real gap is 20-90s; cap it in the terminal
                time.sleep(0.2)
        elif not fast:
            time.sleep(m.delay_ms / 1000)
            out.write("  …对方正在输入\r")
            out.flush()
            time.sleep(m.typing_ms / 1000)
            out.write(" " * 24 + "\r")
        out.write(f"{name}: {m.text}\n")
        out.flush()


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="nightshift", description="hyato(兼职打工人) - 规则驱动的拟真对话程序")
    ap.add_argument("--fast", action="store_true", help="不模拟打字延迟")
    ap.add_argument("--debug", action="store_true", help="显示命中的规则和内部状态")
    ap.add_argument("--db", default="nightshift.sqlite", help="SQLite 文件路径 (默认 nightshift.sqlite, ':memory:' 为不落盘)")
    ap.add_argument("--session", default=None, help="会话 ID (默认新建)")
    ap.add_argument("--pack", default=None, help="自定义数据包目录")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--script", default=None, help="从文本文件逐行读取用户输入 (非交互)")
    args = ap.parse_args(argv)

    engine = ChatEngine(args.pack, db_path=args.db, seed=args.seed)
    sid = args.session or uuid.uuid4().hex[:8]
    first = engine.state(sid) == {}
    lines = open(args.script, encoding="utf-8").read().splitlines() if args.script else None

    print(f"[session {sid}]  Ctrl-C / 空行连按两次退出\n")
    if first:
        render(engine.opening(sid), args.fast)
    li, blank = 0, 0
    while True:
        try:
            if lines is not None:
                if li >= len(lines):
                    break
                text = lines[li]; li += 1
                print(f"你: {text}")
            else:
                text = input("你: ")
        except (EOFError, KeyboardInterrupt):
            print()
            break
        blank = blank + 1 if not text.strip() else 0
        if blank >= 2:
            break
        r = engine.respond(sid, text)
        render(r, args.fast)
        if args.debug:
            d = r.debug
            print(f"   [rule={r.rule_id} +{r.append_id} ~{r.interrupt_id} act={r.analysis.speech_act} sent={r.analysis.sentiment} "
                  f"ood={r.analysis.ood} patience={d['patience']} trust={d['trust']} mood={d['mood']} obs={d['obsession']}]")
    return 0
