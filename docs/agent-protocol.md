# 阶段交接协议 1.0

`task context TASK` 是执行入口。返回 `account_id`、`task_id`、`content_id`、`platform`、`workflow`、`current_stage`、`objective`、`run_token`、`agent`、`confirmed_inputs`、`task_inputs`、`input_artifacts`、`constraints`、`missing_inputs` 和 `required_outputs`。路径来自现有账号目录。不要从别的账号补风格、指标或人设。

执行者在 `required_outputs` 指定路径生成文件，随后保存外层交接 JSON，用 `task submit TASK --receipt FILE` 提交。下面的标识和路径是字段示意，执行时从当前上下文复制实际值。

如果该阶段成果齐全且没有外部来源、缺口或假设，可直接用 `task submit TASK --summary "本次交付概述"` 生成外层交接并提交。需要记录证据、假设或阻塞时使用完整交接。

```json
{
  "schema_version": "1.0",
  "task_id": "task-id",
  "account_id": "account-id",
  "agent_id": "short-video-script",
  "current_stage": "script-writing",
  "run_token": "当前上下文的令牌",
  "status": "waiting_confirmation",
  "summary": "已交付一份目标明确、可拍的分镜前脚本",
  "output_artifacts": [{"name": "video-script", "path": "当前 required_outputs 对应实际文件路径"}],
  "assumptions": [],
  "data_sources": [],
  "warnings": [],
  "confirmation_required": true,
  "next_stage": "video-production"
}
```

- 无确认的成功结果用 `completed` 和 `false`，末阶段的 `next_stage` 为 `null`。
- 阻塞用 `blocked`、`confirmation_required: false`、`next_stage: null`。在 `warnings` 写出补材料或可重试条件。仍能保存真正生成的部分成果。
- 证据对象使用 `kind`、`status`、`title`、`observed_at`，再附 `url`、`path` 或说明。可访问证据需有链接或对应证据文件及带时区的观察时间。公共文件引用来自本项目 `knowledge/`。
- 作品成果另存为版本快照。原插件已有 JSON 结构时直接放在对应业务文件。例如语言风格文件使用 `style_tags`、`core_features`、`generated_text`，语言分析阶段的生成文本为 `null`。

## 结构化成果

| 成果 | 必要结构 |
| --- | --- |
| `topic-candidates` | `choices[]` 每项具 `id`、`title`、`angle`、`evaluation`，可指定 `format`（video、graphic）与 `specialty`（general、book、quote、fiction） |
| `evaluation` | `ip_fit`、`audience_need`、`timeliness`、`differentiation`、`feasibility`、`reach_potential`、`business_value`、`compliance_risk` |
| `trend-evidence` | `categories` 包含 `platform`、`industry`、`benchmark`，每项 `status` 为 `verified` 或 `missing`。已证实附 `source_indices`（外层 `data_sources` 的零基下标），缺失附 `gap` |
| `book-titles` | `choices[]` 至少五项，每项 `id` 和 `title` |
| `review-decision` | `verdict` 为 `clear`、`needs_revision` 或 `blocked`，附 `unresolved_risks[]` 和 `rule_status`（verified、partial、unavailable）。已核实须带来源 |
| `profile-patch` | 需要变动的账号字段。允许空对象表达维持当前方向，结合策略报告提供依据 |

## 人工批准

```sh
python3 scripts/studio.py --account my-douyin task approve "$task_id" --gate copy-accepted --version "$current_version" --message "确认这版文案，可以继续"
```

确认为当前成果快照保存用户原话、确认时间、版本、关卡及可选的 `choice`。有候选的关卡使用 `--choice <候选ID>`。CLI 控制工作流能否推进，调用该命令的 Agent 会话仍须核对用户确实同意当前快照。运行日志归属当前账号。
