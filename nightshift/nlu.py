"""Shallow pragmatic extraction: speech act, sentiment polarity, entity slots.

No parsing, no segmentation: only the XML lexicon (regexes and word lists).
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Pattern, Tuple

from .interfaces import Analysis, Entity

_PUNCT = re.compile(r"[\s，。！？、；：,.!?;:~～…\-—'\"“”‘’（）()\[\]【】]+")


def _kids(root: ET.Element, tag: str) -> List[ET.Element]:
    el = root.find(tag)
    return list(el) if el is not None else []


def _t(el: Optional[ET.Element]) -> str:
    return (el.text or "").strip() if el is not None else ""


# words that merely *end* in a negator character: 特别开心 is not 别+开心
_NOT_NEG = ("特别", "分别", "个别", "告别", "差别", "区别", "道别", "离别", "辞别", "性别", "另别", "类别", "辨别")


@dataclass
class ActDef:
    name: str
    priority: int
    maxlen: int
    patterns: List[Pattern[str]]


@dataclass
class Lexicon:
    question: Pattern[str]
    acts: List[ActDef]
    topics: Dict[str, List[Pattern[str]]]
    entities: List[Tuple[str, float, Pattern[str]]]
    generic_entity: Optional[Tuple[str, float, Pattern[str]]]
    generic_junk: Pattern[str]
    pos: List[str]
    neg: List[str]
    strong_neg: List[str]
    negators: List[str]
    sarcasm: Pattern[str]
    catch: Pattern[str]
    adj: Pattern[str]
    laugh: Pattern[str]
    latin: Pattern[str]
    name_pat: Pattern[str]
    adj_vocab: set = field(default_factory=set)

    @classmethod
    def from_xml(cls, path_or_text: str, is_text: bool = False) -> "Lexicon":
        root = ET.fromstring(path_or_text) if is_text else ET.parse(path_or_text).getroot()
        rx = lambda s: re.compile(s, re.I)
        acts = []
        for a in _kids(root, "speech_acts"):
            acts.append(ActDef(a.get("name", ""), int(a.get("priority", "50")),
                               int(a.get("maxlen", "0")), [rx(_t(p)) for p in a.findall("p")]))
        acts.sort(key=lambda a: -a.priority)
        topics = {t.get("name", ""): [rx(_t(p)) for p in t.findall("p")]
                  for t in _kids(root, "topics")}
        ents = []
        for e in _kids(root, "entities"):
            words = [w for w in _t(e).split("|") if w]
            words.sort(key=len, reverse=True)  # longest match first
            ents.append((e.get("cat", "misc"), float(e.get("weight", "1")),
                         re.compile("|".join(re.escape(w) for w in words), re.I)))
        g = root.find("generic_entity")
        generic = (g.get("cat", "misc"), float(g.get("weight", "0.7")), re.compile(_t(g))) if g is not None else None
        junk = re.compile("^(" + (_t(root.find("generic_entity_junk")) or "$^") + ")$")
        s = root.find("sentiment")
        split = lambda tag: [w for w in _t(s.find(tag)).split("|") if w]  # type: ignore[union-attr]
        echo, flags = root.find("echo"), root.find("flags")
        lex = cls(
            question=rx(_t(root.find("question_markers"))), acts=acts, topics=topics,
            entities=ents, generic_entity=generic, generic_junk=junk,
            pos=split("pos"), neg=split("neg"), strong_neg=split("strong_neg"), negators=split("negators"),
            sarcasm=rx(_t(s.find("sarcasm"))),  # type: ignore[union-attr]
            catch=rx(_t(echo.find("catch"))),  # type: ignore[union-attr]
            adj=rx(_t(echo.find("adj_pattern"))),  # type: ignore[union-attr]
            laugh=rx(_t(flags.find("laugh"))), latin=rx(_t(flags.find("latin"))),  # type: ignore[union-attr]
            name_pat=rx(_t(flags.find("name_pattern"))),  # type: ignore[union-attr]
        )
        lex.adj_vocab = set(lex.pos) | set(lex.neg)
        return lex


class LexiconAnalyzer:
    """Implements the ``Analyzer`` protocol."""

    def __init__(self, lexicon: Lexicon) -> None:
        self.lex = lexicon

    # -- helpers
    @staticmethod
    def normalize(text: str) -> str:
        text = text.strip()
        return text.translate(str.maketrans("？！，。：；（）", "?!,.:;()"))

    def _sentiment(self, text: str) -> Tuple[str, float]:
        lex = self.lex
        score = 0.0
        for words, sign, w in ((lex.pos, 1, 1.0), (lex.neg, -1, 1.0), (lex.strong_neg, -1, 1.0)):
            for word in words:
                start = 0
                while True:
                    i = text.find(word, start)
                    if i < 0:
                        break
                    start = i + len(word)
                    prefix = text[max(0, i - 2): i]
                    neg = any(prefix.endswith(n) for n in lex.negators) and not prefix.endswith(_NOT_NEG)
                    score += (-sign if neg else sign) * w
        if lex.sarcasm.search(text):
            return "sarcastic", min(score, 0.0) - 0.5
        if score >= 1:
            return "pos", score
        if score <= -1:
            return "neg", score
        return "neutral", score

    def _entities(self, text: str) -> List[Entity]:
        out: List[Entity] = []
        seen = set()
        for cat, weight, rx in self.lex.entities:
            for m in rx.finditer(text):
                if m.group(0) not in seen:
                    seen.add(m.group(0))
                    out.append(Entity(m.group(0), cat, weight, m.start()))
        if self.lex.generic_entity:
            cat, weight, rx = self.lex.generic_entity
            for m in rx.finditer(text):
                w = m.group(1)
                if w in seen or self.lex.generic_junk.match(w) or any(w in s or s in w for s in seen):
                    continue
                out.append(Entity(w, cat, weight, m.start()))
                seen.add(w)
        return sorted(out, key=lambda e: e.pos)

    # -- main
    def analyze(self, text: str, ctx: Optional[Dict[str, Any]] = None) -> Analysis:
        lex = self.lex
        norm = self.normalize(text)
        bare = _PUNCT.sub("", norm)
        n = len(bare)
        a = Analysis(text=text.strip(), length=n)
        a.is_question = bool(lex.question.search(norm))
        a.sentiment, a.valence = self._sentiment(norm)
        a.entities = self._entities(norm)
        a.topics = [name for name, pats in lex.topics.items() if any(p.search(norm) for p in pats)]

        act = None
        for d in lex.acts:
            if d.maxlen and n > d.maxlen:
                continue
            if any(p.search(norm) for p in d.patterns):
                act = d.name
                break
        if act is None:
            if a.is_question:
                act = "question"
            elif a.topics or a.entities:
                act = "chitchat"
            elif n <= 3:
                act = "ack"  # "对吧" "是哦": too short to be out-of-domain, it is a back-channel
            else:
                act = "ood"
        if a.sentiment == "sarcastic" and act in ("ack", "share", "chitchat", "ood", "question", "thanks"):
            act = "snark"
        a.speech_act = act
        # An utterance is out-of-domain when nothing in it hooks into any rule vocabulary.
        a.ood = not a.topics and not a.entities and act in ("question", "ood", "chitchat")

        m = lex.catch.search(norm)
        a.echo_catch = m.group(0) if m else None
        for m in lex.adj.finditer(norm):
            core = m.group(1)
            if core in lex.adj_vocab or core[:1] in lex.adj_vocab:
                a.echo_adj = core
                break
        m = lex.name_pat.search(text)
        a.name = m.group(1) if m and not any(j in m.group(1) for j in ("什么", "啥", "谁", "甚么")) else None
        a.flags = {
            "laugh": bool(lex.laugh.search(norm)),
            "latin": bool(lex.latin.match(norm)),
            "empty": n == 0,
        }
        return a
