"""Global key/value blackboard: the single source of truth for rule criteria."""
from __future__ import annotations

from typing import Any, Dict, Iterable, Optional, Tuple


class Blackboard:
    """Flat dict with dotted keys (``self.patience``, ``user.act`` ...).

    * numeric keys may have bounds, enforced on every write
    * keys with an *ephemeral prefix* (``user.``, ``mem.``) are wiped each turn
    """

    EPHEMERAL_PREFIXES: Tuple[str, ...] = ("user.", "mem.")

    def __init__(self, data: Optional[Dict[str, Any]] = None,
                 bounds: Optional[Dict[str, Tuple[float, float]]] = None) -> None:
        self._d: Dict[str, Any] = dict(data or {})
        self.bounds: Dict[str, Tuple[float, float]] = {k: tuple(v) for k, v in (bounds or {}).items()}  # type: ignore

    # -- access
    def get(self, key: str, default: Any = None) -> Any:
        return self._d.get(key, default)

    def __getitem__(self, key: str) -> Any:
        return self._d[key]

    def __contains__(self, key: str) -> bool:
        return key in self._d

    def set(self, key: str, value: Any) -> None:
        if isinstance(value, (int, float)) and not isinstance(value, bool) and key in self.bounds:
            lo, hi = self.bounds[key]
            value = max(lo, min(hi, value))
        self._d[key] = value

    __setitem__ = set

    def add(self, key: str, delta: float) -> None:
        cur = self._d.get(key, 0)
        if not isinstance(cur, (int, float)) or isinstance(cur, bool):
            cur = 0
        self.set(key, round(cur + delta, 6))

    def update(self, items: Dict[str, Any]) -> None:
        for k, v in items.items():
            self.set(k, v)

    def keys(self) -> Iterable[str]:
        return self._d.keys()

    # -- lifecycle
    def clear_ephemeral(self) -> None:
        for k in [k for k in self._d if k.startswith(self.EPHEMERAL_PREFIXES)]:
            del self._d[k]

    def snapshot(self, persistent_only: bool = True) -> Dict[str, Any]:
        if not persistent_only:
            return dict(self._d)
        return {k: v for k, v in self._d.items() if not k.startswith(self.EPHEMERAL_PREFIXES)}

    def __repr__(self) -> str:  # pragma: no cover
        return f"Blackboard({self._d!r})"
