"""Interactive terminal client. Honours typing delays unless --fast."""
from __future__ import annotations

import argparse
import select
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
            if m.hesitate_ms:                              # typing... stops... (she changes her mind) ... starts again
                out.write("  …对方正在输入\r")
                out.flush()
                time.sleep(m.hesitate_ms / 1000)
                out.write(" " * 24 + "\r")
                out.flush()
                time.sleep(m.hesitate_gap_ms / 1000)
            out.write("  …对方正在输入\r")
            out.flush()
            time.sleep(m.typing_ms / 1000)
            out.write(" " * 24 + "\r")
        if m.kind == "recall":
            out.write(f"  （{name} 撤回了一条消息）\n")
            out.flush()
            continue
        if m.quote:
            out.write(f"  ┌ 回复你：「{m.quote}」\n")
        out.write(f"{name}: {m.text}\n")
        out.flush()


def _read_line(engine: ChatEngine, sid: str, args, idle_clock: float):
    """input() that lets hyato speak first when you stay silent (interactive, non --fast only)."""
    if args.fast or args.idle_after <= 0 or not sys.stdin.isatty():
        return input("你: ")
    print("你: ", end="", flush=True)
    while True:
        ready, _, _ = select.select([sys.stdin], [], [], 1.0)
        if ready:
            line = sys.stdin.readline()
            if not line:
                raise EOFError
            return line.rstrip("\n")
        idle = time.time() - idle_clock
        if idle >= args.idle_after:
            n = engine.nudge(sid, idle)
            if n:
                print()
                render(n, False)
                print("你: ", end="", flush=True)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="nightshift", description="hyato(兼职打工人) - 规则驱动的拟真对话程序")
    ap.add_argument("--fast", action="store_true", help="不模拟打字延迟")
    ap.add_argument("--debug", nargs="?", const=1, type=int, default=0, metavar="LEVEL",
                    help="每轮显示 trace: 1=理解+语境+命中规则(默认), 2=再加候选规则/被挡原因/状态变化")
    ap.add_argument("--trace", default=None, metavar="FILE", help="把每轮完整 trace 以 JSONL 写入文件 (可与 --debug 同用)")
    ap.add_argument("--db", default="nightshift.sqlite", help="SQLite 文件路径 (默认 nightshift.sqlite, ':memory:' 为不落盘)")
    ap.add_argument("--session", default=None, help="会话 ID (默认新建)")
    ap.add_argument("--pack", default=None, help="自定义数据包目录")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--script", default=None,
                    help="从文本文件逐行读取用户输入 (非交互); 行 '/idle 60' = 用户沉默 60 秒, 看她会不会主动搭话; '/age 30' = 隔 30 小时再来; '/set 键 值' = 强制内部状态")
    ap.add_argument("--realtime", action="store_true", help="用真实时钟决定她“此刻在干嘛”(默认虚拟时钟)")
    ap.add_argument("--idle-after", type=float, default=45.0,
                    help="交互模式下用户多少秒没输入就让她主动搭话 (0=关闭, 仅非 --fast 生效)")
    args = ap.parse_args(argv)

    engine = ChatEngine(args.pack, db_path=args.db, seed=args.seed, realtime=args.realtime)
    trace_fh = None
    if args.debug or args.trace:
        engine.trace = True
        if args.trace:
            import json
            trace_fh = open(args.trace, "a", encoding="utf-8")
            engine.trace_sink = lambda rec: (trace_fh.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n"), trace_fh.flush())
    sid = args.session or uuid.uuid4().hex[:8]
    lines = open(args.script, encoding="utf-8").read().splitlines() if args.script else None

    print(f"[session {sid}]  Ctrl-C / 空行连按两次退出\n")
    render(engine.opening(sid), args.fast)     # new chat: she speaks first; old chat: she notices you are back
    li, blank = 0, 0
    idle_clock = time.time()
    while True:
        try:
            if lines is not None:
                if li >= len(lines):
                    break
                text = lines[li]; li += 1
                print(f"你: {text}")
                if text.startswith("/idle"):
                    secs = float(text.split()[1]) if len(text.split()) > 1 else 60.0
                    n = engine.nudge(sid, secs)
                    if n:
                        render(n, args.fast)
                    else:
                        print("  （没动静）")
                    continue
                if text.startswith("/age"):         # "/age 30": she hears from you again 30 hours later
                    engine.skip_time(sid, float(text.split()[1]) if len(text.split()) > 1 else 24.0)
                    print("  （隔了一段时间…）")
                    render(engine.opening(sid), args.fast)
                    continue
                if text.startswith("/set"):         # "/set time.minutes 1400": force an inner state (review scripts)
                    parts = text.split()
                    if len(parts) >= 3:
                        raw = parts[2]
                        val = {"true": True, "false": False}.get(raw.lower())
                        if val is None:
                            try:
                                val = float(raw)
                            except ValueError:
                                val = raw
                        engine.set_state(sid, **{parts[1]: val})
                    continue
                if text.startswith("/burst"):      # "/burst 在吗 | 我跟你说 | 我被骂了": three messages in a row
                    burst = [x.strip() for x in text[len("/burst"):].split("|") if x.strip()]
                    r = engine.respond_burst(sid, burst)
                    render(r, args.fast)
                    continue
            else:
                text = _read_line(engine, sid, args, idle_clock)
                if text is None:
                    continue
        except (EOFError, KeyboardInterrupt):
            print()
            break
        blank = blank + 1 if not text.strip() else 0
        if blank >= 2:
            break
        r = engine.respond(sid, text)
        render(r, args.fast)
        idle_clock = time.time()
        if args.debug:
            tr = r.debug.get("trace")
            if tr:
                from .trace import lint, render_turn
                lint([tr])
                print("\n".join(l for l in render_turn(tr, args.debug).splitlines()[2:]))
            else:
                d = r.debug
                print(f"   [rule={r.rule_id} +{r.append_id} ~{r.interrupt_id} act={r.analysis.speech_act} sent={r.analysis.sentiment} "
                      f"ood={r.analysis.ood} patience={d['patience']} trust={d['trust']} mood={d['mood']} obs={d['obsession']}]")
    if trace_fh:
        trace_fh.close()
    return 0
