"""Debug / trace tooling (M17).

* ``play(engine, lines, ...)``  - run a review script (same mini-language as ``--script``) and collect one record per event
* ``render_turn(rec)``          - human readable per-turn trace (what she understood, her state, who competed, what changed)
* ``lint(records)``             - automatic *coherence* findings (topic jumps, shallow answers, unbound follow-ups, repeats ...)
* ``why(rec, rule_id, engine)`` - why did rule X not win on this turn? (failing criteria / cooldown / gating)

Everything is observational: switching the trace on never changes a seeded conversation (tests/test_m17.py).
"""
from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any, Dict, Iterable, List, Optional

from .blackboard import Blackboard

# rule ids / groups that are "she had nothing specific to say"
_GENERIC_RX = re.compile(r"^(catchall|_safety|ood_|share_neutral|ack_|chitchat_default|th_ood|th_fu_nocontext|th_.*_generic|fallback)")
_ASIDE_GROUPS = {"aside", "agenda", "progress", "body", "dawn", "pull", "callback", "arc"}
_SELF_TALK_RX = re.compile(r"(房租|甲方|平台|接单|送单|电量|肚子|饿了|麻薯|室友|我妈)")


# ------------------------------------------------------------------ script player
def parse_value(raw: str) -> Any:
    low = raw.lower()
    if low in ("true", "false"):
        return low == "true"
    try:
        return float(raw)
    except ValueError:
        return raw


def play(engine, lines: Iterable[str], sid: str = "trace", opening: bool = True) -> List[Dict[str, Any]]:
    """Run script lines. Commands: ``/idle N`` ``/age H`` ``/set key value`` ``/burst a | b | c``; ``#`` lines are comments.
    Returns records: {kind: open|turn|nudge|burst|age, user, bubbles, trace?, rule, append, interrupt}."""
    prev, engine.trace = engine.trace, True
    out: List[Dict[str, Any]] = []

    def bubbles(r) -> List[Dict[str, Any]]:
        return [{"kind": m.kind, "text": m.text, **({"quote": m.quote} if m.quote else {})} for m in r.messages]

    def add(kind: str, user: str, r) -> None:
        tr = (r.debug or {}).get("trace") if r is not None else None
        rec = dict(tr) if tr else {"kind": kind}
        rec.update({"kind": kind if kind != "turn" else rec.get("kind", "turn"), "user": user})
        if r is not None:
            rec.setdefault("bubbles", bubbles(r))
            rec.update({"silent": r.silent, "rule": r.rule_id})
            rec.setdefault("append_id", r.append_id)
            rec.setdefault("interrupt_id", r.interrupt_id)
        out.append(rec)

    try:
        if opening:
            add("open", "", engine.opening(sid))
        for raw in lines:
            text = raw.rstrip("\n")
            if not text.strip() or text.startswith("#"):
                continue
            parts = text.split()
            if text.startswith("/idle"):
                r = engine.nudge(sid, float(parts[1]) if len(parts) > 1 else 60.0)
                add("nudge", text, r) if r else out.append({"kind": "nudge", "user": text, "bubbles": [], "rule": None})
            elif text.startswith("/age"):
                engine.skip_time(sid, float(parts[1]) if len(parts) > 1 else 24.0)
                add("age", text, engine.opening(sid))
            elif text.startswith("/set"):
                if len(parts) >= 3:
                    engine.set_state(sid, **{parts[1]: parse_value(parts[2])})
            elif text.startswith("/burst"):
                bursts = [x.strip() for x in text[len("/burst"):].split("|") if x.strip()]
                add("burst", text, engine.respond_burst(sid, bursts))
            else:
                add("turn", text, engine.respond(sid, text))
    finally:
        engine.trace = prev
    return out


# ------------------------------------------------------------------ rendering
def _bub(rec: Dict[str, Any]) -> str:
    return " ‖ ".join((f"[{b['kind']}]" if b["kind"] not in ("normal", "away_return") else "") + b["text"] for b in rec.get("bubbles", [])) or ("(已读不回)" if rec.get("silent") else "(无)")


