"""Project workflows, handoffs, and version-bound approvals."""
from copy import deepcopy
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from studio_account_evidence import diagnosis_evidence
from studio_store import (
    FORMATS, SPECIALTIES, StudioError, bytes_hash, identifier, immutable, json_text,
    nonempty, read_json, reject_constant, require, safe_child, timestamp, token, zone,
)

TOPIC_WORKFLOWS = {"topic-selection", "daily-research"}
PROFILE_WORKFLOWS = {"ip-setup", "strategy-update", "weekly-review"}
MAIN_WORKFLOWS = TOPIC_WORKFLOWS | {"content-production", "review-publishing"}
EVALUATION = {"ip_fit", "audience_need", "timeliness", "differentiation", "feasibility",
              "reach_potential", "business_value", "compliance_risk"}
TOPIC_CATEGORIES = {"platform", "industry", "benchmark"}
SUPPLY_FIELDS = {"content_direction", "existing_audience", "goal", "style_sample_brief",
                 "requested_change", "keyword", "prior_results", "brief", "comment_scope",
                 "source_gaps", "constraints"}
STAGE_INPUT_EXTENSIONS = {
    "language-analysis": {".txt",".md",".vtt",".srt",".wav",".mp3",".m4a",".aac",".flac",".aiff",".ogg"},
    "visual-analysis": {".png",".jpg",".jpeg",".webp",".heic",".bmp"},
}

def web_url(value):
    try:
        parsed = urlsplit(value)
        return parsed.scheme in {"http", "https"} and bool(parsed.hostname) and not parsed.username
    except (AttributeError, ValueError, TypeError):
        return False


def work(state, content_id):
    identifier(content_id, "content_id")
    require(content_id in state["contents"], f"当前账号没有作品 {content_id}")
    return state["contents"][content_id]


def add_content(store, state, content_id, title, platform):
    identifier(content_id, "content_id")
    require(content_id not in state["contents"], f"作品 ID 已存在 {content_id}")
    require(platform in state["profile"]["details"]["platforms"], "平台不属于当前账号")
    item = {"content_id":content_id,"title":nonempty(title,"作品标题"),"platform":platform,
            "status":"idea","topic_task_id":None,"publication":None,"metrics":[],"interactions":[]}
    state["contents"][content_id] = item
    store.emit_event(state, None, "创建内容灵感", None, "idea")["content_id"] = content_id
    return item


def set_content_state(store, state, task, current, reason, *, artifacts=None, approval=None):
    if not task.get("content_id") or not current or task["workflow"] not in MAIN_WORKFLOWS:
        return
    item = work(state, task["content_id"])
    previous = item["status"]
    if previous != current:
        item["status"] = current
        store.emit_event(state, task, reason, previous, current, agent=task.get("last_agent"),
                         artifacts=artifacts, approval=approval)


def get_task(state, task_id):
    identifier(task_id, "task_id")
    require(task_id in state["tasks"], f"当前账号没有任务 {task_id}")
    return state["tasks"][task_id]


def stage_for(store, task, index=None):
    index = task["stage_index"] if index is None else index
    if index == len(task["stages"]):
        return None
    stage_id = task["stages"][index]
    return next(stage for stage in store.workflows[task["workflow"]]["stages"] if stage["id"] == stage_id)


def role_for(stage, task):
    return stage.get("platform_agents", {}).get(task["platform"], stage["agent_id"])


def status(store, state, task, new_status, reason, *, artifacts=None, approval=None):
    store.emit_event(state, task, reason, task["status"], new_status, agent=task.get("last_agent"),
                     artifacts=artifacts, approval=approval)
    task["status"] = new_status


def result_refs(task):
    return [ref for stage in task["stages"] for ref in task["results"].get(stage,{}).get("output_artifacts",[])]


def referenced_inputs(store, state, task):
    refs = list(result_refs(task))
    for parent_id in task["dependencies"]:
        parent = get_task(state, parent_id)
        require(parent["status"] == "completed", f"前置任务已失效 {parent_id}")
        refs.extend(result_refs(parent))
    refs.extend(task.get("prior_artifacts", []))
    refs.extend(task["profile"]["artifacts"].values())
    refs.extend(state["imports"][label] for label in task["input_assets"])
    if task.get("content_id"):
        publication = work(state, task["content_id"]).get("publication")
        if publication:
            refs.append(publication["artifact"])
    unique = {ref["path"]:ref for ref in refs}
    for ref in unique.values():
        store.assert_ref(state, ref)
    return list(unique.values())


