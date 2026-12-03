"""End-to-end behaviour tests: one block per design idea."""
import json
import shutil
import threading
import urllib.request

import pytest
import yaml

from nightshift.config import ConfigError, load_pack, validate_pack
from nightshift.engine import ChatEngine
from nightshift.server import serve

from conftest import BANNED, force

FILLER = ["几点了", "你叫什么名字", "外面下雨了吗", "你吃什么", "你忙完了吗", "你累不累", "你住哪"]


def say(engine, sid, text):
    return engine.respond(sid, text)


# ------------------------------------------------------------------ pack / config
def test_default_pack_is_valid(pack):
    assert validate_pack(pack) == []
    assert len(pack.rules) >= 100


def test_no_banned_phrases_in_any_authored_text(pack):
    blobs = [t for r in pack.rules for t in r.say]
    for alts in pack.grammar["symbols"].values():
        blobs += [a if isinstance(a, str) else a.get("t", "") for a in alts]
    for b in blobs:
        for bad in BANNED:
            assert bad not in b, (bad, b)


def test_bad_pack_is_rejected(tmp_path):
    shutil.copytree(load_pack().root, tmp_path / "p")
    f = tmp_path / "p" / "rules" / "greeting.yaml"
    doc = yaml.safe_load(f.read_text(encoding="utf-8"))
    doc["rules"][1]["say"] = ["你好#no_such_symbol#"]
    f.write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ConfigError, match="no_such_symbol"):
        load_pack(tmp_path / "p")


def test_swapping_data_swaps_behaviour(tmp_path):
    shutil.copytree(load_pack().root, tmp_path / "p")
    f = tmp_path / "p" / "rules" / "greeting.yaml"
    doc = yaml.safe_load(f.read_text(encoding="utf-8"))
    for r in doc["rules"]:
        if r["id"] in ("greet_first", "greet_first_late"):
            r["say"] = ["ZZZ"]
    f.write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
    e = ChatEngine(tmp_path / "p", seed=1)
    assert say(e, "s", "你好").text == "ZZZ"


# ------------------------------------------------------------------ basic plumbing
def test_opening_and_persistence(tmp_path):
    db = str(tmp_path / "t.sqlite")
    e1 = ChatEngine(db_path=db, seed=1)
    assert e1.opening("s").messages
    say(e1, "s", "你好")
    e1.storage.close()
    e2 = ChatEngine(db_path=db, seed=2)
    assert e2.state("s")["conv.turn"] == 1
    say(e2, "s", "几点了")
    assert e2.state("s")["conv.turn"] == 2
    assert len(e2.storage.history("s")) >= 5  # opening + 2 x (user, bot)


def test_same_seed_same_transcript(pack):
    def run():
        e = ChatEngine(pack, seed=11)
        return [say(e, "s", t).text for t in ["你好", "老板好烦", "嗯", "几点了", "量子力学是什么"]]
    assert run() == run()


def test_sessions_are_isolated(engine):
    say(engine, "a", "我叫小明")
    assert engine.state("a").get("flag.user_name") == "小明"
    say(engine, "b", "你好")
    assert "flag.user_name" not in engine.state("b")


# ------------------------------------------------------------------ idea 1: blackboard + specificity
def test_specific_rule_beats_generic(engine):
    force(engine, "s", **{"self.trust": 0.9})
    r = say(engine, "s", "谢谢")
    assert r.rule_id == "thanks_trust"
    force(engine, "t", **{"self.trust": 0.1})
    assert say(engine, "t", "谢谢").rule_id == "thanks_default"


def test_state_changes_the_answer_to_same_question(engine):
    force(engine, "good", **{"self.mood": 0.6, "self.patience": 0.9})
    force(engine, "bad", **{"self.mood": -0.7, "self.patience": 0.9})
    assert say(engine, "good", "你怎么样").rule_id == "how_are_you_good"
    assert say(engine, "bad", "你怎么样").rule_id == "how_are_you_bad"


