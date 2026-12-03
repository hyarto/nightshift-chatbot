"""Topic calendar (M11.4): remember the *upcoming things* the user mentioned (an interview tomorrow, a confession
this weekend, mum coming over ...) and ask how it went when they come back on another day.

Pure data-driven: kinds / time words live in persona.yaml (`stories`). State lives in the session dict
(`st["stories"]`), so it survives restarts like the rest of the session.
"""
from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional


class StoryBook:
    def __init__(self, cfg: Optional[Dict[str, Any]] = None) -> None:
        cfg = cfg or {}
        self.kinds = [(k["id"], k["label"], re.compile(k["pat"])) for k in cfg.get("kinds", [])]
        self.time_re = re.compile(cfg.get("time_pat", "(?!)"))
        self.intent_re = re.compile(cfg.get("intent_pat", "(?!)"))
        self.past_re = re.compile(cfg.get("past_pat", "(?!)"))
        self.min_gap_h = float(cfg.get("min_gap_h", 6))
        self.max_age_d = float(cfg.get("max_age_days", 14))
        self.keep = int(cfg.get("keep", 5))
        # M16 "ongoing" situations (a fight with a friend, a job hunt): no future time word needed, closed by a resolution word
        self.ongoing = [(k["id"], k["label"], re.compile(k["pat"])) for k in cfg.get("ongoing", [])]
        self.resolved_re = re.compile(cfg.get("resolved_pat", "(?!)"))

    # ------------------------------------------------------------ extraction
    def extract(self, text: str, is_question: bool = False) -> Optional[Dict[str, Any]]:
        """A story needs: a known kind + (a time word or an intent word) + no 'already happened' marker."""
        if text and not is_question and not self.resolved_re.search(text) and not re.search(r"[他她它]们?[在正]", text):
            for kid, label, pat in self.ongoing:
                if pat.search(text):
                    return {"kind": kid, "label": label, "text": text[:30]}
        if not text or "我" not in text and not self.time_re.search(text):
            return None
        if self.past_re.search(text):
            return None
        if is_question and "我" not in text:                 # "你面试过吗" is about her, not the user's plan
            return None
        if not (self.time_re.search(text) or self.intent_re.search(text)):
            return None
        for kid, label, pat in self.kinds:
            if pat.search(text):
                return {"kind": kid, "label": label, "text": text[:30]}
        return None

    # ------------------------------------------------------------ book keeping
    def add(self, st: Dict[str, Any], story: Dict[str, Any], now: Optional[float] = None) -> None:
        now = time.time() if now is None else now
        book: List[Dict[str, Any]] = st.setdefault("stories", [])
        for s in book:                                        # same kind within half a day = same story, refreshed
            if s["kind"] == story["kind"] and now - s["ts"] < 12 * 3600 and not s.get("asked"):
                s.update(text=story["text"], ts=now)
                return
        book.append({**story, "ts": now, "asked": False})
        st["stories"] = book[-self.keep:]

    def close_if_reported(self, st: Dict[str, Any], text: str) -> Optional[Dict[str, Any]]:
        """The user volunteers how it went (\"我昨天面试 还行\") without being asked: close that story so she does not ask later."""
        if text and self.resolved_re.search(text):               # M16: "我们和好了 / 已经没事了" closes an ongoing situation
            for s in st.get("stories", []):
                if not s.get("closed") and any(kid == s["kind"] for kid, _l, _p in self.ongoing):
                    s["closed"] = s["asked"] = True
                    return {"kind": s["kind"], "label": s["label"]}
        if not text or not self.past_re.search(text):
            return None
        for s in st.get("stories", []):
            if s.get("closed"):
                continue
            for kid, label, pat in self.kinds:
                if kid == s["kind"] and pat.search(text):
                    s["closed"] = s["asked"] = True
                    return {"kind": kid, "label": label}
        return None

    def due(self, st: Dict[str, Any], now: Optional[float] = None) -> Optional[Dict[str, Any]]:
        """Oldest unasked story that is old enough (the user has been away) and not stale."""
        now = time.time() if now is None else now
        for s in st.get("stories", []):
            age_h = (now - s["ts"]) / 3600.0
            if not s.get("asked") and not s.get("closed") and self.min_gap_h <= age_h <= self.max_age_d * 24:
                return {**s, "age_h": age_h, "ago": self.ago(age_h)}
        return None

    def mark_asked(self, st: Dict[str, Any], story_id: Optional[str]) -> None:
        for s in st.get("stories", []):
            if s["kind"] == story_id and not s.get("asked"):
                s["asked"] = True
                return

    @staticmethod
    def ago(age_h: float) -> str:
        if age_h < 20:
            return "之前"
        if age_h < 48:
            return "昨天"
        if age_h < 24 * 7:
            return "前几天"
        return "上次"