def need_dependencies(store, state, workflow, item):
    dependencies = []
    for required in store.workflows[workflow].get("depends_on", []):
        if required == "published":
            require(item and item["publication"], "需要同账号已经人工登记的作品")
            required = "review-publishing"
        if required == "selected-topic":
            selected = item and item.get("topic_task_id")
            require(selected, "先确认选题并完成选题框架")
            candidates = [get_task(state, selected)]
        else:
            candidates = [task for task in state["tasks"].values()
                          if task["content_id"] == item["content_id"] and task["workflow"] == required]
        upstream = next((task for task in candidates if task["status"] == "completed"), None)
        require(upstream, f"前置工作流尚未完成 {required}")
        dependencies.append(upstream["task_id"])
    return dependencies


def stage_status(store, state, task, *, approval=None):
    stage = stage_for(store, task)
    if stage is None:
        finish(store,state,task,approval)
        return
    task["last_agent"] = role_for(stage, task)
    status(store,state,task,"waiting_manual_action" if stage.get("manual") else "running",
           f"进入 {stage['id']}",approval=approval)
    set_content_state(store,state,task,stage.get("content_state"),f"进入 {stage['id']}",approval=approval)


def choose_defaults(workflow, options, defaults, account_tz):
    permitted = SUPPLY_FIELDS | {
        "include_language","include_visual","generate_style_sample","topic_count","topic_mode",
        "format","specialty","period_start","period_end","analysis_content_id","skip_reason",
    }
    require(set(options) <= permitted, "任务配置含未知字段")
    options = {**defaults, **options}
    if workflow in TOPIC_WORKFLOWS:
        provided = options.get("topic_mode") == "provided"
        require(not provided or workflow == "topic-selection", "每日热点流程须至少提供五个候选")
        if provided:
            options["topic_count"] = 1
        count = options["topic_count"]
        require(type(count) is int and (count == 1 if provided else 5 <= count <= 30), "候选题数量须在 5 至 30 之间")
    if workflow == "ip-setup":
        keys = ("include_language","include_visual","generate_style_sample")
        require(all(type(options[key]) is bool for key in keys), "IP 素材开关须为 JSON 布尔值")
        require(not options["generate_style_sample"] or options["include_language"], "生成风格样例须先拆解语言素材")
        if not options["include_language"] or not options["include_visual"]:
            nonempty(options.get("skip_reason"), "用户同意暂缓的原因")
    if workflow in {"weekly-review","publishing-queue"}:
        today = datetime.now(zone(account_tz)).date()
        default_start, default_end = ((today - timedelta(days=today.weekday()), today) if workflow == "weekly-review"
                                      else (today, today + timedelta(days=6-today.weekday())))
        try:
            start = date.fromisoformat(options.get("period_start", str(default_start)))
            stop = date.fromisoformat(options.get("period_end", str(default_end)))
        except (TypeError,ValueError) as error:
            raise StudioError("复盘周期使用 YYYY-MM-DD") from error
        require(start <= stop, "复盘周期起始日须早于或等于结束日")
        options.update(period_start=str(start), period_end=str(stop))
    return options


