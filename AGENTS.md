# AGENTS.md — 跨对话记忆沉淀

> 任何新对话/新 agent 接手前**先读本文件和 TODO.md**。做完一块就更新这里并 commit + push。

## 项目一句话
`nightshift`:**零训练、纯规则**的拟真中文对话程序。
**当前角色(M8 起): hyato,女,26 岁,无正式工作的兼职打工人(灵活就业/打零工)**;
旧角色「夜班收银员小林」已废弃。包名仍是 `nightshift`(不改,避免破坏打包/CI)。
把规则引擎的盲区合理化成“人设”(叙事边界封装): 答不上来 = “我就是个打零工的,哪懂这个”。

## 五套核心思路 → 代码落点
| # | 思路 | 模块 | 配置 |
|---|------|------|------|
| 1 | 黑板 + 规则特异性打分 (L4D Response Rules) | `blackboard.py` `rules.py` | `data/rules/*.yaml` |
| 2 | 私有议程 + OOD 路由到性格状态机 | `agenda.py` + `rules.py` | `data/persona.yaml` `data/rules/fallback.yaml` |
| 3 | 浅层语用抽取 + 延迟回溯记忆 | `nlu.py` `memory.py` | `data/lexicon.xml` `data/rules/callbacks.yaml` |
| 4 | PCFG 组合文法 + 不完美节奏 + 词汇共振 | `grammar.py` `timing.py` `entrainment.py` | `data/grammar.yaml` `data/timing.yaml` |
| 5 | 叙事边界封装 | 全局人设 | `data/persona.yaml` |

## 架构约定(不要破坏)
- **管线**: `Analyzer(nlu) → Blackboard 更新 → RuleEngine.select → Realizer(grammar) → Planner(timing) → Messages`
- 各层之间只通过 `interfaces.py` 里的 Protocol / dataclass 通信,可替换。
- **数据驱动**: 词典=XML(`lexicon.xml`),规则/文法/人设/节奏=YAML,会话状态/情景记忆/规则使用记录=SQLite。
  新增行为**优先改 YAML/XML,不要改 Python**。
- 规则条件 = 黑板键上的比较;**specificity = 条件权重和**,冷却(cooldown,按轮数)内的规则不参与;同分按 priority,再按随机。
- 超纲输入(`speech_act == "ood"`)**绝不**输出“我不明白”。由 `fallback.yaml` 按 patience/trust/mood 路由。
- 所有随机都走 `random.Random(seed)`,保证测试可复现。
- 文本生成中禁止出现 AI 腔: “作为”“我是一个程序”“很抱歉我无法”。测试里有黑名单扫描。

## 运行 / 测试
```bash
pip install -e .[dev]           # 或 pip install pyyaml pytest
python -m nightshift            # 交互式(带真实打字延迟)
python -m nightshift --fast     # 无延迟
python -m nightshift.server     # HTTP API: POST /chat {session, text}
python -m pytest -q
python -m nightshift.tools coverage      # 回放语料,列出从未触发的规则(找被压住的死规则)
```

## 决策记录 (ADR 简版)
- 中文不引入分词库(零依赖原则),用词典子串 + 正则 + 简单 n-gram 抽实体。
- 延迟/拆条只由 `timing.Planner` 产出 `Message(text, delay_ms)`,引擎本身不 sleep;CLI/Server 决定是否真的等待。
- 沙箱里 venv 缺 pip,使用 `pip install --user --break-system-packages`。
- GitHub 令牌**不落盘**: 推送时用 `git -c http.extraheader=...`。

## 已知坑
- 规则平局靠随机打破;**状态路由类规则要加 `bonus`**,否则会被“更多条件的默认规则”压住(OOD 路由踩过一次)。
- 词典正则太宽会误判(如 `几点` 同时匹配“几点了”和“几点下班”)—— 改词典后跑 `pytest tests/test_nlu.py`。
- 带 `{slot}` 的备选项在 slot 缺失时被整条丢弃;若一个 say 列表全部都需要 slot,必须留一条不需要 slot 的兜底。
- 规则 `expect` 只活一轮(下一轮写入 `conv.expect` 后清空);设置了 `expect` 的主规则不会再追加 append 规则(避免一轮问两个问题)。
- 黑板 `user.*` / `mem.*` 每轮清空;`self.*` `flag.*` `cfg.*` `time.*` `conv.*` 持久化到 SQLite sessions.state。

## 规则优先级经验(bonus 取值)
- 具体话题/状态路由规则 `bonus 0.5~0.8`;实体泛聊 `entity_*` 只有 `0.6`,必须低于 `complain_*` / `share_pos|neg`(2.0)。
- 兜底 `catchall` 条件为空(specificity 0),只是安全网。
- 改完规则先跑 `nightshift.tools coverage`,看是否有规则被意外压住。

## 更新日志
- 初始化仓库,写好 AGENTS.md / TODO.md。
- M1–M5 完成: 126 条规则 / 6 个议程 / 词典 XML / PCFG / 拟人节奏 / 延迟回溯 / CLI / HTTP API。
- 测试 74 项全绿(规则、NLU、生成、E2E、模糊测试、HTTP)。
- 覆盖率工具、CI、打包 schema.sql 修复;80 项测试全绿。
- 展示页(React)位于沙箱工程根目录而非本仓库,数据来自 `ChatEngine(seed=4)` 的真实运行。
- **提醒用户**: 对话中出现过的 GitHub 令牌应立即在 GitHub 设置里吊销并换新。
- **M8 开始**: 用户要求把角色改成 hyato(女,无正式工作的兼职打工人),并继续加“更像真人”的设计。计划见 TODO.md M8。
  工作方式: 小步提交、每步 push;改完规则跑 `pytest` + `python -m nightshift.tools coverage`;并用 `--script` 真实跑对话审阅。
- 推送脚本(沙箱内,不在仓库里): `GH_TOKEN=xxx /tmp/push.sh \"msg\"`; 本质是 `git -c http.extraHeader=\"Authorization: Basic base64(x-access-token:TOKEN)\" push`。
