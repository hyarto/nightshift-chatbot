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
- 推送脚本(沙箱内,不在仓库里): `GH_TOKEN=xxx /tmp/push.sh "msg"`; 本质是 `git -c http.extraHeader="Authorization: Basic base64(x-access-token:TOKEN)" push`。
- M8.1-8.4 完成: 人设数据全换成 hyato; 新增 `life.py` + `data/life.yaml`(今日零工/电量/饥饿/收入/当前活动/随机事件);
  新增规则通道 `interrupt`(先说“等下”,`@@` 之后是“回来了”,**然后仍然回答用户刚才的问题**);`Message.kind=away_return`。

## M8 新增约定 / 踩坑
- **YAML 1.1 陷阱**: 键名 `on`/`off`/`yes`/`no` 会被 PyYAML 解析成布尔!`life.yaml` 里用 `active`,测试里有回归检查。
- 规则通道: `main`(主回复) / `append`(追加一条) / `open`(她先开口) / `interrupt`(生活打断,先于主回复输出)。
- 文法里的 `@@` = 离开再回来(planner 加 20-90s 停顿,CLI 里只等几秒并显示“离开了一会儿”)。
- `{doing}` 的取值必须以“在…”开头且**不含逗号**(否则自动拆条会拆在怪地方);`{gig_label}` 是谓语,用法 “今天{gig_label}”。
- 只有一个话题条件的“关于她自己”的规则要 `bonus: 0.8`,否则会被实体泛聊 `entity_*`(1.6 分)压住;带状态变体的默认规则(how_are_you_default)反而要压低到 0.5。
- 测试夹具 `engine` 关闭了随机生活事件(`e.life.events = []`),保证规则测试确定;事件用 `tests/test_life.py` 单独测。
- 同一执念的台词要 ≥4 条且 `penalty_window: 30`,否则几轮内就会重复。
- M8.5/8.7 完成: `Message.kind=recall`(“撤回了一条消息”,`timing.recall_chance`;下一轮 `conv.recalled_prev` 供规则判断,用户问“撤回了什么”有对应回答,没撤回过就否认);
  `timing.style`: 心情好→“哈哈哈哈”/emoji/“～”,心情差→🙃😭,没精力→不打句号/😴,问句不加装饰。
- M8.6/8.8 完成: `engine.nudge(sid, idle_s)` 三级主动搭话(阈值 `persona.idle.after_s`),第三级她“去忙了”(`conv.gone`),用户回来时 `idle_user_back`(interrupt 通道)先打招呼再回答;
  CLI 脚本里写 `/idle 60` 模拟沉默,交互模式 `--idle-after N`;HTTP `POST /idle`。
  `engine.opening()` 对老会话: `mem.returning`/`mem.gap_h`(临时键),隔 ≥6h 视为新的一天(`life.new_day`: 换零工、手机满电、收入清零),并可回访旧话题。
- M8.9/8.10 第一轮审阅(热络型/冷淡型/试探型三类用户脚本,见 `tests/test_review.py`): 修了 词典漏词(最近怎么样/不稳定/你爸妈怎么看/周末干嘛/要不要一起)、
  实体泛聊压住 tease、代词错位(我妈→你妈,`engine._flip`)、被打断那轮不再追加 append、期待回答的规则不再劫持 谢谢/晚安、`你好烦` 不是 greet(词典用负向先行断言)、
  新增边界规则(不给小区地址/不发自拍)、被说烦时会反驳(`blamed`)。**工作流: 写脚本 → 跑 `python -m nightshift --fast --seed N --script x.txt` → 读 → 修 → 把句子加进回归测试。**

## M9 (第二轮拟真) 进度与约定
- M9.1 完成: 词典新增 act `advice`(建议类问题) 与 topics `pet / meta_recent / meta_old`; 新规则文件 `rules/opinion.yaml`
  (她从不当人生导师: 先自嘲没资格,给一句具体的,再把问题抛回去 `expect: self_view`)。
- 新 slot `{last_said}` = 她上一次真的发出的最后一条气泡(engine 存在 `st["last_bot"]`);用户问“你刚才说啥”时**引用原话**而不是编。
  新 slot 必须登记到 `config.KNOWN_SLOTS`,否则 pack 校验失败(这是好事,防拼写错误)。
- `life.rates.event_gap`(默认 4 轮): 任意两个生活事件之间的最小间隔,解决“饿+充电+来单”扎堆。
- **expect 规则要防劫持**: 跟进类规则(advice_followup)必须加 `user.topic: none` + `user.new_topic: false`,否则用户换话题时被它吞掉。
- 她问了用户问题就设 `expect`(如 ask_pet→pet_answer),并写对应跟进规则,否则 append 通道会立刻抛出无关话题(问完“你养吗”就接“房东催房租”)。
- M9.2 完成: **反问接续**。`engine._REFLEX` 匹配 `你呢/那你呢/你也是吗…`(整句),若上一轮有话题/实体(`st["prev"]`),
  就把 `a.topics/a.entities` 替换成上一轮的并置 `user.reflex=true`、`is_question=true`——于是 `ask_*` 等规则自然回答“她自己的版本”。
  上一轮没话题时保持原样(落到 how_are_you)。`rules/context.yaml` 兜底只有实体的情况。新增规则文件不用改 Python。
- M9.3 完成: **偏好一致性** `taste.py` + `persona.yaml: taste` + `rules/taste.yaml`。对任意 X 的“你喜欢/怕/讨厌 X 吗”: 手写 `fixed` 优先,
  否则 `sha1(seed|X)` 决定档位(love/like/meh/dislike/hate)和理由 → **同一个 X 永远同一个态度**(跨会话、重启不变,无需存库)。
  用户说“我喜欢 X”时她会同意/不同意/无感(不是应声虫)。键: `user.like_kind/verb/stance/obj`; slot `{like_obj} {like_reason}`。
  坑: 惰性正则会把“什么”切成“什”,所以 `_BAD_OBJ` 要对 **整个尾部** 判断; 抽到的宾语要去掉前导动词(吃/喝/看…)。
  想改她的口味: 只改 `persona.yaml: taste.fixed`,别改 Python。
- M9.4 完成: **用户画像** `profile.py` + `persona.yaml: profile`(宠物/职业/城市词表) + `rules/profile.yaml`。存在 `st["profile"]`,并镜像成 `flag.pet/job/city`;
  `flag.facts`(有无任何事实)、`user.learned`(这一轮刚透露了啥,如 "city,job")供规则用。slot: `{user_facts} {user_pet} {user_pet_full} {user_pet_wrong} {user_job} {user_city}`。
  她只复述**用户真说过的**(测试断言“只说了仓鼠就不能出现程序员”);`recall_pet_slip` 40% 概率先说错宠物再自己更正(bonus 必须高于 recall_me_known,靠 `chance` 控频)。
  坑: `我叫什么` 曾被抽成名字“什么”→ nlu 名字黑名单(什么/啥/谁)。“我叫什么吗”这种尾巴也要过滤(用 `in` 不要用 `==`)。
