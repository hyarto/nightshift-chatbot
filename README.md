# nightshift · hyato(兼职打工人)

**零训练、零梯度、纯规则**的拟真中文对话程序。没有神经网络,没有语料训练 ——
只有一块黑板、470 条声明式规则、一份 XML 词典、一份 PCFG 文法,和一个有脾气、有生活、有自己的“连续剧”、会记事的角色。

> 角色:**hyato**,26 岁,女,没有正式工作的兼职打工人(外卖/仓库日结/地推/家教/接单剪视频…),
> 县城出身,合租次卧一千二,爸妈催她找个稳定工作。
> 引擎答不上来的东西,在世界观里统统合理化成“我就是个打零工的,哪懂这个”。
> (包名仍叫 `nightshift`:它是上一个角色「夜班收银员小林」留下的,不改是为了不破坏打包/CI。)

```
你: 我明天要去面试 有点紧张
hyato: 祝你顺利！结果出来了记得告诉我，我替你紧张
hyato: 面试，我记下了。有结果告诉我哦                        ← 话题日历: 记下“将要发生的事”
      …(隔了一天)…
hyato: 来啦。对了，昨天提到的面试，结果呢                     ← 隔天主动问进展,只问一次
你: 我昨天面试 还行吧 感觉有戏                                  ← 你没等她问就说了结果: 故事日历直接结案,之后不会再问“面试怎么样了”
hyato: 这个值得庆祝，你请客啊
你: 你昨天干嘛了 / 前天呢 / 你上周末干嘛了
hyato: 昨天跑外卖，进账一百多块，腿到现在还有点酸       ← 来自“生活日记”: 问几遍都一样,隔天后“昨天”变“前天”也不会穿帮
你: 我室友天天半夜吵 睡不着
hyato: 听着就累。我最近也有点类似，室友半夜在客厅打电话…咱俩算难兄难弟   ← 自我披露对等: 用她自己正在进行的“连续剧”共情
你: 你记错了吧
hyato: 我理解错了吗，抱歉哈。我记着的是：你叫阿杰，养了只猫。不对的你纠正我   ← 只复述你真说过的事实
你: 你今天赚了多少 / 你今天赚了多少 / 你到底赚了多少啊
hyato: 还没怎么开张呢，基本是零 / 你刚说过了啊 / 第三遍了啊哈哈，你是在测我记性吗
你: 今天周几 / 明天你上班吗
hyato: 今天周四啊 / 明天周五，群里的活明早才发，有就去，没有就在家补觉   ← 星期是真的(新会话取真实今天,跨午夜/隔天会 +1),周末她反而最忙
你: 我觉得你该跟房东谈谈房租的事
hyato: 行，我回头照你说的办，成了再来汇报
      …(隔了一天)…
hyato: 对了，房租这事我照你说的去跟房东聊了，他同意宽限几天，我松了一大口气   ← 你的建议真的改变了她的故事,隔天主动汇报
你: 你有没有遇到过特别奇葩的客户 → 真的假的 → 那你当时怎么办的
hyato: 有一次一个客户让我把外卖送到二十楼…我到了他说他在一楼… / 真的啊，骗你干嘛。最后我坐了三趟电梯，他还给了差评 / 能怎么办，认了呗   ← 轶事: 先讲、追问再讲后续、不会编第三段
你: 我们来玩个游戏吧
hyato: 行啊，来个二选一，别想太久：永远不用睡觉还是永远不用吃饭？  → (你答) 我选永远不用睡觉，我睡眠本来就不够…下一个：…
你: 你是机器人吗
hyato: 有这么明显吗哈哈。你认真问的话，我也认真回你           ← 随口问: 打趣,但不声称自己是真人
你: 说实话 你是不是程序
hyato: 说实话，我是个程序。hyato 这个人和她的日子都是编出来的，不过我接你的话不是糊弄
```

## 关于“像真人”与诚实

这是一个**角色扮演 / 图灵测试式的工程实验**。拟真的目标是“聊起来舒服、有人味”,不是骗人:

- 第一次随口问“你是机器人吗” → 打趣,**但不会说自己是真人**。
- 第二次追问,或带“说实话 / 认真的 / 别装了”这类字眼 → **如实说明**是程序在扮演 hyato,之后保持一致,不再改口;此时她不会插“我妈来电话了”之类的生活桥段,语气放软。
- `data/persona.yaml` 里 `initial.cfg.disclose: true` 则第一次就直说。
- 零工、房租、室友这些是**人设**,不是拿来欺骗用户的素材。

## 五套核心思路 → 落点

| # | 思路 | 实现 | 可配置数据 |
|---|------|------|-----------|
| 1 | **黑板 + 规则特异性打分**(Left 4 Dead Response Rules) | `blackboard.py` `rules.py` | `data/rules/*.yaml` |
| 2 | **私有议程**,把“听不懂”伪装成“有性格” | `agenda.py` + `fallback.yaml` | `data/persona.yaml` |
| 3 | **浅层语用抽取 + 延迟回溯记忆** | `nlu.py` `memory.py` | `data/lexicon.xml` + SQLite |
| 4 | **PCFG + 不完美节奏 + 词汇共振** | `grammar.py` `timing.py` | `data/grammar.yaml` `data/timing.yaml` |
| 5 | **叙事边界封装** | 整个数据包 | `persona.yaml` + 所有规则文案 |

### 管线
```
text ─▶ Analyzer(nlu)             言语行为 / 情绪 / 话题 / 实体 / OOD
     ─▶ profile / taste / stories  用户画像、稳定口味、话题日历(将要发生的事)
     ─▶ Blackboard               user.* mem.* self.* life.* time.* conv.* flag.*
     ─▶ EpisodicMemory(SQLite)   记下实体+情绪,择机回溯
     ─▶ Agenda + Life            patience/trust/mood/energy · 今日零工/电量/饥饿/收入/随机生活事件 · 生活日记 · 连续剧 arcs
     ─▶ RuleEngine.select        main(主回复) · interrupt(生活打断) · append(追加一句)
     ─▶ Grammar.realize          PCFG 展开 + 近期重复惩罚 + {slot} 词汇共振
     ─▶ HumanPlanner.plan        拆条 / 改口 / 错字 / 撤回 / 表情包 / 犹豫 / 打字延迟
     ─▶ [Message(text, delay_ms, typing_ms, kind, hesitate_ms, hesitate_gap_ms, quote)]
```
各层之间只通过 `nightshift/interfaces.py` 的 dataclass / Protocol 通信,可替换。引擎本身**不 sleep**,延迟交给客户端渲染。

## 拟真机制一览

