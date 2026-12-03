# nightshift · 夜班收银员小林

**零训练、零梯度、纯规则**的拟真中文对话程序。
没有神经网络、没有语料训练 —— 只有一块黑板、几百条声明式规则、一份 XML 词典、一份 PCFG 文法和一个有脾气的角色。

> 角色:24 小时炸鸡汉堡店的夜班收银员「小林」(22 岁,站到早上六点,冰淇淋机永远是坏的)。
> 引擎答不上来的东西,在世界观里统统合理化成“我就是个收银的”。

```
你: 嗯
小林: 话说，你刚才提过的论文，后来怎么样了？          ← 延迟回溯(5 轮前提到的)
你: 你觉得黎曼猜想怎么样
小林: 这个得去问上网的人
小林: 我手机电量只剩百分之十五，不敢查                  ← 超纲 → 叙事边界,不是“我不明白”
你: 你是机器人吗
小林: 我要是机器人早就不用上夜班了吧
```

## 五套思路 → 落点

| # | 思路 | 实现 | 可配置数据 |
|---|------|------|-----------|
| 1 | **黑板 + 规则特异性打分**(Left 4 Dead Response Rules) | `blackboard.py` `rules.py` | `data/rules/*.yaml` |
| 2 | **私有议程**,把“听不懂”伪装成“有性格” | `agenda.py` + `fallback.yaml` | `data/persona.yaml` |
| 3 | **浅层语用抽取 + 延迟回溯记忆** | `nlu.py` `memory.py` | `data/lexicon.xml` `rules/callbacks.yaml` + SQLite |
| 4 | **PCFG + 不完美节奏 + 词汇共振** | `grammar.py` `timing.py` | `data/grammar.yaml` `data/timing.yaml` |
| 5 | **叙事边界封装** | 整个数据包 | `persona.yaml` + 所有规则文案 |

### 管线
```
text ─▶ Analyzer(nlu)            言语行为 / 情绪 / 实体槽位 / 口头禅 / OOD
     ─▶ Blackboard              user.* mem.* self.* time.* conv.* flag.*
     ─▶ EpisodicMemory(SQLite)  记下实体+情绪,择机生成 mem.callback_*
     ─▶ Agenda                  patience/trust/mood/energy 动力学 + 虚拟时钟 + 执念轮换
     ─▶ RuleEngine.select       main 通道取最具体的一条;append 通道可再追加一条(回溯/拽话题)
     ─▶ Grammar.realize         PCFG 展开 + 近期重复惩罚 + {slot} 词汇共振
     ─▶ HumanPlanner.plan       拆条 / 改口 / 错字更正 / 打字延迟
     ─▶ [Message(text, delay_ms, typing_ms, kind)]
```
各层只通过 `nightshift/interfaces.py` 的 dataclass / Protocol 通信,可单独替换。引擎本身**不 sleep**,延迟交给客户端渲染。

## 快速开始

```bash
pip install -e .[dev]               # 依赖只有 pyyaml(+pytest)
python -m nightshift                # 终端聊天(真实打字延迟)
python -m nightshift --fast --debug # 无延迟,显示命中的规则和内部状态
python -m nightshift.server         # HTTP API, 默认 127.0.0.1:8765
python -m pytest -q
```

```python
from nightshift.engine import ChatEngine
bot = ChatEngine(db_path="chat.sqlite", seed=1)
for m in bot.opening("alice").messages: print(m.text)
reply = bot.respond("alice", "今天老板又让我加班，好烦")
for m in reply.messages:
    print(m.delay_ms, m.typing_ms, m.kind, m.text)   # 客户端据此播放“正在输入…”
```

HTTP:
```
POST /chat   {"session":"s1","text":"你好","debug":false}
GET  /open?session=s1        角色先开口
GET  /state?session=s1       内部状态(黑板快照)
```

## 数据驱动:改行为不用改 Python

| 文件 | 内容 |
|------|------|
| `data/persona.yaml` | 初始状态、状态边界、**状态动力学**(`dynamics`)、执念列表、虚拟时钟、记忆策略 |
| `data/lexicon.xml` | 言语行为 / 话题 / 实体(含回溯权重)/ 情绪词 / 讽刺 / 口头禅 / 形容词模式 |
| `data/grammar.yaml` | PCFG 符号。`#sym#` 嵌套,`{slot}` 取值(缺值则整条备选项失效),`\|\|` 分气泡,`~~` 半句改口 |
| `data/timing.yaml` | 打字速度、思考停顿、拆条、改口停顿、错字表 |
| `data/rules/*.yaml` | 回复规则 |
| `data/schema.sql` | SQLite 表结构 |

