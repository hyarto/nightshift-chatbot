"""SQLite persistence: sessions, turn log, episodic memory, rule usage."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from importlib import resources
from typing import Any, Dict, List, Optional

from .rules import UsageState


def _schema_sql() -> str:
    return resources.files("nightshift").joinpath("data/schema.sql").read_text(encoding="utf-8")


class Storage:
    def __init__(self, path: str = ":memory:") -> None:
        self.path = path
        self._lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with self._lock:
            self.db.executescript(_schema_sql())
            self.db.commit()

    def close(self) -> None:
        with self._lock:
            self.db.close()

    # -- sessions
    def load_session(self, sid: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self.db.execute("SELECT state FROM sessions WHERE id=?", (sid,)).fetchone()
        return json.loads(row["state"]) if row else None

    def save_session(self, sid: str, state: Dict[str, Any]) -> None:
        now = time.time()
        with self._lock:
            self.db.execute(
                "INSERT INTO sessions(id,state,created,updated) VALUES(?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET state=excluded.state, updated=excluded.updated",
                (sid, json.dumps(state, ensure_ascii=False), now, now),
            )
            self.db.commit()

    def list_sessions(self) -> List[str]:
        with self._lock:
            return [r["id"] for r in self.db.execute("SELECT id FROM sessions ORDER BY updated DESC")]

    # -- turn log
    def log_turn(self, sid: str, turn: int, role: str, text: str,
                 rule_id: Optional[str] = None, meta: Optional[Dict[str, Any]] = None) -> None:
        with self._lock:
            self.db.execute(
                "INSERT INTO turns(session_id,turn,role,text,rule_id,meta,ts) VALUES(?,?,?,?,?,?,?)",
                (sid, turn, role, text, rule_id, json.dumps(meta or {}, ensure_ascii=False), time.time()),
            )
            self.db.commit()

    def history(self, sid: str) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self.db.execute(
                "SELECT turn,role,text,rule_id FROM turns WHERE session_id=? ORDER BY id", (sid,)
            ).fetchall()
        return [dict(r) for r in rows]

    # -- rule usage
    def load_usage(self, sid: str) -> UsageState:
        u = UsageState()
        with self._lock:
            for r in self.db.execute("SELECT rule_id,last_turn,uses FROM rule_usage WHERE session_id=?", (sid,)):
                u.last[r["rule_id"]] = r["last_turn"]
                u.count[r["rule_id"]] = r["uses"]
        return u

    def save_usage(self, sid: str, usage: UsageState, keys: List[str]) -> None:
        with self._lock:
            for k in keys:
                self.db.execute(
                    "INSERT INTO rule_usage(session_id,rule_id,last_turn,uses) VALUES(?,?,?,?) "
                    "ON CONFLICT(session_id,rule_id) DO UPDATE SET last_turn=excluded.last_turn, uses=excluded.uses",
                    (sid, k, usage.last[k], usage.count[k]),
                )
            self.db.commit()

    # -- episodes (raw access; policy lives in memory.py)
    def query(self, sql: str, params: tuple = ()) -> List[sqlite3.Row]:
        with self._lock:
            return self.db.execute(sql, params).fetchall()

    def execute(self, sql: str, params: tuple = ()) -> int:
        with self._lock:
            cur = self.db.execute(sql, params)
            self.db.commit()
            return cur.lastrowid or 0