- M9.5 完成: **表情包** `timing.yaml: sticker` + `HumanPlanner._sticker`: 按心情(pos/neg/tired/neutral 池)偶尔单独发一条 `Message.kind="sticker"`,文本形如 `[表情包:狗头]`;
  问句结尾/已带 emoji 时不发。规则里写 `||[表情包:xx]` 也会被 planner 识别为 sticker。sticker **不进** `last_bot`(“你刚才说啥”不会引用表情包)。
  用户发 `[表情包]/[图片]` 或纯 emoji → `rules/stickers.yaml` 按 vibe 反应(emoji 写进了 lexicon 的 pos/neg 词表,所以有情绪极性)。
  顺手修: 积极的 ack(“太好了/真不错”)不再被 ack_cold_* 当作“心情不好”(那几条加了 `user.sentiment: {ne: pos}`),新增 `ack_positive`; `赚了好多` 算 brag。
  **前端/客户端要渲染 kind=sticker**(CLI 目前只是原样打印文本)。
- M9.6 完成: **情绪感染 + 关系推进**。
  - `gentle` 模式: 用户情绪为 neg(complain/share/chitchat/ack)时,planner 不发表情包、不加 emoji/～(ctx["gentle"])。
  - `engine._stage(trust)` → `conv.stage` = stranger/acquaintance/close(阈值 `persona.relationship.stages` [0.35,0.6]);`conv.stage_up` 为升级当轮标记。
  - `rules/relationship.yaml`: 到达阶段 **且** 聊够轮数(6/14)才说“聊得自在/很少聊这么久”(once);用户难过时不说。教训: 信任度靠夸奖会一下子蹿高,里程碑台词必须再加 `conv.turn` 门槛。
  - 称呼: `engine._nickname`,trust≥0.45 且知道名字时 15% 概率、8 轮冷却在回复里叫名字(`persona.nickname`);设了 expect / no_append 的规则不叫,避免打断问答。
  - 真正的痛苦(`valence<=-2`)优先级高于话题类吐槽: `complain_strong*` bonus 1.5(之前被 `complain_boss` 的老板梗压住,用户说“快崩溃了”她却在讲甲方)。
- M9.7 第 1 轮审阅(脚本留在 `tests/scripts/review_*.txt`,用 `python -m nightshift --fast --seed 21 --script tests/scripts/xxx.txt` 回放): 
  新增 `rules/rev2.yaml`(今天赚多少/笑话/推荐歌影书/聊天请求/怎么不说话/你说话好假/借钱/旅行/恋爱史/天气冷热/见面边界…共 ~35 条)、
  `taste.skill`(“你会X吗”按哈希稳定:good/some/none + 手写 `taste.skills`)、**情绪陪伴模式** `conv.sad_turns`(用户失恋/崩溃/自责后 4 轮: 不接生活打断、不追加 append、
  `listen_sad` 倾听式回复)、反问允许前缀(“是啊 你那边呢”)且把上一句原文放回 `user.text`(让 weather_hot 之类 regex 规则看得到)。
  **踩坑**: 在 persona.yaml 末尾“追加”块时,缩进会静默挂到上一个顶层键下(skills 曾挂在 nickname 下,YAML 不报错、功能静默失效)→ 追加后必须 `yaml.safe_load` 检查键归属;
  `吉他` 含代词“他”,代词黑名单要先剔除这类词;引用原话 `{last_said}` 要去掉逗号,否则 planner 会把引用拆成两条气泡。

## M10 (第三轮拟真) 进度与约定
- **接手第一步**: 读本文件+TODO.md; 沙箱里仓库在 `/app/nightshift-chatbot`(没有就 clone); 令牌**只在推送时**用 `GH_TOKEN=xxx /tmp/push.sh "msg"`(脚本不在仓库里,内容见上文: `git -c http.extraHeader="Authorization: Basic base64(x-access-token:TOKEN)" push origin HEAD`)。
- M10.1: 长对话审阅 r4。新增 `rules/r4.yaml`; lexicon 新话题 live_alone/rent_amount/past_job/childhood/fear_q/anger_q/annoy_q/judge_me/drop_topic/recall_pet_name/recall_job/already_told/lonely;
  `profile.py` 新增 `pname`(宠物名;键名故意不叫 pet_name,因为 `user.learned: contains pet` 是子串匹配会误命中)+ `user.pname_hit` + slot `{user_pname}`。
  **吐槽安静模式** `conv.vent`: gentle(neg 的 complain/share/chitchat/ack)后 3 轮,不接生活打断、不追加 append。
  **坑**: lexicon 里 `<sentiment>` 词表是**纯子串**(按 `|` 切),不能写正则(`被.{0,3}骂` 无效);`<act>/<topic>` 才是正则。
- M10.2-10.4 在 `rules/human2.yaml`,状态键由 engine 维护: `conv.care_pending/care_age`(hurting 时置位,`hurt_turn` 刷新)、`conv.snapped`(mood<-0.3 且原因在她自己: 饿/没电/钱压力)、
  `conv.sleepy/sleepy_n/asleep`(规则里 set/add)。`asleep_silent` 用 `silent: true` 已读不回; `engine._wake()` = 新的一天(换零工+清睡意),开场(opening)隔 ≥6h 或会话内隔 ≥6h 都会触发。
  `opening` 里规则带 `expect` 现在无论有没有 callback 都会生效(open_care 需要)。
- M10.5: `engine.respond_burst`; 合并成一句(用“，”连接)交给同一条管线; `timing.burst_wait_ms`(默认 1200ms/多一条)让首气泡更晚出现。
- 测试: `tests/test_m10.py`(强制状态用 `conftest.force`; 强制深夜用 `time.minutes`; 改历史时间用 `engine.storage.db.execute("UPDATE turns SET ts=ts-36000 ...")`)。
- M10.6: `python -m nightshift.tools repeats [--turns N --sessions K]`(口头禅过拟合检测, `tools.repeat_stats` 被测试调用)。睡着后连续被敲 4 次 → `asleep_wake`(醒来、`conv.slept` 当晚不再犯困)。
- M10.7 (`rules/r5.yaml`, 脚本 review_r5_night / r6_cold / r7_talker):
  **NLU bug**: 否定词表含“别”,“特别开心”被判成 别+开心(neg)。`nlu._NOT_NEG` 排除 特别/分别/告别… 。**凡是词表里的单字否定词都要想想“XX别”类复合词**。
  关心(`conv.care_pending`)现在只在**持续低落**(连续 2 轮 neg `conv.neg_streak`,或失恋/自责)时触发,一句抱怨不算。
  `它` 指代宠物: `st["pet_ctx"]`(最近 3 轮聊过宠物)→ `user.pname_hit`; “我还养了一只狗”(还/也/又 前缀)现在能抽到宠物。
  通用跟进规则(feel_better_say)要加 `conv.expect: none`,否则抢掉 `cb_answer` 这类“回答她问题”的规则。
