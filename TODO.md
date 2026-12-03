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
- [x] M9.7 每轮真实对话审阅 + 回归测试(`tune:` 提交) —— 第 1 轮(r1 闲聊/r2 失恋/r3 刁难)已完成,下一轮见想法池
- [ ] M9.8 README / AGENTS 收尾

工作流(每个子项): 先写脚本跑真实对话 → 改 YAML/XML(优先)或 Python → `pytest` + `tools coverage` → commit → push。

## 想法池(M9 之后)
- [ ] 第 2 轮审阅脚本: 长对话(40+ 轮)里的重复度统计(同一规则/同一句式出现频率),找“口头禅过拟合”
- [ ] 用户连续发多条短消息(分句输入)时合并理解 / 她等用户说完再回(打字中状态)
- [ ] 她主动提起之前聊过的话题的“话题日历”(跨天,而不只是 callback 单实体)
- [ ] HTTP 客户端/展示页渲染 kind=sticker / away_return / recall
- [ ] coverage 工具的语料加入 /tmp/r1-3 脚本(现在 never fired 偏多只是语料太少)

## M10 更像真人(第三轮): 长对话审阅 + 时间维度的人味 —— 进行中
起因: 43 轮长对话(`tests/scripts/review_r4_long.txt`)暴露: 日常问句答非所问(一个人住吗/以前做过什么/房租多少/小时候/怕什么/生气/我很烦吗)、
宠物名字没记住(反而说“我自己不养”)、用户吐槽时她却去煮面、“算了不聊这个”被当成建议跟进、“我要去睡了”不是告别、引用原话带着她自己的错别字。
- [x] M10.1 审阅修复: `rules/r4.yaml`(22 条) + 宠物名字记忆(`profile.pname`) + 吐槽安静模式(`conv.vent`,3 轮内不起身/不插话) + 引用去错字(`engine._said`) + 孤单共情
- [x] M10.2 **延迟关心**: 用户难过过(hurting)→ 之后 ≥5 轮她主动问“现在好点没”(append,只问一次,有 `care_answer_good/bad` 跟进);隔天回来 `open_care`
- [x] M10.3 **失态后道歉**: 她因饿/没电/钱压力心情差(`conv.snapped`)→ 缓过来后补一句“刚才语气冲,不是冲你”;用户骂她造成的不算
- [x] M10.4 **犯困收工**: 深夜+低电量 → `sleepy_signoff` → 回复变短(`sleepy_reply`)→ `sleepy_goodnight` → `conv.asleep`: 之后已读不回/偶尔迷糊回一句;隔 ≥6h 再来自动醒(`engine._wake`)
- [x] M10.5 **连发合并**: `engine.respond_burst(sid, [..])` / CLI `/burst a | b | c` / HTTP `{texts:[..]}`: 当一句话理解、只回一次、首气泡多等一会儿
- [x] M10.6 长对话重复度统计工具(`python -m nightshift.tools repeats`) + 测试阈值(近距离重复 ≤3%,单规则 <30%); 附带 `asleep_wake`(连发消息会把睡着的她吵醒)
- [x] M10.7 第 5 轮审阅 r5 深夜/r6 冷淡/r7 话痨: 修 `特别开心` 被当否定的 NLU bug(`_NOT_NEG`)、辞职/家庭/孤单/感谢/好转/犯困/旅行/暂离 ~25 条规则、`它`指代宠物(`pet_ctx`)、关心只在持续低落时触发
- [x] M10.8 用户暂离连续性: 用户说“我去洗澡/带它遛一圈”→ 她不催“在吗”(nudge 返回 None),用户回来先说“回来啦”(`conv.away_prev` + interrupt)
- [x] M10.9 第 8 轮审阅(日常人生问句): `rules/r6.yaml` 14 条(想家/朋友/钱/一百万/买房/追剧/过年/面试/秘密/笑起来/敷衍/开玩笑)、去掉荒谬的“手机电量不敢查”通用搪塞、个人/假设类超纲问题改成“这个我还真没认真想过,你先说”(`ood_personal_question`)
- [x] M10.10 README / AGENTS 收尾(本次)