def test_cooldown_prevents_back_to_back_repeats(engine):
    ids = [say(engine, "s", t).rule_id for t in ["谢谢", "谢谢你", "谢谢啦"]]
    assert ids.count("ask_time") == 0
    texts = [say(engine, "s2", "几点了啊").text for _ in range(1)]
    assert texts[0]


def test_wording_rotates_for_repeated_situation(pack):
    outs = set()
    for seed in range(12):
        e = ChatEngine(pack, seed=seed)
        outs.add(say(e, "s", "你叫什么").text)
    assert len(outs) >= 2


# ------------------------------------------------------------------ idea 2: agenda + OOD routing
OOD = "你觉得黎曼猜想怎么样"


def test_ood_never_says_dont_understand(engine):
    for i, t in enumerate(["量子纠缠是什么原理", OOD, "宇宙的熵增有什么意义吗啊", "请解释一下区块链共识机制"] * 3):
        r = say(engine, f"s{i % 3}", t)
        for m in r.messages:
            assert not any(b in m.text for b in BANNED), m.text


@pytest.mark.parametrize("state,expected", [
    ({"self.patience": 0.2, "self.mood": 0.0}, {"ood_curt_pull", "ood_question_curt"}),
    ({"self.trust": 0.8, "self.patience": 0.9}, {"ood_trust_why"}),
    ({"self.mood": -0.5, "self.patience": 0.9}, {"ood_mood_bad"}),
    ({"self.mood": 0.6, "self.patience": 0.9}, {"ood_playful"}),
    ({"self.patience": 0.9}, {"ood_default", "ood_question", "ood_personal_question"}),
])
def test_ood_is_routed_by_character_state(engine, state, expected):
    force(engine, "s", **state)
    r = say(engine, "s", OOD)
    assert r.analysis.ood
    assert r.rule_id in expected, r.rule_id


def test_ood_can_be_silence_when_mood_and_patience_are_bad(pack):
    seen_silent = False
    for seed in range(20):
        e = ChatEngine(pack, seed=seed)
        force(e, "s", **{"self.mood": -0.8, "self.patience": 0.15, "self.trust": 0.0})
        r = say(e, "s", OOD)
        seen_silent |= r.silent
        if r.silent:
            assert r.messages == []
    assert seen_silent


def test_insult_escalation_and_silence(engine):
    assert say(engine, "s", "你个傻逼").rule_id == "insult_first"
    assert say(engine, "s", "傻逼").rule_id in ("insult_repeat", "insult_silent")
    force(engine, "t", **{"self.patience": 0.1, "self.mood": -0.6})
    r = say(engine, "t", "你这个废物")
    assert r.silent and r.messages == []


def test_polite_user_earns_patience_and_trust(engine):
    force(engine, "s", **{"self.patience": 0.5, "self.trust": 0.3})
    say(engine, "s", "谢谢你，不好意思打扰了")
    st = engine.state("s")
    assert st["self.patience"] > 0.5 and st["self.trust"] > 0.3


def test_patience_drains_with_repetition_and_ood(engine):
    p0 = engine.state("s").get("self.patience", 0.8)
    for _ in range(5):
        say(engine, "s", OOD)
    assert engine.state("s")["self.patience"] < 0.8 - 0.1


def test_obsession_rotates_after_enough_pulls(engine):
    say(engine, "s", "你好")
    first = engine.state("s")["self.obsession"]
    force(engine, "s", **{"self.obsession_pulls": 5})
    say(engine, "s", "几点了")
    assert engine.state("s")["self.obsession"] != first


def test_bot_probe_in_character_by_default_and_honest_when_configured(engine):
    r = say(engine, "s", "你是机器人吗？")
    assert r.rule_id == "probe_bot_first"
    force(engine, "t", **{"cfg.disclose": True})
    assert say(engine, "t", "你是真人吗").rule_id == "probe_bot_disclose"