def start(store, state, workflow, task_id, platform, content_id, options, labels):
    require(workflow in store.workflows, f"未知工作流 {workflow}")
    identifier(task_id, "task_id")
    require(task_id not in state["tasks"], f"任务 ID 已存在 {task_id}")
    flow = store.workflows[workflow]
    scope = flow["scope"]
    require(scope != "content" or content_id, "该工作流必须指定 --content")
    require(scope != "account" or not content_id, "账号级工作流无需绑定单条内容")
    item = work(state,content_id) if content_id else None
    details = state["profile"]["details"]
    platform = platform or (item and item["platform"]) or details["launch_platform"]
    require(platform in details["platforms"] and (not item or item["platform"] == platform), "平台与当前账号或作品不匹配")
    if item:
        require(item["status"] != "archived", "作品已归档")
        require(not item["publication"] or workflow == "comment-operations", "已登记的发布版本固定；新版本使用新的内容 ID")
        for existing in state["tasks"].values():
            if existing["content_id"] == content_id:
                if workflow in MAIN_WORKFLOWS and existing["workflow"] == workflow:
                    raise StudioError(f"该作品已有此工作流，使用 resume 或 revise {existing['task_id']}")
                if workflow in MAIN_WORKFLOWS and existing["workflow"] in MAIN_WORKFLOWS and existing["status"] != "completed":
                    raise StudioError(f"该作品已有待处理工作流 {existing['task_id']}")
                if workflow == existing["workflow"] and existing["status"] != "completed":
                    raise StudioError(f"先继续已有任务 {existing['task_id']}")
        if workflow in TOPIC_WORKFLOWS:
            require(not item["topic_task_id"], "该作品已有选题任务，使用 task revise 重开原选题")
    elif workflow in {"ip-setup","strategy-update"}:
        require(not any(t["workflow"] in {"ip-setup","strategy-update"} and t["status"] not in {"completed","cancelled"}
                        for t in state["tasks"].values()), "先继续当前账号已有的 IP 初始化或策略任务")
    if workflow in MAIN_WORKFLOWS:
        require(not state.get("profile_reopening_task"),"先完成已重开的账号资料确认")
    if workflow == "ip-setup":
        reusable = {field:details.get(key) for field,key in {"content_direction":"content_direction",
                                                            "goal":"objective","existing_audience":"audience"}.items()}
        options = {**{k:v for k,v in reusable.items() if v is not None},**options}
    if options.get("analysis_content_id"):
        release = work(state,options["analysis_content_id"])["publication"]
        require(workflow == "weekly-review" and release, "单条复盘须绑定已登记发布的作品")
        options = dict(options)
        options.setdefault("period_start", timestamp(details["timezone"],release["published_at"])[:10])
    options = choose_defaults(workflow,options,flow.get("defaults",{}),details["timezone"])
    if workflow == "content-production":
        options.setdefault("format", item.get("format", "video"))
        options.setdefault("specialty", item.get("specialty", "general"))
        require(options["format"] in FORMATS and options["specialty"] in SPECIALTIES, "内容形式或专项创作配置无效")
    inputs = list(dict.fromkeys(labels))
    require(set(inputs) <= state["imports"].keys(), "含当前账号未导入的素材标识")
    dependencies = need_dependencies(store, state, workflow, item)
    stage_ids = [s["id"] for s in flow["stages"] if all(options.get(k) == v for k,v in s.get("when",{}).items())]
    require(stage_ids, "没有适用的工作阶段")
    task = {
        "schema_version":"1.0","task_id":task_id,"account_id":state["account_id"],"content_id":content_id,
        "workflow":workflow,"platform":platform,"options":options,"stages":stage_ids,"stage_index":0,
        "status":"new","run_token":token(),"results":{},"history":[],"input_assets":inputs,
        "dependencies":dependencies,"profile":deepcopy(state["profile"]),"prior_artifacts":[],
        "invalidated_by":None,"created_at":store.now(state),
    }
    if workflow == "daily-research":
        previous = [t for t in state["tasks"].values() if t["workflow"] == workflow and t["platform"] == platform
                    and not t["invalidated_by"] and t["results"].get("trend-research", {}).get("status")=="completed"]
        if previous:
            task["prior_artifacts"] = previous[-1]["results"]["trend-research"]["output_artifacts"]
    state["tasks"][task_id] = task
    stage_status(store,state,task)
    return task


def work_dir(store, state, task, stage):
    return safe_child(store.account_dir(state["account_id"]),store.workflows[task["workflow"]]["category"],
                      task["task_id"],stage["id"],"work-"+task["run_token"])


def gaps_for(state, task, stage, account_content=None):
    options = task["options"]
    required = [field for field in stage.get("required_options",[]) if options.get(field) in (None,"",[],{})]
    if stage["id"] == "ip-diagnosis" and account_content and account_content["works"]:
        optional = {"existing_audience", "goal"}
        if any(row["title"] for row in account_content["works"]):
            optional.add("content_direction")
        required = [field for field in required if field not in optional]
    if stage.get("require_input"):
        inputs = [state["imports"][name] for name in task["input_assets"]]
        extensions = STAGE_INPUT_EXTENSIONS.get(stage["id"])
        if extensions and not any(Path(ref["path"]).suffix.lower() in extensions for ref in inputs):
            required.append("需关联获授权的该阶段素材，扩展名 " + ", ".join(sorted(extensions)))
        if stage["id"] == "comment-intake" and not any(ref["kind"] in {"user-feedback","dashboard-screenshot","csv","excel"}
                                                       for ref in inputs):
            required.append("需关联真实的评论或反馈来源")
    return required


