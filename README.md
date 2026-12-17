# 自媒体智能体通用版 v1.1.0

一套15项中文能力，由自媒体内容生产总控按需调度14项专业技能。采用 Agent Skills 开放规范，提供 Agent Plugins 清单、单技能安装包与完整对话指令。

## 通过 GitHub 一键安装全部15个技能

仓库已公开，可通过这个链接获取全部15项 Agent Skills：

https://github.com/dzhu3152-svg/ai-media-studio-skills

在目标 Agent 的项目目录中执行下面命令（需要 Node.js 22.20+）。安装器自动选择当前识别到的 Agent，安装全部15项技能：

```sh
npx -y skills@1.11.0 add https://github.com/dzhu3152-svg/ai-media-studio-skills --project --skill '*' --yes
```

也可以同时指定多个支持技能目录的宿主：

```sh
npx -y skills@1.11.0 add https://github.com/dzhu3152-svg/ai-media-studio-skills --project --skill '*' --agent codex claude-code openclaw --copy --yes
```

将链接直接交给有终端和技能安装能力的 Agent 时，可以使用以下指令：

> 请从这个 GitHub 仓库安装全部15个 Agent Skills 到当前项目，按照 README 中的全量安装命令执行。安装后检查15个 SKILL.md 和总控内置的14项专业指令，并按中文技能列表反馈安装结果。

## 下载和安装