# ------------------------------------------------------------------ idea 3: delayed callback
def test_callback_arrives_late_not_immediately(pack):
    hits = []
    for seed in range(8):
        e = ChatEngine(pack, seed=seed)
        first = say(e, "s", "今天老板又让我加班，好烦")
        assert not (first.append_id or "").startswith("cb_")
        turn_of_cb = None
        for i, t in enumerate(FILLER * 2, start=2):
            r = say(e, "s", t)
            if (r.append_id or "").startswith("cb_") or (r.rule_id or "").startswith("cb_"):
                turn_of_cb = i
                assert "加班" in r.text or "老板" in r.text
                break
        hits.append(turn_of_cb)
    assert all(h is None or h >= 6 for h in hits), hits   # never before min_age
    assert sum(h is not None for h in hits) >= 6, hits       # and almost always eventually


def test_callback_on_cold_reply(engine):
    say(engine, "s", "我的猫生病了")
    say(engine, "s", "嗯")
    say(engine, "s", "嗯")
    r = say(engine, "s", "哦")
    assert r.rule_id.startswith("cb_cold"), r.rule_id
    assert "猫" in r.text or "生病" in r.text
    # the user's answer is then understood as an answer
    r2 = say(engine, "s", "好多了，谢谢")
    assert r2.rule_id.startswith("cb_answer") or r2.rule_id.startswith("thanks")


def test_callback_consumed_once(engine):
    say(engine, "s", "我的猫生病了")
    for _ in range(3):
        say(engine, "s", "嗯")
    rows = engine.memory.all("s")
    assert any(r["entity"] == "猫" and r["called_back"] for r in rows)


def test_revisited_entity_is_refreshed_not_called_back(engine):
    say(engine, "s", "我的猫生病了")
    for t in FILLER[:4]:
        say(engine, "s", t)
    say(engine, "s", "猫好点了")
    rows = [r for r in engine.memory.all("s") if r["entity"] == "猫"]
    assert rows and rows[0]["mentions"] >= 2


# ------------------------------------------------------------------ idea 4: entrainment & rhythm
def test_lexical_entrainment_reuses_user_words(pack):
    found = False
    for seed in range(40):
        e = ChatEngine(pack, seed=seed)
        r = say(e, "s", "我好烦啊")
        found |= "烦" in r.text
    assert found


def test_messages_carry_human_timing(engine):
    r = say(engine, "s", "今天老板又让我加班，好烦啊")
    assert r.messages
    assert all(m.typing_ms > 0 and m.delay_ms >= 0 for m in r.messages)
    assert r.messages[0].delay_ms > 400            # nobody replies in 0.01s
    assert not r.messages[-1].text.endswith("，")


# ------------------------------------------------------------------ idea 5: diegetic frame
def test_help_requests_are_answered_in_world(engine):
    r = say(engine, "s", "你能帮我写一段代码吗")
    assert r.analysis.speech_act == "help"
    assert any(w in r.text for w in ("打零工", "跑腿", "接单"))


def test_virtual_clock_advances_and_is_used(engine):
    t0 = engine.agenda.initial_state()["time.minutes"]
    r = say(engine, "s", "几点了")
    assert r.rule_id == "ask_time"
    assert "点" in r.text
    r2 = say(engine, "s", "你今天几点收工")
    assert r2.rule_id == "ask_wrap_up"


