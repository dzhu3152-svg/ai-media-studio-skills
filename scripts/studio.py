#!/usr/bin/env python3
"""AI-Media-Studio command-line interface. Structured output is JSON."""
import argparse
from pathlib import Path
import sys

import studio_analytics as analytics
import studio_engine as engine
from studio_research import PLATFORMS, Research
from studio_research_browser import browser_handoff, login_for_research, page_jobs, research_browser_profile, search_jobs
from studio_research_csv import (
    DEFAULT_RECENT_DAYS, MIN_DOUYIN_LIKES, export_douyin_library, export_recent_douyin, export_search,
)
from studio_store import ROOT, Store, StudioError, identifier, json_input, json_text, nonempty, read_json, require, token


def arg(command, *names, **kwargs):
    command.add_argument(*names, **kwargs)


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    arg(parser,"--account",help="显式使用该账号。省略时读取当前工作区账号")
    arg(parser,"--data-dir",type=Path,help="可选的数据根目录。测试或隔离演练可用")
    families = parser.add_subparsers(dest="family",required=True)
    help_text = {
        "account":"多账号及配置", "agent":"技能注册和原始技能读取", "workflow":"查看工作流定义",
        "task":"任务、交接、人工确认和恢复", "content":"账号作品与版本状态", "asset":"账号素材",
        "source":"来源状态", "publication":"人工发布事实", "metrics":"运营数据录入和复盘",
        "interaction":"人工互动事实", "research":"作品与博主搜索、读取与对标库", "doctor":"项目完整性检查",
    }
    subs = {}
    for name,description in help_text.items():
        family = families.add_parser(name,help=description)
        if name != "doctor":
            subs[name] = family.add_subparsers(dest="action",required=True)

    def command(family, action, help=None):
        return subs[family].add_parser(action,help=help)

    c=command("account","create")
    arg(c,"account_id"); arg(c,"--name",required=True); arg(c,"--platform",action="append",required=True)
    arg(c,"--profile",default="{}",help="JSON 对象或 @本地JSON文件")
    command("account","list")
    command("account","show")
    c=command("account","switch"); arg(c,"account_id")
    c=command("account","windows"); arg(c,"hours",type=int,nargs="+")
    command("agent","list")
    c=command("agent","load",help="校验并读取完整原始技能"); arg(c,"agent_id")
    command("workflow","list")
    c=command("workflow","show"); arg(c,"workflow_id")

    c=command("task","start")
    arg(c,"workflow_id"); arg(c,"--id"); arg(c,"--content"); arg(c,"--platform")
    arg(c,"--options",default="{}",help="JSON 对象或 @本地JSON文件")
    arg(c,"--input",action="append",default=[],help="已导入素材的标识，可重复")
    c=command("task","list"); arg(c,"--content"); arg(c,"--status")
    for action in ("show","context","retry","refresh"):
        c=command("task",action); arg(c,"task_id")
    c=command("task","resume"); arg(c,"task_id",nargs="?")
    c=command("task","submit"); arg(c,"task_id")
    submission=c.add_mutually_exclusive_group(required=True)
    arg(submission,"--receipt",type=Path,help="外层交接文件，支持记录来源、缺口及其他元数据")
    arg(submission,"--summary",help="以当前上下文收集齐备的本地成果，生成无外部证据的成功交接")
    c=command("task","approve")
    arg(c,"task_id"); arg(c,"--gate",required=True); arg(c,"--version",required=True)
    arg(c,"--message",required=True,help="用户明确确认的原话"); arg(c,"--choice")
    c=command("task","revise"); arg(c,"task_id"); arg(c,"--stage",required=True); arg(c,"--reason",required=True)
    c=command("task","supply"); arg(c,"task_id"); arg(c,"--options",default="{}"); arg(c,"--input",action="append",default=[])

    c=command("content","list"); arg(c,"--status")
    c=command("content","create"); arg(c,"--id"); arg(c,"--title",required=True); arg(c,"--platform")
    for action in ("show","finish","archive"):
        c=command("content",action); arg(c,"content_id")
        if action=="finish":
            arg(c,"--review-task",required=True)

    command("asset","list")
    c=command("asset","add"); arg(c,"--id",required=True); arg(c,"--file",required=True); arg(c,"--kind",default="user-file")
    c=command("asset","share")
    arg(c,"--from",dest="origin",required=True); arg(c,"--asset",required=True); arg(c,"--id",required=True)
    arg(c,"--scope",required=True,help="指定允许使用此素材的目标工作流")
    arg(c,"--authorization",required=True,help="用户对来源账号、目标账号和用途的授权原话")

    command("source","list")
    c=command("source","set"); arg(c,"kind"); arg(c,"--status",required=True); arg(c,"--evidence",required=True)
    c=command("publication","record"); arg(c,"task_id"); arg(c,"--entry",required=True); arg(c,"--version",required=True)
    c=command("metrics","add"); arg(c,"content_id"); arg(c,"--entry",required=True)
    c=command("metrics","import"); arg(c,"content_id"); arg(c,"--file",required=True)
    c=command("metrics","summary"); arg(c,"--start"); arg(c,"--end"); arg(c,"--content")
    c=command("interaction","record"); arg(c,"task_id"); arg(c,"--summary",required=True); arg(c,"--evidence",required=True)
    for action, description in (("plan", "生成此回合要执行的站点与搜索词"),
                                ("search", "用 Playwright 搜索并导出 CSV，默认搜索抖音作品")):
        c=command("research",action,description)
        arg(c,"query"); arg(c,"--platform",choices=PLATFORMS,action="append")
        arg(c,"--mode",choices=("works","creators","both"),default="works" if action=="search" else "both")
        arg(c,"--creator",help="附加博主名称或公开账号标识"); arg(c,"--limit",type=int,default=12)
        if action=="search":
            arg(c,"--headed",action="store_true",help="显示 Playwright 使用的浏览器窗口")
            arg(c,"--use-research-login",action="store_true",help="使用已通过 research login 扫码的小红书浏览器会话")
            arg(c,"--days",type=int,default=DEFAULT_RECENT_DAYS,help="抖音高赞榜回看天数")
            arg(c,"--min-likes",type=int,default=MIN_DOUYIN_LIKES,help="抖音高赞榜的已核点赞下限")
    c=command("research","link","开始读取分享链接")
    arg(c,"link")
    c=command("research","browse","用 Playwright 读取指定作品、博主或已保存的分享链接")
    arg(c,"search_id"); arg(c,"--item",action="append",default=[],help="本轮序号或结果 ID，可重复")
    arg(c,"--headed",action="store_true")
    arg(c,"--use-research-login",action="store_true",help="使用已通过 research login 扫码的小红书浏览器会话")
    command("research","login","打开小红书官方登录页，等待本人扫码供研究使用")
    command("research","list","查找已保存的搜索回合")
    c=command("research","show","查看本轮作品、来源与数据")
    arg(c,"search_id"); arg(c,"--item",help="本轮序号或结果 ID")
    c=command("research","record","保存已完成的真实搜索或读取")
    arg(c,"search_id"); arg(c,"--file",type=Path,required=True)
    c=command("research","save","将指定结果存进公共对标库")
    arg(c,"search_id"); arg(c,"--item",action="append",required=True); arg(c,"--note")
    c=command("research","export","导出搜索记录的 UTF-8 CSV")
    arg(c,"search_id"); arg(c,"--item",action="append",default=[],help="本轮序号或结果 ID，可重复")
    command("research","library","更新并输出累计抖音作品 CSV")
    c=command("research","rank","按发布时间和已核点赞数导出近期抖音视频")
    arg(c,"search_id",nargs="?",help="限定搜索回合，省略时使用已有抖音记录")
    arg(c,"--days",type=int,default=DEFAULT_RECENT_DAYS)
    arg(c,"--min-likes",type=int,default=MIN_DOUYIN_LIKES)
    arg(c,"--limit",type=int,default=12)
    c=command("research","topics","将指定结果交给当前账号的选题流程")
    arg(c,"search_id"); arg(c,"--item",action="append",required=True); arg(c,"--brief"); arg(c,"--id")
    return parser.parse_args()


