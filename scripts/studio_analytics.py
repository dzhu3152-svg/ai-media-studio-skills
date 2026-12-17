"""Manual publication records and comparable observations."""
import csv
from datetime import date, datetime
import math
from pathlib import Path
from urllib.parse import urlsplit

from studio_engine import (
    advance, get_task, prepare_sources, referenced_inputs, result_refs, set_content_state, stage_for, web_url, work,
)
from studio_store import StudioError, bytes_hash, file_hash, immutable, json_text, nonempty, read_json, require, safe_child, timestamp

COUNT_METRICS = ("views","reads","likes","comments","favorites","shares","new_followers","conversions")
RATE_METRICS = ("completion_rate","click_through_rate","two_second_bounce_rate","five_second_completion_rate")
OTHER_METRICS = ("average_watch_seconds",)
METRICS = COUNT_METRICS + RATE_METRICS + OTHER_METRICS


def timezone(state):
    return state["profile"]["details"]["timezone"]


def publish(store,state,task,entry,authorization_version):
    require(task["workflow"] == "review-publishing", "只有审核与发布工作流可以登记作品")
    item = work(state,task["content_id"])
    if "platform" in entry:
        require(entry["platform"] == item["platform"], "发布平台与作品不匹配")
    if "account_id" in entry:
        require(entry["account_id"] == state["account_id"], "发布账号与作品不匹配")
    url = entry.get("url")
    require(web_url(url) and urlsplit(url).scheme == "https", "人工发布须提供有效的 HTTPS 作品链接")
    domain = urlsplit(url).hostname
    domains = store.platforms[item["platform"]]["publication_domains"]
    require(not domains or any(domain == base or domain.endswith("."+base) for base in domains), "作品链接域名与发布平台不匹配")
    published_at = timestamp(task["profile"]["details"]["timezone"],nonempty(entry.get("published_at"),"实际发布时间"))
    require(datetime.fromisoformat(published_at) <= datetime.fromisoformat(store.now(state)), "实际发布时间不能晚于当前时间")
    length = entry.get("duration_seconds")
    require(length is None or (type(length) in {int,float} and math.isfinite(length) and length > 0), "作品时长须是正秒数")
    approved = task["results"].get("publish-check",{}).get("approval")
    require(approved and approved["version"] == authorization_version, "须绑定该任务已确认的发布检查清单版本")
    require(datetime.fromisoformat(published_at) >= datetime.fromisoformat(approved["at"]),
            "实际发布时间早于发布版本确认时间")
    record = {
        "account_id":state["account_id"],"content_id":task["content_id"],"platform":item["platform"],
        "work_id":nonempty(entry.get("work_id"),"实际作品 ID"),"title":nonempty(entry.get("title"),"实际作品标题"),
        "content_type":item.get("specialty") if item.get("specialty","general") != "general" else item.get("format","video"),
        "duration_seconds":length,"published_at":published_at,"url":url,"user_confirmation":approved,
        "source":{"kind":"user-feedback","status":"manual","title":"用户提供实际发布记录"},
        "artifact_versions":{ref["name"]:ref["version"] for ref in result_refs(task) if ref["stage"] != "manual-publication"},
    }
    if item["publication"]:
        prior = item["publication"]
        require(all(prior.get(k) == value for k,value in record.items()),"该内容的发布记录已登记")
        return prior
    stage = stage_for(store,task)
    require(stage and stage.get("manual") and task["status"] == "waiting_manual_action"
            and not task["invalidated_by"], "工作流尚未进入用户人工发布登记")
    referenced_inputs(store,state,task)
    for candidate in state["contents"].values():
        previous = candidate["publication"]
        if previous and previous["platform"] == item["platform"]:
            require(previous["work_id"] != record["work_id"] and previous["url"] != url, "该平台作品已登记在另一条内容中")
    payload = json_text(record).encode()
    dest = safe_child(store.account_dir(state["account_id"]),"publishing",task["task_id"],
                      "manual-publication",f"publication-{bytes_hash(payload)[:16]}.json")
    immutable(dest,payload)
    ref = {"name":"publication","path":store.relative(dest),"sha256":bytes_hash(payload),
           "version":authorization_version,"task_id":task["task_id"],"stage":"manual-publication"}
    stored = {**record,"artifact":ref,"recorded_at":store.now(state)}
    item["publication"] = stored
    task["results"][stage["id"]] = {"agent_id":store.config["orchestrator"],"status":"completed",
                                    "summary":"登记用户实际发布记录","output_artifacts":[ref],"approval":approved}
    set_content_state(store,state,task,"published","用户提供实际作品链接",artifacts=[ref],approval=approved)
    advance(store,state,task,approved)
    return stored


def windows(store,state):
    return state.get("metrics_windows_hours",store.config["metrics_windows_hours"])