- M10.8: 用户暂离。`user_brb_say` set `conv.user_away`; engine 每轮算 `conv.away_prev`(用户这轮不是又一次暂离才算);`user_back_greet` 是 interrupt 通道; `nudge()` 在 `conv.user_away` 时返回 None。
- M10.9 (`rules/r6.yaml`, review_r8_mixed): 日常人生问句。**规则分数经验**: 规则条件多 → specificity 高 → 会压过更具体的规则;`fallback.yaml: ood_personal_question`
  条件很多(5.6)所以用 `bonus: -3` 压回 2.6,并且只在平稳状态(mood/trust/patience 区间)生效,否则会抢掉状态路由测试。`你会X吗` 这类 taste.skill 规则 bonus 很高,
  “你会买房吗”这类要自己写更高 bonus(4.0)。lexicon `<topic>` 之间互相吃: 加新话题后跑 `pytest` 看是否有旧话题被抢(曾:面试紧张 同时命中“我面试”和“你面试”)。
- 当前: 277 项测试; coverage(含审阅脚本语料)6000 轮命中 ≈200/310 规则; repeats(8×60 轮)近距离重复 ≈1。

## M11 (第四轮拟真) 进度与约定
- **接手**: 仓库 clone 到 `/tmp/nightshift-chatbot`(沙箱工程根 `/app` 只是无关的 Next.js 模板); 令牌只在推送时临时传入,脚本 `/tmp/push.sh`(不在仓库里:
  `git -c credential.helper= -c http.extraHeader="Authorization: Basic base64(x-access-token:$GH_TOKEN)" push origin HEAD`; clone 后立刻 `git remote set-url` 去掉令牌,保证 `.git/config` 里没有令牌)。
- **ADR(重要): 机器人试探 = 诚实升级,不再硬否认**。第一次随口问 → 打趣但**不声称自己是真人**(`probe_bot_first`); 第二次追问,或带“说实话/认真/别装/老实说”(topic `bot_sincere`) → 如实说是程序在扮演 hyato(`probe_bot_sincere` / `probe_bot_repeat`, 置 `flag.bot_known`);
  之后任何证明/追问都保持一致(`probe_bot_known`),用户说“无所谓”就翻篇(`bot_dismiss_say`)。`cfg.disclose: true` 则第一次就直说。`conv.honest`(4 轮倒计时)期间不插“我妈来电话了”之类生活打断/追加,语气放软。
  人设里的零工/房租是“设定”,不是对用户撒谎的素材。以后改这块**不要**加回“我是真人/不信发语音”这类句子(测试 `DENIALS` 会拦)。
- M11.1 `rules/r7.yaml`: 恋爱倾诉(crush_user / crush_signal / confess_q / reject_fear / date_plan / decide_go / nervous_user / ideal_type)。`conv.crush`(persona.yaml `focus`)倒计时 8 轮: 期间 “他今天给我带了奶茶”
  走 `crush_share_say`、不追加旧回溯(避免“你之前说同事时不开心”这种误报)。**坑**: `我(决定|要)…约` 的正则会把 “我要不要表白” 当成决定 → 用 `要(?!不要)`; `要不要约` 同时是 lexicon 里 tease 的触发词,所以 date_plan 规则 bonus 要 ≥5。
- M11.2 **同话题追问**: `engine` 在 `st["topic_hist"]` 里记 (turn, 主话题), `user.topic_repeat` = 近 `repeat.window`(8) 轮内同一话题被问了几次(“你喜欢X吗”没有 topic 时用 `like:X` 当话题; `你在干嘛` 不带问号,靠 `repeat.always_topics`)。
  第 2 次且换了说法 → 答案前加随机前缀“刚说过啦，”(`repeat.prefixes`, 规则 id 含 `again` 的不加); 第 3 次 → `topic_repeat_protest`(bonus 6)。`question_markers` 补了 `喜不喜欢|要不要|想不想…` 这类正反问。
  **事实一致性**: 吃饭 `flag.ate_ans`(“yes”/“no” 必须**加引号**,YAML 1.1 会把裸 yes/no 变布尔)→ 第二次问口径一致(`ask_eaten_again_*`),`_wake` 新的一天重置。
- M11.4 **话题日历** `stories.py` + `persona.yaml: stories` + `rules/stories.yaml`: 用户说“我明天要去面试/周末就约他/下周看房/我妈要来”(种类词 + 时间词或意图词,排除“已经/被拒/昨天”等过去式,排除“你面试过吗”)→ 存 `st["stories"]`;
  用户隔 ≥`min_gap_h`(6h)再来: `opening()` 里 `mem.story_due` → `story_followup_open`; 没走 opening 直接发消息 → `story_followup_append`(追加在第一句回复后)。规则 `group: story` 被发出就算问过(`engine._story_asked`),只问一次;
  用户回答时 `conv.expect: story_answer` → `story_answer_pos/neg/neutral`(bonus 6/6/4,要压过 `good_news_work` 这类泛规则),并 `memory.mark_text_called` 让同实体的泛回溯不再重复问。新槽位 `{story_label} {story_ago}`。
  新增“故事种类”只改 `persona.yaml: stories.kinds`; 不能把模块命名成 `calendar`(与标准库重名)。测试时用 `age()`(见 tests/test_stories.py)把 `turns.ts` 和故事 `ts` 同时拨回去。
- M11.5 **犹豫** `Message.hesitate_ms / hesitate_gap_ms`(`timing.yaml: hesitate`): 不新增空文本气泡(会破坏所有客户端和断言),而是给某条真实气泡加字段 → 客户端先显示“正在输入”,停掉,隔 gap 再真正输入。
  不和撤回(recall)同时出现; `ctx["weighty"]`(用户 gentle/难过/倾诉、她在诚实回答)概率 ×3。CLI 已渲染,HTTP 靠 `to_dict` 带出。
- M11.7 (`rules/r8.yaml`, review_r12_daily): **回溯期待劫持**是这轮最大的坑 —— 她追加“现在好点了吗”后设了 `expect: callback_answer`,下一句“你周末干嘛/说个笑话”被 `cb_answer_any` 当成回答吞掉。
  现在 cb_answer_* 排除 advice/invite/tease/help/probe_bot,`cb_answer_any` 要求 `user.topic: none`。**凡是设 expect 的追加规则,都要检查对应跟进规则会不会吞别的问题。**
  “我要去洗澡了” 词典里既是 bye 又是 user_brb: `user_brb_say` bonus 6 才压得过 bye_default。回溯文案别用“气消了没”(恐惧/紧张也会被记成 neg),`bye_callback` 不对动物实体说“那边加油”。
- M11.8 (`rules/r9.yaml`, review_r13_close): 亲近关系类问题。**情感安全约定**: 用户说“我喜欢你”时 — 没说明身份: 温和刹车(先当朋友、别放太多心思在我身上); 已说明是程序(`flag.bot_known`): 如实说回应不了这份喜欢,建议找真正能回应的人。
  `你会想我吗/你对我什么感觉` 同理分 known / unknown 两套。不要写成撩人或暧昧话术。情感类话题已加进 `repeat.ignore_topics`(不套“刚说过啦”前缀)。
