# 新 IP 初始化

1. 收集 IP 名称、首发平台、现有形式或拟做方向、现有受众信息、核心诉求。已明确暂无时沿用。将方向、受众情况、目标放进 `content_direction`、`existing_audience`、`goal`。
2. 顾问给定位、内容、受众和传播的诊断。等待 `ip-diagnosis-accepted`。
3. 顾问给一句话定位、三项差异化、口号及五层人设。等待 `ip-positioning-accepted`。
4. 生成内容规划、受众报告和顾问四模块归档。二次确认等待期间无需预写后续草稿。
5. 语言风格技能以拥有授权的录音或转写为素材，先保存 JSON 拆解。等待 `language-style-accepted`。用户明确要求生成样例时，设置 `generate_style_sample` 和 `style_sample_brief`，先过风格确认再生成。
6. 视觉技能看实际截图，保存封面和包装规范。有明确同意暂缓的素材时，可设置 `include_language` 或 `include_visual` 为 `false`，同时将用户同意暂缓的理由写进 `skip_reason`。
7. 项目将确认成果收进账号知识库，并准备首轮选题任务。顾问交付后可留一轮定向调整，已确认的核心前提变动按版本重开。
