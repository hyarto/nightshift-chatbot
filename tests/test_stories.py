"""M11.4 topic calendar: upcoming things the user mentions come back as 'how did it go?' on another day."""
import pytest

from conftest import force
from nightshift.engine import ChatEngine
from nightshift.stories import StoryBook


@pytest.fixture
def book(pack):
    return StoryBook(pack.persona["stories"])


def say(e, text, sid="u"):
    return e.respond(sid, text)


def txt(r):
    return " ".join(m.text for m in r.messages)


def age(e, sid, hours):
    """Pretend `hours` have passed (turn log + story timestamps)."""
    e.storage.db.execute("UPDATE turns SET ts=ts-? WHERE session_id=?", (hours * 3600, sid))
    st = e._load(sid)
    for s in st.get("stories", []):
        s["ts"] -= hours * 3600
    e.storage.save_session(sid, st)


@pytest.fixture
def e(pack):
    eng = ChatEngine(pack, db_path=":memory:", seed=5)
    eng.life.events = []
    return eng


# ---------------------------------------------------------------- extraction
@pytest.mark.parametrize("text,kind", [
    ("我明天要去面试", "interview"), ("下周三我有个考试", "exam"), ("好 我决定了 周末就约他", "confess"),
    ("我准备搬家了", "move"), ("我后天要去医院复查", "doctor"), ("我周五要出差", "trip"),
    ("我妈明天要来看我", "family"), ("明天要交付项目", "deadline"),
])
def test_extracts_upcoming_things(book, text, kind):
    s = book.extract(text)
    assert s and s["kind"] == kind, (text, s)


@pytest.mark.parametrize("text", [
    "我今天面试被拒了", "我昨天去面试了", "我已经考完试了", "你面试过吗", "你明天要去哪",
    "今天天气不错", "面试好难啊",                         # no time/intent word
])
def test_ignores_past_events_questions_and_chitchat(book, text):
    assert book.extract(text, is_question=text.startswith("你")) is None, text


def test_same_story_is_refreshed_not_duplicated(book):
    st = {}
    book.add(st, book.extract("我明天要面试"), now=1000)
    book.add(st, book.extract("明天面试我有点慌"), now=1100)
    assert len(st["stories"]) == 1


def test_due_needs_a_gap_and_not_too_old(book):
    st = {}
    book.add(st, book.extract("我明天要面试"), now=0)
    assert book.due(st, now=3600) is None                       # one hour later: not yet
    assert book.due(st, now=10 * 3600)["ago"] == "之前"
    assert book.due(st, now=22 * 3600)["ago"] == "昨天"
    assert book.due(st, now=60 * 3600)["ago"] == "前几天"
    assert book.due(st, now=20 * 24 * 3600) is None            # stale after 14 days
    book.mark_asked(st, "interview")
    assert book.due(st, now=30 * 3600) is None                 # asked once only


# ---------------------------------------------------------------- end to end
def test_opening_next_day_asks_about_the_interview(e):
    say(e, "我明天要去面试 有点紧张")
    say(e, "嗯 先去睡了")
    age(e, "u", 22)
    r = e.opening("u")
    assert r.rule_id == "story_followup_open" and "面试" in txt(r)
    r = say(e, "面试还不错 他们说一周内给结果")
    assert r.rule_id in ("story_answer_pos", "story_answer_neutral")
    age(e, "u", 8)
    assert e.opening("u").rule_id != "story_followup_open"      # asked once only


def test_respond_without_opening_appends_the_question(e):
    say(e, "我明天要去面试")
    say(e, "嗯 先去睡了")
    age(e, "u", 22)
    r = say(e, "在吗")
    assert r.append_id == "story_followup_append" and "面试" in txt(r)
    assert e._load("u")["expect"] == "story_answer"


@pytest.mark.parametrize("answer,rule", [
    ("面试通过了 太好了", "story_answer_pos"),
    ("面试挂了 好难过", "story_answer_neg"),
])
def test_answer_branches_follow_the_users_feeling(e, answer, rule):
    say(e, "我明天要去面试")
    say(e, "嗯 先去睡了")
    age(e, "u", 22)
    e.opening("u")
    r = say(e, answer)
    assert r.rule_id == rule, r.rule_id


def test_calendar_replaces_the_generic_callback_for_that_entity(e):
    say(e, "我明天要去面试")
    say(e, "嗯 先去睡了")
    age(e, "u", 22)
    e.opening("u")
    say(e, "面试还不错")
    age(e, "u", 8)
    assert e.opening("u").rule_id != "open_return_callback"     # "面试那事有进展吗" would be a second, duplicate ask
    rows = e.storage.query("SELECT called_back FROM episodes WHERE session_id='u' AND entity='面试'")
    assert rows and all(r["called_back"] for r in rows)


def test_story_noted_when_user_is_not_distressed(pack):
    noted = 0
    for seed in range(20):
        eng = ChatEngine(pack, db_path=":memory:", seed=seed)
        eng.life.events = []
        force(eng, "u", **{"self.patience": 0.9})
        r = eng.respond("u", "下周三我要去看房")
        noted += r.append_id == "story_noted_append"
    assert noted >= 5