## 想法池(M10 之后)
- [ ] 用户自己的“小故事”(宠物/家人)跨天记忆: 现在只有 pname + 单实体 callback,可做“话题日历”
- [ ] 打字中途改主意(typing 气泡出现又消失)、被连续追问同一话题时小小抗议
- [ ] 第 9 轮审阅: 恋爱/情感倾诉长对话、用户连续试探“你是不是机器人”的多轮一致性
- [ ] 通用兜底还太集中: coverage 里仍有 ~100 条规则从未触发,可继续把审阅脚本加入语料并清理死规则
- [ ] 展示页/客户端渲染 kind=sticker / away_return / recall / 睡着已读不回

## M11 更像真人(第四轮): 话题日历 / 一致性 / 小情绪 —— 进行中
起因: 想法池里长期未做的几项 + 第 9 轮审阅(恋爱倾诉、反复试探“你是机器人吗”、被追问同一件事)。
工作流: 写脚本真跑 → 读 → 修 → 加回归测试 → commit → push(每块都推,防丢进度)。
- [x] M11.1 第 9 轮审阅(`review_r9_romance` / `r10_robot` / `r11_repeat`): 恋爱倾诉 9 处答非所问、机器人试探多轮答非所问、`你今天吃了什么` 无规则、吃饭前后矛盾 —— 已全部修复(`rules/r7.yaml`)
- [x] M11.2 被反复追问同一件事: 第 2 次(换了说法)答案前加“刚说过啦，”,第 3 次 `topic_repeat_protest`; 偏好类(你喜欢猫吗)也计入; 吃饭回答前后一致(`flag.ate_ans`)
- [x] M11.3 机器人试探: **诚实升级**(第 1 次随口问→打趣但不否认; 第 2 次或带“说实话/认真”→如实说是程序在扮演; 之后保持一致; 说明期间不插“我妈来电话了”)
- [x] M11.4 话题日历 `stories.py`: 抽取用户“将要发生的事”(面试/考试/表白/搬家/看病/出行/汇报/家里事),隔 ≥6h 再来时开场或第一轮追加问进展,按回答好/坏/一般接话,问过一次就不再问,并取代同实体的泛回溯
- [x] M11.5 打字中途改主意: `Message.hesitate_ms/hesitate_gap_ms`(“正在输入”出现→停→隔一会儿才真发),沉重时刻(用户难过/倾诉/她在说实话)概率 ×3; CLI 已渲染,HTTP 通过 to_dict 带出
- [x] M11.7 第 12 轮日常长对话审阅(`review_r12_daily`): 体检/打针/想不想养/开心的事/我也怕/再想想/犯困/你去吗 等 9 类空缺补规则(`rules/r8.yaml`); 回溯期待不再吞新问题(`cb_answer_*` 加话题/act 限制); `我要去洗澡了` 视为暂离不是告别; 告别回溯不再说“猫那边加油”; `taste.fixed` 加 打针/蟑螂/鬼/恐怖片
- [x] M11.8 第 13 轮亲近关系审阅(`review_r13_close`): 被夸/为我开心/你有感情吗/你会想我吗/当朋友/转钱/生日/烦心事/休息 等补规则(`rules/r9.yaml`); **用户表白时温和刹车**(未说明身份: 先当朋友,别放太多心思; 已说明是程序: 如实说回应不了这份喜欢)
- [x] M11.6 README 全面重写(角色/诚实政策/机制表/HTTP 与 Message 字段/工作流) + AGENTS 沉淀

## 想法池(M11 之后)
- [ ] 话题日历扩展: 用户“回来说结果”但没被问到时主动结案(现在只有被问才结案); 一个故事被反复推迟(“又延期了”)
- [ ] 第 14 轮审阅: 连续多天的老会话(3 天以上)、她的生活连续性(昨天的零工今天还记得吗)
- [ ] 展示页/客户端渲染 `hesitate_ms` / sticker / away_return / recall / 已读不回
- [ ] 清理 coverage 里从未触发的规则(taste 的 like_share_mid_neg / like_share_disagree / skill_good 等需要补语料)
- [ ] 规则分数越来越依赖 bonus 数值: 考虑给 tools 增加“同一输入下命中前三名规则”的诊断命令

