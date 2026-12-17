# 搜索作品、读取链接与保存对标

在支持终端与浏览器的 Agent 会话中使用「自媒体内容生产总控」。默认用 Playwright 找抖音作品、读公开数据并交付 CSV。搜索、读原帖和存公共参考可以在建账号前进行。选题任务需要已建立的目标账号。

- 「用 Playwright 找抖音上讲 AI 工作台的作品，查标题、作者和可见互动数，更新抖音内容库。」
- 「在网页和小红书找做 AI 工作台的博主，把这一轮单独存成 CSV。」
- 「继续刚才那轮，打开第 2 条，帮我看实际内容、作者和能看到的数据。」
- 「把第 2 条存进对标库，用第 1、2 条给我的账号做五个选题。」
- 直接粘贴抖音或小红书分享文字，请总控读取原帖。

Playwright 用本机已安装的 Node.js 模块和 Chrome 查公开页面。搜索页遇到登录、验证或加载问题时，总控保留访问记录，用 宿主的公开索引补候选，并在可访问的原帖核对数据。索引里的标题、简介或日期会标为摘要。已配置可用的小红书 MCP 时也可读取笔记。用户给的分享链接、截图或文字可作为证据。 [Playwright 浏览器说明](https://playwright.dev/docs/browsers) · [抖音搜索接入说明](https://developer.open-douyin.com/product/search)

在豆包电脑版先用「本地电脑」运行两站各自的关键词搜索。小红书提示登录时，运行 `python3 scripts/studio.py research login` 打开官网，请账号本人用小红书 App 扫码。项目会在本机研究浏览器中保留会话，之后的小红书关键词搜索会自动复用。抖音站内出现验证时，可由豆包内置浏览器搜索 `site:douyin.com/video 关键词`，再打开找到的原视频读取互动栏。

实时榜单与作品搜索分别取证。抖音可查看官方热点榜及页面更新时间。小红书可检查登录后的创作服务平台或搜索页面。创作页面只显示「经典话题」或「暂无数据」时，记录页面状态。第三方榜项按其公开的采集时间注明来源。作品逐条提供原链接，赞、评、藏以可核对的作品字段为准。 [抖音官方热点榜](https://www.douyin.com/share/billboard) · [小红书创作服务平台](https://creator.xiaohongshu.com/new/inspiration)

## 抖音内容库 CSV

更新后的累计表位于 数据目录的 `knowledge/viral-content-cases/抖音内容库.csv`。每个抖音作品 ID 占一行。同一作品在新关键词或分享链接中出现时合并到已有行。作品的各项指标沿用各自最近一次有证据的值，观察时间和取证来源写在「指标采集明细」。历史查询记录保存在 `logs/research/`。

- 表头包含作品标题、作者名、发布时间、作者粉丝数、视频点赞数、评论数、收藏数、分享数、点赞粉丝比、新增粉丝数，以及作品链接、来源和采集时间。平台 ID 加 `dy:` 前缀，避免表格软件把长数字改写。
- 主表收录已核点赞至少 100，且具备标题、作者、发布时间和链接的作品。点赞已达门槛、其他公开字段尚待核的作品会在待核 CSV 标明具体缺项。搜索导出分别返回 `rows`、`verified_rows` 和 `pending_rows`。 待核表在同一数据目录。
- 发布时间和采集时间带「北京时间」标签，以文本读取。只核到日期时标为「仅日期」。原始时间戳保留在查询证据中。
- 点赞粉丝比使用同一观察日的作品点赞数除以作者粉丝数。作者粉丝数若显示为「2.6 万」等缩写，保留页面显示并注明比值是约数。只在有可用于计算的两项数据时填写。
- 公开对标表保留「新增粉丝数」列。自己账号有能按作品归属的真实新增粉丝数据时，先用既有的运营数据导入，再指定账号导出。账号导出取相同抖音作品 ID 的最近有效观察和统计窗口，文件保存在该账号目录。 [抖音授权数据说明](https://developer.open-douyin.com/capacity-center-page/capacity-detail/7180284622729658424)
- CSV 采用 UTF-8 BOM。缺失数值填 0，对应列名写入「缺项填0字段」。原始证据继续保留未知状态，页面确认为 0 的值只写入数值列。飞书文档同步使用已有授权连接和用户指定的文档。

### 近期高赞筛选

抖音视频默认取近 30 个北京时间日历日，已核点赞至少 100。结果按已核点赞数降序，同赞按发布时间降序。导出另带点赞采集时间。未达门槛的原帖记录保存在搜索证据中。CLI 可用 `--days` 调整日期范围，用 `--min-likes` 提高门槛。

## 给 Agent 和 CLI 的交接

`research search` 执行浏览器搜索并导出本轮 CSV。抖音记录也会更新累计表。`research plan` 可单独为其他已授权工具准备查询，用 `research record` 写回证据。用 `research link` 发起分享链接的读取，必要时在当前回合用用户实际提供的地址打开。原页跳转到规范链接时，用 `resolved_from` 记录起点，持久化链接会去掉临时令牌和跟踪参数。

```sh
python3 scripts/studio.py research search "AI 工作台" --mode works
python3 scripts/studio.py research list
python3 scripts/studio.py research show "$search_id" --item 2
python3 scripts/studio.py research browse "$search_id" --item 2
python3 scripts/studio.py research record "$search_id" --file "$results_file"
python3 scripts/studio.py research export "$search_id"
python3 scripts/studio.py research rank "$search_id" --days 30 --min-likes 100
python3 scripts/studio.py research library
python3 scripts/studio.py --account my-douyin research library
python3 scripts/studio.py research save "$search_id" --item 2
python3 scripts/studio.py --account my-douyin research topics "$search_id" --item 1 --item 2
```

`--platform` 可重复。`--mode works` 找作品，`--mode creators` 找作者主页，`--creator` 可附加昵称或公开账号标识。浏览器命令可加 `--headed` 显示窗口。工作机需要有 Node.js、Playwright 和 Chrome 或 Playwright Chromium。CSV 导出和读取已有数据可直接运行 Python。

交接文件的字段如下。链接和值是格式示意，执行时使用本轮工具读到的数据。

```json
{
  "checks": [
    {
      "platform": "xiaohongshu",
      "method": "public-page",
      "status": "blocked",
      "detail": "该站搜索公开页面显示安全限制"
    }
  ],
  "results": [
    {
      "platform": "douyin",
      "url": "<实际作品原链接>",
      "title": "示例：实际作品标题",
      "author": "实际作者名",
      "published_at": "2026-01-01T12:00:00+08:00",
      "method": "public-page",
      "read_level": "chapters",
      "summary": "仅填写实际读到的原帖内容。",
      "metrics": {"likes": null, "views": null}
    }
  ]
}
```

| 字段 | 约定 |
| --- | --- |
| `checks[].platform` | `web`、`douyin`、`xiaohongshu`。核对实际渠道 |
| `method` | `web-index` 搜索索引、`public-page` 页面所见、`mcp` 已配置 MCP 只读结果、`authorized-api` 授权接口、`user-provided` 用户提供 |
| `provider` | 可选，实际使用的工具，例如 `Playwright` 或 `宿主联网搜索` |
| `checks[].status` | `available`、`empty`、`blocked`、`unavailable`。负责解释本轮渠道是否可用 |
| `kind` | 通用网页可填 `page`、`work` 或 `creator`。抖音和小红书由公开链接类型确定 |
| `read_level` | `snippet` 搜索摘要、`metadata` 标题或简介、`chapters` 章节、`transcript` 实际转写、`text` 正文、`unavailable` 未取得内容 |
| `metrics` | `views`、`reads`、`likes`、`favorites`、`comments`、`shares`、`followers`。页面数字可用整数、显示缩写或 null |
| `published_at`、`observed_at` | 可用日期或带时区的时间。观察时刻如未提供，采用本地记录时间 |
| `author_url` | 实际核对过的同平台作者主页 |
| `summary` | 简要记录读到的内容。章节、正文与转写级别应有摘要 |

搜索记录在 `logs/research/`，按序号或稳定的结果 ID 回读。更新同一链接会保存新观察，正文和指标分别保留各自的取证时间。公开对标输出在 `knowledge/viral-content-cases/references/`。送入选题时复制证据到目标账号，由已有选题流程生成候选并等待用户决定。
