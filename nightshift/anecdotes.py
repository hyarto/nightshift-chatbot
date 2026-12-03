"""Anecdotes: a small story she tells when asked (\"你有没有遇到过奇葩客户\") and continues when the user asks
\"后来呢 / 那你怎么办的 / 真的假的\". Real people do not have a story for everything, but the ones they have they
tell in two beats; this keeps that structure (``tell`` then ``then``) consistent per session.

State in ``st[\"anec\"]``: ``{kind, i, stage}`` (stage 1 = told, 2 = continued) and ``st[\"anec_used\"]``.
Rules (``rules/m13.yaml``) read ``user.anec_step`` and the slots ``{anec_tell} {anec_then}``.
"""
from __future__ import annotations

import random
from typing import Any, Dict, Optional


class Anecdotes:
    def __init__(self, cfg: Optional[Dict[str, Any]], rng: Optional[random.Random] = None) -> None:
        self.data: Dict[str, list] = {k: list(v) for k, v in (cfg or {}).items()}
        self.rng = rng or random.Random()

    def has(self, kind: str) -> bool:
        return bool(self.data.get(kind))

    def kinds(self):
        return list(self.data)

    def tell(self, st: Dict[str, Any], kind: str) -> Dict[str, str]:
        """She starts the story. A fresh one if she has any left, else (honestly) one she already told."""
        items = self.data[kind]
        used = st.setdefault("anec_used", {}).setdefault(kind, [])
        fresh = [i for i in range(len(items)) if i not in used]
        again = not fresh
        i = self.rng.choice(fresh or list(range(len(items))))
        if i not in used:
            used.append(i)
        st["anec"] = {"kind": kind, "i": i, "stage": 1}
        return {"anec_step": "tell_again" if again else "tell", "anec_tell": items[i]["tell"]}

    def more(self, st: Dict[str, Any]) -> Dict[str, str]:
        """\"后来呢\": the second beat, once; asking again gets \"没有后续了\"."""
        cur = st.get("anec")
        if not cur:
            return {}
        if cur["stage"] >= 2:
            return {"anec_step": "done"}
        cur["stage"] = 2
        return {"anec_step": "more", "anec_then": self.data[cur["kind"]][cur["i"]]["then"]}