def prepare_snapshot(store,state,item,payload):
    require(item["publication"], "只能向已经登记的作品录入运营数据")
    require(isinstance(payload,dict),"指标记录须是对象")
    official = item["publication"]
    for field,value in {"account_id":state["account_id"],"platform":item["platform"],"work_id":official["work_id"],
                        "content_id":item["content_id"]}.items():
        if field in payload:
            require(payload[field] == value, f"指标的 {field} 与当前作品不一致")
    observed_at = timestamp(timezone(state),nonempty(payload.get("observed_at"),"数据统计时间"))
    elapsed = (datetime.fromisoformat(observed_at)-datetime.fromisoformat(official["published_at"])).total_seconds()/3600
    require(0 <= elapsed and datetime.fromisoformat(observed_at) <= datetime.fromisoformat(store.now(state)),
            "统计时间须在实际发布后且不能晚于当前")
    metric_values = payload.get("metrics",{})
    require(isinstance(metric_values,dict) and set(metric_values) <= set(METRICS), "指标字段不符合配置")
    row = dict.fromkeys(METRICS)
    for key,value in metric_values.items():
        if value is None:
            continue
        require(type(value) in {int,float} and math.isfinite(value),f"指标 {key} 须为有限数字或 null")
        if key in COUNT_METRICS:
            require(type(value) is int and value >= 0, f"计数 {key} 须为非负整数")
        elif key in RATE_METRICS:
            require(0 <= value <= 1, f"比例 {key} 使用 0 至 1 的小数")
        else:
            require(value >= 0, f"指标 {key} 不能为负数")
        row[key] = value
    require(any(value is not None for value in row.values()), "没有可录入的数值。用 source set 或复盘报告记录数据缺口")
    source = payload.get("source")
    require(isinstance(source,dict), "运营数据须有真实来源")
    source = {**source,"observed_at":observed_at}
    prepare_sources(store,state,[source])
    require(source["status"] in {"manual","connected","available"}, "运营数据的来源不可用")
    if source["status"] == "manual":
        require(source.get("path") or source.get("url") or source.get("note"), "人工来源须附证据文件、链接或说明")
    window = payload.get("window_hours")
    if window is not None:
        require(type(window) is int and window in windows(store,state), "数据窗口未在账号配置中")
        tolerance = store.config["metrics_tolerance_hours"].get(str(window),max(1,window//6))
        require(abs(elapsed-window) <= tolerance, "实际采集时间超出所选窗口的容差；可用 null 登记临时观察")
    conversion = payload.get("conversion_details")
    require(conversion is None or isinstance(conversion,dict), "conversion_details 须是对象或 null")
    return {
        "observed_at":observed_at,"window_hours":window,"actual_hours_after_publication":round(elapsed,3),
        "metrics":row,"conversion_details":conversion,"source":source,
    }


def record_metrics(store,state,content_id,entries):
    item = work(state,content_id)
    snapshots = [prepare_snapshot(store,state,item,entry) for entry in entries]
    for snapshot in snapshots:
        if snapshot not in item["metrics"]:
            item["metrics"].append(snapshot)
            store.emit_event(state,None,f"保存运营观察 {snapshot['observed_at']}",item["status"],item["status"])["content_id"] = content_id
    return snapshots


def table_payload(rows,source):
    entries = []
    for row in rows:
        require("observed_at" in row and isinstance(row["observed_at"],str), "表格的 observed_at 列须是带时区的文本")
        try:
            metrics = {field:(int(str(row[field])) if field in COUNT_METRICS else float(row[field]))
                       for field in METRICS if row.get(field) not in ("", None, "null")}
            window = int(str(row["window_hours"])) if row.get("window_hours") not in ("",None,"null") else None
        except (ValueError,TypeError) as error:
            raise StudioError("表格数值无效。计数使用整数字面值，比例使用小数") from error
        entry = {"observed_at":row["observed_at"],"window_hours":window,"metrics":metrics,"source":source}
        for field in ("account_id","platform","content_id","work_id"):
            if row.get(field) not in ("",None):
                entry[field] = str(row[field])
        entries.append(entry)
    require(entries,"没有可导入的运营数据行")
    return entries


def spreadsheet_rows(path):
    try:
        from openpyxl import load_workbook
    except ImportError as error:
        raise StudioError("Excel 读取环境缺少 openpyxl。可导出 UTF-8 CSV 后导入") from error
    workbook = load_workbook(path,read_only=True,data_only=True,keep_links=False)
    try:
        iterator = workbook.active.values
        headers = [value for value in next(iterator,())]
        require(headers and len(set(headers)) == len(headers) and "observed_at" in headers, "Excel 第一行需要唯一的列名")
        return [dict(zip(headers,line)) for line in iterator if any(value is not None for value in line)]
    finally:
        workbook.close()


def import_metrics(store,state,content_id,filename):
    path = store.input_file(state,filename)
    extension = path.suffix.lower()
    require(extension in {".csv",".xlsx",".json"}, "指标可导入 CSV、XLSX 或 JSON")
    kind = {".csv":"csv",".xlsx":"excel",".json":"user-file"}[extension]
    label = "metrics-" + file_hash(path)[:20]
    ref = state["imports"].get(label) or store.import_asset(state,path,label,kind)
    snapshot_file = store.assert_ref(state,ref)
    source = {"kind":kind,"status":"available","title":path.name,"path":ref["path"]}
    if extension == ".json":
        data = read_json(snapshot_file)
        require(isinstance(data,dict) and isinstance(data.get("observations"),list) and data["observations"], "JSON 须含 observations 数组")
        require(all(isinstance(row,dict) for row in data["observations"]), "JSON 指标行须是对象")
        entries = [{**row,"source":source} for row in data["observations"]]
    elif extension == ".xlsx":
        entries = table_payload(spreadsheet_rows(snapshot_file),source)
    else:
        with snapshot_file.open(encoding="utf-8-sig",newline="") as stream:
            reader = csv.DictReader(stream)
            require(reader.fieldnames and len(set(reader.fieldnames)) == len(reader.fieldnames), "CSV 第一行须是唯一列名")
            entries = table_payload(reader,source)
    return record_metrics(store,state,content_id,entries)


def summarize(store,state,start=None,stop=None,content_id=None):
    observed = []
    gaps = []
    for item in state["contents"].values():
        release = item["publication"]
        if not release or (content_id and item["content_id"] != content_id):
            continue
        published = timestamp(timezone(state),release["published_at"])[:10]
        if (start and published < start) or (stop and published > stop):
            continue
        by_window = {}
        for hours in windows(store,state):
            candidates = [snapshot for snapshot in item["metrics"] if snapshot["window_hours"] == hours]
            if candidates:
                by_window[str(hours)] = min(candidates,key=lambda row: abs(row["actual_hours_after_publication"]-hours))
            else:
                gaps.append({"content_id":item["content_id"],"window_hours":hours,"status":"missing"})
        observed.append({"content_id":item["content_id"],"publication":release,"comparable_snapshots":by_window,
                         "off_window_snapshots":[s for s in item["metrics"] if s["window_hours"] is None]})
    cohorts = {}
    for platform in sorted({row["publication"]["platform"] for row in observed}):
        platforms = [row for row in observed if row["publication"]["platform"] == platform]
        cohorts[platform] = {}
        for hours in windows(store,state):
            key = str(hours)
            samples = [row["comparable_snapshots"][key] for row in platforms if key in row["comparable_snapshots"]]
            stats = {}
            for metric in METRICS:
                values = [sample["metrics"][metric] for sample in samples if sample["metrics"][metric] is not None]
                stats[metric] = {"observed_count":len(values),"mean":round(sum(values)/len(values),4) if values else None}
            cohorts[platform][key] = {"recorded_count":len(samples),"work_count":len(platforms),"metrics":stats}
    return {"account_id":state["account_id"],"period_start":start,"period_end":stop,"works":observed,
            "cohorts":cohorts,"gaps":gaps,"work_count":len(observed),
            "data_status":"observed" if any(row["comparable_snapshots"] or row["off_window_snapshots"] for row in observed) else "missing"}


def date_range(start,stop):
    if start:
        start = date.fromisoformat(start).isoformat()
    if stop:
        stop = date.fromisoformat(stop).isoformat()
    require(not start or not stop or start <= stop, "复盘开始日期不得晚于截止日期")
    return start,stop


def record_interaction(store,state,task_id,result,evidence):
    task = get_task(state,task_id)
    require(task["workflow"]=="comment-operations" and task["status"]=="completed",
            "仅完成的评论区运营流程可以登记人工互动结果")
    require(evidence in state["imports"],"互动结果需要已导入的真实记录或截图")
    ref = state["imports"][evidence]
    store.assert_ref(state,ref)
    item=work(state,task["content_id"])
    record={"task_id":task_id,"summary":nonempty(result,"真实互动结果"),"evidence":ref,"at":store.now(state)}
    item["interactions"].append(record)
    store.emit_event(state,task,"登记人工互动结果",item["status"],item["status"],artifacts=[ref])
    return record


def close_content(store,state,content_id,action,review_task=None):
    item = work(state,content_id)
    if action == "finish":
        task = get_task(state,review_task)
        require(task["workflow"]=="weekly-review" and task["status"]=="completed","需要已经确认策略的复盘任务")
        require(item["status"] in {"published","analyzing"}, "只有已经发布的作品可以完成")
        start,stop = task["options"]["period_start"],task["options"]["period_end"]
        coverage = task.get("analytical_snapshot",{})
        require(content_id in {row["content_id"] for row in coverage.get("works",[])}, "已确认的复盘范围不含该作品")
        previous = item["status"]
        item["status"] = "completed"
        store.emit_event(state,task,f"完成 {start} 至 {stop} 的复盘",previous,"completed",
                         artifacts=result_refs(task),approval=task["results"]["strategy-review"]["approval"])["content_id"] = content_id
    else:
        require(item["status"] == "completed","须先完成复盘再归档")
        item["status"] = "archived"
        store.emit_event(state,None,"归档内容及其文件","completed","archived")["content_id"] = content_id
    return item