def brief(task):
    result = {key:task.get(key) for key in ("task_id","account_id","content_id","platform","workflow","status",
                                          "last_agent","created_at","updated_at","invalidated_by")}
    index = task["stage_index"]
    result["current_stage"] = task["stages"][index] if index<len(task["stages"]) else None
    current = task["results"].get(result["current_stage"])
    if current:
        result.update(current_result=current)
    return result


def payload(store,state,value):
    if value.startswith("@"):
        value = "@"+str(store.input_file(state,value[1:]))
    return json_input(value)


def account_command(store,args):
    action=args.action
    if action=="create":
        account_id = identifier(args.account_id,"account_id")
        initial = payload(store,{"account_id":account_id},args.profile)
        return store.create(account_id,args.name,args.platform,initial)["profile"]
    if action=="switch":
        profile = store.switch(args.account_id)
        return {"account_id":args.account_id,"profile":profile}
    if action=="list":
        accounts=[]
        for state in store.list_accounts():
            accounts.append({
                "account_id":state["account_id"],"profile":state["profile"]["details"],"updated_at":state["updated_at"],
                "tasks":[brief(t) for t in state["tasks"].values() if t["status"]!="completed"],
                "content_states":{cid:value["status"] for cid,value in state["contents"].items()},
            })
        return {"active_account":store.pointer()["active_account"],"accounts":accounts}
    state=store.account(args.account)
    if action=="windows":
        require(all(1 <= hours <= 2160 for hours in args.hours), "观察窗口小时数必须在 1 至 2160 之间")
        state["metrics_windows_hours"]=sorted(set(args.hours))
        store.save(state)
    return {"account_id":state["account_id"],"profile":state["profile"],"metrics_windows_hours":analytics.windows(store,state),
            "latest_events":state["events"][-10:]}


