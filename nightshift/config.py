"""Loads and validates a *data pack* (persona + lexicon + grammar + timing + rules).

A pack is just a directory:

    persona.yaml  lexicon.xml  grammar.yaml  timing.yaml  rules/*.yaml  [schema.sql]

Swap the directory to swap the character (deep-sea radio operator, antique
terminal ...). No Python needs to change.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import yaml

from .grammar import Grammar, normalize_alts
from .nlu import Lexicon
from .rules import Rule, RuleError, rule_from_dict

DEFAULT_PACK = Path(__file__).parent / "data"

KNOWN_SLOTS = {
    "owed_q",        # M17: the question she asked that the user skipped
    "date_text", "holiday_text", "rent_days_text",
    "entity", "entity_cat", "echo_catch", "echo_adj", "callback_entity", "callback_cat",
    "user_name", "user_pname", "time_vague", "time_text", "obsession", "obsession_label",
    # life layer (life.py)
    "gig_label", "gig_pay", "doing", "earned_text", "battery_pct",
    # M9: context & profile slots (engine._slots)
    "story_label", "story_ago", "last_said", "like_obj", "like_reason", "pref_reason", "prev_topic_text", "user_pet", "user_job", "user_city", "user_like", "user_pet_word", "user_facts", "user_pet_wrong", "user_pet_full",
    # M12: arcs / diary / nickname
    "arc_text", "yday_gig", "yday_earned", "d2_gig", "d2_earned", "wk_gig", "wk_earned", "user_nick",
    # M13: weekday
    "weekday_text", "tomorrow_text", "follow_line", "game_q", "game_mine", "game_why", "anec_tell", "anec_then", "advice_text",
}


class ConfigError(ValueError):
    pass


@dataclass
class DataPack:
    root: Path
    persona: Dict[str, Any]
    lexicon: Lexicon
    grammar: Dict[str, Any]
    timing: Dict[str, Any]
    life: Dict[str, Any] = field(default_factory=dict)
    rules: List[Rule] = field(default_factory=list)


def _yaml(path: Path) -> Dict[str, Any]:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise ConfigError(f"{path}: invalid YAML: {e}") from e


def load_pack(path: Union[str, Path, None] = None, validate: bool = True) -> DataPack:
    root = Path(path) if path else DEFAULT_PACK
    if not root.is_dir():
        raise ConfigError(f"data pack not found: {root}")
    rules: List[Rule] = []
    for f in sorted((root / "rules").glob("*.yaml")):
        doc = _yaml(f)
        for d in doc.get("rules", []):
            try:
                rules.append(rule_from_dict(d, source=f.name))
            except RuleError as e:
                raise ConfigError(str(e)) from e
    pack = DataPack(
        root=root,
        persona=_yaml(root / "persona.yaml"),
        lexicon=Lexicon.from_xml(str(root / "lexicon.xml")),
        grammar=_yaml(root / "grammar.yaml"),
        timing=_yaml(root / "timing.yaml"),
        life=_yaml(root / "life.yaml") if (root / "life.yaml").exists() else {},
        rules=rules,
    )
    if validate:
        errs = validate_pack(pack)
        if errs:
            raise ConfigError("data pack invalid:\n  - " + "\n  - ".join(errs))
    return pack


def validate_pack(pack: DataPack) -> List[str]:
    """Static checks: every #symbol# exists, every {slot} is known, ids unique."""
    errs: List[str] = []
    symbols: Dict[str, Any] = pack.grammar.get("symbols", {})
    obs_ids = [o["id"] for o in pack.persona.get("agenda", {}).get("obsessions", [])]
    import re
    slot_in_tag = re.compile(r"\{obsession\}")

    def check(template: str, where: str) -> None:
        tags, slots = Grammar.refs(template)
        for t in tags:
            names = [slot_in_tag.sub(o, t) for o in obs_ids] if "{obsession}" in t else [t]
            for n in names:
                if "{" in n:
                    errs.append(f"{where}: dynamic tag '#{t}#' only supports {{obsession}}")
                elif n not in symbols:
                    errs.append(f"{where}: unknown symbol '#{n}#'")
        for s in slots:
            if s not in KNOWN_SLOTS:
                errs.append(f"{where}: unknown slot '{{{s}}}'")

    for name, alts in symbols.items():
        for text, _, req in normalize_alts(alts):
            check(text, f"grammar:{name}")
            for r in req:
                if r not in KNOWN_SLOTS:
                    errs.append(f"grammar:{name}: unknown required slot '{r}'")
    for r in pack.rules:
        for t, _, _ in normalize_alts(r.say):
            check(t, f"{r.source}:{r.id}")
        for lines in r.follow.values():              # M15 follow-up lines are plain text (+ known slots)
            for t in lines:
                check(t, f"{r.source}:{r.id}:follow")
    for o in obs_ids:
        if f"obs_{o}" not in symbols:
            errs.append(f"persona: obsession '{o}' has no grammar symbol 'obs_{o}'")
    for ch in ("main", "append", "open"):
        if not any(r.channel == ch for r in pack.rules):
            errs.append(f"rules: no rule in channel '{ch}'")
    return errs