def context(store, state, task):
    stage = stage_for(store,task)
    require(stage, "工作流已结束，请用 task show 查看成果")
    require(not task.get("invalidated_by"), "当前任务成果已失效，须等待前置任务并使用 task refresh")
    agent_id = role_for(stage,task)
    role = store.agents[agent_id]
    skill_problem = None
    try:
        store.read_skill(agent_id)
    except (StudioError, OSError, UnicodeError) as error:
        skill_problem = str(error)
    current = task["results"].get(stage["id"])
    directory = work_dir(store,state,task,stage)
    if task["status"] == "running":
        directory.mkdir(parents=True,exist_ok=True)
    account_content = diagnosis_evidence(store, state, task["platform"]) if stage["id"] == "ip-diagnosis" else None
    required_outputs = [{"name":slot,"path":str(directory/f"{slot}.{ext}"),"format":ext}
                        for slot,ext in stage["outputs"].items()]
    return {
        "schema_version":"1.0","task_id":task["task_id"],"account_id":state["account_id"],
        "content_id":task["content_id"],"platform":task["platform"],"workflow":task["workflow"],
        "current_stage":stage["id"],"objective":stage["objective"],"agent":role,"status":task["status"],
        "run_token":task["run_token"],"confirmed_inputs":{
            "profile":task["profile"],"approvals":{sid:r["approval"] for sid,r in task["results"].items() if r.get("approval")},
            "selected_topic":task.get("selected_topic"),
        },
        "task_inputs":task["options"],"input_artifacts":referenced_inputs(store,state,task),
        "constraints":["单账号上下文","每次只执行本阶段","按用户授权范围和可核验来源行动"],
        "gate":stage.get("gate"),"current_result":current,"missing_inputs":gaps_for(state,task,stage,account_content),
        "account_content": account_content,
        "agent_error":skill_problem,
        "required_outputs":required_outputs,"work_dir":str(directory),
        "expected_status":"waiting_confirmation" if stage.get("gate") else "completed",
        "next_stage":task["stages"][task["stage_index"]+1] if task["stage_index"]+1 < len(task["stages"]) else None,
        "source_states":{**store.config["source_defaults"],**{k:v["status"] for k,v in state["sources"].items()}},
    }


def prepare_sources(store, state, rows):
    require(isinstance(rows,list), "data_sources 必须是数组")
    for row in rows:
        require(isinstance(row,dict), "来源项需要 JSON 对象")
        kind = row.get("kind")
        require(isinstance(kind,str) and kind in store.config["source_defaults"], "未知来源类型")
        require(row.get("status") in store.config["source_states"], "未知来源状态")
        nonempty(row.get("title"), "来源标题")
        if row.get("url"):
            require(web_url(row["url"]), "来源 URL 无效")
        if row.get("path"):
            path = Path(row["path"])
            if not path.is_absolute():
                path = store.data_root / path
            if any(path.is_relative_to(root / "knowledge") for root in {store.root, store.data_root}):
                require(path.resolve() == path and path.is_file(), "公共知识来源不可用")
            else:
                require(store.private_path(state,path).is_file(), "该账号的证据文件不可用")
        if row.get("status") in {"available","connected"}:
            require(row.get("url") or row.get("path"), "有效来源需要 URL 或实际文件")
            timestamp(state["profile"]["details"]["timezone"],nonempty(row.get("observed_at"),"观察时间"))
    return rows


def parse_choices(value, minimum):
    require(isinstance(value,dict) and isinstance(value.get("choices"),list), "候选成果须含 choices 数组")
    choices = value["choices"]
    require(len(choices) >= minimum, f"候选数不足，至少需要 {minimum} 个")
    ids = set()
    for choice in choices:
        require(isinstance(choice,dict), "候选项格式错误")
        choice_id = identifier(choice.get("id"),"候选 ID")
        require(choice_id not in ids, "候选 ID 重复")
        ids.add(choice_id)
        nonempty(choice.get("title"),"候选标题")
    return choices


