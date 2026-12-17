"""Exercise public search results and the existing topic workflow via the CLI."""

import csv
import json
from datetime import datetime, timedelta
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
DOUYIN_WORK = "https://www.douyin.com/video/7698973258284059913"
DOUYIN_CREATOR = "https://www.douyin.com/user/MS4wLjABAAAA_MwbLwyLnMARlAErwvPwmlhVlvG_NOgc80_3TeHIj-E"
XHS_ID = "6773d92500000000140263e6"


class ResearchTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="studio-research-test-")
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name).resolve()
        self.input_file = self.directory / "input.json"

    def cli(self, *args, account=None, ok=True):
        command = [sys.executable, str(ROOT / "scripts/studio.py"), "--data-dir", str(self.directory)]
        if account:
            command += ["--account", account]
        run = subprocess.run([*command, *args], cwd=ROOT, capture_output=True, text=True, timeout=10)
        if ok:
            self.assertEqual(run.returncode, 0, run.stderr)
            return json.loads(run.stdout)
        self.assertEqual(run.returncode, 2, run.stdout)
        return run.stderr

    def write(self, search_id, results=None, checks=None, ok=True):
        payload = {"results": results or [], "checks": checks or []}
        self.input_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return self.cli("research", "record", search_id, "--file", str(self.input_file), ok=ok)

    def test_deduplication_keeps_content_and_metric_evidence(self):
        session = self.cli("research", "plan", "AI 工作台", "--mode", "both")
        self.assertEqual(session["status"], "awaiting-sources")
        self.assertEqual({r["platform"] for r in session["requests"]}, {"web", "douyin", "xiaohongshu"})
        self.assertIn("site:douyin.com/user AI 工作台", session["requests"][1]["web_queries"])
        search_id = session["search_id"]
        indexed = {"title": "AI 工作台", "url": DOUYIN_WORK + "?utm_source=demo#intro", "method": "web-index",
                   "read_level": "snippet", "summary": "公开索引提到选题、创作与复盘。"}
        blocked = {"platform": "xiaohongshu", "method": "public-page", "status": "blocked", "detail": "公开页限制"}
        first = self.write(search_id, [indexed], [blocked])
        self.assertIsNone(first["results"][0]["metric_observation"])
        self.assertEqual(first["checks"][0]["status"], "blocked")
        opened = {"title": "工作台全流程", "url": "https://www.iesdouyin.com/share/video/7698973258284059913/",
                  "author": "在下小曾 O", "author_url": DOUYIN_CREATOR, "method": "public-page",
                  "read_level": "chapters", "summary": "开头讲找选题，后半展示记录与导表。",
                  "metrics": {"likes": "1.2万", "comments": 0}, "observed_at": "2026-12-09T16:02:00+08:00"}
        view = self.write(search_id, [opened])
        self.assertEqual(len(view["results"]), 1)
        current = view["results"][0]
        self.assertEqual(current["number"], 1)
        self.assertEqual(current["url"], DOUYIN_WORK)
        self.assertEqual(current["read_level"], "chapters")
        self.assertEqual(current["metric_observation"]["metrics"]["likes"], "1.2万")
        self.assertEqual(current["metric_observation"]["metrics"]["comments"], 0)
        self.assertIsNone(current["metric_observation"]["metrics"]["views"])
        self.write(search_id, [{"url": DOUYIN_WORK, "method": "public-page", "read_level": "unavailable"}])
        self.assertEqual(self.cli("research", "show", search_id, "--item", "1")["read_level"], "chapters")
        saved = self.cli("research", "save", search_id, "--item", "1", "--note", "可学选题证据")
        report = (self.directory / saved["report"]).read_text()
        self.assertIn(DOUYIN_WORK, report)
        self.assertIn("可学选题证据", report)
        self.assertIn("评论 0", report)
        repeated = self.cli("research", "save", search_id, "--item", current["result_id"], "--note", "可学选题证据")
        self.assertEqual(saved, repeated)

    def test_short_links_require_matching_redirect_and_exclude_tracking(self):
        share = "复制打开小红书 https://xhslink.com/a/example 见原帖"
        session = self.cli("research", "link", share)
        search_id = session["search_id"]
        link = f"https://www.xiaohongshu.com/discovery/item/{XHS_ID}?xsec_token=ephemeral"
        row = {"url": link, "method": "public-page", "read_level": "text", "title": "笔记样例", "summary": "正文摘要"}
        self.assertIn("跳转", self.write(search_id, [row], ok=False))
        row["resolved_from"] = session["target_url"]
        result = self.write(search_id, [row])["results"][0]
        self.assertEqual(result["url"], f"https://www.xiaohongshu.com/explore/{XHS_ID}")
        self.assertNotIn("xsec_token", (self.directory / session["path"]).read_text())
        self.assertIn("公开站点", self.cli("research", "link", "http://127.0.0.1/video", ok=False))

    def test_reject_index_counts_and_unrelated_site_results(self):
        session = self.cli("research", "plan", "AI", "--platform", "xiaohongshu", "--mode", "works", "--limit", "1")
        search_id = session["search_id"]
        candidate = {"method": "web-index", "read_level": "snippet", "title": "工作台"}
        self.assertIn("不在本次", self.write(search_id, [{**candidate, "url": DOUYIN_WORK}], ok=False))
        link = f"https://www.xiaohongshu.com/explore/{XHS_ID}"
        self.assertIn("互动量", self.write(search_id, [{**candidate, "url": link, "metrics": {"likes": 84}}], ok=False))
        self.assertIn("原作品", self.write(search_id, [{**candidate, "url": "https://miniapp.xiaohongshu.com/doc/a"}], ok=False))
        self.write(search_id, [{**candidate, "url": link}])
        added = {**candidate, "url": "https://www.xiaohongshu.com/explore/" + "0"*24}
        self.assertIn("上限", self.write(search_id, [added], ok=False))
        self.assertEqual(len(self.cli("research", "show", search_id)["results"]), 1)

    def test_transfer_starts_existing_workflow_without_approval(self):
        self.cli("account", "create", "channel-a", "--name", "验收账号", "--platform", "douyin")
        self.cli("account", "create", "channel-b", "--name", "第二账号", "--platform", "xiaohongshu")
        launch = self.cli("research", "plan", "工作台", "--mode", "creators", "--creator", "在下小曾")
        search_id = launch["search_id"]
        self.assertIn("在下小曾", launch["requests"][1]["web_queries"][0])
        self.write(search_id, [{"url": DOUYIN_CREATOR, "method": "public-page", "read_level": "metadata",
                                "title": "在下小曾 O", "metrics": {"followers": "2.6万"}}])
        args = ("research", "topics", search_id, "--item", "1", "--brief", "找适合本号的原创切口")
        self.assertIn("--account", self.cli(*args, ok=False))
        task = self.cli(*args, account="channel-a")
        self.assertEqual(task["status"], "running")
        self.assertEqual(task["current_stage"], "topic-candidates")
        self.assertEqual(task["task_id"], self.cli(*args, account="channel-a")["task_id"])
        context = self.cli("task", "context", task["task_id"], account="channel-a")
        self.assertEqual(context["gate"], "topic-choice")
        self.assertEqual(context["confirmed_inputs"]["approvals"], {})
        ref = context["input_artifacts"][0]
        self.assertEqual(ref["provenance"]["search_id"], search_id)
        source = json.loads((self.directory / ref["path"]).read_text())
        self.assertEqual(source["references"][0]["url"], DOUYIN_CREATOR)
        self.assertEqual(self.cli("asset", "list", account="channel-b"), [])

    def read_export(self, output):
        path = self.directory / output["csv"]
        self.assertTrue(path.read_bytes().startswith(b"\xef\xbb\xbf"))
        with path.open(encoding="utf-8-sig", newline="") as source:
            return list(csv.DictReader(source))

    def test_export_separates_post_text_from_hashtags_and_keeps_original_evidence(self):
        search = self.cli("research", "plan", "自动剪辑", "--mode", "works")["search_id"]
        caption = "用 C#写剪辑工具！操作说明 #剪映PC#豆包剪映 ＃剪映PC 剪辑关键词"
        common = {"author": "原帖作者", "published_at": "2026-12-11", "method": "public-page",
                  "read_level": "metadata", "metrics": {"likes": 200}}
        self.write(search, [common | {"url": DOUYIN_WORK, "title": caption}, common | {
            "url": "https://www.xiaohongshu.com/explore/" + XHS_ID,
            "title": "剪辑笔记 #AI 工具[话题]# 试用技巧", "summary": "真实摘要",
        }])
        douyin, xhs = self.read_export(self.cli("research", "export", search))
        self.assertEqual(douyin["作品标题"], "用 C#写剪辑工具！")
        self.assertEqual(douyin["正文"], "操作说明\n剪辑关键词")
        self.assertEqual(douyin["话题标签"], "#剪映PC、#豆包剪映")
        self.assertEqual(douyin["视频点赞数"], "200")
        self.assertEqual((xhs["作品标题"], xhs["话题标签"], xhs["正文"], xhs["内容摘要"]),
                         ("剪辑笔记", "#AI 工具", "试用技巧", "真实摘要"))
        self.assertEqual(self.cli("research", "show", search)["results"][0]["title"], caption)

    def test_douyin_csv_accumulates_works_and_retains_known_counters(self):
        session = self.cli("research", "plan", "AI 工作台", "--platform", "douyin")
        work = {"url": DOUYIN_WORK, "title": "=Test，标题", "author": "作者",
                "author_url": DOUYIN_CREATOR, "published_at": "2026-10-21T12:28:00+08:00",
                "method": "public-page", "read_level": "metadata", "provider": "Playwright",
                "observed_at": "2026-12-09T10:22:00+08:00",
                "metrics": {"likes": 1200, "comments": 0, "favorites": 50, "shares": 30}}
        profile = {"url": DOUYIN_CREATOR, "title": "作者", "method": "public-page", "read_level": "metadata",
                   "observed_at": "2026-12-09", "metrics": {"followers": "2.6万"}}
        first = self.write(session["search_id"], [work, profile])
        initially = self.read_export(first["douyin_library"])
        self.assertEqual(len(initially), 1)
        self.assertEqual(initially[0]["作品标题"], "'=Test，标题")
        self.assertEqual(initially[0]["发布时间"], "2026-10-21 12:28（北京时间）")
        self.assertEqual(initially[0]["采集时间"], "2026-12-09 10:22（北京时间）")
        self.assertEqual(initially[0]["作品ID"], "dy:7698973258284059913")
        self.assertEqual(initially[0]["作者粉丝数"], "2.6万")
        self.assertEqual(initially[0]["点赞粉丝比"], "0.0462")
        self.assertEqual(initially[0]["新增粉丝数"], "0")
        self.assertEqual(initially[0]["缺项填0字段"], "新增粉丝数")
        self.assertEqual(initially[0]["评论数"], "0")

        followup = self.cli("research", "plan", "选题", "--platform", "douyin")
        changed = {**work, "url": DOUYIN_WORK + "?utm_source=trial",
                   "observed_at": "2026-12-09T12:00:00+08:00", "metrics": {"likes": 1300}}
        fresh = {**work, "url": "https://www.douyin.com/video/7683918905055661347", "title": "新增作品",
                 "published_at": "2026-09-10", "author": None, "author_url": None, "metrics": {"likes": 150}}
        updated = self.write(followup["search_id"], [changed, fresh])
        library = updated["douyin_library"]
        rows = {row["作品ID"]: row for row in self.read_export(library)}
        self.assertEqual(len(rows), 1)
        self.assertEqual(library["pending_rows"], 1)
        merged = rows["dy:7698973258284059913"]
        self.assertEqual(merged["视频点赞数"], "1300")
        self.assertEqual(merged["评论数"], "0")
        self.assertAlmostEqual(float(merged["点赞粉丝比"]), 0.05)
        self.assertIn("Playwright", merged["指标采集明细"])
        pending_row = self.read_export({"csv": library["pending_csv"]})[0]
        self.assertEqual(pending_row["作者粉丝数"], "0")
        self.assertIn("作者粉丝数", pending_row["缺项填0字段"])
        self.assertEqual(pending_row["发布时间"], "2026-09-10（仅日期）")
        self.assertIn("作者名", pending_row["待核公开字段"])
        one_row = self.cli("research", "export", followup["search_id"], "--item", "2")
        self.assertEqual(self.read_export(one_row), [])
        self.assertEqual(self.read_export({"csv": one_row["pending_csv"]})[0]["作品标题"], "新增作品")
        self.assertEqual(self.cli("research", "export", followup["search_id"], "--item", "2"), one_row)

    def test_follower_gain_is_only_exported_for_the_named_account_and_work(self):
        self.cli("account", "create", "account-a", "--name", "测试甲", "--platform", "douyin")
        self.cli("account", "create", "account-b", "--name", "测试乙", "--platform", "douyin")
        state_path = self.directory / "accounts/account-a/state.json"
        state = json.loads(state_path.read_text())
        state["contents"]["example"] = {
            "publication": {"platform": "douyin", "work_id": "7698973258284059913"},
            "metrics": [{"observed_at": "2026-12-09T10:00:00+08:00", "window_hours": 24,
                         "metrics": {"new_followers": 21}, "source": {"title": "验收用后台来源"}}],
        }
        state_path.write_text(json.dumps(state))
        session = self.cli("research", "plan", "单账号搜索", "--platform", "douyin")
        self.write(session["search_id"], [{"url": DOUYIN_WORK, "title": "公开作品", "author": "验收作者",
                                          "published_at": "2026-12-08T10:00:00+08:00", "method": "public-page",
                                          "read_level": "metadata", "metrics": {"followers": 29, "likes": 104,
                                            "comments": 2, "favorites": 1, "shares": 1}}])
        for account, expected in ((None, "0"), ("account-a", "21"), ("account-b", "0")):
            result = self.cli("research", "library", account=account)
            row = self.read_export(result)[0]
            self.assertEqual(row["新增粉丝数"], expected)
            self.assertEqual("新增粉丝数" in row["缺项填0字段"], expected == "0")
            if account:
                self.assertTrue(result["csv"].startswith(f"accounts/{account}/research/"))

    def test_recent_rank_uses_observed_likes_and_publication_dates(self):
        session = self.cli("research", "plan", "近期高赞", "--platform", "douyin")
        today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
        recent = (today - timedelta(days=2)).isoformat()
        older = (today - timedelta(days=31)).isoformat()
        sample = {"method": "public-page", "read_level": "metadata", "author": "测试账号"}
        items = [
            ("11", "近期较低点赞", recent, {"likes": 1300, "comments": 0}),
            ("12", "近期较高点赞", recent, {"likes": "1.2万+"}),
            ("13", "较早高赞", older, {"likes": 50_000}),
            ("14", "近期缺少点赞", recent, {}),
            ("15", "近期低于门槛", recent, {"likes": 99}),
            ("16", "近期等于门槛", recent, {"likes": 100}),
            ("17", "近期原页零赞", recent, {"likes": 0}),
        ]
        results = [{**sample, "url": f"https://www.douyin.com/video/{number}", "title": title,
                    "published_at": published, "metrics": metrics} for number, title, published, metrics in items]
        update = self.write(session["search_id"], results)
        cumulative = self.read_export(update["douyin_library"])
        self.assertEqual({row["作品ID"] for row in cumulative}, {"dy:11", "dy:12", "dy:13", "dy:16"})
        export = self.cli("research", "export", session["search_id"])
        self.assertEqual({row["作品ID"] for row in self.read_export(export)}, {"dy:11", "dy:12", "dy:13", "dy:16"})
        missing = self.cli("research", "show", session["search_id"], "--item", "4")
        self.assertIsNone(missing["metric_observation"])
        ranked = self.cli("research", "rank", session["search_id"])
        rows = self.read_export(ranked)
        self.assertEqual([row["作品ID"] for row in rows], ["dy:12", "dy:11", "dy:16"])
        self.assertEqual([row["排名"] for row in rows], ["1", "2", "3"])
        self.assertEqual(rows[1]["评论数"], "0")
        self.assertNotIn("评论数", rows[1]["缺项填0字段"])
        stricter = self.read_export(self.cli("research", "rank", session["search_id"], "--min-likes", "1000"))
        self.assertEqual([row["作品ID"] for row in stricter], ["dy:12", "dy:11"])
        rejected = self.cli("research", "rank", session["search_id"], "--min-likes", "99", ok=False)
        self.assertIn("至少为 100", rejected)
