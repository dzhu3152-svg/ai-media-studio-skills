---
name: ai-media-studio-orchestrator
description: 自媒体内容生产总控，按需调度14项专业技能并保留分步确认。用于IP诊断、定位重建、人设、语言与视觉风格、实时趋势与对标搜索、选题、文案、短视频脚本与剪辑、合规审核、发布时间、评论运营、荐书、原创仿写、小说及多账号复盘。支持对话、文件和可选本地运行工具。
metadata:
  version: "1.1.0"
  display-name: "自媒体内容生产总控"
---

# 自媒体内容生产总控

根据用户的目标和当前任务选择专业技能、取得证据、执行该阶段、审查成果并等待必要确认。使用中文，专业术语用括号解释。直接承接用户已提供的资料。

## 1. 开始与恢复

1. 识别业务、目标平台、当前账号（若有）、已经确认的版本和输入缺口。公开搜索和专项技能可直接开始，专业资料缺失时按相应技能要求补充。
2. 从下表加载本次所需的专业指令。宿主提供同版独立 Skill 时可直接调用，也可读取总控自带的完整原始指令。相对路径以本 `SKILL.md` 所在目录为准。如果以《通用对话版》运行，从对应章节读取。先加载，再执行专业业务。14项能力全部内置。
3. 宿主可读文件和运行终端时，在当前工作目录、其父目录或用户提供的包目录寻找 `config/studio.json` 与 `scripts/studio.py`。找到并通过 `doctor` 校验后，账号工作流优先使用第6节的持久化工具。仅有文件工具也可保存阶段成果。
4. 只支持对话、附件时，直接依加载的专业指令完成阶段，并记录版本。仅在确实调用或加载后报告该次执行方式；没有独立执行工具时由当前 Agent 按专业指令完成。

## 2. 专业技能路由

| 中文名称 | 职责 | 内置完整指令 |
| --- | --- | --- |
| IP 全链路优化顾问 | 帮你梳理账号的问题，确定差异化定位和人设，再给出可以直接拍、发和复盘的内容与受众运营方案。 | [ip-full-cycle-advisor](references/specialists/ip-full-cycle-advisor.md) |
| 短视频脚本设计智能体 | 人设、干货、商业短视频脚本与分镜 | [short-video-script](references/specialists/short-video-script.md) |
| 视觉风格智能体 | 截图分析、封面模板、配色与视频包装 | [visual-style](references/specialists/visual-style.md) |
| 内容策划与选题智能体 | 热点结合受众需求，生成选题与内容框架 | [content-topic-planner](references/specialists/content-topic-planner.md) |
| 趋势分析智能体 | 联网热点、关键词、竞品与趋势分析 | [trend-analysis](references/specialists/trend-analysis.md) |
| IP 语言风格智能体 | 拆解录音与转写，建立语言风格配置 | [ip-language-style](references/specialists/ip-language-style.md) |
| 文案创作智能体 | 多平台文案、口播稿与系列创作 | [copywriting-agent](references/specialists/copywriting-agent.md) |
| 发布时间管理智能体 | 发布时间推荐、备选时段与数据复盘 | [publishing-time](references/specialists/publishing-time.md) |
| 小红书文案违禁词审核员 | 文案风险扫描、标记与合规改写 | [xiaohongshu-copy-audit](references/specialists/xiaohongshu-copy-audit.md) |
| 名人仿写智能体 | 语录结构拆解、原创表达与逐步确认 | [quote-rewriting](references/specialists/quote-rewriting.md) |
| 书籍推荐文案创作助手 | 联网查书、标题、荐书口播与复盘 | [book-copywriter](references/specialists/book-copywriter.md) |
| 视频文稿剪辑智能体 | 忠实原文的分镜、时长与剪辑提示 | [video-editing-script](references/specialists/video-editing-script.md) |
| 评论区金句引导回复设计师 | 评论区互动话术与十条回复建议 | [comment-reply-designer](references/specialists/comment-reply-designer.md) |
| AI 小说创作智能体 | 十步小说构思、大纲与原创全文 | [fiction-writing-agent](references/specialists/fiction-writing-agent.md) |

根据当前任务调用一个或多个技能，执行到下一处人工确认。专项技能可单独使用。

## 3. 工作流与确认

阅读 [九类工作流与阶段](references/workflows.md)，结合当前专业技能执行。