def validate_artifact(slot, ext, path, task, sources, blocked):
    data = path.read_bytes()
    require(data.strip(), f"成果为空 {slot}")
    text = data.decode("utf-8-sig")
    if ext != "json":
        return data
    value = json.loads(text,parse_constant=reject_constant)
    require(isinstance(value,dict), f"JSON 成果须为对象 {slot}")
    if slot == "topic-candidates":
        count = task["options"]["topic_count"]
        choices = parse_choices(value,count)
        if count == 1:
            require(len(choices) == 1, "用户指定题只登记一个候选")
        for choice in choices:
            require(choice.get("format","video") in FORMATS and choice.get("specialty","general") in SPECIALTIES, "候选内容形式或专项类型无效")
            nonempty(choice.get("angle"),"候选切口")
            require(isinstance(choice.get("evaluation"),dict) and EVALUATION <= choice["evaluation"].keys(),
                    "候选需要八个评价维度")
    elif slot == "book-titles":
        parse_choices(value,5)
    elif slot in {"language-style","language-sample"}:
        require({"style_tags","core_features","generated_text"} <= value.keys(), "需保留原语言风格 JSON 字段")
        require(isinstance(value["style_tags"],list) and isinstance(value["core_features"],(dict,list)),
                "语言风格 JSON 业务字段格式有误")
        if slot == "language-style":
            require(value["generated_text"] is None,"用户确认前 generated_text 须为 null")
        else:
            nonempty(value["generated_text"],"语言迁移样例")
    elif slot == "trend-evidence":
        require(isinstance(value.get("categories"),dict) and set(value["categories"]) == TOPIC_CATEGORIES,
                "研究材料须覆盖平台、行业、对标三类来源状态")
        verified = 0
        for category, evidence in value["categories"].items():
            require(isinstance(evidence,dict) and evidence.get("status") in {"verified","missing"}, f"热源状态无效 {category}")
            if evidence["status"] == "missing":
                nonempty(evidence.get("gap"),"热点缺口")
                continue
            indexes = evidence.get("source_indices",[])
            require(isinstance(indexes,list) and bool(indexes), f"该类热点缺少来源引用 {category}")
            require(all(type(i) is int and 0 <= i < len(sources) and sources[i]["status"] in {"available","connected"}
                        for i in indexes),f"该类热点包含不可用来源 {category}")
            verified += 1
        require(verified > 0 or blocked, "三类热点均无证据，请提交阻塞并记录原因")
    elif slot == "review-decision":
        require(value.get("verdict") in {"clear","needs_revision","blocked"}, "审核结论无效")
        require(isinstance(value.get("unresolved_risks"),list), "审核须记录未解决风险数组")
        require(value.get("rule_status") in {"verified","partial","unavailable"}, "须记录平台规则取证状态")
        if value["rule_status"] == "verified":
            require(any(s["status"] in {"available","connected"} for s in sources), "规则已核实须附有效来源")
    return data


def output_files(store,state,task,stage,rows,sources,blocked):
    require(isinstance(rows,list), "output_artifacts 必须是数组")
    directory = work_dir(store,state,task,stage)
    outputs = {}
    for row in rows:
        require(isinstance(row,dict), "成果项需要 JSON 对象")
        slot = row.get("name")
        require(isinstance(slot,str) and slot in stage["outputs"] and slot not in outputs, f"非法或重复成果项 {slot}")
        path = store.private_path(state, row.get("path"))
        extension = stage["outputs"][slot]
        require(path == directory / f"{slot}.{extension}" and path.is_file(), f"未在该阶段工作目录找到实际成果 {slot}")
        outputs[slot] = (path, validate_artifact(slot,extension,path,task,sources,blocked))
    return outputs