| 机制 | 表现 | 入口 |
|---|---|---|
| **生活层** | 今日零工/电量/饥饿/收入;来单、没电、肚子饿 → “等我下”,隔一阵自己回来 | `life.py` `data/life.yaml` |
| **撤回 / 表情包 / 口吻** | 偶尔撤回一条、按心情发表情包、累了不打句号、开心拖长音 | `timing.py` |
| **犹豫**(M11) | “正在输入…”出现又停下,过一会儿才真发;沉重时刻(用户难过/倾诉/她在说实话)更常见 | `Message.hesitate_ms` |
| **主动搭话** | 用户沉默 → 在吗 → 睡着了吗 → 去忙了;用户说“去洗澡”则不催,回来先说“回来啦” | `engine.nudge` |
| **记得你** | 名字/宠物(含宠物名)/职业/城市/爱好;诚实地说“你没说过”;偶尔记错再自己更正 | `profile.py` |
| **稳定的口味** | 对**任意**事物的喜好按哈希稳定:同一个东西永远同一个态度 | `taste.py` |
| **话题日历**(M11) | 记住“明天面试/周末表白/下周看房/我妈要来”,**隔天**主动问进展(只问一次),按你的回答好/坏/一般接话 | `stories.py` |
| **追问察觉**(M11) | 同一件事被问第 2 次: “刚说过啦，…”;第 3 次: 小小抗议;吃饭等事实前后口径一致 | `user.topic_repeat` |
| **恋爱倾诉**(M11) | 听你说喜欢的人:追问、替你高兴、不当情感导师;期间不插无关回溯 | `rules/r7.yaml` `conv.crush` |
| **情绪陪伴** | 你难过时不起身、不插话、不发表情包;难过过一阵后主动问“好点没” | `conv.vent` `conv.care_pending` |
| **失态与修复** | 饿/没电时语气冲,缓过来补一句“刚才不是冲你” | `conv.snapped` |
| **作息** | 深夜低电量 → 犯困 → 晚安 → 睡着(已读不回/迷糊回);连发消息会吵醒她 | `rules/human2.yaml` |
| **连发合并** | 你连发几条 → 当一句话理解、只回一次、首气泡多等一会儿 | `engine.respond_burst` |
| **关系推进** | 陌生人 → 熟人 → 亲近,称呼与坦白程度随信任度变化 | `conv.stage` |
| **生活日记**(M12) | 每天的零工/收入被记下;问“昨天/前天/上周末干嘛”口径一致,第一天之前的过去也是**编一次就永远不变**;隔天回来偶尔提“昨天那单” | `life.py` `st["diary"]` |
| **她的连续剧**(M12) | 房租缺口/甲方改稿/正式岗面试/手机屏幕/室友噪音/我妈要来,每条 3-4 个阶段,随轮数和隔夜推进;“你有什么新鲜事/烦心事”用它回答;问“房租后来呢”按 进行中/已翻篇/常青/**没发生过(诚实说没提过)** 分别答 | `life.yaml: arcs` |
| **自我披露对等**(M12) | 你吐槽老板/房租/室友/手机时,她拿自己当前那条连续剧共情(“我最近也有点类似…”);真痛苦时不抢戏 | `rules/m12.yaml` `user.arc_relate` |
| **被纠正**(M12) | “你记错了/我说的不是这个”→认错但不卑微,不追加无关碎碎念,有事实时只复述你真说过的 | `topic user_correct` |
| **日历结案**(M12) | 你主动说了面试/考试结果 → 故事结案(覆盖她残留的追问期待),之后不再问;按好/坏/一般接话 | `stories.close_if_reported` |
| **小互动**(M12) | 起外号(整场稳定,优先用你说过的宠物/职业)、打赌、猜谜流程、“你会不会消失”(已说明是程序时给诚实版)、劝她睡觉(深夜版)、笑死我了、被夸可爱 | `rules/m12.yaml` |
| **星期感**(M13) | `今天周几/是不是周五了/明天你上班吗/你周末干嘛`: 新会话取**真实**今天,跨午夜、隔天 +1;你说错了她会纠正;地推/家教偏周末、仓库偏工作日,日记带星期 | `agenda.weekday_claim` `time.weekday` |
| **建议改变她的故事**(M13) | 你对她说“你该跟房东谈谈”→ 她记下;她的连续剧下一阶段走“采纳”分支(`took`),**隔天主动汇报**,之后问“后来呢”口径一致;不是她的事(“你该多喝水”)只礼貌收下 | `Life.advice_target` `life.yaml: took` |
| **引用回复**(M13) | 她被打断(“我妈来电话了”)回来后,回答**引用你原来那句话**;你连发多条时她引用其中的问句 | `Message.quote` |
| **轶事**(M13) | 问她奇葩客户/最惨的活/社死/最暖的一单/被放鸽子:先讲一段,你追问“后来呢/真的假的/那你怎么办的”再讲后续(只一次,再追问说“没后续了”),讲过的不重复(用完了会说“这个我好像讲过”) | `anecdotes.py` `persona.yaml: anecdotes` |
| **二选一小游戏**(M13) | “来玩个游戏”→ 她出题、你答、她按手写的立场(+理由)回应并出下一题,5 轮收尾;中途问真问题不会被游戏吞掉 | `games.py` `persona.yaml: games` |
| **在场确认**(M13) | `你在听吗`(“听着呢”)、`你好慢`(道歉并说刚在干嘛)、`你睡了吗`(看时间答)、`我想问你个问题`(“你问”)、`开玩笑的啦`、`我随便问问`、`我话好多`、`羡慕你`、`你今天开心吗`(随心情答,`为什么`接得上) | `rules/m13.yaml` |
| **诚实升级**(M11) | 见上文“关于像真人与诚实” | `rules/persona_qa.yaml` |

## 快速开始

```bash
pip install -e .[dev]                 # 依赖只有 pyyaml(+pytest)
python -m nightshift                  # 终端聊天(真实打字延迟、犹豫、暂离)
python -m nightshift --fast --debug   # 无延迟,显示命中的规则和内部状态
python -m nightshift --fast --seed 7 --db :memory: --script tests/scripts/review_r9_romance.txt   # 回放脚本
python -m nightshift.server           # HTTP API, 默认 127.0.0.1:8765
python -m pytest -q                   # 478 项测试
```

终端里的特殊输入(脚本里同样可用):`/idle 60` = 你沉默了 60 秒,看她会不会主动开口;`/age 30` = 隔了 30 小时再来(她开场、新的一天、日记、连续剧推进);`/set time.minutes 1400` = 强制内部状态(例如深夜);`/burst 在吗 | 我跟你说 | 我被骂了` = 连发三条。

```python
from nightshift.engine import ChatEngine
bot = ChatEngine(db_path="chat.sqlite", seed=1)
for m in bot.opening("alice").messages: print(m.text)          # 她先开口(老会话会回访旧话题/问“面试怎么样了”)
reply = bot.respond("alice", "今天老板又让我加班，好烦")
for m in reply.messages:
    print(m.delay_ms, m.typing_ms, m.kind, m.hesitate_ms, m.text)   # 客户端据此播放“正在输入…”
```

### HTTP
```
POST /chat   {"session":"s1","text":"你好","debug":false}         → {"messages":[...],"silent":false}
POST /chat   {"session":"s1","texts":["在吗","我跟你说","我被骂了"]}   连发合并
GET  /open?session=s1                                              角色先开口
GET  /state?session=s1                                             内部状态(黑板快照)
POST /idle   {"session":"s1","idle_s":60}                          用户沉默后她可能主动搭话
GET  /health
```
`Message.kind`:`normal | repair | correction | away_return | recall | sticker`。客户端建议渲染:
`away_return`(“离开了一会儿”)、`recall`(“撤回了一条消息”)、`sticker`(`[表情包:狗头]`)、`silent: true`(已读不回);
`quote` 非空:这条气泡是在回复你的某句话(渲染成“回复:「…」”引用条;终端里显示为 `┌ 回复你：「…」`);
`hesitate_ms > 0`:先显示 `hesitate_ms` 毫秒“正在输入”,停掉,再过 `hesitate_gap_ms` 毫秒重新开始输入(不认识这个字段的客户端会自然退化为普通打字)。

## 数据驱动:改行为不用改 Python

| 文件 | 内容 |
|------|------|
| `data/persona.yaml` | 初始状态、状态动力学、执念、虚拟时钟、**口味(taste)**、**画像词表(profile)**、**追问察觉(repeat)**、**话题日历(stories)**、关系阶段、**外号池(nickname.pool)**、**反问话题映射(reflex_map)**、**二选一题库(games)**、**轶事(anecdotes)** |
| `data/lexicon.xml` | 言语行为 / 话题 / 实体 / 情绪词 / 讽刺 / 口头禅(`<act>/<topic>` 是正则,`<sentiment>` 是纯子串) |
| `data/grammar.yaml` | PCFG 符号。`#sym#` 嵌套,`{slot}` 取值(缺值则整条备选项失效),`\|\|` 分气泡,`~~` 半句改口,`@@` 离开再回来 |
| `data/timing.yaml` | 打字速度、停顿、拆条、撤回、表情包、**犹豫**、错字表 |
| `data/life.yaml` | 今日零工、随机生活事件、活动时间表、**连续剧 arcs**(阶段文本要自成一体,可标 `keys` / `relate` / `evergreen`,并为每个阶段写一条 `took` 分支)、gig 的 `weekend_x/weekday_x` 权重 |
| `data/rules/*.yaml` | 回复规则(按主题分文件;新增一个文件即自动加载) |

整个目录就是一个**数据包**,`python -m nightshift --pack my_pack/` 即可换角色。载入时会静态校验:每个 `#符号#` 是否存在、`{slot}` 是否登记、规则字段是否拼错。

### 写一条规则
```yaml
- id: confess_q_say
  when:                                   # Criteria: 全部成立才算候选
    user.topics: { contains: confess_q }
    self.patience: { gt: 0.3 }
  bonus: 4.0                              # specificity = 条件权重和 + bonus,最高者胜
  expect: self_view                       # 下一轮的期待(“你觉得呢”的作答)
  cooldown: 3                             # 冷却(轮)
  say:
    - "我不好替你拿主意。我自己的话，会想：说了可能尴尬一阵，不说可能遗憾很久"
  channel: main                           # main | append | open | interrupt
```
同分按 `priority`,再随机(种子可复现)。**状态路由类规则要加 `bonus`**,否则会被“条件更多的默认规则”压住。

### 超纲输入怎么办
`user.ood: true` 时**永远不输出“我不明白”**,而是交给角色状态机:耐心低 → 敷衍并拽回自己的执念;信任高 → 反问;心情差 → 嫌烦甚至已读不回;
心情好 → 调侃;个人/假设类问题 → “这个我还真没认真想过,你先说”;其它 → 世界观内的耸肩。

### 给她加一条“连续剧”(只改 YAML)
```yaml
# data/life.yaml
arcs:
  - id: bike_broken
    keys: [电动车, 车胎]                    # 用户问“你那个电动车后来呢”时靠这些词认出是哪条
    relate: [delivery, gig_tired]           # 用户聊到这些话题时,她会“我这边也有类似的”
    stages:                                 # 每一阶段都要自成一体(隔夜可能直接跳过上一阶段)
      - 跑外卖的电动车昨天爆胎了，修了六十块
      - 电动车爆胎那事花的六十块，这两天终于赚回来了
```
她会在对话里自然地讲起新进展(append 通道有空就说,被占用不会丢),被问“后来呢”时按阶段回答;**没发生过的事她不会编**,会说“这事我好像没跟你提过”。

### 给她加一个“轶事”(只改 YAML)
```yaml
# data/persona.yaml
anecdotes:
  customer:                                  # kind;词典里对应话题 anec_customer
    - tell: "有个客户订了杯奶茶，非要我拍送达照片，还要我带着奶茶一起入镜"   # 先讲这一段
      then: "我举着奶茶笑了十秒，他满意地给了五星，我自己都觉得离谱"         # 用户追问“后来呢”才讲
```
新增一个 kind 需要在 `lexicon.xml` 加话题 `anec_<kind>`(**先 `grep` 确认话题名不重名**——重名会静默覆盖旧话题)。`tell`/`then` 各自成句、不含槽位。

### 让用户的建议影响她的连续剧(只改 YAML)
```yaml
# data/life.yaml 里每条 arc 加一个与 stages 等长的 took 列表(第 0 项 null)
    stages: [ "…", "房租交上了…" ]
    took:   [ ~,   "房租这事我照你说的去跟房东聊了，他同意宽限几天" ]     # 含“你”,自成一体
```
用户的建议命中该 arc 的 `keys`(且它是当前或 `evergreen` 的 arc)就会生效;测试 `test_every_arc_has_a_took_branch_per_stage` 会检查长度和措辞。

## 连贯性专项(M15 / M16)
真人聊天最容易穿帮的不是答错,而是**突然切话题**。这两轮专门修这个:

| 机制 | 说明 |
|------|------|
| 话题线程 `conv.focus`(M15) | 用户还在顺着刚才的话题追问/讲述时,她不插生活碎碎念、不接电话、不翻旧账 |
| 追问绑定 `follow:`(M15/16) | `为什么/然后呢/好看吗/你后来怎么办的/那你难过吗` 都是对**她上一句**的追问,按那条规则自带的台词作答,同一种追问只答一次 |
| **trouble 倾诉模式**(M16) | 用户在讲自己的烦心事(没回音的简历、跟朋友吵架)或问“我是不是不行/我要不要先道歉”→ 她留在这件事上,不评判、不插话,给立场并追问细节 |
| 习惯/拥有一致性(M16) | `你平时看电影吗 / 你有存款吗 / 你做饭吗`:按对象哈希决定,**同一个问题永远同一个答案**,不再答“你是问哪个” |
| 轶事续讲(M16) | “最奇葩的事/吵过架吗”→ 先讲第一拍,`真的假的`只是反应,`后来呢`才给第二拍 |
| 未了之事跨天追问(M16) | 吵架/找工作这类没结论的事,隔天回来她会问“昨天你说的跟朋友吵架那事,后来怎么样了”,和好了就结案不再问 |

调试:`python -m nightshift --fast --debug --seed 5 --script tests/scripts/review_r26_coherence_a.txt` 逐轮显示命中的规则。
回归测试:`tests/test_m15.py`、`tests/test_m16.py`(共 637 项测试)。

## 质量工具与工作流

```bash
python -m nightshift.tools coverage    # 回放语料,列出从未触发的规则(找被压住的死规则)
python -m nightshift.tools repeats     # 口头禅过拟合检测(近距离重复率)
```
**审阅工作流**:写一份脚本放进 `tests/scripts/review_*.txt` → `python -m nightshift --fast --seed N --script f.txt` 真跑 →
读输出找“答非所问/前后矛盾/语境错位” → 先改 YAML/XML、不够再改 Python → 把句子加进回归测试 → commit + push。
已完成 19 轮审阅(热络/失恋/刁难/长对话/深夜/冷淡/话痨/日常人生/恋爱倾诉/机器人试探/追问同一件事/日常长对话/亲近关系/被纠正与小游戏/自我披露对等/多天长对话/**星期与建议/口语跳跃型/多天连续性**)。多天脚本用 `/age` 复现:`python -m nightshift --fast --seed 7 --script tests/scripts/review_r19_days.txt`。
手测 HTTP:`python -m nightshift.server --port 8799 --db :memory: &` 然后 `curl -XPOST localhost:8799/chat -d '{"session":"a","text":"今天周几"}'`。

## 项目约定
见 [AGENTS.md](AGENTS.md)(架构约定 / 已知坑 / 决策记录 / 跨对话记忆)与 [TODO.md](TODO.md)(进度与想法池)。


## 调试 / 追踪 (M17)
```bash
# 每轮显示她“怎么理解的 / 处在什么语境 / 哪些规则竞争 / 为什么没选另一条 / 状态怎么变”
python3 -m nightshift --fast --debug 2 --seed 5 --db :memory: --script tests/scripts/review_r30_boss_chain.txt
python3 -m nightshift --fast --debug --trace out.jsonl --db :memory: --script x.txt   # 同时落盘 JSONL

python3 -m nightshift.tools trace tests/scripts/review_r29_hobby_deep.txt --level 2 --flagged   # 只看被 lint 标红的轮次
python3 -m nightshift.tools lint --seeds 1,2,3 --quiet       # 连贯性 lint: 话题乱切 / 浅回答 / 追问没接上 / 重复
python3 -m nightshift.tools why tests/scripts/review_r30_boss_chain.txt 9 ask_rent   # 第 9 轮为什么没触发 ask_rent
```
打开 trace 不会改变带种子的对话(见 `tests/test_m17.py`)。
