"""Stable tastes: hyato has a consistent opinion about *anything* the user asks about.

A person who says "香菜?恶心" today must not say "香菜我超爱" tomorrow. We cannot hand-write opinions for every
noun, so: a few hand-written ones (persona.yaml ``taste.fixed``) and for everything else a deterministic hash of
(seed, object) picks a level (love/like/meh/dislike/hate) and one reason. Same object -> same answer, forever,
across sessions and restarts, without storing anything.

Blackboard keys written by the engine (see ``Taste.analyse``):
    user.like_kind   ask | share      "你喜欢X吗" vs "我喜欢X"
    user.like_verb   pos | neg        喜欢/爱吃  vs  讨厌/怕/受不了
    user.like_stance yes | mid | no   her answer (ask) or whether she agrees (share)
    user.like_obj / slots {like_obj} {like_reason}
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, Optional, Tuple

_POS = r"(?:最)?(?:喜欢|爱吃|爱喝|爱看|爱听|爱玩|爱穿|爱用|爱)"
_NEG = r"(?:讨厌|害怕|怕|受不了|不喜欢|烦|吃不惯|讨厌吃)"
_BAD_OBJ = re.compile(r"[你我他她这那]|什么|啥|哪|谁|多|怎么|样的|东西|事情|工作|一切|所有|人$|什么样")
_END = r"[?？!！。~～ ]*$"
_ASK = re.compile(r"^(?:那|所以|诶|哎)?你(?:到底|真的|平时|一般|是不是|会不会|也|还)?(" + _POS + "|" + _NEG + r")(.{1,8}?)(?:吗|么|嘛|不|吧|呢|没)?" + _END)
_SHARE = re.compile(r"^我(?:真的|超|特别|一直|也|还挺|比较|最|其实|就|是真的)?(" + _POS + "|" + _NEG + r")(.{1,8}?)(?:的|了|啊|呀|哦|呢|啦)?" + _END)
_SKILL = re.compile(r"^(?:那|所以|诶|哎)?你(?:还|也|平时|真的)?会(.{1,6}?)(?:吗|么|不|嘛|呀|吧|呢)?[?？!！。 ]*$")
_EXP = re.compile(r"^(?:那|所以|诶|哎)?你(?:到底|真的|有没有|曾经|以前|之前|有)?(吃|喝|尝|去|逛|爬|坐|住|看|听|追|读|玩|用|试|学|做|买|拍)(?:过|到过)(.{1,8}?)(?:吗|么|没有|没|嘛|呀|吧|呢)?[?？!！。~ ]*$")
_EXP_CAT = {"吃": "eat", "喝": "eat", "尝": "eat", "去": "go", "逛": "go", "爬": "go", "坐": "go", "住": "go",
            "看": "watch", "听": "watch", "追": "watch", "读": "watch"}      # everything else: "try" (玩/用/试/学/做/买)
_HABIT = re.compile(r"^(?:那|所以|诶|哎)?你(?:平时|平常|一般|经常|常常|有时候|周末|晚上|空了|最近|还|也)?(?:会)?(?:经常|常)?(看|玩|听|喝|逛|刷|读|写|画|练|跑|唱|追|用|做|打|吃|买)([^，。,.!?？吗么嘛呀吧呢]{0,6}?)(?:吗|么|嘛|呀|吧|不)[?？!！。 ]*$")
_HAVE = re.compile(r"^(?:那|所以|诶|哎)?你(?:自己|现在|真的)?(?:有没有|有|养了|买了|存了)(.{1,6}?)(?:吗|么|没有|没|嘛|呀|吧)[?？!！。 ]*$")
_HABIT_BAD = re.compile(r"[了到完]|好听|难听|好不好|好吗|行不行|厉害|怎么样|什么|啥|哪|谁|多|怎么|样|东西|事|这|那|我|你|他|她|早饭|午饭|晚饭|宵夜|夜宵|吃饭")
_HAVE_SKIP = re.compile(r"宠物|猫|狗|对象|男朋友|女朋友|男友|女友|朋友|室友|爸|妈|家人|时间|空|事|问题|梦想|想法|兄弟|姐妹|孩子|工作|病|意见|理想|办法")
EXP_LEVELS = ("often", "once", "never")
LEVELS = ("love", "like", "meh", "dislike", "hate")
SKILL_LEVELS = ("good", "some", "none")


class Taste:
    def __init__(self, cfg: Optional[Dict[str, Any]] = None) -> None:
        c = cfg or {}
        self.enabled = bool(c)
        self.seed = str(c.get("seed", "hyato"))
        self.fixed: Dict[str, Dict[str, str]] = c.get("fixed", {})
        self.reasons: Dict[str, list] = c.get("reasons", {})
        w = c.get("weights", {"love": 14, "like": 30, "meh": 30, "dislike": 18, "hate": 8})
        self.weights = [float(w.get(k, 0)) for k in LEVELS]
        self.skills: Dict[str, Dict[str, str]] = c.get("skills", {})
        sw = c.get("skill_weights", {"good": 15, "some": 35, "none": 50})
        self.skill_weights = [float(sw.get(k, 0)) for k in SKILL_LEVELS]
        self.skill_notes: Dict[str, list] = c.get("skill_notes", {})
        self.exp_fixed: Dict[str, Dict[str, str]] = c.get("experience_fixed", {})
        self.exp_notes: Dict[str, Dict[str, list]] = c.get("experience_notes", {})
        ew = c.get("experience_weights", {"often": 18, "once": 32, "never": 50})
        self.exp_weights = [float(ew.get(k, 0)) for k in EXP_LEVELS]
        self.habit_fixed: Dict[str, Dict[str, str]] = c.get("habit_fixed", {})
        self.habit_notes: Dict[str, list] = c.get("habit_notes", {})
        hw = c.get("habit_weights", {"often": 30, "once": 40, "never": 30})
        self.habit_weights = [float(hw.get(k, 0)) for k in EXP_LEVELS]
        self.have_fixed: Dict[str, Dict[str, str]] = c.get("have_fixed", {})
        self.have_notes: Dict[str, list] = c.get("have_notes", {})

    @staticmethod
    def _h(s: str) -> int:
        return int(hashlib.sha1(s.encode("utf-8")).hexdigest(), 16)

    def verdict(self, obj: str) -> Tuple[str, str]:
        """(level, reason) for an object; deterministic."""
        for key, v in self.fixed.items():
            if key in obj or obj in key:
                return v["level"], v.get("reason", "")
        h = self._h(self.seed + "|" + obj)
        total = sum(self.weights)
        x = (h % 10000) / 10000 * total
        level = LEVELS[-1]
        for lv, w in zip(LEVELS, self.weights):
            if x < w:
                level = lv
                break
            x -= w
        pool = self.reasons.get(level) or [""]
        return level, pool[(h >> 20) % len(pool)]

    def analyse(self, text: str, speech_act: str) -> Optional[Dict[str, Any]]:
        if not self.enabled or speech_act in ("bye", "insult", "probe_bot", "greet", "tease", "compliment", "invite"):
            return None
        t = text.strip().replace("？", "?").replace("！", "!")
        kind, m = "ask", _ASK.match(t)
        if not m:
            kind, m = "share", _SHARE.match(t)
        if not m:
            return None
        verb_raw, obj = m.group(1), m.group(2).strip("，, ")
        if _BAD_OBJ.search(t[m.start(2):]):       # judge the whole tail: lazy matching may cut "什么" in half
            return None
        if kind == "ask":
            obj = re.sub(r"^不(?:喜欢|爱吃|爱喝|爱看|爱听|爱玩|爱|讨厌|害怕|怕|烦)", "", obj) or obj      # 你怕不怕鬼 -> 鬼
        if len(obj) > 2 and obj[0] in "吃喝看听玩穿用做去":
            obj = obj[1:]                          # 喜欢吃榴莲 -> 榴莲
        if not obj or len(obj) > 6:
            return None
        verb = "neg" if re.fullmatch(_NEG, verb_raw) else "pos"
        level, reason = self.verdict(obj)
        likes = level in ("love", "like")
        dislikes = level in ("dislike", "hate")
        if level == "meh":
            stance = "mid"
        elif verb == "pos":
            stance = "yes" if likes else "no"
        else:
            stance = "yes" if dislikes else "no"
        return {"kind": kind, "verb": verb, "stance": stance, "obj": obj, "level": level, "reason": reason}

    def skill(self, text: str) -> Optional[Dict[str, str]]:
        """\"你会唱歌吗\" -> {obj, level: good|some|none, note}; same object, same answer, forever."""
        if not self.enabled:
            return None
        m = _SKILL.match(text.strip().replace("？", "?"))
        if not m or _BAD_OBJ.search(m.group(1).replace("吉他", "")):   # 吉他 contains the pronoun 他
            return None
        obj = m.group(1).strip()
        if "它" in obj or not obj or obj.startswith(("想", "要", "去", "愿意", "不", "能", "有", "是", "一起")):   # 你会想养一只吗 is not a skill question
            return None
        for key, v in self.skills.items():
            if key in obj or obj in key:
                return {"obj": obj, "level": v["level"], "note": v.get("note", "")}
        h = self._h(self.seed + "|skill|" + obj)
        x = (h % 10000) / 10000 * sum(self.skill_weights)
        level = SKILL_LEVELS[-1]
        for lv, w in zip(SKILL_LEVELS, self.skill_weights):
            if x < w:
                level = lv
                break
            x -= w
        pool = self.skill_notes.get(level) or [""]
        return {"obj": obj, "level": level, "note": pool[(h >> 20) % len(pool)]}

    def experience(self, text: str) -> Optional[Dict[str, str]]:
        """\"你吃过海底捞吗 / 你去过北京吗\" -> {obj, level: often|once|never, note}; same thing, same answer, forever."""
        if not self.enabled or not self.exp_notes:
            return None
        m = _EXP.match(text.strip().replace("？", "?").replace("！", "!"))
        if not m:
            return None
        verb, obj = m.group(1), m.group(2).strip("，, ")
        if not obj or len(obj) > 6 or obj.endswith("了") or _BAD_OBJ.search(obj):
            return None
        for key, v in self.exp_fixed.items():
            if key in obj or obj in key:
                return {"obj": obj, "level": v["level"], "note": v.get("note", "")}
        cat = _EXP_CAT.get(verb, "try")
        h = self._h(self.seed + "|exp|" + obj)             # keyed by object only: 吃过X / 去过X do not contradict each other
        x = (h % 10000) / 10000 * sum(self.exp_weights)
        level = EXP_LEVELS[-1]
        for lv, w in zip(EXP_LEVELS, self.exp_weights):
            if x < w:
                level = lv
                break
            x -= w
        pool = (self.exp_notes.get(cat) or {}).get(level) or [""]
        return {"obj": obj, "level": level, "note": pool[(h >> 20) % len(pool)]}

    def _pick(self, h: int, weights) -> str:
        x = (h % 10000) / 10000 * sum(weights)
        for lv, w in zip(EXP_LEVELS, weights):
            if x < w:
                return lv
            x -= w
        return EXP_LEVELS[-1]

    def habit(self, text: str) -> Optional[Dict[str, str]]:
        """M16 "你平时看电影吗 / 你玩游戏吗 / 你刷短视频吗" -> {obj, level: often|once|never, note}; consistent per object."""
        if not self.enabled or not self.habit_notes:
            return None
        m = _HABIT.match(text.strip().replace("？", "?").replace("！", "!"))
        if not m:
            return None
        obj = (m.group(1) + m.group(2)).strip()
        if len(obj) < 2 or len(obj) > 6 or _HABIT_BAD.search(m.group(2)) or (not m.group(2) and m.group(1) not in "做"):
            return None
        for key, v in self.habit_fixed.items():
            if key in obj or obj in key:
                return {"obj": obj, "level": v["level"], "note": v.get("note", "")}
        h = self._h(self.seed + "|habit|" + obj)
        level = self._pick(h, self.habit_weights)
        pool = self.habit_notes.get(level) or [""]
        return {"obj": obj, "level": level, "note": pool[(h >> 20) % len(pool)]}

    def have(self, text: str) -> Optional[Dict[str, str]]:
        """M16 "你有存款吗 / 你有驾照吗 / 你有吉他吗" -> {obj, level: often(=有)|never(=没有), note}; consistent per object."""
        if not self.enabled or not self.have_notes:
            return None
        m = _HAVE.match(text.strip().replace("？", "?").replace("！", "!"))
        if not m:
            return None
        obj = m.group(1).strip("，, ")
        if not obj or _BAD_OBJ.search(obj.replace("吉他", "")) or _HAVE_SKIP.search(obj):
            return None
        for key, v in self.have_fixed.items():
            if key in obj or obj in key:
                return {"obj": obj, "level": v["level"], "note": v.get("note", "")}
        h = self._h(self.seed + "|have|" + obj)
        level = "often" if (h % 100) < 35 else "never"
        pool = self.have_notes.get(level) or [""]
        return {"obj": obj, "level": level, "note": pool[(h >> 20) % len(pool)]}