def submit(store, state, task, receipt):
    require(isinstance(receipt,dict), "交接文件必须是 JSON 对象")
    stage = stage_for(store,task)
    receipt_hash = bytes_hash(json.dumps(receipt,ensure_ascii=False,sort_keys=True,allow_nan=False).encode())
    if any(result.get("receipt_hash") == receipt_hash for result in task["results"].values()):
        return task
    require(stage and not stage.get("manual") and task["status"] == "running" and not task["invalidated_by"],
            "当前阶段不能提交。检查任务状态、人工确认和前置版本")
    identities = {"schema_version":"1.0","task_id":task["task_id"],"account_id":state["account_id"],
                  "agent_id":role_for(stage,task),"current_stage":stage["id"],"run_token":task["run_token"]}
    require(all(receipt.get(k) == v for k,v in identities.items()), "交接标识与当前阶段或版本不一致")
    referenced_inputs(store,state,task)
    summary = nonempty(receipt.get("summary"),"交接概述")
    ensure_list = ("assumptions","warnings")
    for key in ensure_list:
        require(isinstance(receipt.get(key),list) and all(isinstance(x,str) for x in receipt[key]), f"{key} 必须是字符串数组")
    source_rows = prepare_sources(store,state,receipt.get("data_sources"))
    outcome = receipt.get("status")
    blocked = outcome == "blocked"
    if not blocked:
        store.read_skill(identities["agent_id"])
    expected = "waiting_confirmation" if stage.get("gate") else "completed"
    require(blocked or outcome == expected, f"交接状态需为 {expected} 或 blocked")
    require(receipt.get("confirmation_required") is (bool(stage.get("gate")) and not blocked), "确认标记与阶段不符")
    next_stage = task["stages"][task["stage_index"]+1] if task["stage_index"]+1 < len(task["stages"]) else None
    require(receipt.get("next_stage") == (None if blocked else next_stage), "交接目标阶段与配置不一致")
    outputs = output_files(store,state,task,stage,receipt.get("output_artifacts"),source_rows,blocked)
    if blocked:
        require(receipt["warnings"], "请说明阻塞原因、资料缺口或执行错误")
    else:
        account_content = diagnosis_evidence(store, state, task["platform"]) if stage["id"] == "ip-diagnosis" else None
        require(not gaps_for(state,task,stage,account_content), "仍缺少必需的输入，请先追加资料")
        require(set(outputs) == stage["outputs"].keys(), "当前阶段的成果不全")
        if stage.get("require_verified"):
            require(any(row.get("status") in {"available","connected"} for row in source_rows), "研究阶段至少需要一个可核验数据来源")
    if "review-decision" in outputs:
        decision = json.loads(outputs["review-decision"][1].decode("utf-8-sig"))
        if decision["verdict"] != "clear" or decision["unresolved_risks"]:
            require(blocked, "审核存在未解决风险，请以 blocked 提交后修订")
    if "profile-patch" in outputs:
        validate_profile_patch(store,state,json.loads(outputs["profile-patch"][1].decode("utf-8-sig")))
    snapshot = "".join(slot+bytes_hash(data) for slot,(_,data) in sorted(outputs.items()))
    version = "v-" + bytes_hash((task["run_token"]+receipt_hash+snapshot).encode())[:20]
    refs = []
    for slot,(path,data) in outputs.items():
        category = stage.get("artifact_categories",{}).get(slot,store.workflows[task["workflow"]]["category"])
        destination = safe_child(store.account_dir(state["account_id"]),category,task["task_id"],stage["id"],version,path.name)
        immutable(destination,data)
        refs.append({"name":slot,"path":store.relative(destination),"sha256":bytes_hash(data),
                     "task_id":task["task_id"],"stage":stage["id"],"version":version})
    result = {**identities,"status":outcome,"summary":summary,"output_artifacts":refs,
              "assumptions":receipt["assumptions"],"warnings":receipt["warnings"],"data_sources":source_rows,
              "confirmation_required":bool(stage.get("gate")) and not blocked,"next_stage":None if blocked else next_stage,
              "gate":stage.get("gate"),"version":version,"at":store.now(state),"approval":None,"receipt_hash":receipt_hash,
              "stage":stage["id"]}
    task["results"][stage["id"]] = result
    task["history"].append(result.copy())
    task["last_agent"] = identities["agent_id"]
    if blocked:
        status(store,state,task,"blocked",summary,artifacts=refs)
        blocked_state = "revision_required" if stage["id"] == "review-revision" else "blocked"
        set_content_state(store,state,task,blocked_state,summary,artifacts=refs)
    elif stage.get("gate"):
        status(store,state,task,"waiting_confirmation",summary,artifacts=refs)
        set_content_state(store,state,task,stage.get("pending_state"),summary,artifacts=refs)
    else:
        status(store,state,task,"running",summary,artifacts=refs)
        advance(store,state,task)
    return task


def advance(store,state,task,approval=None):
    task["stage_index"] += 1
    task["run_token"] = token()
    stage_status(store,state,task,approval=approval)


def explicit_approval(message, choice):
    message = nonempty(message,"用户明确确认原话")
    require(not re.search(r"不确认|不同意|不满意|不通过|不选|不批准|不要继续|未确认|暂不|先别|等一下|not approv|reject|don't approv",
                          message, flags=re.I), "该原话包含否定、暂停或未确认的表述")
    require(not message.endswith(("？","?")), "问句需要澄清为明确的确认")
    text = message.strip("。！! ")
    matches = re.fullmatch(
        r"(?:我(?:已|明确)?\s*)?(?:确认|同意|满意|通过|认可|批准|可以继续|继续下一步|可以发布|按此发布|就用这版)"
        r"(?:[\s，、。！!].*|(?:这|当前|本|该|第|修订|发布|诊断|人设|文案|脚本|定位|语言|选题|方案|版本|继续|共享).*)?",
        text,
    )
    version_accepted = re.fullmatch(r"(?:这版|这一版|这[个份]稿子|当前版本)(?:没问题|通过了|就这样|可以[了发]?)(?:[\s，、。].*)?",text)
    chosen = choice and re.search(r"选择|选第|选用|我选|^选\s|^选[0-9]|^选[一二三四五六七八九十]|choose|select",text,re.I)
    require(matches or version_accepted or chosen or re.fullmatch(r"(?:approved?|confirm(?:ed)?|i approve)(?:[ .!].*)?",text,re.I),
            "请记录用户对当前版本的明确确认。资料补充或“收到”不算确认")
    return message


