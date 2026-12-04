"""ChatEngine: the facade that wires the whole pipeline together.

    reply = engine.respond("session-1", "今天老板又让我加班")
    for m in reply.messages: ...   # each has text / delay_ms / typing_ms

The engine never sleeps; whoever renders the messages (CLI, HTTP client)
decides whether to honour the delays.
"""
from __future__ import annotations

import datetime as _datetime

import random
import re
import zlib
import threading
import time
from typing import Any, Dict, Optional, Union
from pathlib import Path

from .agenda import Agenda, weekday_claim
from .blackboard import Blackboard
from .config import DataPack, load_pack
from .anecdotes import Anecdotes
from .games import Games
from .grammar import Grammar
from .interfaces import Analysis, Entity, Reply
from .life import Life
from . import ml
from .memory import EpisodicMemory
from .nlu import LexiconAnalyzer
from .rules import RuleEngine, UsageState, apply_effects
from .stories import StoryBook
from .profile import Profile
from .storage import Storage
from .taste import Taste
from .timing import HumanPlanner


# "你呢 / 那你呢 / 你也是吗": a bounce-back that only makes sense against the user's previous turn
_REFLEX = re.compile(r"^(?:是啊|对啊|嗯|哈哈|哦|对|是的|我也是|我也一样)?[ ,，]*(那|所以|诶|哎|欸)?你(自己)?(那边|这边)?(呢|觉得呢|觉得怎么样|怎么看|怎么想的|也是吗|也一样吗|也这样吗|也是这样吗|是不是也是|也有吗|也会吗|也是吧)[?？!！。~～ 啊呀]*$")


# M15: which user topics are "short follow-ups about what she just said" -> key of Rule.follow
_FU_KIND = {"fu_why": "why", "followup_q": "more", "fu_eval": "eval", "fu_what": "what", "fu_end": "end",
            "fu_howmuch": "howmuch", "really_q": "real", "fu_react": "react", "fu_try": "try",
            "fu_how": "how", "fu_feel": "feel", "fu_check": "check", "fu_doubt": "doubt", "fu_agree": "agree", "fu_ellip": "ellip", "fu_valid": "valid", "fu_selfq": "selfq"}
_NO_FOLLOW_EXPECT = ("anec_follow", "game_choice", "guess_reveal", "story_answer", "restate")
_ASIDE_OK_GROUPS = ("milestone", "care", "repair")     # while the user is on a thread only these may be appended
_ASIDE_OK_ENGAGED = _ASIDE_OK_GROUPS + ("story", "relate", "body", "dawn")      # callbacks only when the user gives nothing to hold on to   # user brought content / asked: only things about the *user*


# M18: ML-suggested utterance function -> the follow-up topic the thread machinery already understands
_ML_TOPIC = {"selfq": "fu_selfq", "valid": "fu_valid", "react": "fu_react", "why": "fu_why", "more": "followup_q", "check": "fu_check", "doubt": "fu_doubt", "agree": "fu_agree", "ellip": "fu_ellip"}
_WHAT_HAPPENED = re.compile(r"怎么回事|咋回事|啥情况|什么情况|怎么了|咋了|怎么啦|咋啦|发生(了)?什么|出(了)?(什么|啥)事|怎么个情况|怎么说")
_ML_MIN_P = {"selfq": 0.62, "valid": 0.6, "react": 0.62, "why": 0.6, "more": 0.6, "check": 0.62, "doubt": 0.6, "agree": 0.6, "ellip": 0.6}
_ML_MAXLEN = {"selfq": 14, "valid": 9, "ellip": 9, "agree": 10}      # long ones are content questions ("你觉得它是不是想出去玩"): the regular rules own them
_ML_NEEDS = {"selfq": re.compile(r"哪|怎么|什么|干嘛|怎样|咋|呢|吗|能做")}    # a self-question needs a question word (\"可是我不想\" is not one)
_ML_SKIP_ACTS = ("bye", "greet", "insult", "probe_bot", "thanks", "advice", "compliment")     # M19: praise is never an "implicit question"
# M19: whole-utterance bare answers / hedges / presence pings: the ML layer yields to the rules (users saw 是吗/可能吧 -> "真的啦没骗你", 在 -> "就那样吧")
# M19: only a pure backchannel (嗯/哦/哈哈) makes her add the next bit of the topic; 我明白了 / 你说得对 / 不知道 are not invitations to continue
_BACKCHANNEL = re.compile(r"^(嗯+|哦+|噢+|啊+|哈+|呵+|嘿+|额+|唔+|emm+|哇+|诶+|哎+|好吧|好的|是哦|这样啊|原来如此|对啊|是啊)[吧啊呀哦呢啦~～,，。.!！… ]*$", re.I)
_DEAD_END = re.compile(r"^(没有然后|没什么然后|没啥然后)")
_BARE_YIELD = re.compile(r"^(嗯+|哦+|噢+|啊+|额+|呃+|唔+)?[,，]?(是吗|是嘛|是么|可能吧|也许吧|或许吧|大概吧|可能|也许|或许|应该吧|说不定|不知道|不清楚|不确定|说不好|不一定|难说|在|我在|在的|在呢|还在|在听|没走|回来了|我回来了|回来啦|我回来啦|来了|刚忙完|忙完了|刚到家|好吧|行吧|也是|有的|没有|有啊|随便|无所谓|还行|还好|一般|就那样|有点|有一点|有可能|你说得对|你说的对|说得对|我明白了|我懂了|明白了|我知道了|稍等|等一下|等我一下|加油|那倒是)[吧呢啊哦哈嘿呵嗯的了啦呀哒，,。.!！~… ]*$")
_SELF_TELL = re.compile(r"^(我|刚|今天|昨天|最近|刚刚)")


_OPINION_Q = re.compile(r"^(那|所以|诶)?(你(说|觉得|怎么看|怎么想)(呢|吧|的呢)?|换(作|成)?是?你(呢|会怎么(办|样|做))?)[?？!！。~ ]*$")
_LEAD_REFLEX = re.compile(r"^(?:那|所以|诶|哎)?你呢[,，、 ]*([^?？!！。]{3,}[?？!！。]*)$")      # M17: 你呢 + a real question


def _flip(text: str) -> str:
    """Her reply is about the *user's* things: 我妈 -> 你妈, 我的猫 -> 你的猫."""
    return "你" + text[1:] if text and text[0] == "我" and len(text) > 1 else text