def render_turn(rec: Dict[str, Any], level: int = 1) -> str:
    """level 0 = transcript only, 1 = + decision line, 2 = + competitors / gating / state delta."""
    kind = rec.get("kind")
    head = f"你: {rec.get('user', '')}" if rec.get("user") else "(她先开口)"
    lines = [head, f"她: {_bub(rec)}"]
    if level <= 0 or "nlu" not in rec:
        if level > 0 and rec.get("rule"):
            lines.append(f"   ⟨{kind}:{rec['rule']}⟩")
        return "\n".join(lines)
    n, c, m = rec["nlu"], rec["ctx"], rec["main_pick"]
    flags = [k for k in ("focus", "telling", "listening", "trouble", "vent", "sad", "honest", "crush", "hurting") if c.get(k)]
    pick = f"main={m['id']}({m['score']})" + (f" +append={rec['append_id']}" if rec.get("append_id") else "") + (f" ~interrupt={rec['interrupt_id']}" if rec.get("interrupt_id") else "")
    lines.append(f"   ⟨T{rec['turn']}⟩ {pick}")
    lines.append(f"   理解: act={n['act']} sent={n['sent']}({n['valence']}) topics={n['topics'] or '-'} ent={n['entities'] or '-'}"
                 f"{' ood' if n['ood'] else ''}{' ?' if n['question'] else ''} len={n['len']}")
    lines.append(f"   语境: {','.join(flags) or '-'} | expect_in={c.get('expect_in')} fu={c.get('fu_kind')}{'(hit)' if c.get('fu_hit') else ''} "
                 f"prev={c.get('prev_topics') or '-'}@{c.get('prev_age')} thread={c.get('thread_rule') or '-'}@{c.get('thread_age')} she_asked={c.get('she_asked_prev')}")
    if level >= 2:
        mc = rec["main"]
        lines.append("   候选: " + "  ".join(f"{i}({s}{',' + g if g else ''}{',' + f if f else ''})" for i, s, g, f in mc["cands"]) + (f"  …共{mc['n_cands']}条" if mc["n_cands"] > len(mc["cands"]) else ""))
        if mc["blocked"]:
            lines.append("   被挡: " + "  ".join(f"{i}({s}):{w}" for i, s, w in mc["blocked"][:4]))
        if mc["near"]:
            lines.append("   差一条件: " + "  ".join(f"{i}({s}): {w}" for i, s, w in mc["near"][:3]))
        ap = rec.get("append") or {}
        if ap.get("closed_by"):
            lines.append(f"   追加关闭: {','.join(ap['closed_by'])}")
        elif "mode" in ap:
            lines.append(f"   追加[{ap['mode']}] only={ap['only']} ex={ap['exclude']} 候选={[x[0] for x in ap['cands']]} 被挡={[(x[0], x[2]) for x in ap['blocked'][:3]]}")
        it = rec.get("interrupt") or {}
        if it.get("held_by"):
            lines.append(f"   打断被挡: {','.join(it['held_by'])}")
        s = rec["state"]
        lines.append(f"   状态: mood={s['mood']} trust={s['trust']} patience={s['patience']} energy={s['energy']} battery={s['battery']} hunger={s['hunger']}")
        if rec["state_delta"]:
            lines.append("   变化: " + " ".join(f"{k}:{v[0]}→{v[1]}" if isinstance(v, list) else k for k, v in list(rec["state_delta"].items())[:14]))
    for f in rec.get("findings", []):
        lines.append(f"   ⚠ {f['code']}: {f['msg']}")
    return "\n".join(lines)


# ------------------------------------------------------------------ coherence lint
def _is_content(rec: Dict[str, Any]) -> bool:
    n = rec["nlu"]
    return bool(n["topics"] or n["entities"] or n["len"] >= 6) and n["act"] not in ("greet", "bye", "thanks", "ack")


