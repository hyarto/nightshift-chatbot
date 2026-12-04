"""Tiny, dependency-free utterance-function classifier (M18).

Why: the lexicon only knows the *literal* forms of follow-ups ("这么累" , "为什么…").  Real users say
"那岂不是很辛苦" / "怎么就歇菜了" / "你是不是又没吃饭" -- implicit questions and comments that no regex lists.
A character n-gram multinomial Naive Bayes trained on ``data/func_train.tsv`` generalises over those forms.

* pure python, trains in a few ms at import (no model file, no numpy, deterministic)
* labels: react / why / more / check / tell / back / other   (see the header of func_train.tsv)
* it only **suggests** (label + probability); the engine decides whether to use it (gating by context)
"""
from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

LABELS = ("react", "why", "more", "check", "doubt", "agree", "ellip", "valid", "selfq", "tell", "back", "presence", "praise", "other")
_STRIP = re.compile(r"[\s，。！、；：,.!;:~～…\-—'\"“”‘’（）()\[\]【】]+")
_DATA = Path(__file__).parent / "data" / "func_train.tsv"


_LEAD = re.compile(r"^(?:哦+|噢+|嗯+|哈+|呵+|hh+|好吧|好的|原来如此|如此|是吗|这样啊|对啊|是啊|诶+|哎+|唉+|哇+|嘿+)+(?=.{2,})", re.I)


def _norm(text: str) -> str:
    t = text.strip().replace("？", "?")
    t = _STRIP.sub("", t).lower()
    return _LEAD.sub("", t)


def features(text: str) -> List[str]:
    t = _norm(text)
    q = "?" in t
    t = t.replace("?", "")
    f: List[str] = []
    s = "^" + t + "$"
    for n in (1, 2, 3):
        f += [s[i:i + n] for i in range(len(s) - n + 1)]
    f.append("S:" + t[:2])
    f.append("E:" + t[-2:])
    f.append("L:%d" % min(len(t) // 3, 5))
    if t[:1] == "我":
        f.append("FIRST_PERSON")
    if t[:2] == "你不" or t[:2] == "你是" or t[:2] == "你该":
        f.append("YOU_GUESS")
    if q:
        f.append("QMARK")
    return f


def load_rows(path: Optional[Path] = None) -> List[Tuple[str, str]]:
    rows = []
    for line in (path or _DATA).read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        lab, _, txt = line.partition("\t")
        if lab in LABELS and txt.strip():
            rows.append((lab, txt.strip()))
    return rows


class FuncClassifier:
    def __init__(self, rows: Optional[Iterable[Tuple[str, str]]] = None, alpha: float = 0.25) -> None:
        rows = list(rows) if rows is not None else load_rows()
        self.alpha = alpha
        self.counts: Dict[str, Counter] = {l: Counter() for l in LABELS}
        self.totals: Dict[str, int] = {l: 0 for l in LABELS}
        vocab = set()
        for lab, txt in rows:
            for ft in features(txt):
                self.counts[lab][ft] += 1
                self.totals[lab] += 1
                vocab.add(ft)
        self.v = max(1, len(vocab))

    def scores(self, text: str) -> Dict[str, float]:
        fs = features(text)
        out = {}
        for lab in LABELS:                      # uniform prior on purpose: "other" is not a default
            c, tot = self.counts[lab], self.totals[lab]
            out[lab] = sum(math.log((c.get(ft, 0) + self.alpha) / (tot + self.alpha * self.v)) for ft in fs)
        return out

    def predict(self, text: str) -> Tuple[str, float, Dict[str, float]]:
        sc = self.scores(text)
        n = max(1, len(features(text)))
        temp = max(1.0, n / 5.0)               # NB is over-confident on long inputs: soften with length
        m = max(sc.values())
        ex = {l: math.exp((s - m) / temp) for l, s in sc.items()}
        z = sum(ex.values())
        probs = {l: v / z for l, v in ex.items()}
        best = max(probs, key=lambda l: probs[l])
        return best, probs[best], probs


_SHARED: Optional[FuncClassifier] = None


def shared() -> FuncClassifier:
    global _SHARED
    if _SHARED is None:
        _SHARED = FuncClassifier()
    return _SHARED


def evaluate(eval_path: Path) -> Tuple[float, List[Tuple[str, str, str, float]]]:
    clf = shared()
    rows = load_rows(eval_path)
    bad = []
    for lab, txt in rows:
        p, pr, _ = clf.predict(txt)
        if p != lab:
            bad.append((lab, p, txt, pr))
    return 1 - len(bad) / max(1, len(rows)), bad
