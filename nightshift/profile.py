"""What she knows about the *user*: a tiny, honest fact sheet extracted from what they said.

Persisted inside the session state (``st["profile"]``) and mirrored into blackboard keys ``flag.pet`` / ``flag.job`` /
``flag.city`` so rules can test them. Vocabulary (pets / jobs / cities) lives in ``persona.yaml: profile``.
She can then (a) answer "你还记得我吗", (b) mention facts naturally, (c) occasionally mix them up and correct herself.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

_PNAME = re.compile(r"(?<!我)(?:名叫|叫做|名字(?:是|叫)|叫)([\u4e00-\u9fff]{1,4}?)(?=[，。！？,.!?\s吧就了啊呀的]|$)")
_BAD_PNAME = {"什么", "啥", "啥来着", "我", "你", "它", "他", "她", "什么来着"}
_NEG = re.compile(r"没(?:有)?养|不养|想养|养不起|没有|不能养|以前养|养过|想要")


class Profile:
    def __init__(self, cfg: Optional[Dict[str, Any]] = None) -> None:
        c = cfg or {}
        self.pets: List[str] = c.get("pets", ["猫", "狗", "仓鼠", "兔子", "鹦鹉", "乌龟", "鱼"])
        self.jobs: List[str] = c.get("jobs", [])
        self.cities: List[str] = c.get("cities", [])
        self.fish_like = set(c.get("measure_tiao", ["鱼"]))
        alt = lambda xs: "|".join(sorted(map(re.escape, xs), key=len, reverse=True))
        self.pet_rx = re.compile(r"我(?:们)?(?:还|也|又|现在|最近|早就)?(?:家(?:里)?(?:的|有(?:一?[只条个])?)?|的|养了?(?:一?[只条个]|两只|三只)?|有(?:一?[只条个])?|养着|养的是)(" + alt(self.pets) + ")") if self.pets else None
        self.job_rx = re.compile(r"我(?:是|做|当|在.{1,8}?做|干)(?:个|一名|一个|名)?(" + alt(self.jobs) + ")") if self.jobs else None
        self.city_rx = re.compile(r"我(?:在|住在|住|来自|老家|是)(" + alt(self.cities) + ")") if self.cities else None
        self.student_rx = re.compile(r"我(?:还)?(?:是|在)(?:个)?(?:大学生|研究生|学生|读(?:研|博|大学|高中|大[一二三四]))")

    def extract(self, text: str, known_pet: bool = False) -> Dict[str, str]:
        out: Dict[str, str] = {}
        t = text.strip()
        if self.pet_rx and not _NEG.search(t):
            m = self.pet_rx.search(t)
            if m:
                out["pet"] = m.group(1)
        if ("pet" in out or known_pet) and not t.endswith(("吗", "?", "？", "呢")):
            m = _PNAME.search(t)             # "我养了一只猫 叫团团" / "它叫团团"
            if m and m.group(1) not in _BAD_PNAME:
                out["pname"] = m.group(1)
        if self.job_rx:
            m = self.job_rx.search(t)
            if m:
                out["job"] = m.group(1)
        if "job" not in out and self.student_rx.search(t):
            out["job"] = "学生"
        if self.city_rx:
            m = self.city_rx.search(t)
            if m:
                out["city"] = m.group(1)
        return out

    def measure(self, pet: str) -> str:
        return ("条" if pet in self.fish_like else "只") + pet

    def facts_text(self, p: Dict[str, Any], name: Optional[str] = None) -> str:
        """\"你叫小林，在成都做程序员，还养了只猫\" - only what she was really told."""
        bits: List[str] = []
        if name:
            bits.append(f"叫{name}")
        if p.get("city") and p.get("job"):
            bits.append(f"在{p['city']}做{p['job']}" if p["job"] != "学生" else f"在{p['city']}读书")
        elif p.get("city"):
            bits.append(f"在{p['city']}")
        elif p.get("job"):
            bits.append(f"是{p['job']}" if p["job"] == "学生" else f"做{p['job']}")
        if p.get("pet"):
            bits.append(f"养了{self.measure(p['pet'])}" + (f"，叫{p['pname']}" if p.get("pname") else ""))
        likes = p.get("likes") or []
        if likes:
            bits.append(f"喜欢{likes[-1]}")
        if not bits:
            return ""
        return "你" + "，".join(bits)