def lint(records: List[Dict[str, Any]], window: int = 12) -> List[Dict[str, Any]]:
    """Heuristic coherence checks over trace records (attaches ``rec['findings']``; returns the flat list).

    codes (higher = worse for realism):
      ASIDE_WHILE_ENGAGED   she appended her own-day aside / pulled the topic while the user was on a thread or telling something
      INTERRUPT_IN_FOCUS    phone ping / walk-off in the middle of a thread
      SHALLOW_ON_CONTENT    user said something with content, she answered with a generic filler
      FU_UNBOUND            short follow-up (为什么/然后呢/好看吗…) not answered from the thread
      OOD_ON_QUESTION       the user asked a question and she dodged ("你是问哪个"/打零工搪塞)
      TOPIC_DROP            user stayed on topic T (same topic as the previous turn) but her answer came from a rule that never mentions T
      DOUBLE_QUESTION       main answer and appended aside both end in a question
      REPEAT_BUBBLE         same bubble said again within `window` turns
      SELF_TALK_ON_USER_STORY  user told a problem of theirs; her reply is mostly about her own (房租/甲方/电量…)
    """
    findings: List[Dict[str, Any]] = []
    seen: Dict[str, int] = {}
    prev_rec: Optional[Dict[str, Any]] = None

    def add(rec, code, msg):
        f = {"code": code, "turn": rec.get("turn"), "msg": msg, "user": rec.get("user", "")}
        rec.setdefault("findings", []).append(f)
        findings.append(f)

    for rec in records:
        rec["findings"] = []
        if rec.get("kind") not in ("turn", "burst") or "nlu" not in rec:
            continue
        n, c, mp = rec["nlu"], rec["ctx"], rec["main_pick"]
        t = rec["turn"]
        mid, aid, iid = mp["id"], rec.get("append_id"), rec.get("interrupt_id")
        engaged = c.get("focus") or c.get("telling") or c.get("listening") or c.get("trouble") or c.get("sad")
        ag = ((rec.get("append") or {}).get("cands") or [])
        append_group = None
        if aid:
            append_group = next((g for i, _, g, _f in ag if i == aid), None)
        if aid and engaged and append_group in _ASIDE_GROUPS:
            add(rec, "ASIDE_WHILE_ENGAGED", f"{aid}[{append_group}] appended while user is engaged ({'focus' if c.get('focus') else 'telling/trouble'})")
        if iid and (c.get("focus") or c.get("trouble") or c.get("sad")):
            add(rec, "INTERRUPT_IN_FOCUS", f"{iid} fired during a thread")
        if _GENERIC_RX.match(mid) and _is_content(rec) and not c.get("fu_kind"):
            add(rec, "SHALLOW_ON_CONTENT", f"{mid} on content turn (topics={n['topics']}, len={n['len']})")
        if c.get("fu_kind") and c["fu_kind"] != "none" and not c.get("fu_hit") and not mid.startswith("th_") and c.get("thread_age", 99) <= 3 \
                and not mid.startswith(("m13_anec", "m16_anec", "m16_you_too")):
            add(rec, "FU_UNBOUND", f"follow-up '{c['fu_kind']}' answered by {mid}, not from the thread ({c.get('thread_rule')})")
        if n["question"] and (mid.startswith("ood_") or mid in ("th_ood_clarify", "catchall", "_safety")):
            add(rec, "OOD_ON_QUESTION", f"question answered with {mid}")
        bubs = [b["text"] for b in rec.get("bubbles", []) if b["kind"] == "normal"]
        if aid and len(bubs) >= 2 and bubs[0].rstrip().endswith(("？", "?")) and bubs[-1].rstrip().endswith(("？", "?")) and not iid:
            add(rec, "DOUBLE_QUESTION", f"'{bubs[0][-14:]}' + append '{bubs[-1][-14:]}'")
        if c.get("same_topic") and n["topics"] and not c.get("fu_kind") and not mid.startswith("th_") and prev_rec and prev_rec.get("nlu"):
            if _GENERIC_RX.match(mid):
                add(rec, "TOPIC_DROP", f"user stays on {n['topics']} but main={mid}")
        if _is_content(rec) and c.get("telling") and not n["question"] and bubs and _SELF_TALK_RX.search(" ".join(bubs)) and not _SELF_TALK_RX.search(rec["user"]):
            add(rec, "SELF_TALK_ON_USER_STORY", f"reply talks about herself: {' / '.join(bubs)[:40]}")
        for b in bubs:
            key = re.sub(r"[，。！？!?,.~～ ]+", "", b)
            if len(key) >= 6:
                if key in seen and t - seen[key] <= window:
                    add(rec, "REPEAT_BUBBLE", f"'{b[:24]}' (also T{seen[key]})")
                seen[key] = t
        prev_rec = rec
    return findings


def summarize(findings: List[Dict[str, Any]]) -> Counter:
    return Counter(f["code"] for f in findings)


# ------------------------------------------------------------------ "why not rule X ?"
def why(rec: Dict[str, Any], rule_id: str, engine) -> str:
    """Explain why ``rule_id`` did not (or did) win on this recorded turn, using the blackboard snapshot stored in the trace."""
    r = engine.rules.by_id.get(rule_id)
    if r is None:
        return f"unknown rule {rule_id}"
    bb = Blackboard(rec.get("bb") or {})
    if rec.get("main_pick", {}).get("id") == rule_id:
        return f"{rule_id} WON (score {rec['main_pick']['score']})"
    out = [f"{rule_id}: channel={r.channel} specificity={r.specificity:.2f} group={r.group} cooldown={r.cooldown} once={r.once} chance={r.chance} source={r.source}"]
    if r.channel != "main":
        out.append("  (not a main-channel rule: it can only be appended / interrupt / open)")
    bad = r.failing(bb)
    if bad:
        out.append("  criteria that FAIL on this turn:")
        out += [f"    ✗ {b}" for b in bad]
    else:
        mc = rec["main"]
        out.append(f"  all criteria hold -> it lost on score: winner {rec['main_pick']['id']}({rec['main_pick']['score']}) vs {rule_id}({r.specificity:.2f})")
        hit = [b for b in mc["blocked"] if b[0] == rule_id]
        if hit:
            out.append(f"  blocked: {hit[0][2]}")
    return "\n".join(out)


def dump_jsonl(records: List[Dict[str, Any]], path: str) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