def approve(store,state,task,gate,version,message,choice_id):
    for prior in task["results"].values():
        if prior.get("approval") and prior["approval"]["version"] == version:
            require(prior["approval"]["gate"] == gate and prior["approval"]["choice"] == choice_id,
                    "该版本已确认，关卡或选择不同")
            return task
    stage = stage_for(store,task)
    require(stage and task["status"] == "waiting_confirmation" and not task["invalidated_by"], "没有可确认的当前阶段")
    result = task["results"][stage["id"]]
    require(result["gate"] == gate and result["version"] == version, "关卡或成果版本不符")
    referenced_inputs(store,state,task)
    message = explicit_approval(message,choice_id)
    if stage.get("choice"):
        ref = next(ref for ref in result["output_artifacts"] if ref["name"] == stage["choice"])
        choices = read_json(store.assert_ref(state,ref))["choices"]
        chosen = next((entry for entry in choices if entry["id"] == choice_id),None)
        require(chosen, "选择须指向当前版本的候选 ID")
        if gate == "topic-choice":
            item = (work(state,task["content_id"]) if task["content_id"] else
                    add_content(store,state,"content-"+token(),chosen["title"],task["platform"]))
            item.update(title=chosen["title"], topic_task_id=task["task_id"], format=chosen.get("format","video"), specialty=chosen.get("specialty","general"))
            task["content_id"] = item["content_id"]
            task["selected_topic"] = chosen
    else:
        require(choice_id is None, "这个确认关卡无需候选 ID")
    approval = {"gate":gate,"version":version,"message":message,"choice":choice_id,"at":store.now(state)}
    result["approval"] = approval
    task["history"].append({"stage":stage["id"],"approval":approval})
    status(store,state,task,"running",f"用户确认 {gate}",artifacts=result["output_artifacts"],approval=approval)
    advance(store,state,task,approval)
    return task


def validate_profile_patch(store,state,patch):
    require(isinstance(patch,dict) and set(patch) <= set(store.config["profile_fields"]) - {"name","platforms"},
            "策略修改含无效字段；平台和名称按账号基础资料管理")
    if "timezone" in patch:
        zone(patch["timezone"])
    if "launch_platform" in patch:
        require(patch["launch_platform"] in state["profile"]["details"]["platforms"],"首发平台须属于本账号")


def finish(store,state,task,approval=None):
    flow = task["workflow"]
    refs = result_refs(task)
    status(store,state,task,"completed","工作流成果已归档",artifacts=refs,approval=approval)
    if flow in TOPIC_WORKFLOWS:
        set_content_state(store,state,task,"topic_confirmed","选题已确认并完成框架",artifacts=refs,approval=approval)
    if flow == "content-production":
        set_content_state(store,state,task,"producing","制作成果已准备好，等待审核",artifacts=refs)
    if flow in PROFILE_WORKFLOWS:
        previous = state["profile"]
        details = dict(previous["details"])
        profile_refs = dict(previous["artifacts"])
        if flow == "ip-setup":
            for key, value in {"content_direction":task["options"].get("content_direction"),
                               "objective":task["options"].get("goal")}.items():
                if value:
                    details[key] = value
        for ref in refs:
            if ref["name"] == "profile-patch":
                details.update(read_json(store.assert_ref(state,ref)))
            if ref["name"] in {"ip-diagnosis","ip-positioning","persona","audience-profile","ip-content-plan",
                               "ip-advisory","language-style","visual-style","strategy-review"}:
                profile_refs[ref["name"]] = ref
        new_profile = {"version":previous["version"]+1,"details":details,"artifacts":profile_refs,"task_id":task["task_id"]}
        state["profile"] = new_profile
        state["profile_history"].append(new_profile)
        if state.get("profile_reopening_task") == task["task_id"]:
            state.pop("profile_reopening_task",None)
        if details != previous["details"] or (flow == "ip-setup" and profile_refs != previous["artifacts"]):
            for other in state["tasks"].values():
                if eligible_for_profile_refresh(state,other,task):
                    invalidate(store,state,other,f"账号资料更新至 v{new_profile['version']}")
        if flow == "ip-setup" and not any(t["workflow"] in TOPIC_WORKFLOWS for t in state["tasks"].values()):
            starter = start(store,state,"topic-selection","task-"+token(),None,None,
                            {"brief":"IP 初始化后的首轮选题"},[])
            task["initialized_topic_task"] = starter["task_id"]