def input_scope(store,state,flow,labels):
    for label in labels:
        require(label in state["imports"],f"当前账号没有资料 {label}")
        ref = state["imports"][label]
        provenance=ref["provenance"]
        if provenance["type"]=="cross-account":
            require(provenance["scope"] == flow,f"共享素材 {label} 的授权范围不含此工作流")
        store.assert_ref(state,ref)


def task_context(store,state,task):
    context=engine.context(store,state,task)
    if task["workflow"]=="weekly-review":
        context["account_observations"]=task["analytical_snapshot"]
    if task["workflow"]=="publishing-queue":
        context["publishing_queue"]=[{"content_id":item["content_id"],"title":item["title"],"platform":item["platform"],
                                      "approvals":[brief(other) for other in state["tasks"].values()
                                                   if other["content_id"]==item["content_id"] and other["workflow"]=="review-publishing"]}
                                     for item in state["contents"].values() if item["status"]=="ready_to_publish"]
    return context


def draft_receipt(store,state,task,summary):
    context = engine.context(store,state,task)
    return {
        **{key:context[key] for key in ("schema_version","task_id","account_id","current_stage","run_token","next_stage")},
        "agent_id":context["agent"]["agent_id"],"status":context["expected_status"],
        "summary":summary,"output_artifacts":context["required_outputs"],"confirmation_required":bool(context["gate"]),
        "assumptions":[],"data_sources":[],"warnings":[],
    }


def task_command(store,state,args):
    action=args.action
    if action=="list":
        tasks = [brief(t) for t in state["tasks"].values() if not args.content or args.content == t["content_id"]]
        return [t for t in tasks if not args.status or args.status == t["status"]]
    if action=="resume" and not args.task_id:
        pending = next((evt["task_id"] for evt in reversed(state["events"]) if evt["task_id"] is not None and
                        state["tasks"][evt["task_id"]]["status"] != "completed"),None)
        require(pending,"当前账号没有未完成的任务")
        args.task_id=pending
    if action=="start":
        options=payload(store,state,args.options)
        input_scope(store,state,args.workflow_id,args.input)
        task=engine.start(store,state,args.workflow_id,args.id or "task-"+token(),args.platform,args.content,options,args.input)
        if task["workflow"]=="weekly-review":
            task["analytical_snapshot"]=analytics.summarize(store,state,task["options"]["period_start"],
                                                            task["options"]["period_end"],task["options"].get("analysis_content_id"))
            for row in task["analytical_snapshot"]["works"]:
                item=state["contents"][row["content_id"]]
                if item["status"]=="published":
                    item["status"]="analyzing"
                    store.emit_event(state,task,"开始分析该作品的观测数据","published","analyzing")["content_id"]=item["content_id"]
    else:
        task=engine.get_task(state,args.task_id)
        if action=="show":
            return task
        if action=="context":
            return task_context(store,state,task)
        if action=="resume":
            return brief(task) if task["invalidated_by"] or task["status"]=="completed" else task_context(store,state,task)
        if action=="submit":
            receipt=(read_json(store.input_file(state,args.receipt)) if args.receipt else
                     draft_receipt(store,state,task,args.summary))
            engine.submit(store,state,task,receipt)
        elif action=="approve":
            engine.approve(store,state,task,args.gate,args.version,args.message,args.choice)
        elif action=="revise":
            engine.revise(store,state,task,args.stage,args.reason)
        elif action=="refresh":
            engine.refresh(store,state,task)
            if task["workflow"]=="weekly-review":
                task["analytical_snapshot"]=analytics.summarize(store,state,task["options"]["period_start"],
                                                                task["options"]["period_end"],task["options"].get("analysis_content_id"))
        elif action=="supply":
            input_scope(store,state,task["workflow"],args.input)
            engine.supply(store,state,task,payload(store,state,args.options),args.input)
        elif action=="retry":
            engine.retry(store,state,task)
    store.save(state)
    return brief(task)


