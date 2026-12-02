import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nightshift.config import load_pack  # noqa: E402
from nightshift.engine import ChatEngine  # noqa: E402

BANNED = ["我不明白", "我不理解", "无法理解", "听不懂", "很抱歉", "作为", "AI助手", "人工智能助手",
          "很高兴为您", "有什么可以帮", "我是一个", "语言模型", "无法回答"]


@pytest.fixture(scope="session")
def pack():
    return load_pack()


@pytest.fixture
def engine(pack):
    """Calm engine: random life interruptions (battery/order pings...) are off so rule tests stay deterministic.
    Life events are covered by tests/test_life.py and by the fuzz test (which uses a normal engine)."""
    e = ChatEngine(pack, db_path=":memory:", seed=42)
    e.life.events = []
    return e


def force(engine, sid, **kv):
    """Set blackboard keys of a session directly (to put the character in a given inner state)."""
    st = engine._load(sid)
    st["bb"].update(kv)
    engine.storage.save_session(sid, st)