## M12 更像真人(第五轮): 生活连续性 / 被纠正 / 自己的连续剧 / 小互动 —— 进行中
起因: 第 14 轮探索脚本 `tests/scripts/review_r14_repair.txt` 暴露: `你今天干嘛了`→“你接着说”、纠正她(`你记错了`/`不是我说的是…`)被当泛聊、
`你昨天干嘛了/前天/上周末`无生活连续性、`猜错了哈哈`→“你怎么突然说这个”、`你会不会突然消失`语病、`早点睡`→“怎么突然聊起这个”、`你好可爱`→“在呢在呢”。
- [x] M12.1 被纠正/误解修复: `不是…我说的是/你记错了/你理解错了/我没说过` → 认错但不卑微,让用户重说或核对她记的事实(`{user_facts}`)
- [x] M12.2 小互动补洞: 今天干嘛/讲讲你的一天/外号/打赌/猜我…/你会不会消失/早点睡/笑死我了/可爱 等(`rules/m12.yaml`)
- [x] M12.3 **生活日记** `diary`: 每天的零工/收入/小事被记下 → `你昨天干嘛了/前天/上周末` 口径一致; 隔天回来她会提“昨天那单”
- [x] M12.4 **她自己的连续剧** `arcs`: 房租缺口/甲方改稿/正式工面试等多阶段小故事,会推进、会被用户追问“后来呢”
- [x] M12.5 (改做) 修 M11.5 存量 bug: 引擎从未把 `weighty` 传给 planner,“沉重时刻更常犹豫”其实没生效; 连续剧新进展改为 `life.arc_pending` 持久待说(append 被 expect 挡住时不丢)
- [x] M12.6 第 15/16 轮审阅(`review_r15_relate` / `review_r16_days` 多天长对话)(`review_r15_relate`): **自我披露对等**(用户聊到的话题碰到她的连续剧 → 吐槽走主通道 `m12_relate_vent`、中性话题走 append `m12_relate_chat`); `listen_sad` 不再吞掉有具体话题的新消息; 用户手机没电(`user_battery`)不再答成她自己的电量; `你呢` 经 `persona.reflex_map` 把“我要面试”换成她的版本。继续: 深夜/多天长对话审阅
- [x] M12.7 README 更新(机制表/新增 arc 教程/`/age` `/set`/数字) + AGENTS 沉淀 + pyproject 描述去掉过期的“夜班收银员”

工作流不变: 真跑 → 读 → 修 → 回归测试 → commit → push(每块都推)。
- [x] M12.6b 第 16 轮(多天): 连续剧文本自成一体 + `evergreen`(房租永远可聊)、`news_q`/`vent_ask` 用连续剧回答、辞退(`fired_user`→也触发关心)、面试过去式(`interview_done`)、`你怎么还不睡`、
  **用户主动报告结果 → 故事日历结案**(`StoryBook.close_if_reported`, 覆盖残留 expect, 之后不再问“面试怎么样了”)、CLI 脚本新增 `/age H` `/set 键 值`(`engine.skip_time/set_state`)

## 想法池(M12 之后)
- [ ] 连续剧可由用户影响: 用户给了建议(“你去跟房东商量下”)→ 下一阶段文本分支(采纳/没采纳)
- [ ] 她的“一天”有星期几: `time.weekday`,周末/工作日零工不同,`上周末`日记和真实虚拟日期挂钩
- [ ] `引用回复`(Message.quote): 连发多条时她引用其中某一条来回答
- [ ] 展示页/客户端渲染 `hesitate_ms` / sticker / away_return / recall / 已读不回(仍未做)
- [ ] 第 17 轮审阅: 连续 3 天以上的老会话、arc 全部演完后的循环是否显得重复(目前阶段文本只有 ~20 条)
- [ ] coverage 里仍有一批从未触发的旧规则(emotion.yaml 的 brag_* / complain_* / topic_cat 等)需要补语料或清理