def content_command(store,state,args):
    if args.action=="list":
        return [item for item in state["contents"].values() if not args.status or item["status"]==args.status]
    if args.action=="show":
        return engine.work(state,args.content_id)
    if args.action=="create":
        result = engine.add_content(store,state,args.id or "content-"+token(),args.title,
                                    args.platform or state["profile"]["details"]["launch_platform"])
    else:
        result = analytics.close_content(store,state,args.content_id,args.action,getattr(args,"review_task",None))
    store.save(state)
    return result


def asset_command(store,state,args):
    if args.action=="list":
        return list(state["imports"].values())
    if args.action=="add":
        result=store.import_asset(state,store.input_file(state,args.file),args.id,args.kind)
    else:
        origin=store.account(args.origin)
        require(origin["account_id"]!=state["account_id"],"请选择与当前账号不同的来源账号")
        require(args.scope in store.workflows,"共享范围须对应一个已知工作流")
        require(args.asset in origin["imports"],"来源账号没有该素材")
        message=engine.explicit_approval(args.authorization,None)
        source=origin["imports"][args.asset]
        require(source["provenance"]["type"] != "cross-account","共享素材须由原始来源账号授权")
        result=store.import_asset(state,store.assert_ref(origin,source),args.id,source["kind"],
                                  provenance={"type":"cross-account","origin_account":args.origin,"origin_asset":args.asset,
                                              "origin_sha256":source["sha256"],"scope":args.scope,"authorization":message})
    store.save(state)
    return result


def source_command(store,state,args):
    if args.action=="list":
        return {kind:state["sources"].get(kind,{"status":value}) for kind,value in store.config["source_defaults"].items()}
    options=payload(store,state,args.evidence)
    row={**options,"kind":args.kind,"status":args.status}
    engine.prepare_sources(store,state,[row])
    if args.status in {"unavailable","unverified","manual"}:
        nonempty(row.get("note"),"数据缺口、授权条件或补充方式")
    state["sources"][args.kind]=row
    store.save(state)
    return row


def research_command(store,args):
    research = Research(store)
    if args.action=="plan":
        return research.launch(args.query,args.platform,args.mode,args.creator,args.limit)
    if args.action=="link":
        return research.launch(None,url=args.link)
    if args.action=="list":
        return research.list()
    if args.action=="show":
        session = research.load(args.search_id)
        return (research.choose(session,[args.item],require_read=False)[0]
                if args.item else research.view(session))
    if args.action=="record":
        path = args.file.expanduser().resolve()
        require(not any(path.is_relative_to(folder) for folder in (store.accounts,ROOT/"accounts",Path.home()/".codex")),
                "搜索交接应使用公开来源的文件")
        view = research.record(args.search_id,read_json(path))
        if any(row["platform"]=="douyin" for row in view["results"]):
            view["douyin_library"] = export_douyin_library(research)
        return view
    if args.action=="save":
        return research.save(args.search_id,args.item,args.note)
    if args.action=="export":
        return export_search(research,args.search_id,args.item,args.account)
    if args.action=="library":
        return export_douyin_library(research,args.account)
    if args.action=="rank":
        return export_recent_douyin(research,args.search_id,days=args.days,min_likes=args.min_likes,limit=args.limit)
    return brief(research.topics(args.account,args.search_id,args.item,args.brief,args.id))


