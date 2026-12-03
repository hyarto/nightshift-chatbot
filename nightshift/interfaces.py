"""Public contracts of the pipeline.

    Analyzer -> Blackboard -> RuleSelector -> Realizer -> Planner -> [Message]

Every stage talks to the next one only through the dataclasses / Protocols
defined here, so any stage can be swapped (e.g. a different NLU, a different
rule store) without touching the others.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Protocol, Sequence


# --------------------------------------------------------------------- NLU
@dataclass(frozen=True)
class Entity:
    text: str
    cat: str
    weight: float = 1.0  # how "callback-worthy" the entity is
    pos: int = 0


@dataclass
class Analysis:
    """Result of the shallow pragmatic analysis of one user utterance."""

    text: str
    speech_act: str = "ood"
    sentiment: str = "neutral"  # pos | neg | sarcastic | neutral
    valence: float = 0.0
    topics: List[str] = field(default_factory=list)
    entities: List[Entity] = field(default_factory=list)
    is_question: bool = False
    ood: bool = False
    length: int = 0
    echo_catch: Optional[str] = None  # user's catchphrase (lexical entrainment)
    echo_adj: Optional[str] = None  # user's adjective core, e.g. 烦 / 累
    name: Optional[str] = None  # "我叫xx"
    flags: Dict[str, Any] = field(default_factory=dict)

    @property
    def main_entity(self) -> Optional[Entity]:
        if not self.entities:
            return None
        return max(self.entities, key=lambda e: (e.weight, -e.pos))

    def to_blackboard(self) -> Dict[str, Any]:
        ent = self.main_entity
        return {
            "user.text": self.text,
            "user.act": self.speech_act,
            "user.sentiment": self.sentiment,
            "user.valence": self.valence,
            "user.topic": self.topics[0] if self.topics else "none",
            "user.topics": list(self.topics),
            "user.entity": ent.text if ent else "",
            "user.entity_cat": ent.cat if ent else "none",
            "user.has_entity": ent is not None,
            "user.is_question": self.is_question,
            "user.ood": self.ood,
            "user.len": self.length,
            "user.short": self.length <= 4,
            "user.echo_catch": self.echo_catch or "",
            "user.echo_adj": self.echo_adj or "",
            "user.name": self.name or "",
            **{f"user.{k}": v for k, v in self.flags.items()},
        }


# ------------------------------------------------------------------ output
@dataclass
class Message:
    text: str
    delay_ms: int = 0  # pause before the typing indicator starts
    typing_ms: int = 0  # how long the typing indicator is shown
    kind: str = "normal"  # normal | repair | correction | away_return | recall | sticker
    hesitate_ms: int = 0  # M11.5: >0 = "正在输入" shows for this long, stops (she changes her mind), then ...
    hesitate_gap_ms: int = 0  # ... this long later she really starts typing (typing_ms)
    quote: str = ""  # M13.1: reply-to: the user's message this bubble answers (shown as a quote above it)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Reply:
    messages: List[Message]
    silent: bool = False
    rule_id: Optional[str] = None
    append_id: Optional[str] = None
    interrupt_id: Optional[str] = None
    analysis: Optional[Analysis] = None
    debug: Dict[str, Any] = field(default_factory=dict)

    @property
    def text(self) -> str:
        return "\n".join(m.text for m in self.messages)

    def to_dict(self, debug: bool = False) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "messages": [m.to_dict() for m in self.messages],
            "silent": self.silent,
        }
        if debug:
            out["rule_id"] = self.rule_id
            out["append_id"] = self.append_id
            out["interrupt_id"] = self.interrupt_id
            out["debug"] = self.debug
        return out


# --------------------------------------------------------------- protocols
class Analyzer(Protocol):
    def analyze(self, text: str, ctx: Optional[Dict[str, Any]] = None) -> Analysis: ...


class Realizer(Protocol):
    def realize(self, key: str, templates: Sequence[str], slots: Dict[str, str], turn: int) -> str: ...


class Planner(Protocol):
    def plan(self, text: str, ctx: Dict[str, Any]) -> List[Message]: ...


class MemoryStore(Protocol):
    def remember(self, session_id: str, turn: int, analysis: Analysis) -> None: ...

    def pick_callback(self, session_id: str, turn: int, cold: bool) -> Optional[Dict[str, Any]]: ...

    def mark_called(self, session_id: str, episode_id: int, turn: int) -> None: ...


class RuleSelector(Protocol):
    def select(self, bb: Any, channel: str, usage: Any, turn: int, **kw: Any) -> Any: ...