- 当前: **356 项测试**; repeats(8×60 轮)近距离重复 ≈3; 审阅脚本 r1–r13 在 `tests/scripts/`; 规则约 470 条。
- 沙箱注意: `read_file/create_file` 工具只认工程根(`/app`)内的相对路径,操作 `/tmp/nightshift-chatbot` 要用 bash(heredoc/python)。


## M12 (第五轮拟真) 进度与约定
- **接手(本轮)**: 仓库在 `/tmp/nightshift-chatbot`; 令牌只在推送时用 `GH_TOKEN=xxx /tmp/push.sh \"msg\"` 临时传入(脚本不在仓库,内容: `git -c credential.helper= -c http.extraHeader=\"Authorization: Basic base64(x-access-token:$GH_TOKEN)\" push origin HEAD`),
  `.git/config` 里不含令牌。克隆用临时 `GIT_ASKPASS`。`python3 -m pytest -q` 基线 356 项。
- M12 起点: `review_r14_repair.txt` 探索脚本,问题清单见 TODO.md M12。
- M12.1/12.2 (`rules/m12.yaml`): 纠正(`user_correct`: 你记错了/我说的不是这个) → 认错但不卑微,带 `expect: restate`(她刚让你重说,所以**不会再追加**无关碎碎念);
  有 `flag.facts` 时只复述用户真说过的事实。另有 今天干嘛/讲讲你的一天/外号/打赌/猜谜流程(`conv.expect: guess_result`)/会不会消失(`bot_known` 分诚实版)/劝睡(深夜版)/笑死我了/可爱/幸运。
  **坑**: 新话题正则要想想“被吞”: `叫我什么` 会吞 `你叫我什么都行`(加了 `(?!都|也|随)`); `^你好` 的 greet 正则会吞 `你好可爱`(已加否定先行断言)。
- M12.3 **生活日记** (`life.py` + `engine._wake/_slots`): `life.day` 是虚拟天计数(`new_day` **不**重置它,`Life._KEEP`),每次新的一天把结束的那天 `{gig, earned}` 记进 `st["diary"][day]`。
  问“昨天/前天/上周末”时从日记取(`past_entry`);**第一天之前的过去按需编造一次并存进日记**(`_invent_day`),所以问两次一样,隔天后“昨天”变“前天”仍然一致。
  槽位 `{yday_gig} {yday_earned} {d2_gig} {d2_earned} {wk_gig} {wk_earned}`(缺失则整条备选丢弃,每条规则都留了无槽位兜底)。`mem.yday`=刚过了新的一天,`m12_open_yday` 开场偶尔提昨天。
  测试注意: 测试里直接调 `engine._slots` 后必须 `storage.save_session`,否则编造的过去不落库、每次重编。
- M12.4 **连续剧 arcs** (`life.yaml: arcs` + `arc_rates`): 房租缺口/甲方改稿/正式岗面试/手机屏幕/室友噪音/我妈要来,每条 3-4 阶段,每 ≥8 轮 30% 概率推进、隔夜 70% 推进; 演完一条换下一条,**全演完就循环**(生活是重复的),不会没有故事线。
  `{arc_text}` = 当前阶段(一个**不带“我/对了”开头的子句**,规则负责包装)。新进展置 `life.arc_pending`(持久),append 通道有空就说(`m12_arc_news`),被 expect 挡住不丢。
  用户问“房租后来怎么样了”→ `Life.arc_status`: generic/hit(讲当前阶段) | done(“早翻篇了”) | none(**“这事我没跟你提过”——诚实,不凭空编**)。arcs 必须写 `keys` 关键词,新增 arc 同时要想想 `arc_q` 词典正则要不要加词。
- M12.5 **存量 bug**: `weighty` 从 M11.5 起就没传给 planner(统计测试靠运气过); 现在 `engine._respond` 在 `hurting/sad/honest/crush` 时传 True。**凡是“ctx 里的某个键”都要有测试断言它真被传了,不能只测效果。**
- 当前: **390 项测试**。
- M12.6 (r15): **自我披露对等**: arcs 有 `relate` 话题表,engine 每轮算 `user.arc_relate`(arc_q 除外)。吐槽(neg 且 valence>-2 且 `conv.sad_turns: 0`)→ **主通道** `m12_relate_vent`(吐槽安静模式 `conv.vent` 会挡 append,所以不能用 append);
  中性话题 → append `m12_relate_chat`。真痛苦(valence≤-2)仍归 `complain_strong`,她不抢戏。
  `listen_sad` 加了 `user.topic: none`: 陪伴模式 4 轮里用户换到具体话题(房租/妈催婚/手机)要给话题化回应,而不是复读“然后呢,你当时怎么想的”。
  `persona.yaml: reflex_map`: “你呢”接上一轮话题时把用户视角话题换成她的版本(interview_user→interview_ask…)。新增成对话题时要同步这里。
  `user_battery`(我手机快没电) 与 `battery`(你手机还有电吗) 是两个方向; 她的电量低时答“巧了我也是”。**同一个关键词常有“用户的事/她的事”两个方向,加词典时要成对想。**
- 当前: **396 项测试**。
- M12.6b (r16 多天): **多天审阅脚本** 用 `/age 30`(隔 30h 再来,她 `opening`)和 `/set time.minutes 1400`(强制深夜): `python -m nightshift --fast --seed 7 --script tests/scripts/review_r16_days.txt`。
  发现的坑: (1) 连续剧隔夜会跳过没讲过的阶段 → 每条阶段文本必须**自成一体**(点名主体,测试 `test_stage_texts_stand_alone`);
  (2) 她口头执念(房租还差三百多)与 arc 的“这事我没提过”冲突 → arc 可标 `evergreen: true`,状态 `evergreen` 永不否认;
  (3) 她追问了别的(`expect: callback_answer`)时用户却报了面试结果 → `close_if_reported` 直接覆盖 expect 为 `story_answer`;
  (4) 规则只有带槽位的备选时,槽位缺失会让 `realize` 空 → 落到 `_safety`; 依赖 arc 的规则必须加条件 `life.arc: {ne: ""}`(`m12_news_arc` / `m12_vent_arc`)。
  `share_neg_trust` 里有一句“我连你叫什么都不敢记”会和已知名字矛盾,已删——**台词不要假设“用户没说过什么”**。
- 当前: **407 项测试**。

## M13 (第六轮拟真) 进度与约定
- **接手(本轮)**: 仓库在 `/app/nightshift-chatbot`(沙箱工程根 `/app` 是无关的 Next.js 模板); 令牌只在推送时临时传入:
  `GH_TOKEN=xxx /tmp/push.sh`(脚本在 /tmp,不在仓库: `git -c credential.helper= -c http.extraHeader=\"Authorization: Basic base64(x-access-token:TOKEN)\" push origin HEAD`);
  克隆同理用 extraHeader,`.git/config` 不含令牌。依赖: `pip install --user --break-system-packages pyyaml pytest`。基线 `python3 -m pytest -q` = 407 项。