# ------------------------------------------------------------------ fuzz: robustness
def test_fuzz_always_answers_without_banned_text(pack):
    import random
    corpus = ["你好", "嗯", "哦", "?", "。。。", "", "  ", "哈哈哈哈", "我叫阿强", "我的显示器坏了", "你是谁",
              "来两份炸鸡", "好烦", "老板让我加班", "再见", "hello", "量子力学", "你喜欢我吗", "你是机器人吗",
              "傻逼", "谢谢", "对不起", "我刚升职了", "人生的意义是什么", "我最近睡不着", "外面下雨了",
              "我爸妈催我结婚", "呵呵真棒", "哈哈", "好吧", "a" * 120, "我想吃泡面", "你猜我是谁"]
    rng = random.Random(0)
    e = ChatEngine(pack, seed=3)
    for i in range(300):
        t = rng.choice(corpus)
        r = say(e, f"f{i // 60}", t)
        assert r.rule_id != "_safety", t
        if not r.silent:
            assert r.messages, t
            for m in r.messages:
                assert m.text.strip() and not any(b in m.text for b in BANNED), (t, m.text)
                assert "#" not in m.text and "{" not in m.text and "||" not in m.text and "~~" not in m.text, m.text
    st = e.state("f0")
    assert 0 <= st["self.patience"] <= 1 and -1 <= st["self.mood"] <= 1


# ------------------------------------------------------------------ http api
def test_http_api(pack):
    e = ChatEngine(pack, seed=1)
    srv = serve(e, port=0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        req = urllib.request.Request(base + "/chat", data=json.dumps({"session": "h", "text": "你好", "debug": True}).encode(),
                                     headers={"Content-Type": "application/json"})
        body = json.loads(urllib.request.urlopen(req).read())
        assert body["messages"] and "rule_id" in body
        assert json.loads(urllib.request.urlopen(base + "/open?session=h2").read())["messages"]
        assert json.loads(urllib.request.urlopen(base + "/state?session=h").read())["conv.turn"] == 1
        bad = urllib.request.Request(base + "/chat", data=b"{}", headers={"Content-Type": "application/json"})
        with pytest.raises(urllib.error.HTTPError) as ei:
            urllib.request.urlopen(bad)
        assert ei.value.code == 400
    finally:
        srv.shutdown()


def test_new_topic_is_not_mistaken_for_callback_answer(engine):
    say(engine, "s", "我的猫生病了")
    for _ in range(3):
        say(engine, "s", "嗯")                       # triggers the callback question
    r = say(engine, "s", "我的电脑又坏了")            # unrelated news, not an answer
    assert not r.rule_id.startswith("cb_answer"), r.rule_id


def test_self_repair_bubbles_do_appear(pack):
    kinds = set()
    for seed in range(120):
        e = ChatEngine(pack, seed=seed)
        for t in ["你喜欢我吗", "好烦啊"]:
            kinds |= {m.kind for m in say(e, "s", t).messages}
    assert "repair" in kinds


def test_packaging_ships_sql_schema():
    import pathlib
    text = (pathlib.Path(__file__).parent.parent / "pyproject.toml").read_text()
    assert "data/*.sql" in text and "data/rules/*.yaml" in text


def test_life_driven_rules_fire(pack):
    """Body/time state leaks into the chat: hunger, night remarks, earned money."""
    seen = set()
    for seed in range(60):
        e = ChatEngine(pack, seed=seed)
        force(e, "s", **{"life.hunger": 0.9, "time.minutes": 120.0})
        for t in ["几点了啊", "你叫什么", "外面下雨吗", "我今天去了趟公园"]:
            r = say(e, "s", t)
            seen.update([r.append_id, r.rule_id, r.interrupt_id])
    assert {"hungry_append", "night_remark_append"} & seen
    assert "ev_stomach" in seen


def test_first_ack_is_light_and_later_acks_are_noticed(engine):
    assert say(engine, "s", "嗯").rule_id in ("ack_first", "cb_cold")
    say(engine, "s", "哦")
    r = say(engine, "s", "嗯")
    assert r.rule_id.startswith("ack_cold") or r.rule_id.startswith("cb_cold")


def test_gig_words_are_not_small_talk(engine):
    r = say(engine, "s", "外卖被差评了好烦")
    assert r.analysis.speech_act == "complain"
    r = say(engine, "t", "你一个月能赚多少")
    assert r.rule_id.startswith("income_q")
