# TODO

状态: `[ ]` 待办 · `[~]` 进行中 · `[x]` 完成

## M0 脚手架
- [x] 创建 GitHub 仓库 hyarto/nightshift-chatbot
- [x] AGENTS.md / TODO.md / pyproject / .gitignore

## M1 核心骨架
- [x] interfaces.py(Protocol + dataclass)
- [x] storage.py(SQLite: sessions / turns / episodes / rule_usage)
- [x] blackboard.py
- [x] config.py(YAML/XML 加载 + 校验)

## M2 理解层 (思路 3)
- [x] data/lexicon.xml(言语行为 / 情绪 / 实体 / 停用词 / 口头禅)
- [x] nlu.py(speech act / sentiment / entity / 讽刺启发式)

## M3 决策层 (思路 1、2)
- [x] rules.py(criteria 运算符、specificity、cooldown、once、priority)
- [x] agenda.py(patience / trust / mood / obsession,衰减与事件)
- [x] data/persona.yaml
- [x] data/rules/*.yaml(greeting, shift_talk, customer, emotion, fallback, callbacks…)

## M4 生成层 (思路 4)
- [x] grammar.py(Tracery 风格 PCFG,权重 + 短期惩罚)
- [x] 词汇共振(并入 grammar.py: 带 {slot} 的备选项仅在用户真用过该词时才有资格)
- [x] timing.py(打字延迟、拆条、改口)
- [x] memory.py(延迟回溯 callback)

## M5 集成
- [x] engine.py(ChatEngine 门面)
- [x] cli.py / __main__.py
- [x] server.py(stdlib HTTP API)

## M7 展示
- [x] Vite/React 展示页(真实引擎输出回放 + 规则检视器),不在本仓库内

## M6 质量
- [x] pytest 单测(每个模块)
- [x] 端到端脚本化对话测试 + 黑名单扫描
- [x] 多轮 transcript 人工审阅并调参(已做 4 轮,见 git log 'tune:')
- [x] README(含 transcript 示例)

## 想法池
- [ ] 更大语料的人工审阅(目前 4 段对话);实体词典扩充
- [ ] 规则里的“上一轮 bot 说了什么”上下文(现在只有 expect 一轮记忆)
- [ ] 用户昵称/称呼的更自然使用(目前只在自我介绍时回应)
- 规则热加载 / 规则覆盖率统计命令
- 更多人设包(深海电台接线员、古董终端)—— 只换 data/ 目录

## M8 角色重塑: hyato(无正式工作的兼职打工人, 女) —— 进行中(M8.1-8.4 已完成并推送)
设计原则: 先改数据(YAML/XML),再加机制(Python);每完成一块就 commit + push。
- [x] M8.1 persona.yaml / grammar.yaml / lexicon.xml / 全部 rules 换成 hyato(去掉收银员、冰淇淋机、王经理等旧设定)
- [x] M8.2 测试与 tools/cli/README 同步改名,80 项测试保持全绿
- [x] M8.3 **生活层 life.py**(新): 今日零工(外卖/仓库日结/地推/家教/接单剪视频…)、手机电量、饥饿、今日收入、随虚拟时钟变化的当前活动
- [x] M8.4 **打断/离开**: 来单/电量低/肚子饿 → “等我下”,隔一段时间自己回来 (Message.kind=away_return)
- [ ] M8.5 **撤回**: 偶尔发出“撤回了一条消息”,用户追问时有对应反应 (kind=recall)
- [ ] M8.6 **主动搭话**: `engine.nudge()` / CLI `/idle N` / HTTP `POST /idle` ——用户沉默后 hyato 追问、再自己去忙
- [ ] M8.7 **表情与口吻**: 心情/精力影响标点、拖长音、emoji (timing.style)
- [ ] M8.8 **回访记忆**: 老会话再打开时 hyato 记得上次的话题 (opening returning)
- [ ] M8.9 人设深度问答: 收入不稳、爸妈催找正经工作、社保、梦想、合租室友……信任度分级坦白
- [x] M8.10 真实运行 + 多轮对话审阅 + 调参(每轮在 git log 里以 `tune:` 标记)
- [x] M8.11 README / AGENTS 收尾