- 计划见 TODO.md M13。
- M13.2 **星期** (`agenda.py`): `time.weekday`(0=周一; 新会话取**真实**今天) / `time.weekend` / `time.tomorrow_weekend`; 虚拟时钟跨午夜 +1(`Agenda._tick`),新的一天(`Life.new_day`)+1。
  槽位 `{weekday_text} {tomorrow_text}`。用户说“今天是不是周五了/明天周几”→ `agenda.weekday_claim` 算出 `user.wd_which`(today|tomorrow|other) 和 `user.wd_claim`(yes|no|none),规则按这两个键答,**对就说对、错就纠正**。
  gigs 可写 `weekend_x/weekday_x` 权重倍数(地推/家教偏周末,仓库偏工作日);日记条目带 `wd`。`你周末干嘛` 的 `weekend_q` 要排除“上周末”(past_weekend)。
- M13.3 **用户建议改变她的故事**: 词典 `advise_her`(你该/建议你/我觉得你该… 排除 `要不要…我/一起`) → `Life.advice_target`: 若建议命中某条 arc 的 `keys` 且它是当前 arc 或 evergreen → `life.advised=arc_id`;
  该 arc 下次**推进阶段**时用 `took[i]`(life.yaml 每个 arc 必须有与 stages 等长的 `took` 列表,第 0 项 null,文本自成一体且含“你”)并清掉 `life.advised`; `你谈了吗` 在 advised 时答“还没呢”。
  **坑**: 判断“有没有值”用 `exists: true/false`,不要用 `ne: ""`(键不存在时 ne 恒真)。
- M13.4 **二选一小游戏** `games.py` + `persona.yaml: games`: 开始(`game_invite`)→ 每轮用户回答 → 她按手写的 pick/why 回应并出下一题,`max_rounds`(5)后收尾; 状态 `st["game"]`,规则看 `user.game_step`(start|next|end|stop|none) 与 `conv.expect: game_choice`。
  用户中途问真问题(is_question 且长度>4)不会被游戏吞掉。题目里**不要写逗号**(planner 会把一道题拆成两个气泡,测试拦着)。
- 猜谜: `m12_guess_wrong` 现在 `expect: guess_reveal`,用户报答案走 `m13_guess_reveal`(以前答案被泛规则接走并追加无关连续剧)。
- **坑(这轮踩的)**: 词典 `<topic name>` 重名会**静默覆盖**(我新加的 `want_pet` 覆盖了 M11 的同名话题)→ 新增 topic 前 `grep -c 'topic name="xxx"'`,测试 `test_topic_names_are_unique` 现在会拦。
- 当前: **446 项测试**。
- M13.1 **引用回复** `Message.quote`(`engine._attach_quote`): ①`interrupt` 打断后(away_return 之后的第一条正常气泡)引用用户原话; ②`respond_burst` 连发里有问句时,引用最后一个问句(90%)。
  是否引用由文本哈希(crc32)决定,**不额外消耗 rng**(种子对话不会因此漂移); <3 字不引用; 只有一个气泡带 quote。CLI 渲染 `┌ 回复你：「…」`; HTTP 自动在 `messages[].quote`。**客户端要渲染它**。
  实测(真 socket): `python3 -m nightshift.server --port 8799 --db :memory:` + curl `/chat`(**别用 `pkill -f nightshift.server`**: 会匹配到自己的 shell,用 `kill $!`)。测试 451 项。
- M13.4b (r18, `review_r18_banter.txt`): **轶事** `anecdotes.py` + `persona.yaml: anecdotes`(kind→[{tell, then}]); 词典话题 `anec_<kind>`(kind 必须是 persona 里有的),`anec_more`=后来呢/真的假的/那你怎么办的。
  engine 算 `user.anec_step`(tell|tell_again|more|done|none) 与槽位 `{anec_tell} {anec_then}`; tell 设 `expect: anec_follow`,more 再设一次(第二次追问得 done=“没后续了”,不会编第三段)。
  **讲故事规则的通用模式**: 用户追问只有短句,上下文只能靠 expect + 引擎状态(st["anec"]),不要指望词典识别内容。新增故事只改 persona.yaml(tell/then 都要自成一句、不含槽位)。
  心情问答: `你今天开心吗` 按 `self.mood` 三档回答并 `expect: mood_why`,`为什么` 按同一档给理由。短句补洞见 m13.yaml 末尾(asleep/ask_perm/joking/just_asking/talkative/envy/gig_free/spicy/wake_early/weather_you)。
  调参: `recall_chance` 0.06→0.03(35 轮 3 次撤回太多); `累死` 移出 strong_neg(下班累死了不是重度痛苦); `listen_sad` 加 `user.sentiment: {ne: pos}`。
  **测试里比较她的原话要去标点**(planner 会拆气泡/换标点/注入错别字再更正)。当前 **472 项测试**。
- M13.7 (r19 多天): 回溯记忆是“用户的事,她来关心”,**用户在给她建议时方向相反** → `advise_her` 那句话 `memory.mark_text_called`,否则隔天会问“房东那事有进展吗”。
  隔天汇报: `_wake` 里若 `life.advised` 存在,80% 置 `life.advice_pending/advice_text(=took[1])/advice_told`; 规则 `m13_open_advice`(open) / `m13_append_advice`(append,`set: life.advice_pending false`,所以被挡住也不丢); 之后问该 arc → `arc_status=="advised"`(`m13_arc_q_advised` 复述汇报,不会“没跟你提过”)。
  `conv.reopen_turn/conv.fresh_open`: 她迎接回来的用户后的第一句问好是正常的(`m13_greet_reopen`),不是重复问好; `_wake` 清 `topic_hist`。当前 **478 项测试**。


## M15 (第八轮: 连贯性专项) 进度与约定
- **接手(本轮)**: 仓库 clone 到 `/tmp/nightshift-chatbot`; 令牌只在推送时用 `GH_TOKEN=xxx /tmp/push.sh "msg"`(脚本在 /tmp 不在仓库: add -A + commit + `git -c credential.helper= -c http.extraHeader="Authorization: Basic base64(x-access-token:TOKEN)" push origin HEAD`);
  `.git/config` 里不含令牌。依赖 `pip install --user --break-system-packages pyyaml pytest`。基线 556 → 现在 601 项测试。