从 [GitHub 发布页](https://github.com/dzhu3152-svg/ai-media-studio-skills/releases/tag/v1.1.0) 下载对应版本。公开仓库和安装包可直接访问。

| Agent | 安装方式 |
| --- | --- |
| Codex、Claude Code、OpenClaw 等支持 Skill 目录的 Agent | 使用上方 GitHub 一键安装命令，或解压完整安装包，将 `skills/` 下15个子目录放进项目或宿主技能目录 |
| 豆包等有单 Skill ZIP 导入的平台 | 导入「自媒体内容生产总控-单技能」ZIP，保留 `references/`（内含全部14项专业指令） |
| 支持 Agent Plugins 的宿主 | 使用完整包中的 `plugin.json` 和 `skills/` 按该宿主的插件入口安装 |
| ChatGPT 自定义 GPT 或只能写提示词的 Agent | 上传 [通用对话版.md](通用对话版.md) 作为知识/附件，并设置指令要求按第一部分总控路由执行；只能粘贴时使用对应章节 |

格式及入口参考 [Agent Skills 规范](https://agentskills.io/specification) · [Agent Plugins 规范](https://agent-plugins.org/) · [Codex Skills](https://developers.openai.com/plugins/concepts/skills) · [Claude Code Skills](https://code.claude.com/docs/en/skills) · [豆包技能接入说明](https://open.doubao.com/document/doubao-developer-guide/skill-integration-guide)。

### 本地 Codex / Claude Code

解压后也可以直接让 Agent 打开根目录 `AGENTS.md`。需要在宿主发现技能时，将 `skills/` 下各完整目录复制到项目 `.agents/skills/`（Codex）或 `.claude/skills/`（Claude Code）。保留标准英文目录名和 `SKILL.md`；`agents/openai.yaml` 为支持该配置的宿主提供中文显示名。已存在同名技能时先核对版本，保留原版备份。

只需一个入口时，导入完整的 `skills/ai-media-studio-orchestrator/` 目录即可，所有14项专业技能已内置。

OpenClaw 用户可以将同样15个目录放进目标工作区的 `skills/` 中。见 [OpenClaw Skills](https://docs.openclaw.ai/tools/skills)。

已下载完整安装包时，也可以进入目标项目后从解压目录安装全部技能，运行 `npx -y skills@1.11.0 add "完整包解压路径" --project --skill '*' --yes`。见 [skills CLI](https://github.com/vercel-labs/skills/blob/main/README.md)。

### 启动语

> 使用自媒体内容生产总控，根据我的需求选择并执行对应专业技能，保留原有确认环节。实查数据附来源链接，未知字段明确标记。

例如“诊断我的IP”“给我五个小红书选题”“分析我这段转写的语言风格”“查找抖音和小红书对标作品”“继续上一次已确认的任务”。

## 15项能力

| 序号 | 中文名称 | 技能目录 | 版本 |
| --- | --- | --- | --- |
| 1 | IP 全链路优化顾问 | [ip-full-cycle-advisor](skills/ip-full-cycle-advisor/SKILL.md) | 1.0.0 |
| 2 | 短视频脚本设计智能体 | [short-video-script](skills/short-video-script/SKILL.md) | 1.0.0 |
| 3 | 视觉风格智能体 | [visual-style](skills/visual-style/SKILL.md) | 1.0.0 |
| 4 | 内容策划与选题智能体 | [content-topic-planner](skills/content-topic-planner/SKILL.md) | 1.0.0 |
| 5 | 趋势分析智能体 | [trend-analysis](skills/trend-analysis/SKILL.md) | 1.0.0 |
| 6 | IP 语言风格智能体 | [ip-language-style](skills/ip-language-style/SKILL.md) | 1.0.0 |
| 7 | 文案创作智能体 | [copywriting-agent](skills/copywriting-agent/SKILL.md) | 1.0.0 |
| 8 | 发布时间管理智能体 | [publishing-time](skills/publishing-time/SKILL.md) | 1.0.0 |
| 9 | 小红书文案违禁词审核员 | [xiaohongshu-copy-audit](skills/xiaohongshu-copy-audit/SKILL.md) | 1.0.0 |
| 10 | 名人仿写智能体 | [quote-rewriting](skills/quote-rewriting/SKILL.md) | 1.0.0 |
| 11 | 书籍推荐文案创作助手 | [book-copywriter](skills/book-copywriter/SKILL.md) | 1.0.0 |
| 12 | 视频文稿剪辑智能体 | [video-editing-script](skills/video-editing-script/SKILL.md) | 1.0.0 |
| 13 | 评论区金句引导回复设计师 | [comment-reply-designer](skills/comment-reply-designer/SKILL.md) | 1.0.0 |
| 14 | AI 小说创作智能体 | [fiction-writing-agent](skills/fiction-writing-agent/SKILL.md) | 1.0.0 |
| 15 | 自媒体内容生产总控 | [ai-media-studio-orchestrator](skills/ai-media-studio-orchestrator/SKILL.md) | 1.1.0 |

## 本地搜索与任务管理（可选）

完整安装包内有可选的 Python 账号、阶段审批、成果快照、CSV 与 Playwright 网页研究工具。仅使用创作技能或宿主本身的联网搜索时可以直接执行技能指令。

1. 在包根目录准备 Python 3.11+（macOS/Linux），运行 `python3 scripts/studio.py doctor`。
2. 需要本地浏览器时，准备 Node.js 20+，运行 `npm ci`，使用已安装的 Chrome 或运行 `npx playwright install chromium`。
3. 使用 `--data-dir .studio-data` 明确独立账号数据目录，业务资料保存在独立的数据目录。

```sh
python3 scripts/studio.py --data-dir .studio-data doctor
python3 scripts/studio.py --data-dir .studio-data agent list
python3 scripts/studio.py --data-dir .studio-data research search "AI工具" --platform douyin --platform xiaohongshu
```

小红书需要登录时，执行 `python3 scripts/studio.py --data-dir .studio-data research login` 打开官方登录页，由账号本人扫码。详细参数与工作流在 [总控手册](docs/agent-manual.md)、[阶段交接协议](docs/agent-protocol.md)、[搜索研究说明](docs/research-search.md)。

创作、分析和分步确认可由支持文本指令的 Agent 执行。实时搜索、图像读取、文件生成、账号数据与持久任务取决于宿主实际开放的工具和权限。原版总控曾核验抖音和小红书作品；小红书网页官方实时热榜上一轮仍缺真实排名、热度与更新时间。其他宿主的实际安装及页面可见性须按目标环境验证。

## 版本和来源

- 总控 v1.1.0 提供通用调度、独立技能包、对话接续及可选本地运行工具。14项专业技能保持原始 v1.0.0 内容。
- GitHub 源码仓库的 `originals/` 保存先前导出的15份原 ZIP。[源文件校验清单](docs/source-integrity.json) 可用于复核。
- 账号状态、历史查询、运营内容和登录信息在实际使用时本地生成，安装包只提供空账号模板。

本版的实际验收范围详见 [中文验收报告](docs/验收报告.md)。