class ChatEngine:
    def __init__(self, pack: Union[DataPack, str, Path, None] = None, db_path: str = ":memory:",
                 seed: Optional[int] = None, realtime: bool = False) -> None:
        self.pack = pack if isinstance(pack, DataPack) else load_pack(pack)
        self.rng = random.Random(seed)
        p = self.pack
        self.storage = Storage(db_path)
        self.analyzer = LexiconAnalyzer(p.lexicon)
        self.rules = RuleEngine(p.rules, self.rng)
        g = p.grammar
        self.grammar = Grammar(g.get("symbols", {}), self.rng,
                               penalty=g.get("repeat_penalty", 0.2), window=g.get("penalty_window", 8))
        self.planner = HumanPlanner(p.timing, self.rng)
        self.agenda = Agenda(p.persona, self.rng, realtime=realtime)
        self.life = Life(p.life, self.rng)
        self.taste = Taste(p.persona.get("taste"))
        self.profile = Profile(p.persona.get("profile"))
        self.memory = EpisodicMemory(self.storage, p.persona.get("memory"))
        self.stories = StoryBook(p.persona.get("stories"))
        self.games = Games(p.persona.get("games"), self.rng)
        self.anec = Anecdotes(p.persona.get("anecdotes"), self.rng)
        self.entrain_ttl = int(p.persona.get("entrain", {}).get("catch_ttl", 6))
        self.safety = p.persona.get("safety_say", ["嗯。"])
        self.idle_cfg = {"after_s": [40, 150, 420], "minutes_per_nudge": 1, **p.persona.get("idle", {})}
        self._lock = threading.RLock()
        # M17 trace: when on, every reply carries ``reply.debug["trace"]`` (see trace.py); purely observational
        self.trace = False
        self.trace_sink: Optional[Any] = None        # callable(dict) -> None, e.g. a JSONL writer
        self.last_trace: Dict[str, Dict[str, Any]] = {}

    # ---------------------------------------------------------------- state
    def _load(self, sid: str) -> Dict[str, Any]:
        st = self.storage.load_session(sid)
        if st is None:
            ag = self.agenda.initial_state()
            st = {"bb": {**ag, **self.life.initial_state(ag.get("time.weekday"))}, "grammar": {}, "expect": None,
                  "entrain": {}, "last_text": "", "opened": False}
        return st

    def state(self, sid: str) -> Dict[str, Any]:
        """Read-only view of the character's inner state (for debugging / UIs)."""
        st = self.storage.load_session(sid)
        return st["bb"] if st else {}

    stages = ("stranger", "acquaintance", "close")

    def _stage(self, trust: float) -> str:
        lo, hi = self.pack.persona.get("relationship", {}).get("stages", [0.35, 0.6])
        return self.stages[0] if trust < lo else self.stages[1] if trust < hi else self.stages[2]

    def _nickname(self, bb: Blackboard, st: Dict[str, Any], turn: int, text: str) -> str:
        """Once she is comfortable with you she occasionally calls you by name (never robotically often)."""
        cfg = {"min_trust": 0.45, "chance": 0.15, "cooldown": 8, **self.pack.persona.get("nickname", {})}
        name = bb.get("flag.user_name") or st.get("nick")
        if (not name or float(bb.get("self.trust", 0.0)) < cfg["min_trust"] or "@@" in text or name in text
                or turn - int(st.get("nick_last", -99)) <= cfg["cooldown"] or self.rng.random() >= cfg["chance"]):
            return text
        st["nick_last"] = turn
        if text.endswith(("？", "?")):
            return f"{name}，{text}"
        return f"{name}，{text}" if self.rng.random() < 0.6 else text.rstrip("。！，") + f"，{name}"

    # ---------------------------------------------------------------- slots
    def _slots(self, bb: Blackboard, a: Analysis, st: Dict[str, Any], turn: int) -> Dict[str, str]:
        s: Dict[str, str] = {}
        ent = a.main_entity
        if ent:
            s["entity"], s["entity_cat"] = _flip(ent.text), ent.cat
        if a.echo_adj:
            s["echo_adj"] = a.echo_adj
        word, at = st["entrain"].get("catch", (None, -99))
        if word and turn - at <= self.entrain_ttl:
            s["echo_catch"] = word
        if bb.get("mem.callback_ready"):
            s["callback_entity"] = _flip(bb.get("mem.callback_entity"))
            s["callback_cat"] = bb.get("mem.callback_cat")
        if bb.get("flag.user_name"):
            s["user_name"] = bb.get("flag.user_name")
        prof = st.get("profile") or {}
        if prof:
            facts = self.profile.facts_text(prof, bb.get("flag.user_name"))
            if facts:
                s["user_facts"] = facts
            if prof.get("pname"):
                s["user_pname"] = prof["pname"]
            if prof.get("pet"):
                s["user_pet"] = prof["pet"]
                s["user_pet_full"] = self.profile.measure(prof["pet"])
                wrong = [x for x in self.profile.pets if x != prof["pet"] and x in ("猫", "狗", "仓鼠", "兔子", "鸟", "鱼")]
                if wrong:
                    s["user_pet_wrong"] = self.rng.choice(wrong)
            if prof.get("job"):
                s["user_job"] = prof["job"]
            if prof.get("city"):
                s["user_city"] = prof["city"]
        if bb.get("user.like_obj"):
            s["like_obj"], s["like_reason"] = bb.get("user.like_obj"), bb.get("user.like_reason")
        if st.get("last_bot"):
            s["last_said"] = st["last_bot"]
        if st.get("owed"):
            s["owed_q"] = st["owed"]["q"]
        if (st.get("prev") or {}).get("text"):
            s["prev_topic_text"] = re.sub(r"[，。！？,.!?]+", " ", st["prev"]["text"]).strip()            # M16: "刚才说到哪了"
        sn = st.get("story_now")
        if sn:
            s["story_label"] = sn["label"]
            if sn.get("ago"):
                s["story_ago"] = sn["ago"]
        # M12: diary ("你昨天干嘛了"), her own storyline, and the nickname she gave you
        diary, day = st.setdefault("diary", {}), int(bb.get("life.day", 0))
        if "past_yday" in a.topics or bb.get("mem.yday"):
            s.update(self.life.past_slots(self.life.past_entry(diary, day, 1, self.agenda.weekday(bb)), "yday"))
        if "past_2day" in a.topics:
            s.update(self.life.past_slots(self.life.past_entry(diary, day, 2, self.agenda.weekday(bb)), "d2"))
        if "past_weekend" in a.topics:
            s.update(self.life.past_slots(self.life.weekend_entry(diary), "wk"))
        if "nickname_req" in a.topics and not st.get("nick"):
            st["nick"] = self._make_nick(prof)
        if st.get("nick"):
            s["user_nick"] = st["nick"]
        if bb.get("life.advice_text") and (bb.get("life.advice_pending") or bb.get("user.arc_status") == "advised"):
            s["advice_text"] = bb.get("life.advice_text")
        gn = st.get("game_now") or {}
        s.update({k: v for k, v in gn.items() if k.startswith("game_")})
        s.update({k: v for k, v in (st.get("anec_now") or {}).items() if k.startswith("anec_") and k != "anec_step"})
        s.update(self.agenda.time_slots(bb))
        s.update(self.life.slots(bb))
        s.update(self.agenda.obsession_slots(bb))
        return {k: v for k, v in s.items() if v}


    def skip_time(self, sid: str, hours: float) -> None:
        """Dev / review helper: pretend ``hours`` passed since the last message (turn log + story clock), so the next\n        ``opening()`` sees a returning user. Used by CLI scripts (``/age 30``) and tests."""
        with self._lock:
            self.storage.db.execute("UPDATE turns SET ts=ts-? WHERE session_id=?", (hours * 3600, sid))
            st = self.storage.load_session(sid)
            if st is not None:
                for story in st.get("stories", []):
                    story["ts"] -= hours * 3600
                self.storage.save_session(sid, st)

    def set_state(self, sid: str, **kv: Any) -> None:
        """Dev / review helper: force blackboard keys of a session (``/set time.minutes 1400``)."""
        with self._lock:
            st = self._load(sid)
            day = kv.pop("time.date", None)
            st["bb"].update(kv)
            if day:                                               # M14.4: "2026-05-01" moves her calendar (date + weekday)
                bb = Blackboard(st["bb"], self.agenda.bounds)
                self.agenda.set_date(bb, _datetime.date.fromisoformat(str(day)))
                st["bb"].update(bb._d)                            # Blackboard works on a copy
            self.storage.save_session(sid, st)

    def _make_nick(self, prof: Dict[str, Any]) -> str:
        """A nickname made from what she knows about the user (pet / job), else from a small pool. Kept for the session."""
        cfg = self.pack.persona.get("nickname", {})
        pool = list(cfg.get("pool") or ["搭子", "熬夜选手", "嘴硬选手"])
        facts = []
        if prof.get("pet"):
            facts.append(f"{prof['pet']}家长")
        if prof.get("job"):
            facts.append(f"{prof['job']}同学")
        return self.rng.choice(facts) if facts and self.rng.random() < 0.7 else self.rng.choice(pool)

    # ---------------------------------------------------------------- proactive messages
    def nudge(self, sid: str, idle_s: float) -> Optional[Reply]:
        """The user has been silent for ``idle_s`` seconds: maybe she says something first.

        Up to three escalating nudges ("在吗" -> "是不是睡着了" -> "那我先去忙了") per silence;
        returns None when it is not (yet) time or she already walked off. Thresholds: persona.idle.after_s.
        """
        with self._lock:
            st = self.storage.load_session(sid)
            if st is None:
                return None
            bb = Blackboard(st["bb"], self.agenda.bounds)
            level = int(bb.get("conv.nudges", 0)) + 1
            thresholds = self.idle_cfg["after_s"]
            if bb.get("conv.user_away"):          # they told her they were stepping out: no "在吗" nagging
                return None
            if bb.get("conv.gone") or level > len(thresholds) or idle_s < thresholds[level - 1]:
                return None
            self.grammar.load_state(st.get("grammar"))
            usage = self.storage.load_usage(sid)
            turn = int(bb.get("conv.turn", 0))
            self.agenda.skip(bb, max(1.0, idle_s / 60.0))
            self.life.step(bb, turn)
            bb.set("life.event", "none")
            bb.set("idle.level", level)
            bb.set("idle.seconds", int(idle_s))
            bb.set("conv.expect", st.get("expect") or "none")
            m = self.rules.select(bb, "idle", usage, turn)
            if not m:
                return None
            slots = self._slots(bb, Analysis(text=""), st, turn)
            text = self.grammar.realize(m.rule.id, m.rule.say, slots, turn)
            if not text:
                return None
            apply_effects(bb, m.rule.set, m.rule.add)
            usage.touch(m.rule, turn)
            bb.set("conv.nudges", level)
            msgs = self.planner.plan(text, {"energy": bb.get("self.energy", 0.7), "user_len": 0,
                                            "mood": bb.get("self.mood", 0.0), "trust": bb.get("self.trust", 0.0)})
            st["bb"], st["grammar"] = bb.snapshot(), self.grammar.export_state()
            self.storage.save_session(sid, st)
            self.storage.save_usage(sid, usage, [m.rule.id])
            self.storage.log_turn(sid, turn, "bot", "||".join(x.text for x in msgs), m.rule.id,
                                  meta={"nudge": level, "idle_s": int(idle_s)})
            return Reply(msgs, rule_id=m.rule.id, debug={"nudge": level, "idle_s": int(idle_s)})

    def _story_asked(self, st: Dict[str, Any], due: Dict[str, Any]) -> None:
        self.stories.mark_asked(st, due["kind"])
        st["story_asked_text"] = due.get("text", "")

    def _gap_h(self, sid: str) -> float:
        rows = self.storage.query("SELECT MAX(ts) AS ts FROM turns WHERE session_id=?", (sid,))
        return (time.time() - rows[0]["ts"]) / 3600.0 if rows and rows[0]["ts"] else 0.0

    def _wake(self, bb: Blackboard, st: Optional[Dict[str, Any]] = None) -> None:
        if st is not None:                       # M12: the day that just ended goes into her diary
            summary = self.life.close_day(bb)
            if summary:
                st.setdefault("diary", {})[str(int(bb.get("life.day", 0)))] = summary
        self.life.new_day(bb)
        bb.update({"conv.sleepy": False, "conv.sleepy_n": 0, "conv.asleep": False, "conv.slept": False,
                   "conv.asleep_pings": 0, "conv.snapped": False, "flag.ate_ans": "none"})
        if st is not None:
            st["topic_hist"] = []                # yesterday's questions are not "刚说过啦" today
            aid = bb.get("life.advised")         # M13.3: the user advised her yesterday -> she reports back (80%)
            arc = next((x for x in self.life.arcs if x["id"] == aid), None) if aid else None
            took = (arc or {}).get("took") or []
            if len(took) > 1 and took[1] and self.rng.random() < 0.8:
                bb.update({"life.advice_pending": True, "life.advice_text": took[1], "life.advised": "", "life.advice_told": aid})

    @staticmethod
    def _quote_text(text: str) -> str:
        t = re.sub(r"\s+", " ", text).strip()
        return t if len(t) <= 22 else t[:22] + "…"

    def _attach_quote(self, msgs, quoted: str, pct: int = 75) -> None:
        """M13.1 reply-to. A person who walked off mid-chat (phone ping, mum calling) and comes back answers with a
        quote of the question she is answering; so does someone replying to one line out of a burst of messages.
        Only the first real answer bubble gets it; the decision is a hash of the text (no extra rng draws, so
        seeded transcripts stay the same) and trivial one/two-character lines are never quoted."""
        q = self._quote_text(quoted)
        if len(q) < 3 or zlib.crc32(q.encode("utf-8")) % 100 >= pct:
            return
        back = max((i for i, m in enumerate(msgs) if m.kind == "away_return"), default=-1)
        for m in msgs[back + 1:]:
            if m.kind == "normal" and m.text:
                m.quote = q
                return

    def _said(self, msgs) -> list:
        """What she really said, with typos she corrected right away already fixed (for \"你刚才说啥\" quotes)."""
        out = []
        for m in msgs:
            if m.kind == "correction" and out and m.text.startswith("*"):
                right = m.text[1:]
                wrong = self.planner.typos.get(right)
                if wrong and wrong in out[-1]:
                    out[-1] = out[-1].replace(wrong, right, 1)
            elif m.kind in ("normal", "away_return") and m.text:
                out.append(m.text)
        return out

    # ---------------------------------------------------------------- API
    def opening(self, sid: str) -> Reply:
        """The character speaks first (rules in channel 'open'). For a session that already has history
        she notices that the user is back (``mem.returning`` / ``mem.gap_h``) and may call back an old topic."""
        with self._lock:
            known = self.storage.load_session(sid) is not None
            st = self._load(sid)
            self.grammar.load_state(st.get("grammar"))
            bb = Blackboard(st["bb"], self.agenda.bounds)
            usage = self.storage.load_usage(sid)
            turn = int(bb.get("conv.turn", 0))
            cb = None
            if known and turn > 0:
                rows = self.storage.query("SELECT MAX(ts) AS ts FROM turns WHERE session_id=?", (sid,))
                gap_h = (time.time() - rows[0]["ts"]) / 3600.0 if rows and rows[0]["ts"] else 0.0
                bb.set("mem.returning", True)
                bb.set("conv.reopen_turn", turn)
                bb.set("mem.gap_h", round(gap_h, 1))
                if gap_h >= float(self.pack.persona.get("memory", {}).get("new_day_after_h", 6)):
                    self._wake(bb, st)           # a different day: other gig, fresh phone, nothing earned yet, no longer sleepy
                    bb.set("mem.yday", True)
                cb = self.memory.pick_callback(sid, turn + self.memory.min_age, cold=True)
                bb.set("mem.callback_ready", cb is not None)
                if cb:
                    bb.update({"mem.callback_entity": cb["entity"], "mem.callback_cat": cb["cat"],
                               "mem.callback_sentiment": cb["sentiment"], "mem.callback_age": cb["age"]})
            due = self.stories.due(st) if (known and turn > 0) else None      # M11.4: "你上次说的面试后来怎么样了"
            st["story_now"] = due
            bb.set("mem.story_due", bool(due))
            bb.set("mem.story_kind", due["kind"] if due else "none")
            self.agenda._advance_clock(bb)
            self.life.step(bb, turn)
            bb.set("life.event", "none")
            bb.set("conv.opened", True)
            m = self.rules.select(bb, "open", usage, turn)
            a = Analysis(text="")
            slots = self._slots(bb, a, st, turn)
            text = self.grammar.realize(m.rule.id, m.rule.say, slots, turn) if m else self.safety[0]
            if m:
                apply_effects(bb, m.rule.set, m.rule.add)
                usage.touch(m.rule, turn)
                if m.rule.expect:
                    st["expect"] = m.rule.expect
                if m.rule.group == "story" and due:
                    self._story_asked(st, due)
                if m.rule.callback and cb:
                    self.memory.mark_called(sid, cb["id"], turn)
                    st["cb_entity"] = cb["entity"]
            msgs = self.planner.plan(text, {"energy": bb.get("self.energy", 0.7), "user_len": 0,
                                            "mood": bb.get("self.mood", 0.0), "trust": bb.get("self.trust", 0.0)})
            st["bb"], st["grammar"], st["opened"] = bb.snapshot(), self.grammar.export_state(), True
            self.storage.save_session(sid, st)
            self.storage.save_usage(sid, usage, [m.rule.id] if m else [])
            self.storage.log_turn(sid, turn, "bot", "||".join(x.text for x in msgs), m.rule.id if m else None)
            return Reply(msgs, rule_id=m.rule.id if m else None)

    def respond(self, sid: str, text: str) -> Reply:
        with self._lock:
            return self._respond(sid, text)

    def respond_burst(self, sid: str, texts: "list[str]") -> Reply:
        """The user sent several short messages in a row: she waits until they are done, reads them as one thought
        and answers once (the first bubble comes a little later, like someone watching the typing indicator)."""
        parts = [t.strip() for t in texts if t and t.strip()]
        if len(parts) <= 1:
            return self.respond(sid, parts[0] if parts else "")
        merged = "，".join(p.rstrip("。，,.；;") for p in parts[:-1]) + "，" + parts[-1]
        r = self.respond(sid, merged)
        if r.messages:
            r.messages[0].delay_ms += int(self.planner.burst_wait_ms * (len(parts) - 1))
            qs = [p for p in parts if self.analyzer.analyze(p).is_question and len(p) >= 4]
            if qs and not r.silent:                      # M13.1: she answers *that* one of the several lines: reply-to
                for m in r.messages:
                    m.quote = ""
                self._attach_quote(r.messages, qs[-1], pct=90)
        r.debug["burst"] = len(parts)
        return r

    def _function(self, a: Analysis, text: str, st: Dict[str, Any], prev: Optional[Dict[str, Any]], turn: int):
        """M18: classify what a short, topic-less utterance DOES to the conversation (ml.py) and, for implicit
        questions/comments about her ("那岂不是很辛苦" / "怎么就歇菜了" / "你是不是又没吃饭"), add the follow-up topic the
        thread machinery handles.  Never touches utterances the lexicon already understands (topics / reflex)."""
        a.flags["lex_ood"] = a.ood
        self._ml = ("none", 0.0)
        if a.flags.get("empty") or a.length > 18 or a.length == 0:
            return "none", 0.0, False
        if _REFLEX.match(a.text.strip()) or _LEAD_REFLEX.match(a.text.strip()):
            return "none", 0.0, False
        if _BARE_YIELD.match(a.text.strip()):
            return "back", 1.0, False
        label, p, _ = ml.shared().predict(a.text)
        self._ml = (label, p)
        t = self.taste        # preference / skill / experience / habit questions have their own exact answers
        if t.analyse(a.text, a.speech_act) or t.skill(a.text) or t.experience(a.text) or t.habit(a.text) or t.have(a.text):
            self._ml = ("none", 0.0)
            return label, p, False
        if a.flags.get("reflex") or a.topics or a.speech_act in _ML_SKIP_ACTS or label not in _ML_TOPIC or p < _ML_MIN_P[label] or a.length > _ML_MAXLEN.get(label, 18) \
                or (label in _ML_NEEDS and not _ML_NEEDS[label].search(a.text)):
            return label, p, False
        if label == "react":
            # "好辛苦啊" right after the user told THEIR OWN story is about themselves, not a comment on her
            if prev and turn - int(prev.get("turn", -99)) <= 2 and _SELF_TELL.match(prev.get("text", "")) and len(prev.get("text", "")) >= 8:
                return label, p, False
            if a.text.startswith("我") or a.speech_act in ("complain", "share") and "你" not in a.text and p < 0.85:
                return label, p, False
        if label == "why" and _WHAT_HAPPENED.search(a.text):
            label = "more"                       # "怎么回事 / 咋了" asks what happened: she tells more rather than explains a cause
        a.topics.append(_ML_TOPIC[label])
        a.flags["lex_ood"] = a.ood                   # the lexicon alone could not place it (th_yn_elliptic still wants that)
        a.ood = False
        if label in ("why", "more", "check", "doubt", "ellip", "valid", "selfq"):
            a.is_question = True
            if a.speech_act in ("ood", "chitchat", "ack", "share"):
                a.speech_act = "question"
        return label, p, True

    def _respond(self, sid: str, text: str) -> Reply:
        st = self._load(sid)
        self.grammar.load_state(st.get("grammar"))
        bb = Blackboard(st["bb"], self.agenda.bounds)
        usage = self.storage.load_usage(sid)
        tr: Optional[Dict[str, Any]] = {} if self.trace else None
        before = bb.snapshot() if tr is not None else {}

        turn = int(bb.get("conv.turn", 0)) + 1
        bb.set("conv.turn", turn)
        bb.clear_ephemeral()
        bb.set("conv.fresh_open", turn - int(bb.get("conv.reopen_turn", -99)) <= 1)   # first message after she greeted a returning user
        if bb.get("conv.asleep") and self._gap_h(sid) >= float(self.pack.persona.get("memory", {}).get("new_day_after_h", 6)):
            self._wake(bb, st)                               # she slept; it is a new day now
            bb.set("mem.yday", True)

        # 1. shallow pragmatic analysis -> blackboard
        m_lead = _LEAD_REFLEX.match(text.strip())
        lead = m_lead.group(1) if m_lead else text
        if m_lead and "你" not in lead:
            lead = "你" + lead                    # "你呢 吃的什么" = 你吃的什么
        a = self.analyzer.analyze(lead)          # M17: "你呢你有存款吗" is the question after 你呢
        prev = st.get("prev")
        func, func_p, implicit = self._function(a, text, st, prev, turn)       # M18: implicit questions / comments (ML)
        # M14: what the previous (topical) turn was about, and how long ago - rules like "你推荐一个" need that context
        bb.update({"conv.has_prev": bool(prev and prev.get("text")),
                   "conv.prev_topics": ",".join(prev["topics"]) if prev else "",
                   "conv.prev_age": turn - int(prev.get("turn", turn - 99)) if prev else 99,
                   "conv.prev_val": float(prev.get("valence", 0.0)) if prev else 0.0})
        narrative = bool(prev and turn - int(prev.get("turn", -99)) <= 2 and not re.search(r"[?？]|吗|呢|喜欢|爱|想养|养", prev.get("text", ""))
                         and re.search(r"了|又|被|把|昨天|昨晚|今天|刚才|刚", prev.get("text", "")) and prev.get("text", "")[:1] in "我他她它昨今刚又最")
        if narrative and _OPINION_Q.match(a.text.strip()):
            # M18: "你觉得呢 / 你说呢" right after the user TOLD something = "side with me", not the bounce-back "你呢"
            a.topics, a.is_question, a.speech_act, a.ood = ["fu_valid"], True, "question", False
            func, func_p, implicit = "valid", 0.9, True
            a.flags["no_reflex"] = True
        if prev and not a.flags.get("no_reflex") and _REFLEX.match(a.text.strip()) and (prev["topics"] or prev["entities"]):
            # carry the previous topic over: she answers the user's own question about herself
            rmap = self.pack.persona.get("reflex_map", {})
            a.topics = [rmap.get(t, t) for t in prev["topics"] if t != "how_are_you"]
            a.entities = [Entity(*e) for e in prev["entities"]]
            a.is_question, a.speech_act, a.ood = True, "question", False
            a.flags["reflex"] = True
        bb.update(a.to_blackboard())
        bb.update({"user.func": func, "user.func_p": round(func_p, 2), "user.implicit": implicit})
        if a.flags.get("reflex"):
            bb.set("user.text", prev["text"])            # rules that regex the text (weather_hot ...) see the original statement
            bb.set("conv.prev_valence", prev.get("valence", 0.0))
        like = None if a.flags.get("reflex") else self.taste.analyse(a.text, a.speech_act)
        if like:
            bb.update({"user.like_kind": like["kind"], "user.like_verb": like["verb"], "user.like_stance": like["stance"],
                       "user.like_obj": like["obj"], "user.like_reason": like["reason"], "user.ood": False})
        prof = st.setdefault("profile", {})
        learned = self.profile.extract(a.text, known_pet=bool(prof.get("pet")))
        for k, v in learned.items():
            prof[k] = v
            bb.set(f"flag.{k}", v)
        if a.name:
            learned["name"] = a.name
        pn = prof.get("pname")
        pet_warm = turn - int(st.get("pet_ctx", -99)) <= 3          # pets were the subject within the last few turns: "它" = the pet
        hit = bool(pn and (pn in a.text or ("它" in a.text and pet_warm)) and "pname" not in learned)
        bb.set("user.pname_hit", hit)
        bb.set("conv.pet_focus", turn - int(st.get("pet_ctx", -99)) <= 2)
        bb.set("user.pet_talk", bool(hit or (pet_warm and "它" in a.text and not a.is_question)))   # M15: "它很调皮" = about THEIR pet
        if hit or "pet" in a.topics or "cat" in a.topics or any(e.cat == "animal" for e in a.entities) or "pet" in learned:
            st["pet_ctx"] = turn   # she knows the pet's name now
        if bb.get("conv.pet_focus") and not a.is_question and a.length >= 4:
            st["pet_ctx"] = turn          # M16: still telling about their pet - the pet thread stays alive
        bb.set("user.learned", ",".join(sorted(learned)))      # job,city,... that this very turn revealed
        if like and like["kind"] == "share" and like["level"] != "meh":
            key = "likes" if like["verb"] == "pos" else "dislikes"
            lst = [x for x in prof.get(key, []) if x != like["obj"]] + [like["obj"]]
            prof[key] = lst[-5:]
        bb.set("flag.facts", bool(self.profile.facts_text(prof, bb.get("flag.user_name"))))
        # M11.4 topic calendar: something upcoming in the user's life -> noted; if they were away for a while, ask about an old one
        story = None if a.flags.get("reflex") else self.stories.extract(a.text, a.is_question)
        if story:
            self.stories.add(st, story)
        due = None if story else (self.stories.due(st) if self._gap_h(sid) >= self.stories.min_gap_h else None)
        st["story_now"] = ({"label": story["label"], "kind": story["kind"]} if story else due)
        bb.set("user.story", story["kind"] if story else "none")
        bb.set("mem.story_due", bool(due))
        bb.set("mem.story_kind", due["kind"] if due else "none")
        if "arc_q" in a.topics:                 # M12: \"房租后来怎么样了\" -> which of her stories is meant?
            bb.set("user.arc_status", self.life.arc_status(bb, a.text))
        if "weekday_q" in a.topics:             # M13: "今天周几 / 是不是周五了 / 明天周几"
            wc = weekday_claim(a.text, self.agenda.weekday(bb))
            bb.update({"user.wd_which": wc["which"], "user.wd_claim": wc["claim"]})
        if "advise_her" in a.topics:            # M13.3: \"你该跟房东谈谈\" -> she may take it on board (her story follows later)
            bb.set("user.advice_took", "yes" if self.life.advice_target(bb, a.text) else "no")
        skill = None if (a.flags.get("reflex") or like) else self.taste.skill(a.text)
        if skill:                       # "你会唱歌吗": consistent per object (taste.py), note carried in like_reason
            bb.update({"user.skill_level": skill["level"], "user.like_obj": skill["obj"], "user.like_reason": skill["note"],
                       "user.ood": False})
        exp = None if (a.flags.get("reflex") or like or skill) else self.taste.experience(a.text)
        if exp:                         # M14.2 "你吃过海底捞吗": consistent per object (taste.experience)
            bb.update({"user.exp_level": exp["level"], "user.like_obj": exp["obj"], "user.like_reason": exp["note"],
                       "user.ood": False})
        habit = None
        if not (a.flags.get("reflex") or like or skill or exp) and set(a.topics) <= {"money", "hobby"}:      # M16: "你平时看电影吗 / 你有存款吗"
            habit = self.taste.habit(a.text) or self.taste.have(a.text)
        if habit:
            bb.update({"user.exp_level": habit["level"], "user.like_obj": habit["obj"], "user.like_reason": habit["note"],
                       "user.ood": False, "user.is_question": True})
        norm = a.text.lower()
        bb.set("user.repeat", bool(norm) and norm == st.get("last_text") and not a.flags.get("empty"))
        # M11.2: how many times was this very topic asked in the last few turns (reflex "你呢" does not count)
        rp = self.pack.persona.get("repeat", {})
        real_topics = [t for t in a.topics if t not in rp.get("ignore_topics", [])]
        prim = "+".join(sorted(real_topics)) if real_topics else None       # M17: the whole topic set, so "爸妈做什么" and "他们知道吗" are not "the same question"
        if prim is None and (like or skill or exp):
            prim = "like:" + (like or skill or exp)["obj"]              # "你喜欢猫吗" x3 is the same question although it has no topic
        countable = bool(prim) and not a.flags.get("reflex") and (
            a.is_question or any(t in rp.get("always_topics", []) for t in real_topics) or prim.startswith("like:"))
        hist = st.setdefault("topic_hist", [])
        win = int(rp.get("window", 8))
        again = sum(1 for t, tp in hist if tp == prim and 1 <= turn - t <= win) if countable else 0
        bb.set("user.topic_repeat", again)
        if countable:
            hist.append([turn, prim])
            st["topic_hist"] = hist[-12:]
        cold = (a.speech_act == "ack" and not a.flags.get("laugh")) or (a.length <= 3 and not a.is_question and a.speech_act not in ("bye", "greet", "thanks"))
        bb.set("conv.cold_streak", int(bb.get("conv.cold_streak", 0)) + 1 if cold else 0)
        bb.set("conv.qa_streak", int(bb.get("conv.qa_streak", 0)) + 1 if a.is_question else 0)      # M17: consecutive questions from the user
        bb.set("conv.gone_prev", bool(bb.get("conv.gone", False)))   # she walked off because the user was silent
        bb.set("conv.gone", False)
        bb.set("conv.away_prev", bool(bb.get("conv.user_away")) and "user_brb" not in a.topics)   # the user is back from "去洗个澡"
        bb.set("conv.pinged_prev", int(bb.get("conv.nudges", 0)) > 0)      # M19: she pinged (在吗?) and this is the user's first message since
        bb.set("conv.nudges", 0)
        bb.set("conv.recalled_prev", bool(bb.get("conv.recalled", False)))   # did she delete a message last turn?
        bb.set("conv.prev_act", bb.get("conv.last_act", "none"))
        # M17 owed question: she asked something, the user answered with a question of their own (or ignored it) -> she may come back to it
        clause = ([c for c in (st.get("last_bot") or "").split() if c] or [""])[-1]
        she_q = (4 <= len(clause) <= 14 and not clause.startswith("我") and clause not in ("你呢", "那你呢")
                 and bool(re.search(r"(吗|呢|吧)$|什么|哪|怎么|为什么|多少|谁|几|有没有|是不是|要不要|还是", clause)))
        if she_q and bb.get("conv.last_bot_turn") == turn - 1:
            if a.is_question and "你" in a.text and not a.flags.get("reflex"):
                st["owed"] = {"q": clause, "turn": turn}
            elif a.speech_act not in ("bye", "greet", "thanks") and not a.is_question and a.length >= 2:
                st.pop("owed", None)                      # they answered (or at least said something about it)
        ow0 = st.get("owed")
        if ow0 and turn > int(ow0["turn"]) and not a.is_question and a.length >= 6 and a.speech_act not in ("bye", "greet", "thanks", "insult"):
            st.pop("owed", None)                          # a real statement later = they moved on / answered
        ow = st.get("owed") or {}
        bb.update({"conv.owed": bool(ow) and turn - int(ow.get("turn", -99)) <= 12, "conv.owed_age": turn - int(ow["turn"]) if ow else -1})
        bb.set("conv.expect", st.get("expect") or "none")
        st["expect"] = None
        # M13 二选一: she proposes / continues / ends the little game (rules/m13.yaml consume user.game_step)
        st["game_now"], step = {}, "none"
        if self.games.enabled and "game_invite" in a.topics:
            st["game_now"] = self.games.start(st)
        elif bb.get("conv.expect") == "game_choice":
            if "game_stop" in a.topics:
                self.games.stop(st)
                step = "stop"
            elif (not a.is_question or a.length <= 4) and a.speech_act not in ("bye", "greet", "insult", "probe_bot"):
                st["game_now"] = self.games.answer(st)
        bb.set("user.game_step", st["game_now"].get("step", step) if st["game_now"] else step)
        # M13 anecdotes: she tells a story when asked, and continues it on \"后来呢\" (rules/m13.yaml read user.anec_step)
        st["anec_now"] = {}
        kind = next((t[5:] for t in a.topics if t.startswith("anec_") and t != "anec_more" and self.anec.has(t[5:])), None)
        if kind and a.speech_act != "bye":
            st["anec_now"] = self.anec.tell(st, kind)
        elif bb.get("conv.expect") == "anec_follow" and "anec_more" in a.topics:
            if re.match(r"^(哈+|啊|诶|哇)?[ ,，]*(真的假的|真的吗|真的假|真的啊|不会吧|骗人的?吧?|不是吧)[?？!！~ ]*$", a.text.strip()):
                st["anec_now"] = {"anec_step": "real"}          # M16: \"真的假的\" is a reaction, it must not use up the story's second beat
            else:
                st["anec_now"] = self.anec.more(st)
        bb.set("user.anec_step", st["anec_now"].get("anec_step", "none"))
        bb.set("user.anec_really", bool(st["anec_now"]) and "真的" in a.text)
        rep = None if story else self.stories.close_if_reported(st, a.text)      # M12: they told her the result unasked
        if rep:                                       # (overrides a stale expectation such as callback_answer: they changed the subject)
            st["story_now"] = {"label": rep["label"], "kind": rep["kind"]}
            bb.set("conv.expect", "story_answer")                                 # -> story_answer_pos/neg/neutral
            self.memory.mark_text_called(sid, a.text)
        # did the user answer the callback, or start something new?
        cb_prev = st.get("cb_entity") or ""
        bb.set("user.new_topic", bool(a.entities) and not (cb_prev and cb_prev in a.text))
        if a.name:
            bb.set("flag.user_name", a.name)
        if a.echo_catch:
            st["entrain"]["catch"] = [a.echo_catch, turn]

        # 2. episodic memory: remember first, then see if something is due for a callback
        self.memory.remember(sid, turn, a)
        if "advise_her" in a.topics:             # the user is advising HER: "房东那事有进展吗" would turn it around
            self.memory.mark_text_called(sid, a.text)
        if bb.get("conv.expect") == "story_answer":       # the user is answering "后来怎么样了": the calendar owns this topic now
            self.memory.mark_text_called(sid, a.text + " " + st.get("story_asked_text", ""))
        cb = self.memory.pick_callback(sid, turn, cold=bb.get("conv.cold_streak", 0) >= 1)
        bb.set("mem.callback_ready", cb is not None)
        bb.set("mem.callback_due", bool(cb and cb["due"]))
        if cb:
            bb.update({"mem.callback_entity": cb["entity"], "mem.callback_cat": cb["cat"],
                       "mem.callback_sentiment": cb["sentiment"], "mem.callback_age": cb["age"]})

        # 3. private agenda: patience / trust / mood, clock, obsession
        self.agenda.step(bb)
        self.life.step(bb, turn)
        bb.set("user.arc_relate", "arc_q" not in a.topics and self.life.arc_relates(bb, a.topics))
        stage = self._stage(float(bb.get("self.trust", 0.0)))
        bb.set("conv.stage_up", bool(bb.get("conv.stage") and stage != bb.get("conv.stage") and
                                     self.stages.index(stage) > self.stages.index(bb.get("conv.stage"))))
        bb.set("conv.stage", stage)
        gentle = a.sentiment == "neg" and a.speech_act in ("complain", "share", "chitchat", "ack") and "fu_feel" not in a.topics
        # emotional focus: when the user is hurting she stays with them for a few turns (no jokes about her own
        # day, no phone pings, no agenda asides): conv.sad_turns counts down, rules/rev2.yaml listens.
        asking_her = a.is_question and "我" not in a.text      # M17: "为什么分手" asked about HER is not the user hurting
        hurting = "fu_feel" not in a.topics and not asking_her and (a.sentiment == "neg" and (a.valence <= -1.5 or "love" in a.topics)) or "self_blame" in a.topics or "fired_user" in a.topics
        sad = int(bb.get("conv.sad_turns", 0))
        sad = 4 if hurting else max(0, sad - 1)
        bb.set("conv.sad_turns", sad)
        # delayed care: remember that the user was hurting; a few turns later (or next visit) she asks if it got better
        neg_streak = int(bb.get("conv.neg_streak", 0)) + 1 if a.sentiment == "neg" else 0
        bb.set("conv.neg_streak", neg_streak)
        if hurting and (neg_streak >= 2 or "love" in a.topics or "self_blame" in a.topics or "fired_user" in a.topics):   # sustained distress, not one grumble
            bb.update({"conv.care_pending": True, "conv.hurt_turn": turn})
        bb.set("conv.care_age", turn - int(bb.get("conv.hurt_turn", turn)) if bb.get("conv.care_pending") else 0)
        # repair: her own bad state (hungry / dead phone / money worries) made her curt -> apologise once it passes
        own_cause = float(bb.get("life.hunger", 0)) > 0.7 or float(bb.get("life.battery", 100)) < 15 or float(bb.get("self.money_stress", 0)) > 0.75
        if float(bb.get("self.mood", 0)) < -0.3 and own_cause and a.speech_act not in ("insult",) and a.sentiment != "neg":
            bb.set("conv.snapped", True)
        # M14 narrative listening: the user is telling something that happened to them (statements, first person,
        # several turns in a row). From the 2nd turn on she only listens - no phone pings, no asides about her own
        # storyline, no unrelated callbacks - and rules/m14.yaml answers the *content* instead of "然后呢".
        cont = int(bb.get("conv.telling_n", 0)) >= 1          # already mid-story: "好想带回家" (no "我") still continues it
        telling = (not a.is_question and not a.flags.get("reflex")
                   and ((a.length >= 6 and "我" in a.text and a.speech_act in ("ood", "chitchat", "share", "complain"))
                        or (cont and a.length >= 4 and a.speech_act in ("ood", "chitchat", "share", "complain", "ack")))
                   and not bb.get("conv.away_prev") and not bb.get("conv.user_away") and "user_brb" not in a.topics)
        tn = int(bb.get("conv.telling_n", 0)) + 1 if telling else 0
        bb.update({"conv.telling_n": tn, "user.telling": telling})
        listening = tn >= int(self.pack.persona.get("listen", {}).get("quiet_after", 2))
        # M14.3 the user comforted / cheered her: remember when, she reports back later (m14_comfort_report)
        if "comfort_her" in a.topics or "cheer_her" in a.topics:
            bb.set("conv.comfort_turn", turn)
        ct = bb.get("conv.comfort_turn")
        bb.set("conv.comfort_age", turn - int(ct) if ct is not None else -1)
        # venting: for a few turns after the user complains she neither walks off nor adds her own asides
        vent = 3 if gentle else max(0, int(bb.get("conv.vent", 0)) - 1)
        # M16 trouble mode: the user is bringing up THEIR OWN problem (job hunt, fight with a friend, \"我是不是不行\"):
        # she stays on it for several turns - no phone pings, no asides about her rent / client, no unrelated callbacks.
        trig = bool({"trouble", "doubt_me", "fight_ev", "reconcile_q", "blame_other"} & set(a.topics))
        tr_prev = int(bb.get("conv.trouble", 0))
        if trig:
            bb.set("conv.trouble_t0", turn)
        alive = turn - int(bb.get("conv.trouble_t0", -99)) <= 7          # a story is kept alive while they keep telling it, but not forever
        trouble = int(self.pack.persona.get("listen", {}).get("trouble_turns", 5)) if trig else (
            max(tr_prev - 1, 2) if (tr_prev > 0 and telling and alive) else max(0, tr_prev - 1))
        bb.set("conv.trouble", trouble)
        vent = max(vent, trouble)
        bb.set("conv.vent", vent)
        honest = 4 if a.speech_act == "probe_bot" else max(0, int(bb.get("conv.honest", 0)) - 1)
        bb.set("conv.honest", honest)                       # she is being straight with the user: no "我妈来电话了" mid-answer
        fc = self.pack.persona.get("focus", {})
        crush = int(fc.get("crush_turns", 8)) if set(a.topics) & set(fc.get("crush_topics", [])) else max(0, int(bb.get("conv.crush", 0)) - 1)
        bb.set("conv.crush", crush)

        # M15 conversation thread. If the user is still on the topic she just answered (short follow-ups like
        # \"为什么 / 然后呢 / 好看吗\", or the same topic again), she stays on it: no unrelated asides, pulls, phone pings
        # or callbacks, and a follow-up about her last answer is answered from that rule's ``follow`` lines.
        th = st.get("thread") or {}
        t_age = turn - int(th.get("turn", -99))
        fu_kind = None
        for t in a.topics:                  # the first real topic decides ("你为什么不回我" is you_silent, not a follow-up)
            if t in _FU_KIND:
                fu_kind = _FU_KIND[t]
                break
            if t not in ("me_too", "anec_more"):      # anec_more is just \"后来呢\"-ish wording; the follow-up kind decides
                break
        bare = False
        _fresh_more = [l for l in (th.get("follow", {}).get("more") or []) if l not in (th.get("used") or {}).get("more", []) and not _DEAD_END.match(l)]
        if (fu_kind is None and a.speech_act == "ack" and a.length <= 4 and _BACKCHANNEL.match(a.text.strip()) and _fresh_more and t_age <= 2
                and bb.get("conv.expect") in (None, "none") and not (bb.get("conv.sleepy") or bb.get("conv.asleep") or sad or vent)
                and float(bb.get("self.energy", 0.7)) > 0.3
                and self.rng.random() < 0.7):
            fu_kind, bare = "more", True              # M17: 嗯/哈哈 after her answer = backchannel; she adds the next bit of the same topic
        prev_ok = bool(prev) and int(bb.get("conv.prev_age", 99)) <= 3
        same_topic = bool(prev_ok and set(a.topics) & set(prev["topics"]) - {"how_are_you"})
        fragment = not a.topics and not a.entities and a.length <= 8 and "我" not in a.text and a.speech_act not in ("bye", "greet", "insult", "probe_bot", "thanks")
        deictic = not a.topics and bool(re.search(r"^(那|这|它|他|她)|那个|这个|刚才|你说的|你刚说", a.text))   # "那个导演是谁" refers back
        if not deictic and pet_warm and not a.is_question and not a.topics and a.speech_act not in ("bye", "greet", "insult", "probe_bot"):
            deictic = True                                   # M16: they are still telling about THEIR pet ("我养了三年了")
        focus = bool((prev_ok or t_age <= 3) and int(bb.get("conv.cold_streak", 0)) < 2 and not bb.get("conv.away_prev") and not bb.get("mem.story_due") and a.speech_act not in ("bye", "greet", "insult", "probe_bot")
                     and (fu_kind or same_topic or fragment or deictic or a.flags.get("reflex")))
        follow_line = follow_raw = None
        hit = False
        if fu_kind and t_age <= 3 and bb.get("conv.expect") not in _NO_FOLLOW_EXPECT:
            lines = [x for x in (th.get("follow") or {}).get(fu_kind, [])]
            if lines:
                used = (th.get("used") or {}).get(fu_kind, [])
                if bare:
                    lines = [l for l in lines if not _DEAD_END.match(l)]       # "没有然后…" answers 然后呢, not 哦
                fresh = [x for x in lines if x not in used]
                follow_line, hit = self.rng.choice(fresh or lines), True
                follow_raw = follow_line
                if not fresh and fu_kind in ("why", "howmuch", "what", "eval", "how", "end", "more"):                       # asked the same thing again: she repeats herself, a bit put out
                    pre = self.pack.persona.get("repeat", {}).get("prefixes") or ["刚说过啦，"]
                    follow_line = self.rng.choice(pre) + follow_line
        bb.update({"conv.focus": focus, "thread.age": t_age, "thread.rule": th.get("rule", ""), "thread.hit": hit,
                   "user.fu": fu_kind or "none"})

        # 4. rule selection (main channel, then optional append channel)
        touched = []
        match = self.rules.select(bb, "main", usage, turn)
        if match and match.rule.id == "catchall" and not implicit:
            # M18 safety net: a lexicon topic matched but no rule can answer it ("是认真的吗" = anec_more) -> let a confident ML reading take over
            lab, lp = self._ml
            if (lab in _ML_TOPIC and lp >= _ML_MIN_P[lab] + 0.1 and a.length <= _ML_MAXLEN.get(lab, 18) and (lab not in _ML_NEEDS or _ML_NEEDS[lab].search(a.text)) and a.speech_act not in _ML_SKIP_ACTS
                    and not a.flags.get("reflex") and not (lab == "react" and a.text.startswith("我"))):
                if lab == "why" and _WHAT_HAPPENED.search(a.text):
                    lab = "more"
                tp = _ML_TOPIC[lab]
                a.topics.append(tp)
                a.ood = False
                if lab in ("why", "more", "check", "doubt", "ellip", "valid", "selfq"):
                    a.is_question = True
                bb.update({"user.topics": list(a.topics), "user.ood": False, "user.is_question": a.is_question,
                           "user.fu": _FU_KIND.get(tp, "none"), "user.implicit": True, "user.func": lab})
                m2 = self.rules.select(bb, "main", usage, turn)
                if m2 and m2.rule.id != "catchall":
                    match = m2
                    implicit = True
        rule = match.rule if match else None
        rule_id = rule.id if rule else "_safety"
        if tr is not None:
            tr["main"] = self.rules.explain(bb, "main", usage, turn)
            tr["bb"] = {k: v for k, v in bb.snapshot(False).items() if isinstance(v, (str, int, float, bool)) or v is None}
        slots = self._slots(bb, a, st, turn)
        if follow_line:
            merged = {**(th.get("slots") or {}), **slots}
            slots["follow_line"] = re.sub(r"\{(\w+)\}", lambda m: merged.get(m.group(1), ""), follow_line)
        used_cb = False
        parts = []
        if rule:
            apply_effects(bb, rule.set, rule.add)
            usage.touch(rule, turn)
            touched += [rule.id] + ([f"g:{rule.group}"] if rule.group else [])
            st["expect"] = rule.expect
            used_cb |= rule.callback
            if rule.group == "story" and due:
                self._story_asked(st, due)
            if not rule.silent:
                parts.append(self.grammar.realize(rule.id, rule.say, slots, turn))
                if parts[0] and rule.expect is None and not rule.no_append:
                    parts[0] = self._nickname(bb, st, turn, parts[0])
                if (parts[0] and bb.get("user.topic_repeat") == 1 and "again" not in rule.id
                        and rule.id not in ("repeat_input", "topic_repeat_protest") and rp.get("prefixes")
                        and self.rng.random() < float(rp.get("prefix_chance", 0.7))):
                    parts[0] = self.rng.choice(rp["prefixes"]) + parts[0]       # "刚说过啦，" + the answer
        if not parts or not parts[0]:
            if not (rule and rule.silent):
                parts = [self.rng.choice(self.safety)]
        # 4b. life interruption (phone pings, mum calls ...): she leaves, comes back, THEN answers
        interrupt_id = None
        if parts and not (rule and rule.silent):
            care_hot = bool(bb.get("conv.care_pending")) and int(bb.get("conv.care_age", 99)) <= 10      # M17: the user was hurting a moment ago
            held = [n for n, v in (("sad", sad), ("vent", vent), ("honest", honest), ("listening", listening), ("focus", focus), ("care", care_hot)) if v]
            im = self.rules.select(bb, "interrupt", usage, turn) if not held else None   # no "来单了" in the middle of heartbreak
            if tr is not None:
                tr["interrupt"] = {"held_by": held, **(self.rules.explain(bb, "interrupt", usage, turn, top=3, near=0) if not held else {})}
            if im:
                itext = self.grammar.realize(im.rule.id, im.rule.say, slots, turn)
                if itext:
                    apply_effects(bb, im.rule.set, im.rule.add)
                    usage.touch(im.rule, turn)
                    touched += [im.rule.id]
                    parts.insert(0, itext)
                    interrupt_id = im.rule.id
        append_id = None
        if tr is not None and rule:
            gate = [n for n, v in (("silent", rule.silent), ("rule.no_append", rule.no_append), ("rule.expect", bool(rule.expect)),
                                   ("interrupted", bool(interrupt_id)), ("sad", sad), ("vent", vent), ("crush", crush),
                                   ("honest", honest), ("cold_off", int(bb.get("conv.cold_streak", 0)) >= 6), ("ood+focus", rule.id.startswith("ood_") and focus)) if v]
            tr["append"] = {"closed_by": gate}
        if (rule and not rule.silent and not rule.no_append and not rule.expect and not interrupt_id and not sad and not vent and not crush and not honest and int(bb.get("conv.cold_streak", 0)) < 6      # M19: a partner who has said 嗯/哦 six times in a row is not pelted with more topics
                and not (rule.id.startswith("ood_") and focus)):
            ex = [rule.group] if rule.group else []
            content = bool(a.topics or a.entities)
            telling_like = not a.is_question and a.length >= 5 and a.speech_act in ("share", "chitchat", "ood", "complain")
            no_cb = (content and not a.is_question) or telling_like     # they are telling you something: no "对了你之前说的…"
            substantive = content and rule.specificity >= 2.5          # a real, topical answer (not entity_* small talk)
            if focus:
                only = _ASIDE_OK_GROUPS
            elif a.is_question or substantive:
                only = (_ASIDE_OK_ENGAGED if not substantive else _ASIDE_OK_ENGAGED[:5])      # M17: no unrelated callback after answering...
                if int(bb.get("conv.qa_streak", 0)) >= 3 and not no_cb and not substantive:
                    only += ("callback",)                                                      # ...unless it is a pure Q&A ping-pong: then she takes the initiative
            elif listening:
                only = ("milestone",)
            else:
                only = None
                if no_cb:
                    ex.append("callback")            # never \"对了你之前说的…\" while they are telling you about something new
                    ex += ["aside", "agenda", "progress", "body", "dawn", "owed"]     # M16: and no aside about her own day while they tell something
            am = self.rules.select(bb, "append", usage, turn, exclude_groups=ex, only_groups=only)   # M14/M15: quiet while they talk
            if tr is not None:
                tr["append"].update({"mode": ("focus" if focus else "engaged" if (a.is_question or substantive) else "listening" if listening else "open"),
                                     "only": list(only) if only is not None else None, "exclude": sorted(set(ex)), "no_cb": bool(no_cb),
                                     **self.rules.explain(bb, "append", usage, turn, exclude_groups=ex, only_groups=only, top=4, near=2)})
            if am:
                atext = self.grammar.realize(am.rule.id, am.rule.say, slots, turn)
                if atext:
                    apply_effects(bb, am.rule.set, am.rule.add)
                    usage.touch(am.rule, turn)
                    touched += [am.rule.id] + ([f"g:{am.rule.group}"] if am.rule.group else [])
                    st["expect"] = am.rule.expect or st["expect"]
                    used_cb |= am.rule.callback
                    if am.rule.group == "story" and due:
                        self._story_asked(st, due)
                    parts.append(atext)
                    append_id = am.rule.id
                    if append_id == "m17_owed_return":
                        st.pop("owed", None)
        if used_cb and cb:
            self.memory.mark_called(sid, cb["id"], turn)
            st["cb_entity"] = cb["entity"]

        silent = bool(rule and rule.silent)
        msgs = [] if silent else self.planner.plan("||".join(p for p in parts if p), {
            "user_len": a.length, "energy": bb.get("self.energy", 0.7),
            "patience": bb.get("self.patience", 0.7), "busy": bb.get("life.on_gig", False),
            "mood": bb.get("self.mood", 0.0), "trust": bb.get("self.trust", 0.0), "gentle": gentle or bool(honest) or vent > 0,
            "weighty": bool(hurting or sad or honest or crush),
            "no_sticker": bool(listening or trouble or vent or sad or hurting)})   # M17: no 狗头 while they confide something heavy        # M11.5: hesitation is likelier when it matters
        bb.set("conv.recalled", any(m.kind == "recall" for m in msgs))
        if interrupt_id and msgs and not silent and a.text and (a.is_question or a.length >= 6):
            self._attach_quote(msgs, a.text)             # she left for a moment: the answer quotes what she was asked

        # 5. persist
        bb.set("conv.last_act", a.speech_act)
        st["last_text"] = norm
        weak = ("zaima", "time", "me_too", "ask_opinion", "tease_guess", "followup_q", "really_q")       # carry no subject of their own
        keep = [t for t in a.topics if t not in weak and t not in _FU_KIND]
        if not a.flags.get("reflex") and (a.topics or a.entities) and a.speech_act not in ("bye", "greet", "insult"):
            if keep or a.entities or not st.get("prev"):
                st["prev"] = {"topics": keep, "entities": [[e.text, e.cat, e.weight, e.pos] for e in a.entities],
                              "valence": a.valence, "text": a.text[:40], "turn": turn}
            elif a.topics and a.topics[0] in _FU_KIND or a.topics[0] in weak:
                st["prev"]["turn"] = turn                 # a follow-up keeps the subject it follows alive
        elif (not a.flags.get("reflex") and a.sentiment == "neg" and a.speech_act in ("complain", "share")
              and not a.is_question):         # M14: "今天好累啊" -> "你呢" means "are you tired too", not an older topic
            st["prev"] = {"topics": ["feel_neg"], "entities": [], "valence": a.valence, "text": a.text[:40], "turn": turn}
        if (rule and not rule.silent and not rule.id.startswith(("ood_", "th_")) and rule.id != "catchall"
                and (a.topics or a.entities or rule.follow)):
            st["thread"] = {"rule": rule.id, "turn": turn, "follow": rule.follow,
                            "slots": {k: slots[k] for k in ("like_obj", "like_reason", "entity", "user_pname", "gig_label", "doing") if k in slots}}      # a new topical answer = a new thread
        elif rule and rule.id.startswith("th_") and st.get("thread"):
            st["thread"]["turn"] = turn                                                  # answering a follow-up keeps it alive
            if hit and fu_kind and rule.id == "th_follow_hit":
                st["thread"].setdefault("used", {}).setdefault(fu_kind, []).append(follow_raw)          # said once: next time another line
        said = self._said(msgs)
        last_b = said[-1] if said else ""          # M15: did she just ask something? short answers ("有啊/没有/还行") bind to it
        bb.set("conv.she_asked", ("open" if re.search(r"什么|哪|怎么|为什么|多少|谁|几|如何|怎样", last_b) else "yn")
               if re.search(r"[？?]\s*$|(吗|呢|吧|什么|哪里|哪个|怎么样|怎么了|咋了|多少|谁|几点|为啥)\s*$", last_b) else "none")
        if said:
            bb.set("conv.last_bot_turn", turn)
            st["last_bot"] = re.sub(r"[，。！？,.!?]+", " ", said[-1]).strip()[:24]   # no commas: the planner would split the quote
        st["bb"], st["grammar"] = bb.snapshot(), self.grammar.export_state()
        self.storage.save_session(sid, st)
        self.storage.save_usage(sid, usage, touched)
        self.storage.log_turn(sid, turn, "user", text, meta={"act": a.speech_act, "sent": a.sentiment})
        self.storage.log_turn(sid, turn, "bot", "||".join(m.text for m in msgs) or "(silent)", rule_id,
                              meta={"append": append_id, "interrupt": interrupt_id})
        debug = {
            "score": match.score if match else 0, "runners_up": match.runners_up if match else [],
            "patience": round(bb.get("self.patience", 0), 2), "trust": round(bb.get("self.trust", 0), 2),
            "mood": round(bb.get("self.mood", 0), 2), "obsession": bb.get("self.obsession"),
            "fired": bb.get("agenda.fired")}
        if tr is not None:
            debug["trace"] = self._finish_trace(tr, sid, turn, text, a, bb, before, st, rule, match, append_id, interrupt_id, msgs, slots,
                                                {"focus": focus, "telling": telling, "listening": listening, "vent": vent, "trouble": trouble,
                                                 "sad": sad, "honest": honest, "crush": crush, "hurting": hurting, "gentle": gentle,
                                                 "fu_kind": fu_kind, "fu_hit": hit, "same_topic": same_topic, "fragment": fragment,
                                                 "deictic": deictic, "thread_age": t_age, "thread_rule": th.get("rule", "")})
        return Reply(msgs, silent=silent, rule_id=rule_id, append_id=append_id, interrupt_id=interrupt_id, analysis=a, debug=debug)

    def _finish_trace(self, tr, sid, turn, text, a, bb, before, st, rule, match, append_id, interrupt_id, msgs, slots, ctx) -> Dict[str, Any]:
        """M17: assemble the per-turn trace (what she understood, which state she was in, which rules competed, what changed)."""
        after = bb.snapshot()
        delta = {}
        for k, v in after.items():
            o = before.get(k)
            if o != v and not (isinstance(v, float) and isinstance(o, (int, float)) and abs(v - o) < 0.005):
                if k.startswith(("conv.turn", "time.", "conv.prev_", "thread.", "conv.has_prev")) or k in (
                        "conv.last_act", "life.last_min", "life.battery", "life.hunger", "self.energy", "conv.fresh_open"):
                    continue
                if o is None and v in (False, 0, 0.0, "", "none"):
                    continue
                delta[k] = [o, v] if isinstance(v, (str, int, float, bool)) or v is None else "…"
        tr.update({
            "kind": "turn", "sid": sid, "turn": turn, "user": text,
            "nlu": {"act": a.speech_act, "sent": a.sentiment, "valence": round(a.valence, 2), "topics": list(a.topics),
                    "entities": [e.text for e in a.entities], "ood": a.ood, "question": a.is_question, "len": a.length,
                    "flags": {k: v for k, v in a.flags.items() if v}},
            "ctx": {**ctx, "expect_in": bb.get("conv.expect"), "prev_topics": bb.get("conv.prev_topics"),
                    "prev_age": bb.get("conv.prev_age"), "stage": bb.get("conv.stage"),
                    "she_asked_prev": before.get("conv.she_asked")},
            "main_pick": {"id": rule.id if rule else "_safety", "score": round(match.score, 2) if match else 0,
                          "group": rule.group if rule else None, "expect": rule.expect if rule else None,
                          "source": rule.source if rule else None},
            "append_id": append_id, "interrupt_id": interrupt_id,
            "slots": {k: v for k, v in slots.items() if k in ("entity", "echo", "like_obj", "follow_line", "callback_entity", "doing", "user_pname")},
            "bubbles": [{"kind": m.kind, "text": m.text, "delay_ms": m.delay_ms, "typing_ms": m.typing_ms,
                         **({"quote": m.quote} if m.quote else {}), **({"hesitate_ms": m.hesitate_ms} if m.hesitate_ms else {})} for m in msgs],
            "state": {"patience": round(bb.get("self.patience", 0), 2), "trust": round(bb.get("self.trust", 0), 2),
                      "mood": round(bb.get("self.mood", 0), 2), "energy": round(bb.get("self.energy", 0), 2),
                      "battery": bb.get("life.battery"), "hunger": round(float(bb.get("life.hunger", 0)), 2)},
            "state_delta": delta,
            "next_expect": st.get("expect"),
        })
        self.last_trace[sid] = tr
        if self.trace_sink:
            self.trace_sink(tr)
        return tr