- **起因**: 用户反馈“角色对话不连贯,容易切话题”。r23(顺着话题追问)/r24(日常流动)脚本暴露: 兜底后乱插生活碎碎念、短追问(`为什么/结局呢/好看吗/一单多少钱`)接不上、回溯在用户正讲别的事时硬插。
- **话题线程(engine `_respond` 里 `# M15 conversation thread` 段)**:
  - `conv.focus`(bool): 3 轮内用户仍在她刚答的话题上(追问 `fu_*`、同话题、无话题短碎片、`那个/它/刚才` 指代)。focus 时: **不触发 interrupt(来单/电话),append 只放行 milestone/care/repair**,`ood_*` 之后不追加。
  - 追加(append)分级: focus → 仅 `_ASIDE_OK_GROUPS`; 用户提问或她的回答是实质性的(`rule.specificity>=2.5`) → 只放“关于用户”的组(story/relate/body/dawn…); 用户在讲述(陈述句≥5 字)或带话题的陈述 → **一律不追加 callback**(“对了你之前说的…”); 用户给不出内容的轮次才放行 callback/arc 新闻/pull。
    规则的 group 决定它算不算“关于用户”: 只有 `relate`(她把你的事联系到自己)是特意放行的,其他自说自话类 aside 保持 `aside`。
  - 追问解析: lexicon 话题 `fu_why/followup_q(=然后呢)/fu_eval/fu_what/fu_end/fu_howmuch/really_q/fu_react/fu_try` → `engine._FU_KIND` → `user.fu`(why|more|eval|what|end|howmuch|real|react|try|none)。**只看第一个真话题**(`me_too` 可跳过),所以 `你为什么不回我`(you_silent)、`那你为什么不找个正经工作`(why_no_job)不会被当成追问。
  - **Rule.follow**(rules.py 新字段): `follow: {why|more|eval|what|end|howmuch|real|react|try: [台词…]}` = 用户下一句是对*这条回答*的追问时她说什么。engine 在 `st["thread"]` 存 {rule, turn, follow, slots}(只有带话题/实体或带 follow 的主规则才刷新线程; `ood_*`/`th_*`/catchall 不刷新),追问命中则置 `thread.hit=true`,`th_follow_hit`(bonus 10)说 `{follow_line}`(台词里可用 `{like_reason}` 等线程快照槽位)。同一种追问只答一次(用掉就从线程里删),第二次落到 `th_*_generic`。
  - **新增 follow 的做法**: 在规则 id 那行下面加 `follow:` 块(见 `/tmp/w/addfollow.py` 思路或手写); 台词必须对该规则的**所有 say 分支**成立(一个 follow 对应整条规则,不是某个分支); 否则把规则的 say 收敛成口径一致的几条(shows_q_say 就这么做的: 所有分支都是《雾港》)。
  - `rules/thread.yaml`(`th_` 前缀,引擎靠前缀保持线程): `th_follow_hit` → `th_*_generic`(无 follow 时按追问种类的通用但**在上下文里**的回答) → `th_fu_nocontext`(没有可追的:“什么为什么,我没跟上”) → `th_ood_clarify`(线程里超纲问句: “你是问哪个”而不是“我就是个打零工的”)。**不要**在线程里再用打零工搪塞。
- `rules/m15.yaml`: lost_user(不知道该怎么办,不再“我不太会给建议”)、cope_q、meeting(+ 吐槽接续 `conv.prev_topics`)、plan_go(+ `expect: plan_go_answer` 只接“和朋友/一个人…”这类真回答,新陈述不吞)、exp_bare。
- 用户的宠物: `user.pet_talk`(= pname 命中,或 3 轮内聊过宠物且句中有“它”的陈述) + `pet_trait/pet_mess/user_angry` → `th_pet_*`(有名字/无名字两套,避免槽位缺失丢整条)、`th_user_angry_pet`。`profile.pet_rx` 现在认 `我家有只狗`。
- **expect 又踩坑**: 新的 `plan_go_answer` 一开始会吞掉任何下一句陈述(“我买了个新杯子”);凡设了 expect 的规则,配套的“回答”规则必须用 `user.text` 正则限定真的像回答。
- **反复出现的陷阱**: 词典里“好看吗/为什么/然后呢”这类短问句很容易被更早的 topic 抢走或抢走别人; 改完跑 `tests/test_m15.py::test_follow_up_topics_*`。`persona.yaml: repeat.ignore_topics` 里已加入所有 fu_* (否则追问会被加“怎么又问,”前缀)。
- r23/r24 探索脚本在 `tests/scripts/review_r23_thread.txt` / `review_r24_flow.txt`: `python3 -m nightshift --fast --seed 3 --script tests/scripts/review_r23_thread.txt`。

## M16 (第九轮: 连贯性专项续) 进度与约定
- **接手(本轮)**: clone 到 `/tmp/nightshift`; 令牌只在推送时用 `GH_TOKEN=xxx /tmp/push.sh "msg"`(脚本在 /tmp 不在仓库, 内容: `git add -A; commit; git -c credential.helper= -c http.extraHeader="Authorization: Basic base64(x-access-token:TOKEN)" push origin HEAD`)。
  依赖 `pip install --user --break-system-packages pyyaml pytest`; 基线 601 项测试。
- **审阅方法**: `python3 -m nightshift --fast --debug --seed 5 --script tests/scripts/review_r26_coherence_a.txt` (`--debug` 显示每轮命中的主规则/追加规则/打断规则)。
- r26 问题清单见 TODO.md M16。关键教训: 不是缺单条规则, 而是 **“用户在倾诉”** 这种状态没有被建模(M14 telling 只在 ≥2 轮后生效, 且只看“我”字陈述句)。
- **M16 新机制(都在 YAML/XML 里为主,Python 只有几处)**:
  - **trouble 模式** `conv.trouble`(engine `# M16 trouble mode`): 用户话题命中 `trouble/doubt_me/fight_ev/reconcile_q/blame_other`(lexicon)→ 5 轮内 `vent=max(vent,trouble)` = 不打断、不追加;只要用户继续讲述(`telling`)且距触发 ≤7 轮就续期(下限 2),**必须有上限**,否则 `test_callback_arrives_late_not_immediately` 会挂(回溯永远出不来)。曾尝试“任何负面陈述都触发”: 太宽,已删,负面陈述仍走原有 `vent`(3 轮)。
  - **用户陈述时不插自说自话**: engine 追加通道里 `no_cb`(用户在讲内容)时 `exclude_groups += aside/agenda/progress/body/dawn`。**所以所有“关于她自己一天”的追加规则必须设 `group: aside`**(m14 的 rent_day/just_paid/sunday_night/late_month/holiday_today 已补)。无 group 的规则在 `only_groups` 路径下**会被整体排除**(story_noted_append 就是无 group)——只想排除某几类时用 `exclude_groups`,别用 `only_groups`。
  - **规则得分 = specificity(条件权重和) + bonus**: 只靠 `user.text: regex`(权重 1)的规则,即使 bonus 5 也打不过 `th_ood_clarify`(ood+question+focus ≈ 3+4)。**想压住“你是问哪个”,要给问句配词典 topic(topic 命中会令 `user.ood=false`)**,m16 的 fav_type/name_opinion/music_q/sing_q/alone_fear 等都这么做。
  - `taste.habit` / `taste.have`(taste.py + persona.yaml `taste.habit_*/have_*`): `你平时看电影吗/你有存款吗/你做饭吗` 等,固定表优先,否则 `sha1(seed|obj)` 决定档位 → 同一对象永远同一答案;结果复用 `user.exp_level / like_obj / like_reason`(即 `rules/taste.yaml` 的 exp_* 规则)。只在 `topics ⊆ {money,hobby}` 时启用(避免抢话题规则)。评价类(`好听吗/怎么样`)不是习惯问句(`_HABIT_BAD`)。
  - **追问扩展**: `fu_how`(你后来/当时怎么办的)、`fu_feel`(那你难过吗)进 `_FU_KIND` 与 `FOLLOW_KINDS`;fu 循环里 `anec_more` 视同 `me_too` 跳过(否则 `anec_more` 排在 `fu_how` 前面时 fu 永远识别不出)。`th_how_generic / th_feel_generic / th_more_generic` 是线程里的通用承接。
  - **轶事**: 新增 `weird`(最奇葩的事)/`fight`(吵过架)两类;`真的假的` 在 `anec_follow` 里只是反应(`m16_anec_real`),**不消耗第二拍**(`后来呢` 才给 `then`)。
  - **“还没解决的事”跨天追问**: `persona.yaml: stories.ongoing`(吵架/找工作,不需要时间词,`resolved_pat` 结案);`stories.StoryBook.ongoing/resolved_re`。
  - 其它: `conv.pet_focus`(用户的宠物话题 ≤2 轮,陈述句续期 `pet_ctx`)、slot `{prev_topic_text}`(“刚才说到哪了”)、`guess_right` 不再被“对了你叫什么”的“对了”触发、`taste.skill` 排除 `你会想…`、`你怕不怕鬼` 取宾语“鬼”、`fu_feel` 不算用户在受伤(`hurting/gentle` 排除)。
  - **审阅脚本**: r26(a/b/c)/r27/r28 在 `tests/scripts/`; 用 `--debug` 看命中规则; 回归测试 `tests/test_m16.py`(36 项)。总计 637 项测试。
  - **踩坑**: 词典新 topic 名要先 `grep 'topic name="xxx"'` 看有没有重名(`self_doubt` 已被 M14 占用,`test_topic_names_are_unique` 会报);给 `neg` 情绪词表加词会改变 valence,可能让她“阈值以下”的吐槽规则(`m12_relate_vent` 要求 valence>-2)失效——加词后跑全量测试。

