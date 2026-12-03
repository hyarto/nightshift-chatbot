"""A tiny back-and-forth game: 二选一 (would-you-rather).

She asks, the user answers, she gives *her own* (hand-written, hence consistent) pick and asks the next one;
after ``max_rounds`` she says she has to get back to work. State lives in ``st["game"]``; the rules
(``rules/m13.yaml``) only consume the slots ``{game_q} {game_mine} {game_why}``.
"""
from __future__ import annotations

import random
from typing import Any, Dict, List, Optional


class Games:
    def __init__(self, cfg: Optional[Dict[str, Any]], rng: Optional[random.Random] = None) -> None:
        cfg = cfg or {}
        self.rng = rng or random.Random()
        self.items: List[Dict[str, str]] = list(cfg.get("would_rather", []))
        self.max_rounds = int(cfg.get("max_rounds", 5))

    @property
    def enabled(self) -> bool:
        return bool(self.items)

    def _fresh(self, used: List[int]) -> Optional[int]:
        pool = [i for i in range(len(self.items)) if i not in used]
        return self.rng.choice(pool) if pool else None

    def start(self, st: Dict[str, Any]) -> Dict[str, Any]:
        """The user proposed a game: a fresh game state and the first question."""
        old = (st.get("game") or {}).get("used", [])
        used = old if len(old) < len(self.items) - 1 else []          # long-time players get questions again, not silence
        idx = self._fresh(used)
        st["game"] = {"cur": idx, "used": used + ([idx] if idx is not None else []), "n": 0}
        return {"step": "start", "game_q": self.items[idx]["q"] if idx is not None else ""}

    def answer(self, st: Dict[str, Any]) -> Dict[str, Any]:
        """The user answered the current question: her pick for it + the next question (or the end)."""
        g = st.get("game") or {}
        cur = g.get("cur")
        if cur is None:
            return {"step": "none"}
        mine = self.items[cur]
        g["n"] = int(g.get("n", 0)) + 1
        out: Dict[str, Any] = {"game_mine": mine["pick"], "game_why": mine["why"]}
        nxt = None if g["n"] >= self.max_rounds else self._fresh(g.get("used", []))
        if nxt is None:
            out["step"] = "end"
            st["game"] = {**g, "cur": None}
        else:
            out.update(step="next", game_q=self.items[nxt]["q"])
            g.update(cur=nxt, used=g.get("used", []) + [nxt])
            st["game"] = g
        return out

    @staticmethod
    def stop(st: Dict[str, Any]) -> None:
        if st.get("game"):
            st["game"]["cur"] = None
