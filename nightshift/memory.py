"""Episodic cache + delayed callback policy (idea #3).

Entities (with the user's sentiment at the time) are stored silently. Several
turns later - or when the user goes cold ("嗯", "哦") - the engine surfaces one
of them: "说起来，你刚才提过的那个X，后来怎么样了？"
"""
from __future__ import annotations

import time
from typing import Any, Dict, Optional

from .interfaces import Analysis
from .storage import Storage


class EpisodicMemory:
    """Implements the ``MemoryStore`` protocol on top of SQLite."""

    def __init__(self, storage: Storage, cfg: Optional[Dict[str, Any]] = None) -> None:
        c = cfg or {}
        self.storage = storage
        self.min_age = int(c.get("min_age", 5))  # "due" for a polite callback
        self.cold_min_age = int(c.get("cold_min_age", 3))  # earliest when conversation went cold
        self.expire_age = int(c.get("expire_age", 40))
        self.min_weight = float(c.get("min_weight", 0.3))
        self.neg_boost = float(c.get("neg_boost", 1.5))

    def remember(self, session_id: str, turn: int, analysis: Analysis) -> None:
        if analysis.is_question:
            return  # "你们老板凶吗" is about the bot's world, not a story of the user's
        sent = "neg" if analysis.sentiment == "sarcastic" else analysis.sentiment
        for e in analysis.entities:
            if e.weight < self.min_weight:
                continue
            rows = self.storage.query(
                "SELECT id, called_back, sentiment FROM episodes WHERE session_id=? AND entity=? ORDER BY id DESC LIMIT 1",
                (session_id, e.text))
            if rows and not rows[0]["called_back"]:
                new_sent = sent if sent != "neutral" else rows[0]["sentiment"]
                self.storage.execute(
                    "UPDATE episodes SET last_turn=?, mentions=mentions+1, sentiment=?, snippet=? WHERE id=?",
                    (turn, new_sent, analysis.text[:60], rows[0]["id"]))
            else:
                self.storage.execute(
                    "INSERT INTO episodes(session_id,entity,cat,sentiment,weight,first_turn,last_turn,snippet,ts) "
                    "VALUES(?,?,?,?,?,?,?,?,?)",
                    (session_id, e.text, e.cat, sent, e.weight, turn, turn, analysis.text[:60], time.time()))

    def pick_callback(self, session_id: str, turn: int, cold: bool) -> Optional[Dict[str, Any]]:
        floor = self.cold_min_age if cold else self.min_age
        best, best_score = None, -1.0
        for r in self.storage.query(
                "SELECT * FROM episodes WHERE session_id=? AND called_back=0", (session_id,)):
            age = turn - r["last_turn"]
            if age < floor or age > self.expire_age or r["weight"] < self.min_weight:
                continue
            score = r["weight"] * (self.neg_boost if r["sentiment"] == "neg" else 1.0)
            score *= 1 + 0.2 * min(r["mentions"], 3)
            score += age * 0.01
            if score > best_score:
                best, best_score = r, score
        if not best:
            return None
        return {"id": best["id"], "entity": best["entity"], "cat": best["cat"],
                "sentiment": best["sentiment"], "age": turn - best["last_turn"],
                "due": turn - best["last_turn"] >= self.min_age}

    def mark_called(self, session_id: str, episode_id: int, turn: int) -> None:
        self.storage.execute("UPDATE episodes SET called_back=1 WHERE id=? AND session_id=?",
                             (episode_id, session_id))

    def mark_text_called(self, session_id: str, text: str) -> int:
        """The topic calendar already dealt with these things: stop the generic callback from asking again."""
        n = 0
        for r in self.storage.query("SELECT id, entity FROM episodes WHERE session_id=? AND called_back=0", (session_id,)):
            if r["entity"] and r["entity"] in text:
                self.storage.execute("UPDATE episodes SET called_back=1 WHERE id=?", (r["id"],))
                n += 1
        return n

    def all(self, session_id: str):
        return [dict(r) for r in self.storage.query(
            "SELECT entity,cat,sentiment,first_turn,last_turn,mentions,called_back FROM episodes WHERE session_id=?",
            (session_id,))]