## M17 (第十轮: 调试/追踪工具 + 连贯性专项) 进度与约定
- **接手(本轮)**: clone 到 `/tmp/nightshift`; 令牌只在推送时用 `GH_TOKEN=xxx /tmp/push.sh "msg"`(脚本在 /tmp 不在仓库: `git add -A; commit; git -c credential.helper= -c http.extraHeader="Authorization: Basic base64(x-access-token:TOKEN)" push origin HEAD`)。基线 637 → 现在 702 项测试。**令牌出现在对话里过,请用户尽快在 GitHub 吊销并换新。**
- **工作流(必读)**: ① 写一段 15-25 轮的**长链路**脚本放 `tests/scripts/review_rNN_xxx.txt` ② `python3 -m nightshift.tools trace tests/scripts/xxx.txt --level 2` 或 `python3 -m nightshift --fast --debug 1 --seed 5 --db :memory: --script ...` **自己读对话** ③ 修(YAML/XML 优先) ④ 加回归测试到 `tests/test_m17.py` ⑤ `pytest` + `tools lint` ⑥ commit + push。
- **trace 工具(M17.1)**:
  - `engine.trace = True` → 每个 `reply.debug["trace"]` 含: `nlu`(act/topics/entities/ood/question) · `ctx`(focus/telling/listening/trouble/vent/sad/fu_kind/thread…) · `main`(候选 `cands`、被挡 `blocked`(cooldown/once/excluded_group/not_in_only_groups)、差一个条件的 `near`) · `append`(门控 `closed_by`/`mode`/`only`/`exclude` + 候选) · `interrupt`(`held_by`) · `state_delta` · `bubbles`(delay/typing/quote)。`engine.trace_sink` 可接 JSONL。
  - **trace 绝不改变对话**(`rules.explain()` 是纯函数,不抽 `chance` 随机数; `tests/test_m17.py::test_trace_does_not_change_the_conversation` 守护)。以后往 `_respond` 加 trace 内容也必须保持纯观察。
  - CLI: `--debug [1|2]`(2 = 候选/被挡/状态变化) `--trace FILE.jsonl`; tools: `python3 -m nightshift.tools trace SCRIPT [--level 0|1|2] [--jsonl out] [--flagged]` · `lint [SCRIPT...] [--seeds 1,2,3] [--quiet] [--fail-over N]` · `why SCRIPT TURN RULE_ID`(列出失败条件/被谁压住,**排查“规则为什么没触发”首选**)。
  - **lint 代码**: ASIDE_WHILE_ENGAGED / INTERRUPT_IN_FOCUS / SHALLOW_ON_CONTENT / FU_UNBOUND / OOD_ON_QUESTION / TOPIC_DROP / DOUBLE_QUESTION / REPEAT_BUBBLE / SELF_TALK_ON_USER_STORY。lint 只是启发式(SELF_TALK 里有合理的 relate),**以人读对话为准,lint 当回归指标**。基线(28 旧脚本×3 种子): 5.4 条/百轮; 现 34 个脚本 5.4 条/百轮, 但新增的 r29-r34(最难的长链路)中 r30/r32 降到 0-2 条。
- **M17 修出的结构性规律(比单条规则重要)**:
  1. **回溯(callback)是“切话题”的头号来源**: `cb_cold*` 必须 `conv.focus:false`(且 `cold_streak>=2` 时 focus 失效=线程已凉); 回答完问句后不追加回溯,除非 `conv.qa_streak>=3`(纯一问一答)。
  2. **ack 正则是前缀匹配**,`对了你养猫吗`/`哈哈你也太省了` 曾被吞成“应答”→ 触发 cb_cold / 笑什么。已加 `(?!.+你)`; **改 ack 词表要跑全量测试**。
  3. **兜底台词的时态/指代**: 通用 `你当时怎么想的` 只能用于过去事件(`share_neutral_past`); “你家有X啊” 只能用于用户说了“我家/我的/我养”(`entity_animal_own`); `想他` 这类带性别/恋爱假设的措辞要中性化。
  4. **用户在问她 vs 用户在说自己**: `为什么分手/还会想他吗` 是问她,不是用户 hurting(`asking_her`); 重复提问用**完整话题集合**判定。
  5. **脆弱/沉重时刻**(`conv.care_pending`≤10 轮、`trouble`、住院/确诊/去世 → 并入 `trouble` topic): 不打断、不发表情包(`ctx.no_sticker`)、不插自己的 aside/新闻。
  6. **裸应答(嗯/哈哈)**: 70% 概率顺着上一话题接 `follow.more`(`bare` 分支,犯困/难过/没新话时不触发),而不是换话题。
  7. **在线程里的未知问句**: 省略式 yes/no(`一个人吗`)→ `th_yn_elliptic`(白名单开头,**别放宽**,否则会吞真问题); 关于用户自己处境的 → `th_ood_self_q`; 其余才 `th_ood_clarify`。**每次发现“你指的是刚才那个吗”都是该补 topic 的信号**。
  8. 新 topic 压 `th_ood_clarify`(≈7 分)的办法: 词典里给问句配 topic(令 `user.ood=false`); 仅 `user.text` 正则的问句规则(权重 1)压不住,要么 bonus≥9,要么配 topic。
