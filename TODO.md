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
- [x] M8.5 **撤回**: 偶尔发出“撤回了一条消息”,用户追问时有对应反应 (kind=recall)
- [x] M8.6 **主动搭话**: `engine.nudge()` / CLI `/idle N` / HTTP `POST /idle` ——用户沉默后 hyato 追问、再自己去忙
- [x] M8.7 **表情与口吻**: 心情/精力影响标点、拖长音、emoji (timing.style)
- [x] M8.8 **回访记忆**: 老会话再打开时 hyato 记得上次的话题 (opening returning)
- [x] M8.9 人设深度问答: 收入不稳、爸妈催找正经工作、社保、梦想、合租室友……信任度分级坦白
- [x] M8.10 真实运行 + 多轮对话审阅 + 调参(每轮在 git log 里以 `tune:` 标记)
- [x] M8.11 README / AGENTS 收尾

## M9 更像真人(第二轮): 上下文、偏好、表情、记得你 —— 进行中
起因: 第二轮真实对话审阅(`/tmp/s1.txt` 20 句)发现: 建议类问题答成“无所谓了”、`你呢`接不上上一轮话题、`宠物`不识别、
`你昨天说什么来着`无对应、生活事件(饿/充电/面包)扎堆刷屏、连续“嗯”应对机械。
- [x] M9.1 审阅修复: 宠物词典、建议/意见类问题(`你觉得我该…吗`)、“你刚才说啥”元记忆、生活事件限流(冷却)、连续“嗯”升级应对
- [x] M9.2 上下文: 记住上一轮用户话题;`你呢/那你呢/你也是吗` 反问把上一轮话题带过来(她回答的是“同一个问题的她自己版本”)
- [x] M9.3 偏好一致性: `你喜欢/爱吃/讨厌/怕 X 吗` —— 对**任意** X 给出稳定(按 X 哈希)的喜好+理由,同一个 X 永远同一个态度
- [x] M9.4 用户画像记忆: 抽取用户的宠物/工作/城市/名字/爱好,`你还记得我吗/我刚才说啥/我养了什么` 能答对;偶尔“记错再自己更正”
- [x] M9.5 表情包/语音: 新 Message.kind=sticker,按心情偶尔单发一条表情包;语音/视频请求有人设化的拒绝
- [x] M9.6 情绪感染与关系推进: 用户难过时语气放软、变慢;信任度升级时称呼/语气变化(“你”→“你这家伙”)
- [~] M9.7 每轮真实对话审阅 + 回归测试(`tune:` 提交) —— 第 1 轮(r1 闲聊/r2 失恋/r3 刁难)已完成,下一轮见想法池
- [ ] M9.8 README / AGENTS 收尾

工作流(每个子项): 先写脚本跑真实对话 → 改 YAML/XML(优先)或 Python → `pytest` + `tools coverage` → commit → push。

## 想法池(M9 之后)
- [ ] 第 2 轮审阅脚本: 长对话(40+ 轮)里的重复度统计(同一规则/同一句式出现频率),找“口头禅过拟合”
- [ ] 用户连续发多条短消息(分句输入)时合并理解 / 她等用户说完再回(打字中状态)
- [ ] 她主动提起之前聊过的话题的“话题日历”(跨天,而不只是 callback 单实体)
- [ ] HTTP 客户端/展示页渲染 kind=sticker / away_return / recall
- [ ] coverage 工具的语料加入 /tmp/r1-3 脚本(现在 never fired 偏多只是语料太少)