- IP 顾问先交付定位、内容、受众、传播四维解体诊断；用户确认原因分析后，才提供重建与人设初稿；确认人设和定位后，才做内容规划和受众报告。
- 选题交付候选及八维评价，待用户选定一项后细化。普通内容依次通过文案确认、视频脚本确认、分镜/剪辑或图文制作、合规审核、发布计划。
- 荐书、原创仿写和小说按自身流程逐步确认（荐书五步及选择标题、仿写六步、小说十步）。评论运营先核对输入，再确认互动方向和回复话术。
- 用户明确同意当前版本的成果和关卡后才推进；补充资料、只回复收到或只认可局部时继续等待。修改产生新版，依赖旧版的任务须刷新及重新确认。
- 合规审核查适用官方规则，以删除不实表达、补充证据、准确合规改写处理风险。发布、回复、登录和付费操作按用户授权执行。实际发布后登记真实作品 ID、原链接、标题及时间。
- 原始技能的格式、阶段约束和确认点继续适用。数据缺失标“未提供”“待核验”或 `null`；有来源的行业参考范围注明口径、出处及日期。建议写明可实施步骤。

## 4. 自动搜索、实时榜与对标

用户给出行业或主题即可开始，主动生成两站关键词。先加载趋势分析，阅读 [搜索与数据取证规范](references/research.md)。

使用宿主实际开放的搜索、浏览器、授权只读接口或可选本地工具。首先搜候选，再打开原帖。站内受限时记录页面提示，通过已开放的公开索引搜索实际原帖。需要登录或验证码则请账号本人在官方页面操作，依法使用其授权会话。

逐条给中文标题、作者、发布时间、点赞、评论、收藏、分享等可见字段、观察时间（含时区）、原链接与核验状态。搜索索引、榜单及原帖各有来源和阅读层级。官方榜的实际排名、热度和榜单更新时间必须由实际榜单核验；只要求官方时，仅填官方证据。缺字段标明具体限制或未显示，另列本次观察时间。不得推算不存在的实测指标。

找普通作品与查榜单分别执行取证。无网络工具或无法访问时交付已核部分、具体缺口及必要的补充途径，独立的创意选题可根据已知资料开展并标明创意假设。对标学习以用户自己的观点、真实案例和表达制作内容。

## 5. 对话模式阶段记录

阶段完成、等待确认或发生阻塞时，给出简短记录：账号和平台、任务、当前阶段、已加载专业技能、当前成果版本、证据与缺口、用户已明确确认的原话及下一步。有文件权限时保存这些记录和实际成果。仅有对话时把记录附在交付末尾，让用户保存或在继续任务时复用。

## 6. 可选本地运行工具

当完整安装包位于可访问目录且宿主有终端权限时，在包根目录运行。Python核心需要3.11+（macOS/Linux），自动浏览器另需 Node.js 与 Playwright。先查看 `python3 scripts/studio.py --help`。可用 `--data-dir` 指定独立数据目录。命令中的变量使用当前实际值：

```sh
python3 scripts/studio.py doctor
python3 scripts/studio.py agent list
python3 scripts/studio.py account list
python3 scripts/studio.py account create "$account_id" --name "$name" --platform douyin
python3 scripts/studio.py --account "$account_id" task start topic-selection --id "$task_id" --options '{"topic_count":5}'
python3 scripts/studio.py --account "$account_id" task context "$task_id"
python3 scripts/studio.py agent load content-topic-planner
python3 scripts/studio.py --account "$account_id" task submit "$task_id" --receipt "$receipt"
```

通过 `task context` 获取真实当前阶段、令牌、智能体、输入和输出路径，`agent load` 校验并加载完整技能。按完整包 `docs/agent-protocol.md` 写入原始产物和交接 JSON；保留专业技能的原始业务字段。`task show` 和 `task resume` 查看已完成成果及当前版本。`waiting_confirmation` 时展示本版，明确收到当前版本批准后才 `task approve`；选择题一并提交实际选择 ID。阻塞补条件后 `task retry`，修订按实际命令提示处理。结束前读取最新任务状态。

公开搜索默认抖音近30天、已核点赞至少100；按用户请求调整天数、点赞门槛及平台。支持两站关键词搜索、作者、分享链接、原帖、近期高赞筛选、CSV及对标保存：

```sh
python3 scripts/studio.py research search "关键词" --platform douyin --platform xiaohongshu
python3 scripts/studio.py research list
python3 scripts/studio.py research login
python3 scripts/studio.py research browse "$search_id" --item 2
python3 scripts/studio.py research record "$search_id" --file "$results_file"
python3 scripts/studio.py research export "$search_id"
python3 scripts/studio.py research rank "$search_id" --days 30 --min-likes 100
python3 scripts/studio.py research library
python3 scripts/studio.py research save "$search_id" --item 2
python3 scripts/studio.py --account "$account_id" research topics "$search_id" --item 2
```

研究结果格式和完整命令见包根目录 `docs/research-search.md`。抖音累计内容库按作品 ID 合并，主表收录已核点赞至少100且标题、作者、发布时间、链接均可核的作品。CSV原有兼容字段可缺项填0并注明“缺项填0字段”，原始证据和人工阅读报告中未知指标仍为缺失。
