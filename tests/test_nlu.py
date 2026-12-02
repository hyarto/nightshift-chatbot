import pytest

from nightshift.nlu import LexiconAnalyzer


@pytest.fixture(scope="module")
def nlu(pack):
    return LexiconAnalyzer(pack.lexicon)


@pytest.mark.parametrize("text,act", [
    ("你好", "greet"), ("再见啦", "bye"), ("谢谢你", "thanks"), ("对不起", "apology"),
    ("你是机器人吗", "probe_bot"), ("你是真人吗？", "probe_bot"), ("周末要不要出来见个面", "invite"),
    ("你这个傻逼", "insult"), ("我刚升职了", "brag"), ("好累好烦", "complain"),
    ("嗯", "ack"), ("哦哦", "ack"), ("呵呵，真是好样的", "snark"), ("几点了", "question"),
    ("我今天去逛了一下公园", "share"), ("你喜欢我吗", "tease"),
])
def test_speech_acts(nlu, text, act):
    assert nlu.analyze(text).speech_act == act


def test_greet_only_when_short(nlu):
    assert nlu.analyze("你好，请问你今天几点收工，我想算算时间").speech_act != "greet"


def test_sentiment_and_negation(nlu):
    assert nlu.analyze("我今天很开心").sentiment == "pos"
    assert nlu.analyze("我好烦啊").sentiment == "neg"
    assert nlu.analyze("我不开心").sentiment == "neg"       # negated positive
    assert nlu.analyze("好棒哦，呵呵").sentiment == "sarcastic"
    assert nlu.analyze("今天吃了面条").sentiment == "neutral"


def test_entities_and_slots(nlu):
    a = nlu.analyze("今天老板又让我加班，我家的猫还生病了")
    texts = {e.text for e in a.entities}
    assert {"老板", "加班", "猫"} <= texts
    assert a.main_entity.cat in {"animal", "event", "work"}
    assert nlu.analyze("我的仓鼠跑了").main_entity.text == "仓鼠"
    g = nlu.analyze("我的显示器坏了")  # not in dictionary -> generic 我的X capture
    assert [e.text for e in g.entities] == ["显示器"]


def test_ood_detection(nlu):
    assert nlu.analyze("量子纠缠到底是什么原理").ood
    assert nlu.analyze("你觉得黎曼猜想怎么样").ood
    assert not nlu.analyze("几点了").ood
    assert not nlu.analyze("嗯").ood
    assert not nlu.analyze("老板好烦").ood


def test_echo_extraction_and_name(nlu):
    a = nlu.analyze("卧槽，太累了")
    assert a.echo_catch == "卧槽" and a.echo_adj == "累"
    assert nlu.analyze("我叫小明").name == "小明"
    assert nlu.analyze("好像没事").echo_adj is None  # 好像 is not an adjective core


def test_flags(nlu):
    assert nlu.analyze("哈哈哈哈").flags["laugh"]
    assert nlu.analyze("hello there").flags["latin"]
    assert nlu.analyze("  ").flags["empty"]