- **悬挂问题(owed question, M17 新拟真设计)**: 她问了问题(最后一个分句含 吗/呢/什么/哪/怎么…),用户却反问她别的、没回答 → `st["owed"]`; ≥3 轮后(≤10)在用户无内容/无线程时 `m17_owed_return`(append, group `owed`)补一句“对了我刚才问你的…你还没说呢”,**只一次**; 用户之后说了实质陈述(≥6 字)就清掉; 用户在讲述时不弹(`no_cb` 排除组含 owed)。slot `{owed_q}` 已登记 KNOWN_SLOTS。
- 人设事实(写进答案,**保持一致**,见 `rules/m17_persona.yaml`): 县城老家(大巴4小时) · 独生女 · 爸在老家厂里上班/妈在家带邻居孩子 · 大学谈过一次(他回老家考公,异地半年) · 最好的朋友=大学室友小雨(外地) · 合租室友小周+橘猫麻薯 · 奶奶还在/外婆前几年走了 · 单身。
- 脚本: r29 爱好深聊 / r30 老板倾诉链 / r31 全是短答(刻意) / r32 连环追问她 / r33 日常流 / r34 面试后跳话题。回归: `tests/test_m17.py`(含 trace 不变性、lint 合成用例、各脚本的关键句)。

## M18 (第十一轮: 隐式问句 / ML 话语功能层) 进度与约定
- **接手**: 令牌**只在推送时**: `GH_TOKEN=xxx /tmp/push.sh "msg"`(脚本在 /tmp,不在仓库; 内容: `git add -A; commit; git -c credential.helper= -c http.extraHeader="Authorization: Basic base64(x-access-token:TOKEN)" push origin HEAD`)。clone 后记得 `git remote set-url origin https://github.com/hyarto/nightshift-chatbot.git` 去掉 URL 里的令牌。**令牌出现在对话里,请用户尽快吊销换新。**
- **起因(用户真实对话 r35)**: 她开场“我在路边歇口气”,用户问 `hhhh，怎么就歇菜了` → 答“我就是个打零工的”(OOD 兜底); 她说完零工后用户 `如此！那岂不是很辛苦` → `诶，具体怎么回事`(出戏)。根因: 词典只认**字面**追问(`^这么累`),真实对话里的**隐式问句/评论**(反问、求认同、省略 wh)全落进 OOD 兜底。
- **ML 层 `nightshift/ml.py`**: 纯 Python 字符 1-3gram 多项朴素贝叶斯(零依赖,训练 ~30ms,进程内缓存),数据 `data/func_train.tsv`(`label\ttext`),留出集 `tests/data/func_eval.tsv`(准确率测试 ≥0.88,现 ≈0.91)。标签 = **这句话对她上一句起什么作用**:
  `react` 评论/共情她的处境(那岂不是很辛苦) · `why` 隐式追问原因(怎么就歇菜了) · `more` 请展开(说说看/怎么回事) · `check` 猜测式确认(你是不是又没吃饭/你不会一直这样吧) · `doubt` 质疑反问(至于吗/你确定/不然呢) · `agree` 共鸣(谁不是呢) · `ellip` 省略 wh(多久了/哪家/在哪) · `valid` 讲完自己的事后求认同(换你你气不气/你应该能理解吧/对吧) · `tell`/`back`/`other`(只做标记,不注入)。
  **加数据 = 改 tsv,不改 Python**; 加完跑 `python3 -c "from nightshift import ml;from pathlib import Path;print(ml.evaluate(Path('tests/data/func_eval.tsv')))"`。
- **接入点(engine.py)**: `_function()` 在词典分析后调用; 仅对**无词典话题、≤18 字(valid/ellip/agree 更短 `_ML_MAXLEN`)、置信度≥`_ML_MIN_P`**的话把标签映射成已有的线程话题 `fu_react/fu_why/followup_q/fu_check/fu_doubt/fu_agree/fu_ellip/fu_valid`,并置 `user.implicit=true / user.fu / user.func / user.func_p`。于是 **线程机制自动接管**: 上一条规则若有 `follow.<kind>` 台词(`th_follow_hit` bonus 10)优先; 否则落到 `rules/m18.yaml` 的通用答复(按 user.text 子类分: 辛苦/自由/厉害…、吃/忙/累/感受/工作…、真假/夸张/反问、多久/在哪/哪家…)。
  - **三条让步原则(踩坑得来)**: ① ML 绝不覆盖词典已识别的话题 ② 让给 taste 精确规则(like/skill/experience/habit/have,`你会弹吉他吗` 曾被当 valid) ③ `th_yn_elliptic` 改用 `user.lex_ood`(词典层 OOD)判断,因为注入后 `user.ood=false`。
  - **安全网**: 主规则选到 `catchall` 且 ML 置信度≥min+0.1 → 注入后再选一次(词典话题命中但没规则接,如 `是认真的吗`=anec_more)。
  - `怎么回事/咋了/啥情况` 即使 ML 判 why,也当 `more`(问发生了什么,不是问原因)。`你觉得呢/你说呢/换作是你呢` 紧跟用户**叙述**(含 了/又/被/把…、非问句)时是求认同 → `fu_valid`,不是反问“你呢”(否则她会答“我自己不养猫”)。
- **新机制/约定**: `FOLLOW_KINDS` 新增 check/doubt/agree/ellip/valid(rules.py); `persona.yaml repeat.ignore_topics` 含这些 fu_* (否则连问三次被 `topic_repeat_protest`“你今天怎么老问这个”); 重复前缀(“刚说过啦/你刚问过哦”)只用于 why/howmuch/what/eval/how/end/more,**不用于** react/check(曾对“这么少啊”说“你刚问过哦”)。
- **词典踩坑**: `人呢` 匹配 `家人呢`(→“不是不理你”) 改负向后行断言(XML 里 `<` 必须写 `&lt;`); `你家` 匹配 `你家人`; `认真的` 匹配 `你认真的`(应是 doubt,不是“我是认真的”); `一个人在这边吗` = live_alone; `他们不会说你吗` = parents_react_q。人设冲突: “一个人住久了”与合租设定矛盾已改。
- 脚本: r35(用户原对话) / r36(隐式追问职业链)。回归: `tests/test_m18.py`(分类器准确率、r35 八个种子、各类隐式探测、valid 探测、让步原则)。
- **探测工具(沙箱 /tmp/probe.py,不在仓库)**: 给定上文 + 一组探测句,逐句新引擎打印 `[rule_id] 回复`,发现“你是在问我刚才说的那个吗/嗯/没太跟上”就是该补数据或规则的信号。写法: `run(ctx, probes)`; 注意探测句要符合真实说话人(用户讲自己的事时,不会问“它没事吧”)。