def browser_research_command(store,args):
    research = Research(store)
    with store.locked():
        if args.action=="search":
            session = research.launch(args.query,args.platform or ["douyin"],args.mode,args.creator,args.limit)
            jobs = list(search_jobs(session))
        else:
            session = research.load(args.search_id)
            jobs = page_jobs(research,session,args.item)
    storage = getattr(args, "browser_storage", None)
    if not storage and "xiaohongshu" in session["platforms"]:
        profile = research_browser_profile()
        used_profile = getattr(args, "use_research_login", False) or (profile / ".studio-xiaohongshu-session.json").is_file()
        if used_profile and (profile / "Local State").is_file():
            storage = profile
    handoff = browser_handoff(session,jobs,args.headed,storage) if storage else browser_handoff(session,jobs,args.headed)
    with store.locked():
        search_id = session["search_id"]
        view = research.record(search_id,handoff)
        picks = args.item if args.action=="browse" else ()
        view["export"] = export_search(research,search_id,picks,args.account)
        if "douyin" in view["platforms"]:
            view["douyin_library"] = export_douyin_library(research,args.account)
            if args.action=="search" and args.mode!="creators":
                view["recent_rank"] = export_recent_douyin(research,search_id,days=args.days,
                                                          min_likes=args.min_likes,limit=args.limit)
            if args.account:
                export_douyin_library(research)
        return view


def doctor(store):
    catalog={path.parent.name for path in (store.root/"skills").glob("*/SKILL.md")}
    require(catalog==store.agents.keys(),"技能目录和智能体清单不一致")
    for aid in store.agents:
        store.read_skill(aid)
    for name,workflow in store.workflows.items():
        require(len({s["id"] for s in workflow["stages"]})==len(workflow["stages"]),f"阶段 ID 重复 {name}")
        for s in workflow["stages"]:
            require({s["agent_id"],*s.get("platform_agents",{}).values()} <= store.agents.keys(),f"路由缺少智能体 {name}")
    return {"project_root":str(store.root),"data_root":str(store.data_root),"catalog":store.config["marketplace"],
            "verified_skill_files":len(catalog),"configured_workflows":list(store.workflows),
            "source_defaults":store.config["source_defaults"]}


def run(store,args):
    family=args.family
    if family=="doctor":
        return doctor(store)
    if family=="agent":
        return list(store.agents.values()) if args.action=="list" else store.read_skill(args.agent_id)
    if family=="workflow":
        if args.action=="list":
            return list(store.workflows)
        require(args.workflow_id in store.workflows,"未知工作流")
        return store.workflows[args.workflow_id]
    if family=="research" and args.action in {"search","browse"}:
        return browser_research_command(store,args)
    if family=="research" and args.action=="login":
        return login_for_research()
    with store.locked():
        if family=="account":
            return account_command(store,args)
        if family=="research":
            return research_command(store,args)
        state=store.account(args.account)
        if family=="content":
            return content_command(store,state,args)
        if family=="task":
            return task_command(store,state,args)
        if family=="asset":
            return asset_command(store,state,args)
        if family=="source":
            return source_command(store,state,args)
        if family=="publication":
            task=engine.get_task(state,args.task_id)
            result=analytics.publish(store,state,task,payload(store,state,args.entry),args.version)
        elif family=="interaction":
            result=analytics.record_interaction(store,state,args.task_id,args.summary,args.evidence)
        elif args.action=="summary":
            start,stop=analytics.date_range(args.start,args.end)
            if args.content:
                engine.work(state,args.content)
            return analytics.summarize(store,state,start,stop,args.content)
        elif args.action=="add":
            result=analytics.record_metrics(store,state,args.content_id,[payload(store,state,args.entry)])
        else:
            result=analytics.import_metrics(store,state,args.content_id,args.file)
        store.save(state)
        return result


def main():
    args=arguments()
    try:
        store=Store(args.data_dir)
        value=run(store,args)
        if args.family=="agent" and args.action=="load":
            sys.stdout.write(value)
        else:
            sys.stdout.write(json_text(value))
    except (StudioError,ValueError,OSError,KeyError,StopIteration,TypeError) as error:
        print(f"AI-Media-Studio：{error}",file=sys.stderr)
        return 2
    return 0


if __name__=="__main__":
    raise SystemExit(main())
