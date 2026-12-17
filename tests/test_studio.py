"""Run the real CLI against a fresh data directory per test case."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DIMENSIONS = "ip_fit audience_need timeliness differentiation feasibility reach_potential business_value compliance_risk".split()
TEST_TZ = ZoneInfo("Asia/Shanghai")


class StudioTest(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory(prefix="ai-media-test-")
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()

    def cli(self,*args,account=None,ok=True):
        cmd=[sys.executable,str(ROOT/"scripts/studio.py"),"--data-dir",str(self.root)]
        if account:
            cmd.extend(("--account",account))
        result=subprocess.run([*cmd,*map(str,args)],cwd=ROOT,capture_output=True,text=True,timeout=15)
        if not ok:
            self.assertEqual(result.returncode,2,result.stdout+result.stderr)
            return result.stderr
        self.assertEqual(result.returncode,0,result.stderr)
        if args[:2]==("agent","load"):
            return result.stdout
        return json.loads(result.stdout)

    def account(self,id="first",platform="douyin"):
        self.cli("account","create",id,"--name",f"测试 {id}","--platform",platform)

    def opts(self,options):
        return json.dumps(options,ensure_ascii=False)

    def start(self,flow,id,opts=None,content=None,labels=()):
        args=["task","start",flow,"--id",id,"--options",self.opts(opts or {})]
        if content:
            args+=["--content",content]
        for label in labels:
            args+=["--input",label]
        return self.cli(*args)

    def context(self,id):
        return self.cli("task","context",id)

    def receipt(self,context,overrides=None,*,blocked=False,sources=(),warning="验收用显式阻塞"):
        outputs=[]
        for ref in context["required_outputs"]:
            slot=ref["name"]
            if overrides and slot in overrides:
                value=overrides[slot]
            elif blocked:
                continue
            else:
                value=f"# {slot}\n\nCLI 契约测试文件，仅用于测试这个阶段的本地提交。"
            if value is None:
                continue
            path=Path(ref["path"])
            path.write_text(json.dumps(value,ensure_ascii=False) if path.suffix==".json" else value,encoding="utf-8")
            outputs.append({"name":slot,"path":str(path)})
        value={
            "schema_version":"1.0","task_id":context["task_id"],"account_id":context["account_id"],
            "current_stage":context["current_stage"],"agent_id":context["agent"]["agent_id"],"run_token":context["run_token"],
            "status":"blocked" if blocked else context["expected_status"],
            "summary":"CLI 契约确认用交接", "output_artifacts":outputs,"assumptions":[],
            "data_sources":list(sources),"warnings":[warning] if blocked else [],
            "confirmation_required":bool(context["gate"]) and not blocked,
            "next_stage":None if blocked else context["next_stage"],
        }
        path=Path(context["work_dir"])/"receipt.json"
        path.write_text(json.dumps(value,ensure_ascii=False),encoding="utf-8")
        return path

    def submit(self,id,overrides=None,*,blocked=False,sources=(),ok=True):
        ctx=self.context(id)
        path=self.receipt(ctx,overrides,blocked=blocked,sources=sources)
        return self.cli("task","submit",id,"--receipt",path,ok=ok)

    def approve(self,id,choice=None,*,message=None,version=None,ok=True):
        ctx=self.context(id)
        args=["task","approve",id,"--gate",ctx["gate"],"--version",version or ctx["current_result"]["version"],
              "--message",message or ("选择第1项" if choice else "确认这版，可以继续")]
        if choice:
            args.extend(("--choice",choice))
        return self.cli(*args,ok=ok)

    def candidates(self,count=5,format="video",specialty="general"):
        return {"choices":[{"id":f"topic-{n}","title":f"测试选题 {n}","angle":"演示项目流程",
                            "format":format,"specialty":specialty,"evaluation":dict.fromkeys(DIMENSIONS,"观察项")}
                           for n in range(1,count+1)]}

    def selected(self,format="video",specialty="general"):
        self.start("topic-selection","topics",{"topic_mode":"provided"})
        self.submit("topics",{"topic-candidates":self.candidates(1,format,specialty)})
        selected=self.approve("topics","topic-1")
        self.submit("topics")
        return selected["content_id"]

    def production(self,content):
        self.start("content-production","production",content=content)
        self.submit("production")
        reaction=self.approve("production")
        if reaction["current_stage"]=="script-writing":
            self.submit("production")
            self.approve("production")
        self.assertEqual(self.submit("production")["status"],"completed")

    def release_ready(self,content,*,check_risks=False):
        self.start("review-publishing","release",content=content)
        self.submit("release")
        if check_risks:
            risks={"verdict":"needs_revision","rule_status":"partial","unresolved_risks":["未证实的营销承诺"]}
            self.assertIn("未解决风险",self.submit("release",{"review-decision":risks},ok=False))
            self.submit("release",{"review-decision":risks,"final-copy":None},blocked=True)
            self.assertEqual(self.cli("content","show",content)["status"],"revision_required")
            self.cli("task","retry","release")
        cleared={"verdict":"clear","rule_status":"partial","unresolved_risks":[]}
        self.submit("release",{"review-decision":cleared})
        self.approve("release")
        self.submit("release")
        self.submit("release")
        version=self.context("release")["current_result"]["version"]
        self.assertEqual(self.approve("release")["status"],"waiting_manual_action")
        return version

    def publication_entry(self):
        return {"work_id":"7023629162044853511","title":"测试场景中的正式字段",
                "url":"https://www.douyin.com/video/7023629162044853511",
                "published_at":datetime.now(TEST_TZ).isoformat(timespec="seconds"),"duration_seconds":20}

    def test_package_integrity_15_routes_and_original_bytes(self):
        doctor=self.cli("doctor")
        self.assertEqual(doctor["verified_skill_files"],15)
        registry={role["agent_id"]:role for role in self.cli("agent","list")}
        audit=json.loads((ROOT/"docs/source-integrity.json").read_text())["agents"]
        self.assertEqual(set(registry),set(audit))
        for name,info in audit.items():
            skill=ROOT/registry[name]["skill_path"]
            data=skill.read_bytes()
            self.assertEqual(sha256(data).hexdigest(),info["portable_skill_sha256"])
            if name!="ai-media-studio-orchestrator":
                reference=ROOT/"skills/ai-media-studio-orchestrator/references/specialists"/f"{name}.md"
                self.assertEqual(reference.read_bytes(),data)
                self.assertEqual(sha256(data).hexdigest(),info["original_skill_sha256"])
            archive=ROOT/"originals"/info["original_archive"]
            if archive.exists():
                self.assertEqual(sha256(archive.read_bytes()).hexdigest(),info["archive_sha256"])
                with ZipFile(archive) as source:
                    self.assertIsNone(source.testzip())
                    self.assertEqual(sha256(source.read(f"skills/{name}/SKILL.md")).hexdigest(),info["original_skill_sha256"])
            self.assertEqual(self.cli("agent","load",name),data.decode("utf-8-sig"))

    def test_account_isolation_concurrent_updates_and_sharing_scope(self):
        self.account()
        self.account("second","xiaohongshu")
        self.assertEqual(self.cli("account","list")["active_account"],"first")
        asset=self.root/"public-transcript.txt"
        asset.write_text("来自测试场景的有限样本",encoding="utf-8")
        source=self.cli("asset","add","--id","sample","--file",asset)
        self.cli("account","switch","second")
        self.assertEqual(self.cli("asset","list"),[])
        self.assertIn("其他账号",self.cli("asset","add","--id","stolen","--file",self.root/source["path"],ok=False))
        shared=self.cli("asset","share","--from","first","--asset","sample","--id","granted","--scope","ip-setup",
                        "--authorization","确认，允许这个资料用于 second 的 IP 初始化")
        self.assertEqual(shared["provenance"]["origin_account"],"first")
        self.assertIn("授权范围",self.cli("task","start","topic-selection","--input","granted",ok=False))
        with ThreadPoolExecutor(max_workers=6) as pool:
            creations=list(pool.map(lambda n:self.cli("content","create","--id",f"idea-{n}","--title",f"灵感 {n}",
                                                       account="first" if n%2 else "second"),range(12)))
        self.assertEqual(len({x["content_id"] for x in creations}),12)
        self.assertEqual(len(self.cli("content","list",account="first")),6)
        self.assertEqual(len(self.cli("content","list",account="second")),6)
        self.assertIn("没有作品",self.cli("content","show","idea-2",account="first",ok=False))
        self.assertEqual(self.cli("content","show","idea-2",account="second")["platform"],"xiaohongshu")

    def test_ip_two_gates_language_schema_and_profile_activation(self):
        self.account()
        transcript=self.root/"speaking.txt"
        transcript.write_text("先用当前账号看一下。",encoding="utf-8")
        self.cli("asset","add","--id","approved-text","--file",transcript)
        self.cli("asset","add","--id","visual-ref","--file",ROOT/"skills/visual-style/assets/icon.png")
        self.start("ip-setup","setup",{"content_direction":"本地内容制作","existing_audience":"暂无","goal":"降低上手难度"},
                   labels=("approved-text","visual-ref"))
        self.assertEqual(self.submit("setup")["current_stage"],"ip-diagnosis")
        self.assertIn("明确确认",self.approve("setup",message="收到",ok=False))
        self.assertEqual(self.approve("setup")["current_stage"],"ip-rebuild")
        self.submit("setup")
        self.assertEqual(self.approve("setup")["current_stage"],"ip-planning")
        self.submit("setup")
        bad={"style_tags":["短句"],"core_features":["先做给观众看"],"generated_text":"提前生成"}
        self.assertIn("generated_text",self.submit("setup",{"language-style":bad},ok=False))
        good={**bad,"generated_text":None}
        self.submit("setup",{"language-style":good})
        self.assertEqual(self.approve("setup")["current_stage"],"visual-analysis")
        self.assertEqual(self.submit("setup")["status"],"completed")
        profile=self.cli("account","show")["profile"]
        self.assertEqual(profile["version"],2)
        self.assertIn("visual-style",profile["artifacts"])
        self.assertIn("language-style",profile["artifacts"])
        self.assertTrue(self.cli("task","show","setup")["initialized_topic_task"])

    def test_research_rejects_missing_sources_then_recovers(self):
        self.account()
        self.start("daily-research","daily")
        self.assertEqual(self.context("daily")["agent"]["agent_id"],"trend-analysis")
        missing={"categories":{kind:{"status":"missing","gap":"检索环境无法验证"}
                               for kind in ("platform","industry","benchmark")}}
        self.assertIn("均无证据",self.submit("daily",{"trend-evidence":missing},ok=False))
        old=self.context("daily")
        error_file=self.receipt(old,{"trend-report":"# 本轮来源不可取"},blocked=True,warning="数据来源不可访问，本地验收注入阻塞输入")
        self.assertEqual(self.cli("task","submit","daily","--receipt",error_file)["status"],"blocked")
        self.cli("task","retry","daily")
        self.assertNotEqual(self.context("daily")["run_token"],old["run_token"])
        self.assertIn("标识",self.cli("task","submit","daily","--receipt",error_file,ok=False))
        evidence={"kind":"web-search","status":"available","title":"Codex 插件打包",
                  "url":"https://developers.openai.com/plugins/build/plugins","observed_at":datetime.now(TEST_TZ).isoformat()}
        one={"categories":{**missing["categories"],"industry":{"status":"verified","source_indices":[0]}}}
        self.assertEqual(self.submit("daily",{"trend-evidence":one},sources=[evidence])["current_stage"],"topic-candidates")
        ctx=self.context("daily")
        receipt=self.receipt(ctx,{"topic-candidates":self.candidates()})
        first=self.cli("task","submit","daily","--receipt",receipt)
        repeated=self.cli("task","submit","daily","--receipt",receipt)
        self.assertEqual(first,repeated)
        self.assertEqual(self.approve("daily","topic-3")["current_stage"],"topic-framework")

    def test_video_workflow_revision_and_downstream_invalidation(self):
        self.account()
        content=self.selected()
        self.start("content-production","production",content=content)
        self.submit("production")
        version=self.context("production")["current_result"]["version"]
        self.assertIn("版本",self.approve("production",version="v-old",ok=False))
        self.approve("production")
        self.submit("production")
        self.approve("production")
        self.submit("production")
        self.start("review-publishing","release",content=content)
        self.submit("release")
        self.cli("task","revise","production","--stage","copy-writing","--reason","新核心口播")
        self.assertEqual(self.cli("task","show","release")["status"],"blocked")
        self.assertIn("前置",self.cli("task","refresh","release",ok=False))
        self.submit("production")
        self.assertNotEqual(version,self.context("production")["current_result"]["version"])
        self.assertIn("版本",self.approve("production",version=version,ok=False))
        self.approve("production")
        self.submit("production")
        self.approve("production")
        self.submit("production")
        self.assertEqual(self.cli("task","refresh","release")["current_stage"],"compliance-audit")
        snapshot=self.cli("task","show","production")
        state=json.loads((self.root/"accounts/first/state.json").read_text())
        self.assertTrue(any(e["user_confirmation"] and e["user_confirmation"]["version"]==version for e in state["events"]))
        self.assertTrue(any(event.get("version")==version for event in snapshot["history"]))
        self.assertNotIn("script-writing",self.cli("task","show","release")["results"])

    def test_graphic_specialty_and_approval_artifact_integrity(self):
        self.account(platform="xiaohongshu")
        content=self.selected("graphic","book")
        self.start("content-production","production",content=content)
        for step in ("book-1","book-2"):
            self.assertEqual(self.context("production")["current_stage"],step)
            self.submit("production")
            self.approve("production")
        self.submit("production",{"book-titles":self.candidates()})
        self.assertIn("候选 ID",self.approve("production",ok=False))
        self.approve("production","topic-3")
        for step in ("book-3","book-4","book-5"):
            self.assertEqual(self.context("production")["current_stage"],step)
            self.submit("production")
            self.approve("production")
        draft=self.submit("production")
        result=draft["current_result"]
        file=self.root/result["output_artifacts"][0]["path"]
        previous=file.read_bytes()
        file.write_text("人为改过定稿",encoding="utf-8")
        self.assertIn("成果不存在或内容已被改动",self.cli("task","context","production",ok=False))
        file.write_bytes(previous)
        self.assertEqual(self.approve("production")["current_stage"],"graphic-production")
        self.submit("production")
        self.assertNotIn("script-writing",self.cli("task","show","production")["stages"])
        self.start("review-publishing","release",content=content)
        self.assertEqual(self.context("release")["agent"]["agent_id"],"xiaohongshu-copy-audit")

    def test_manual_release_comments_missing_data_and_weekly_review(self):
        self.account()
        content=self.selected()
        self.production(content)
        version=self.release_ready(content,check_risks=True)
        entry=self.publication_entry()
        self.assertIn("已确认",self.cli("publication","record","release","--version","v-invalid",
                                     "--entry",self.opts(entry),ok=False))
        published=self.cli("publication","record","release","--version",version,"--entry",self.opts(entry))
        self.assertEqual(published["content_id"],content)
        self.assertEqual(self.cli("publication","record","release","--version",version,"--entry",self.opts(entry)),published)
        data=self.cli("metrics","summary","--content",content)
        self.assertEqual(data["data_status"],"missing")
        self.assertIsNone(data["cohorts"]["douyin"]["24"]["metrics"]["views"]["mean"])
        self.start("comment-operations","comments",content=content)
        self.assertIn("必需",self.submit("comments",ok=False))
        comment=self.root/"recorded-test-feedback.txt"
        comment.write_text("隔离测试样本，不归入正式评论：切换账号后怎么回来？",encoding="utf-8")
        self.cli("asset","add","--id","feedback","--kind","user-feedback","--file",comment)
        self.cli("task","supply","comments","--input","feedback")
        for gate in ("comment-inputs-accepted","comment-approach-accepted","comment-replies-accepted"):
            self.assertEqual(self.context("comments")["gate"],gate)
            self.submit("comments")
            self.approve("comments")
        insights=self.submit("comments")
        self.assertEqual(insights["status"],"completed")
        self.cli("interaction","record","comments","--summary","登记隔离测试记录","--evidence","feedback")
        self.start("weekly-review","weekly",{"analysis_content_id":content})
        self.assertEqual(self.context("weekly")["account_observations"]["work_count"],1)
        self.submit("weekly")
        self.submit("weekly")
        self.submit("weekly",{"profile-patch":{"content_direction":"用户选择的演示方向"}})
        self.approve("weekly")
        self.cli("content","finish",content,"--review-task","weekly")
        self.assertEqual(self.cli("content","archive",content)["status"],"archived")

    def test_csv_json_xlsx_metrics_and_nulls(self):
        self.account()
        content=self.selected("graphic")
        self.production(content)
        version=self.release_ready(content)
        entry=self.publication_entry()
        # The date on an isolated fixture's approval is seeded to exercise past observation windows.
        state_file=self.root/"accounts/first/state.json"
        state=json.loads(state_file.read_text())
        past=datetime.now(TEST_TZ)-timedelta(days=8)
        state["tasks"]["release"]["results"]["publish-check"]["approval"]["at"]=past.isoformat()
        state_file.write_text(json.dumps(state,ensure_ascii=False),encoding="utf-8")
        entry["published_at"]=(past+timedelta(minutes=2)).isoformat()
        self.cli("publication","record","release","--version",version,"--entry",self.opts(entry))
        observed=(past+timedelta(hours=24,minutes=2)).isoformat()
        sheet=self.root/"metrics.csv"
        sheet.write_text(f"observed_at,window_hours,views,likes,favorites,completion_rate\n{observed},24,33,0,,0.5\n",encoding="utf-8")
        values=self.cli("metrics","import",content,"--file",sheet)
        self.assertEqual(values[0]["metrics"]["likes"],0)
        self.assertIsNone(values[0]["metrics"]["favorites"])
        self.cli("metrics","import",content,"--file",sheet)
        observed72=(past+timedelta(hours=72,minutes=2)).isoformat()
        data_file=self.root/"observations.json"
        data_file.write_text(json.dumps({"observations":[{"observed_at":observed72,"window_hours":72,
                                                          "metrics":{"views":63,"click_through_rate":0.1}}]}))
        self.cli("metrics","import",content,"--file",data_file)
        import importlib.util
        if importlib.util.find_spec("openpyxl"):
            from openpyxl import Workbook
            workbook=Workbook()
            workbook.active.append(["observed_at","window_hours","views","likes"])
            workbook.active.append([(past+timedelta(hours=168,minutes=2)).isoformat(),168,77,4])
            xlsx=self.root/"historical.xlsx"
            workbook.save(xlsx)
            self.cli("metrics","import",content,"--file",xlsx)
        else:
            self.skipTest("This environment does not include openpyxl")
        summary=self.cli("metrics","summary")
        self.assertEqual(summary["data_status"],"observed")
        cohort=summary["cohorts"]["douyin"]
        self.assertEqual(cohort["24"]["metrics"]["views"]["mean"],33)
        self.assertEqual(cohort["24"]["metrics"]["favorites"],{"observed_count":0,"mean":None})
        self.assertEqual(cohort["72"]["metrics"]["views"]["mean"],63)
        self.assertEqual(cohort["168"]["metrics"]["views"]["mean"],77)
        self.assertEqual(len(self.cli("content","show",content)["metrics"]),3)
        bad={"observed_at":observed,"window_hours":24,"metrics":{"views":-4},
             "source":{"kind":"csv","status":"manual","title":"CLI test","note":"test"}}
        self.assertIn("非负整数",self.cli("metrics","add",content,"--entry",self.opts(bad),ok=False))

    def test_specialist_route_counts_and_phase_guards(self):
        self.account()
        for branch,agent,steps in (("quote","quote-rewriting",6),("fiction","fiction-writing-agent",10)):
            task=f"topics-{branch}"
            self.start("topic-selection",task,{"topic_mode":"provided"})
            self.submit(task,{"topic-candidates":self.candidates(1,specialty=branch)})
            selection=self.approve(task,"topic-1")
            self.submit(task)
            task=f"production-{branch}"
            self.start("content-production",task,content=selection["content_id"])
            for step in range(1,steps+1):
                ctx=self.context(task)
                self.assertEqual(ctx["current_stage"],f"{branch}-{step}")
                self.assertEqual(ctx["agent"]["agent_id"],agent)
                self.submit(task)
                self.approve(task)
            self.assertEqual(self.context(task)["current_stage"],"copy-writing")

    def test_stale_handoff_cross_account_and_activation_failure(self):
        self.account()
        self.start("topic-selection","topics")
        ctx=self.context("topics")
        path=self.receipt(ctx,{"topic-candidates":self.candidates()})
        value=json.loads(path.read_text())
        wrong=Path(ctx["work_dir"])/"wrong.json"
        wrong.write_text(json.dumps({**value,"account_id":"second"},ensure_ascii=False))
        self.assertIn("交接标识",self.cli("task","submit","topics","--receipt",wrong,ok=False))
        wrong.write_text(json.dumps({**value,"agent_id":"visual-style"},ensure_ascii=False))
        self.assertIn("交接标识",self.cli("task","submit","topics","--receipt",wrong,ok=False))
        self.cli("task","supply","topics","--options",'{"keyword":"新要求"}')
        self.assertIn("交接标识",self.cli("task","submit","topics","--receipt",path,ok=False))
        role_error=self.context("topics")
        failure=self.receipt(role_error,blocked=True,warning="验收用插件执行失败事件，等待重试")
        self.cli("task","submit","topics","--receipt",failure)
        self.assertEqual(self.cli("task","resume","topics")["status"],"blocked")
        self.cli("task","retry","topics")
        ctx=self.context("topics")
        self.receipt(ctx,{"topic-candidates":self.candidates()})
        self.cli("task","submit","topics","--summary","使用当前上下文收集阶段文件")
        self.assertEqual(self.context("topics")["status"],"waiting_confirmation")


if __name__=="__main__":
    unittest.main()
