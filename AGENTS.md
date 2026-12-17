# 自媒体智能体通用版

## 从公开 GitHub 安装

用户要求安装本仓库时，在目标项目中按 README 的命令安装全部15个技能：

```sh
npx -y skills@1.11.0 add https://github.com/dzhu3152-svg/ai-media-studio-skills --project --skill '*' --yes
```

根据目标宿主选择对应技能目录，实际核验15个 `SKILL.md` 以及总控内置14项专业指令后，以中文技能名称报告安装结果。

## 业务任务

涉及IP、选题、短视频、图文、对标搜索、合规审核和运营时，读取 [自媒体内容生产总控](skills/ai-media-studio-orchestrator/SKILL.md) 并按任务选择其中的专业技能。保持各技能原来分阶段确认，真实数据附来源和日期，缺项明确注明。

具备终端权限时可使用 `python3 scripts/studio.py doctor` 检查本地工作流。使用 `--data-dir` 选择独立账号数据目录。仅支持文本和文件时，使用内置专业指令及对话阶段记录。中文技能列表与安装方法见 [README.md](README.md)。