整个目录就是一个**数据包**,`python -m nightshift --pack my_pack/` 即可换角色(深海电台接线员、古董终端……)。载入时会静态校验:每个 `#符号#` 是否存在、`{slot}` 是否合法、规则字段是否拼错。

### 写一条规则
```yaml
- id: complain_boss
  when:                                   # Criteria: 全部成立才算候选
    user.act: complain
    user.topics: { contains: boss }
    self.patience: { gt: 0.3 }
  say:                                    # 多个模板,随机 + 近期重复惩罚
    - "老板这种生物，哪都一样。我们王经理也是"
    - "又是老板啊…#reaction_neg# #tail_gripe#"
  cooldown: 3                             # 冷却(轮)
  add: { self.trust: 0.03 }               # 副作用
  expect: ...                             # 下一轮的期待(“后来怎么样了”的作答)
  channel: main                           # main | append | open
```
**特异性** = 各条件权重之和(`eq`=1.0, `in`=0.9, 区间=0.8, `ne`=0.3 …)+ `bonus`。冷却中的规则不参与;同分按 `priority`,再随机(种子可复现)。

### 超纲输入怎么办(思路 2 的关键)
`user.ood: true` 时**永远不输出“我不明白”**,而是交给角色状态机:

| 状态 | 表现 |
|------|------|
| 耐心低 | 敷衍一句 + 把话题拽回自己的执念(冰淇淋机/王经理/泡面…) |
| 信任高 | 反问:“诶,你怎么突然说这个?” |
| 心情差 | 嫌烦,甚至**已读不回** |
| 心情好 | 调侃:“你这人思路有点野啊。” |
| 其它 | 世界观内的耸肩:“这我真不懂,我就是个收银的” |
| 非疑问句 | 倾听式追问:“然后呢?” |

## 关于“像真人”的说明

这是一个**角色扮演 / 图灵测试式的工程实验**。默认角色在被问“你是机器人吗”时会*按人设*幽默否认;
若要在真实产品里使用,请把 `persona.yaml` 的 `initial.cfg.disclose` 设为 `true` —— 此时角色会如实说明自己是程序。

## 项目约定
见 [AGENTS.md](AGENTS.md)(架构约定 / 已知坑 / 决策记录)与 [TODO.md](TODO.md)(进度)。


## 拟真机制一览(M8–M10)
| 机制 | 表现 | 入口 |
|---|---|---|
| 生活层 | 今日零工/电量/饥饿/收入,随机事件打断“等我下”再回来 | `life.py` `data/life.yaml` |
| 撤回 / 表情包 / 口吻 | 偶尔撤回一条、按心情发表情包、累了不打句号 | `timing.py` |
| 主动搭话 | 用户沉默 → 在吗 → 睡着了吗 → 去忙了;用户说“去洗澡”则不催 | `engine.nudge` |
| 记得你 | 名字/宠物(含宠物名)/职业/城市/爱好,诚实地说“你没说过” | `profile.py` |
| 稳定的口味 | 对任意事物的喜好按哈希稳定 | `taste.py` |
| 情绪陪伴 | 用户倾诉时不起身不插话;难过过一阵后主动问“好点没” | `conv.vent` `conv.care_pending` |
| 失态与修复 | 饿/没电时语气冲,缓过来补一句“刚才不是冲你” | `conv.snapped` |
| 作息 | 深夜低电量 → 犯困 → 晚安 → 睡着(已读不回/迷糊回);连发会吵醒 | `rules/human2.yaml` |
| 连发合并 | `respond_burst` / CLI `/burst a \| b` / HTTP `{texts:[..]}` | `engine.respond_burst` |

质量工具: `python -m nightshift.tools coverage`(死规则) · `python -m nightshift.tools repeats`(口头禅重复) ·
审阅脚本 `tests/scripts/review_*.txt`(`python -m nightshift --fast --seed N --script f.txt` 回放)。
