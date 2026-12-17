# 九类工作流与阶段

按任务选择工作流，执行符合条件的阶段。每个确认关卡均对当前版本生效。独立专项遵从原技能完整流程。

## IP 初始化（ip-setup）

| 阶段及交付 | 专业技能 | 启用条件与确认 |
| --- | --- | --- |
| 核对 IP 资料并仅交付四维解体诊断（`ip-diagnosis`） | IP 全链路优化顾问 | 所需信息：content_direction、existing_audience、goal；待确认 `ip-diagnosis-accepted` |
| 重建核心定位、差异化、口号和五层人设（`ip-rebuild`） | IP 全链路优化顾问 | 待确认 `ip-positioning-accepted` |
| 交付受众与内容规划，并整理原顾问的四模块方案（`ip-planning`） | IP 全链路优化顾问 | 完成后推进 |
| 拆解获授权的录音或转写，保留原业务 JSON（`language-analysis`） | IP 语言风格智能体 | 仅 include_language=true；需实际资料；待确认 `language-style-accepted` |
| 按明确的生成指令提供语言迁移样例（`language-sample`） | IP 语言风格智能体 | 仅 include_language=true、generate_style_sample=true；所需信息：style_sample_brief |
| 读取真实参考截图，交付配色、封面与视频包装规范（`visual-analysis`） | 视觉风格智能体 | 仅 include_visual=true；需实际资料 |

## 每日趋势研究与选题（daily-research）

| 阶段及交付 | 专业技能 | 启用条件与确认 |
| --- | --- | --- |
| 检索平台热点、行业热点和对标案例，记录日期与证据缺口（`trend-research`） | 趋势分析智能体 | 需真实核验来源 |
| 交付候选选题与八维评价，等待用户选择一项（`topic-candidates`） | 内容策划与选题智能体 | 待确认 `topic-choice` 及候选项 |
| 围绕用户选中的一项编写开头、主体和结尾（`topic-framework`） | 内容策划与选题智能体 | 完成后推进 |

## 独立选题（topic-selection）

| 阶段及交付 | 专业技能 | 启用条件与确认 |
| --- | --- | --- |
| 交付候选选题与八维评价，等待用户选择一项（`topic-candidates`） | 内容策划与选题智能体 | 待确认 `topic-choice` 及候选项 |
| 围绕用户选中的一项编写开头、主体和结尾（`topic-framework`） | 内容策划与选题智能体 | 完成后推进 |

## 内容生产（content-production）

| 阶段及交付 | 专业技能 | 启用条件与确认 |
| --- | --- | --- |
| 确认目标读者及阅读习惯（`book-1`） | 书籍推荐文案创作助手 | 仅 specialty="book"；待确认 `book-1-accepted` |
| 核实书籍与作者并标注信息出处（`book-2`） | 书籍推荐文案创作助手 | 仅 specialty="book"；待确认 `book-2-accepted` |
| 提供五个荐书标题供用户挑选，确认后使用选定标题完成第三步口播（`book-title-choice`） | 书籍推荐文案创作助手 | 仅 specialty="book"；待确认 `book-title-selected` 及候选项 |
| 用已选标题交付原流程第三步的完整荐书口播（`book-3`） | 书籍推荐文案创作助手 | 仅 specialty="book"；待确认 `book-3-accepted` |
| 按用户反馈优化口播、表达和配图安排，等待确认（`book-4`） | 书籍推荐文案创作助手 | 仅 specialty="book"；待确认 `book-4-accepted` |
| 交付优化说明、依据和主观自评，等待用户确认（`book-5`） | 书籍推荐文案创作助手 | 仅 specialty="book"；待确认 `book-5-accepted` |
| 收集参考语录并核对出处（`quote-1`） | 名人仿写智能体 | 仅 specialty="quote"；待确认 `quote-1-accepted` |
| 理解原意和情感（`quote-2`） | 名人仿写智能体 | 仅 specialty="quote"；待确认 `quote-2-accepted` |
| 分析一般结构与修辞（`quote-3`） | 名人仿写智能体 | 仅 specialty="quote"；待确认 `quote-3-accepted` |
| 提取核心概念（`quote-4`） | 名人仿写智能体 | 仅 specialty="quote"；待确认 `quote-4-accepted` |
| 交付独立表达的词汇方案（`quote-5`） | 名人仿写智能体 | 仅 specialty="quote"；待确认 `quote-5-accepted` |
| 按确认的方向交付原创语句（`quote-6`） | 名人仿写智能体 | 仅 specialty="quote"；待确认 `quote-6-accepted` |
| 一句话概括（`fiction-1`） | AI 小说创作智能体 | 仅 specialty="fiction"；待确认 `fiction-1-accepted` |
| 五句一段概括（`fiction-2`） | AI 小说创作智能体 | 仅 specialty="fiction"；待确认 `fiction-2-accepted` |
| 一页人物介绍（`fiction-3`） | AI 小说创作智能体 | 仅 specialty="fiction"；待确认 `fiction-3-accepted` |
| 一页故事大纲（`fiction-4`） | AI 小说创作智能体 | 仅 specialty="fiction"；待确认 `fiction-4-accepted` |
| 人物背景大纲（`fiction-5`） | AI 小说创作智能体 | 仅 specialty="fiction"；待确认 `fiction-5-accepted` |
| 四页大纲（`fiction-6`） | AI 小说创作智能体 | 仅 specialty="fiction"；待确认 `fiction-6-accepted` |
| 人物宝典（`fiction-7`） | AI 小说创作智能体 | 仅 specialty="fiction"；待确认 `fiction-7-accepted` |
| 场景清单（`fiction-8`） | AI 小说创作智能体 | 仅 specialty="fiction"；待确认 `fiction-8-accepted` |
| 逐场规划（`fiction-9`） | AI 小说创作智能体 | 仅 specialty="fiction"；待确认 `fiction-9-accepted` |
| 交付约定范围的原创正文（`fiction-10`） | AI 小说创作智能体 | 仅 specialty="fiction"；待确认 `fiction-10-accepted` |
| 生成标题、封面文案与可用正文。专项成果沿用已确认版本（`copy-writing`） | 文案创作智能体 | 待确认 `copy-accepted` |
| 将已确认文案写为可拍脚本（`script-writing`） | 短视频脚本设计智能体 | 仅 format="video"；待确认 `script-accepted` |
| 生成逐镜分镜、素材清单、剪辑指导以及需要的图像或视频提示词（`video-production`） | 视频文稿剪辑智能体 | 仅 format="video" |
| 整理图文版式、文字、封面、素材与图片提示词（`graphic-production`） | 自媒体内容生产总控 | 仅 format="graphic" |

