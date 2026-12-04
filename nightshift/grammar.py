"""Tracery-style probabilistic context-free grammar with short-term repetition penalty.

Template syntax
    #symbol#         expand another symbol (name may embed slots: ``#obs_{obsession}#``)
    {slot}           fill from slots; an alternative that mentions a slot which is
                     missing/empty is *not eligible* (so lexical entrainment is free:
                     "…{echo_adj}…" only appears when the user actually used such a word)
    ||               hard split into separate chat bubbles (handled by timing.Planner)
    ~~               self-repair split: "half sentence~~算了，当我没说"

Alternatives are either a plain string or ``{t: text, w: weight, requires: [slot]}``.
"""
from __future__ import annotations

import random
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

TAG = re.compile(r"#([^#\s]+)#")
SLOT = re.compile(r"\{(\w+)\}")

Alt = Tuple[str, float, Tuple[str, ...]]


class GrammarError(KeyError):
    pass


def normalize_alts(alts: Sequence[Any]) -> List[Alt]:
    out: List[Alt] = []
    for a in alts:
        if isinstance(a, dict):
            out.append((str(a.get("t", "")), float(a.get("w", 1.0)), tuple(a.get("requires", ()))))
        else:
            out.append((str(a), 1.0, ()))
    return out


def clean(text: str) -> str:
    s = re.sub(r"[ \t]+", " ", text)
    s = re.sub(r"\s*\|\|\s*", "||", s)
    s = re.sub(r"([，、])\1+", r"\1", s)
    s = re.sub(r"[，、]+([。！？…~])", r"\1", s)
    s = re.sub(r"([，、])\|\|", "||", s)
    s = re.sub(r"([。！？])\1+", r"\1", s)
    s = re.sub(r"(\|\|)+", "||", s)
    s = re.sub(r"^(\|\|)|(\|\|)$", "", s)
    s = re.sub(r"(^|\|\|)[，、。 ]+", r"\1", s)
    s = re.sub(r"(?<=[^\x00-\x7f]) (?=[^\x00-\x7f])", "", s)  # no spaces between CJK glyphs
    return s.strip()


class Grammar:
    """Implements the ``Realizer`` protocol."""

    def __init__(self, symbols: Dict[str, Sequence[Any]], rng: Optional[random.Random] = None,
                 penalty: float = 0.2, window: int = 8, max_depth: int = 8) -> None:
        self.symbols: Dict[str, List[Alt]] = {k: normalize_alts(v) for k, v in symbols.items()}
        self.rng = rng or random.Random()
        self.penalty, self.window, self.max_depth = penalty, window, max_depth
        self.history: Dict[str, List[int]] = {}

    # -- persistence of the repetition-penalty memory
    def export_state(self) -> Dict[str, List[int]]:
        return {k: v[-6:] for k, v in self.history.items() if v}

    def load_state(self, data: Optional[Dict[str, List[int]]]) -> None:
        self.history = {k: list(v) for k, v in (data or {}).items()}

    # -- validation
    def has(self, name: str) -> bool:
        return name in self.symbols

    @staticmethod
    def refs(template: str) -> Tuple[Set[str], Set[str]]:
        """(tag names, slot names) mentioned in a template."""
        return set(TAG.findall(template)), set(SLOT.findall(template))

    # -- core
    def _pick(self, key: str, alts: List[Alt], slots: Dict[str, str], turn: int) -> Optional[str]:
        elig: List[Tuple[int, Alt]] = []
        for i, alt in enumerate(alts):
            text, _, req = alt
            need = set(SLOT.findall(text)) | set(req)
            if all(slots.get(s) for s in need):
                elig.append((i, alt))
        if not elig:
            return None
        weights = []
        for i, (text, w, _) in elig:
            if text:
                used = [t for t in self.history.get(f"{key}#{i}", []) if turn - t <= self.window]
                w = w * (self.penalty ** len(used))
                if any(turn - t <= 3 for t in used):
                    w *= 0.05                    # M19: the very same line within the last 3 turns is almost never picked (a person never repeats a rant verbatim)
            weights.append(max(w, 1e-6))
        idx, (text, _, _) = self.rng.choices(elig, weights=weights, k=1)[0]
        if text:
            self.history.setdefault(f"{key}#{idx}", []).append(turn)
        return text

    def expand(self, template: str, slots: Dict[str, str], turn: int, depth: int = 0) -> str:
        if depth > self.max_depth:
            return ""

        def tag(m: "re.Match[str]") -> str:
            name = SLOT.sub(lambda s: slots.get(s.group(1), ""), m.group(1))
            alts = self.symbols.get(name)
            if alts is None:
                return ""
            picked = self._pick(f"sym:{name}", alts, slots, turn)
            return self.expand(picked, slots, turn, depth + 1) if picked else ""

        out = TAG.sub(tag, template)
        return SLOT.sub(lambda s: slots.get(s.group(1), ""), out)

    def realize(self, key: str, templates: Sequence[str], slots: Dict[str, str], turn: int) -> str:
        """Pick one of ``templates`` (rule ``say`` list) and expand it."""
        picked = self._pick(f"rule:{key}", normalize_alts(templates), slots, turn)
        if picked is None:
            return ""
        return clean(self.expand(picked, slots, turn))