def eligible_for_profile_refresh(state,other,task):
    if other["task_id"] == task["task_id"] or other["workflow"] not in MAIN_WORKFLOWS:
        return False
    item = state["contents"].get(other["content_id"],{})
    return not item.get("publication") and item.get("status") != "archived"


def invalidate(store,state,task,reason):
    task["invalidated_by"] = reason
    status(store,state,task,"blocked",reason)
    set_content_state(store,state,task,"blocked",reason)


def invalidate_dependents(store,state,task):
    queue = [task["task_id"]]
    seen = set(queue)
    while queue:
        upstream = queue.pop()
        for child in state["tasks"].values():
            if upstream in child["dependencies"] and child["task_id"] not in seen:
                invalidate(store,state,child,f"前置任务 {upstream} 的成果已按新版本重开")
                seen.add(child["task_id"])
                queue.append(child["task_id"])


def reset(store,state,task,index,reason):
    task["stage_index"] = index
    task["run_token"] = token()
    for sid in task["stages"][index:]:
        task["results"].pop(sid,None)
    if "topic-candidates" in task["stages"][index:]:
        task.pop("selected_topic",None)
    task["invalidated_by"] = None
    task["history"].append({"at":store.now(state),"rewound_to":task["stages"][index],"reason":reason})
    stage_status(store,state,task)
    return task


def revise(store,state,task,stage_id,reason):
    nonempty(reason,"修订原因")
    require(not task["invalidated_by"], "先刷新已失效的依赖")
    require(not (task["content_id"] and work(state,task["content_id"])["publication"]
                 and task["workflow"] in MAIN_WORKFLOWS), "已登记的发布版本不可重开")
    require(stage_id in task["stages"] and task["stages"].index(stage_id) <= task["stage_index"],"只能重开已进入的阶段")
    if state["profile"].get("task_id") == task["task_id"]:
        current = state["profile"]
        prior = state["profile_history"][-2]
        reopened = set(task["stages"][task["stages"].index(stage_id):])
        # Start from the previously adopted profile and retain still-valid IP artifacts.
        refs = {**prior["artifacts"], **{name:ref for name,ref in current["artifacts"].items()
                                       if ref.get("stage") not in reopened}}
        state["profile"] = {**prior,"version":current["version"]+1,"artifacts":refs}
        state["profile_history"].append(state["profile"])
        state["profile_reopening_task"] = task["task_id"]
        for other in state["tasks"].values():
            if eligible_for_profile_refresh(state,other,task):
                invalidate(store,state,other,"已确认的账号资料重开，等待复核")
    invalidate_dependents(store,state,task)
    return reset(store,state,task,task["stages"].index(stage_id),reason)


def refresh(store,state,task):
    require(task["invalidated_by"], "任务仍有效")
    require(not state.get("profile_reopening_task"),"须等待重开的账号资料确认")
    item = work(state,task["content_id"]) if task["content_id"] else None
    task["dependencies"] = need_dependencies(store,state,task["workflow"],item)
    task["profile"] = deepcopy(state["profile"])
    return reset(store,state,task,0,"刷新前置成果和账号资料版本")


def retry(store,state,task):
    require(task["status"] == "blocked" and not task["invalidated_by"], "只有可重试的阻塞任务可继续")
    return reset(store,state,task,task["stage_index"],"重试当前阶段并保留历史交接")


def supply(store,state,task,options,labels):
    require(task["status"] in {"running","blocked"}, "待确认或已完成任务需要先重开相应阶段")
    require(not task["invalidated_by"], "先刷新任务依赖")
    require(set(options) <= SUPPLY_FIELDS, "可补充资料字段有限，不能变更任务分支或发布状态")
    require(set(labels) <= state["imports"].keys(), "素材未导入当前账号")
    stage = stage_for(store,task)
    require(stage and not stage.get("manual"), "当前阶段须录入真实发布事件")
    fixed = {key for previous in task["stages"][:task["stage_index"]]
             for key in next(s for s in store.workflows[task["workflow"]]["stages"] if s["id"]==previous).get("required_options",[])}
    require(all(key not in fixed or val==task["options"].get(key) for key,val in options.items()),
            "补充会改变已确认的关键前提。请先重开对应前置阶段")
    task["options"].update(options)
    task["input_assets"] = list(dict.fromkeys([*task["input_assets"],*labels]))
    task["run_token"] = token()
    store.emit_event(state,task,"补充当前任务资料",task["status"],task["status"])
    return task