## 审核与发布（review-publishing）

| 阶段及交付 | 专业技能 | 启用条件与确认 |
| --- | --- | --- |
| 逐项核查计划发布的标题、正文、素材和声明（`compliance-audit`） | 自媒体内容生产总控 | 小红书调用审核员 |
| 整理修改对照、最终发布稿和结构化风险判定（`review-revision`） | 自媒体内容生产总控 | 小红书调用审核员；待确认 `revision-accepted` |
| 交付主备时段、账户数据或试发依据、时区和复盘方法（`timing`） | 发布时间管理智能体 | 完成后推进 |
| 将获准的成品版本与检查清单绑定，请用户明确确认人工发布（`publish-check`） | 自媒体内容生产总控 | 待确认 `publish-authorized` |
| 等待用户实际发布后提交真实链接和时间（`manual-publication`） | 自媒体内容生产总控 | 人工操作后登记 |

## 评论运营（comment-operations）

| 阶段及交付 | 专业技能 | 启用条件与确认 |
| --- | --- | --- |
| 核对已发布文案、受众与真实评论或反馈来源（`comment-intake`） | 评论区金句引导回复设计师 | 需实际资料；待确认 `comment-inputs-accepted` |
| 说明对真实反馈的理解和回复思路（`comment-concept`） | 评论区金句引导回复设计师 | 待确认 `comment-approach-accepted` |
| 交付十条建议回复和互动话术（`comment-replies`） | 评论区金句引导回复设计师 | 待确认 `comment-replies-accepted` |
| 提取待验证的受众需求与后续选题，保存互动记录或标注待执行（`comment-insights`） | 自媒体内容生产总控 | 完成后推进 |

## 每周运营复盘（weekly-review）

| 阶段及交付 | 专业技能 | 启用条件与确认 |
| --- | --- | --- |
| 按发布时间范围与相同观察窗口分析作品的真实数据（`metrics-analysis`） | 自媒体内容生产总控 | 完成后推进 |
| 结合可核验的需求与可用数据拟定下周选题和排期（`next-topics`） | 内容策划与选题智能体 | 完成后推进 |
| 形成策略变更方案，分开描述观测事实与待验证假设（`strategy-review`） | IP 全链路优化顾问 | 待确认 `strategy-accepted` |

## 策略更新（strategy-update）

| 阶段及交付 | 专业技能 | 启用条件与确认 |
| --- | --- | --- |
| 比较现有 IP 方向与用户提出的变更，给出调整目标与影响（`strategy-proposal`） | IP 全链路优化顾问 | 所需信息：requested_change；待确认 `strategy-accepted` |

## 发布排期（publishing-queue）

| 阶段及交付 | 专业技能 | 启用条件与确认 |
| --- | --- | --- |
| 基于真实待发作品、用户目标和时区整理周发布计划（`weekly-schedule`） | 发布时间管理智能体 | 完成后推进 |

内容形式：video（视频）、graphic（图文）。specialty=general（常规）、book（荐书）、quote（原创语录）、fiction（小说）。语言分析需真实样本，视觉分析需参考图。根据用户要求启用语言分析、视觉分析和风格示例。
