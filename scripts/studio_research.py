"""Public work and creator discovery records for the Codex search tools."""

import ipaddress
import re
from datetime import date
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

import studio_engine as engine
from studio_store import atomic_json, bytes_hash, identifier, immutable, json_text, nonempty, read_json, require, safe_child, timestamp, token


PLATFORMS = ("web", "douyin", "xiaohongshu")
METHODS = ("web-index", "public-page", "mcp", "authorized-api", "user-provided")
CHECK_STATES = ("available", "empty", "blocked", "unavailable")
READ_LEVELS = ("unavailable", "snippet", "metadata", "chapters", "transcript", "text")
COUNTERS = ("views", "reads", "likes", "favorites", "comments", "shares", "followers")
TRACKING_KEYS = {"fbclid", "gclid", "from", "spm", "share_source", "share_token"}
PRIVATE_KEYS = {"token", "access_token", "auth", "session", "sessionid", "xsec_token", "signature"}
PLATFORM_NAMES = {"web": "网页", "douyin": "抖音", "xiaohongshu": "小红书"}
METHOD_NAMES = {"web-index": "公开索引", "public-page": "页面读取", "mcp": "已配置 MCP",
                "authorized-api": "授权接口", "user-provided": "用户提供"}
CHECK_NAMES = {"available": "可用", "empty": "未找到匹配结果", "blocked": "访问受限", "unavailable": "当前不可用"}
LEVEL_NAMES = {"unavailable": "未读到", "snippet": "搜索摘要", "metadata": "公开元数据",
               "chapters": "视频章节", "transcript": "视频转写", "text": "正文"}


def platform_for(host):
    if host in {"douyin.com", "iesdouyin.com"} or host.endswith((".douyin.com", ".iesdouyin.com")):
        return "douyin"
    if host in {"xiaohongshu.com", "xhslink.com", "xhslink.cn"} or host.endswith(
        (".xiaohongshu.com", ".xhslink.com", ".xhslink.cn")
    ):
        return "xiaohongshu"
    return "web"


def identify_url(value):
    value = nonempty(value, "来源链接")
    require(len(value) <= 4096 and not re.search(r"[\s<>\\]", value), "来源链接格式错误")
    parsed = urlsplit(value)
    host = parsed.hostname or ""
    require(parsed.scheme in {"http", "https"} and "." in host and not parsed.username
            and parsed.password is None and parsed.port in {None, 80, 443}, "需要公开 HTTP 或 HTTPS 链接")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    require(not host.endswith((".local", ".internal", ".localhost")) and (ip is None or ip.is_global),
            "需要公开站点的链接")
    platform = platform_for(host)
    path = parsed.path
    if platform == "douyin":
        work = re.fullmatch(r"/(?:share/)?(video|note)/(\d+)/?", path)
        if work:
            return f"https://www.douyin.com/{work[1]}/{work[2]}", platform, "work"
        creator = re.fullmatch(r"/(?:share/)?user/([a-zA-Z0-9_-]+)/?", path)
        if creator and creator[1] != "self":
            return f"https://www.douyin.com/user/{creator[1]}", platform, "creator"
        if host == "v.douyin.com":
            return urlunsplit(("https", host, path, "", "")), platform, "share-link"
    if platform == "xiaohongshu":
        work = re.fullmatch(r"/(?:explore|discovery/item)/([a-fA-F0-9]{24})/?", path)
        if work:
            return f"https://www.xiaohongshu.com/explore/{work[1].lower()}", platform, "work"
        creator = re.fullmatch(r"/user/profile/([a-fA-F0-9]{24})/?", path)
        if creator:
            return f"https://www.xiaohongshu.com/user/profile/{creator[1].lower()}", platform, "creator"
        if any(host == domain or host.endswith("." + domain) for domain in ("xhslink.com", "xhslink.cn")):
            return urlunsplit(("https", host, path, "", "")), platform, "share-link"
    query = urlencode([(key, data) for key, data in parse_qsl(parsed.query, keep_blank_values=True)
                       if not key.lower().startswith("utm_") and key.lower() not in TRACKING_KEYS | PRIVATE_KEYS])
    return urlunsplit((parsed.scheme, host, path or "/", query, "")), platform, "page"


def query_requests(query, creator, platforms, mode):
    term = " ".join(part for part in (query, creator) if part)
    encoded = quote(term, safe="")
    site_paths = {
        "douyin": {
            "works": ["douyin.com/video", "douyin.com/note"],
            "creators": ["douyin.com/user"],
        },
        "xiaohongshu": {
            "works": ["xiaohongshu.com/explore", "xiaohongshu.com/discovery/item"],
            "creators": ["xiaohongshu.com/user/profile"],
        },
    }
    requests = []
    for platform in platforms:
        if platform == "web":
            search_term = f"{term} 创作者 主页" if mode == "creators" else term
            requests.append({"platform": platform, "native_url": None, "web_queries": [search_term]})
            continue
        if platform == "douyin":
            search_type = {"works": "video", "creators": "user", "both": "general"}[mode]
            native = f"https://www.douyin.com/search/{encoded}?type={search_type}"
        else:
            native = f"https://www.xiaohongshu.com/search_result?keyword={encoded}"
        kinds = ("works", "creators") if mode == "both" else (mode,)
        paths = [path for kind in kinds for path in site_paths[platform][kind]]
        requests.append({"platform": platform, "native_url": native,
                         "web_queries": [f"site:{path} {term}" for path in paths]})
    return requests


def compact_text(value, label, limit):
    if value is None:
        return None
    require(isinstance(value, str), f"{label} 须为文字")
    value = " ".join(value.split())
    require(len(value) <= limit, f"{label} 须在 {limit} 字符内")
    return value or None


def counter_value(value):
    if value is None:
        return None
    if type(value) is int:
        require(value >= 0, "公开数据不能为负数")
        return value
    require(isinstance(value, str) and re.fullmatch(r"\d+(?:(?:\.\d+)?[万亿kKmM])?\+?", value),
            "公开数据可使用整数、页面原样缩写或 null")
    return int(value) if value.isdigit() else value


def observed_time(store, reported):
    if isinstance(reported, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", reported):
        return date.fromisoformat(reported).isoformat()
    return timestamp(store.config["timezone"], reported)


def checked_source(store, session, raw):
    require(isinstance(raw, dict), "来源检查须为对象")
    platform = raw.get("platform")
    method = raw.get("method")
    status = raw.get("status")
    require(platform in session["platforms"] and method in METHODS and status in CHECK_STATES,
            "来源检查的平台、读取方式或状态无效")
    detail = compact_text(raw.get("detail"), "情况说明", 500)
    provider = compact_text(raw.get("provider"), "检索工具", 64)
    require(detail or status == "available", "请说明缺口，例如搜索为空、验证码或公开访问受限")
    url = identify_url(raw["url"])[0] if raw.get("url") else None
    row = {"platform": platform, "method": method, "status": status, "detail": detail,
           "url": url, "observed_at": observed_time(store, raw.get("observed_at"))}
    if provider:
        row["provider"] = provider
    return row


def reading(store, session, raw):
    require(isinstance(raw, dict), "作品或博主须为对象")
    url, platform, kind = identify_url(raw.get("url"))
    require(platform in session["platforms"], f"链接来源不在本次搜索范围 {platform}")
    target = session.get("target_url")
    if target and url != target:
        original = raw.get("resolved_from")
        require(original and identify_url(original)[0] == target, "请记录实际从原分享链接跳转的来源")
    if platform == "web":
        kind = raw.get("kind", "page")
        require(kind in {"page", "work", "creator"}, "网页结果类型无效")
    elif not session.get("target_url"):
        require(kind in {"work", "creator"}, "平台搜索结果须指向原作品或原作者")
    if not session.get("target_url"):
        mode = session["mode"]
        require(mode == "both" or mode == "works" and kind in {"work", "page"}
                or mode == "creators" and kind == "creator", "结果类型与本次搜索范围不符")

    source = raw.get("method")
    level = raw.get("read_level")
    require(source in METHODS and level in READ_LEVELS, "请填写已使用的来源与真实读取级别")
    require(source != "web-index" or level in {"unavailable", "snippet", "metadata"},
            "公开搜索索引只能确认摘要、标题或页面元数据")
    title = compact_text(raw.get("title"), "公开标题", 1500)
    summary = compact_text(raw.get("summary"), "内容摘要", 1400)
    require(title or level == "unavailable", "已读取的结果需要公开标题或作者名")
    require(summary or level not in {"chapters", "transcript", "text"}, "已读内容需要摘要")
    author = compact_text(raw.get("author"), "作者名", 150)
    author_url = None
    if raw.get("author_url"):
        author_url, author_platform, author_kind = identify_url(raw["author_url"])
        require(author_platform == platform and (platform == "web" or author_kind == "creator"),
                "作者主页须属于作品的平台")

    published = raw.get("published_at")
    if published is not None:
        require(isinstance(published, str), "发布日期须为日期或带时区的 ISO 时间")
        published = (date.fromisoformat(published).isoformat() if re.fullmatch(r"\d{4}-\d{2}-\d{2}", published)
                     else timestamp(store.config["timezone"], published))
    metrics = raw.get("metrics", {})
    require(isinstance(metrics, dict) and set(metrics) <= set(COUNTERS), "有未知公开指标")
    metrics = {key: counter_value(metrics.get(key)) for key in COUNTERS}
    require(source != "web-index" or not any(value is not None for value in metrics.values()),
            "互动量应来自已打开的页面、授权数据或用户提供的证据")
    require(level != "unavailable" or not summary and not any(value is not None for value in metrics.values()),
            "无法读取的结果不能带有内容摘要或指标")
    stamp = observed_time(store, raw.get("observed_at"))
    result_id = "r-" + bytes_hash(url.encode())[:16]
    row = {
        "url": url, "platform": platform, "kind": kind, "title": title, "author": author,
        "author_url": author_url, "published_at": published, "summary": summary, "metrics": metrics,
        "method": source, "read_level": level, "observed_at": stamp,
    }
    provider = compact_text(raw.get("provider"), "检索工具", 64)
    if provider:
        row["provider"] = provider
    return result_id, row


class Research:
    def __init__(self, store, account_id=None):
        self.store = store
        self.account_id = account_id
        self.directory = (safe_child(store.account_dir(account_id), "research", "searches")
                          if account_id else safe_child(store.logs, "research"))

    def path(self, search_id):
        return safe_child(self.directory, identifier(search_id, "search_id") + ".json")

    def load(self, search_id):
        path = self.path(search_id)
        require(path.is_file(), f"找不到搜索记录 {search_id}")
        return read_json(path)

    def launch(self, query, platforms=None, mode="both", creator=None, limit=12, url=None):
        search_id = "research-" + token()
        creator = compact_text(creator, "博主关键词", 80)
        target_url = None
        if url:
            match = re.search(r"https?://[^\s<>，。；、]+", url)
            require(match, "请提供带有链接的分享文本")
            target_url, platform, kind = identify_url(match[0].rstrip(")]}，。；"))
            if platform != "web":
                require(kind in {"work", "creator", "share-link"}, "请提供作品、主页或分享短链")
            query = None
            platforms = [platform]
            plan = [{"platform": platform, "native_url": target_url, "web_queries": []}]
        else:
            query = nonempty(compact_text(query, "搜索词", 200), "搜索词")
            platforms = list(dict.fromkeys(platforms or PLATFORMS))
            require(set(platforms) <= set(PLATFORMS), "搜索平台不支持")
            plan = query_requests(query, creator, platforms, mode)
        session = {
            "schema_version": "1.0", "search_id": search_id, "query": query, "creator": creator,
            "mode": mode, "platforms": platforms, "target_url": target_url, "limit": limit,
            "created_at": observed_time(self.store, None), "requests": plan, "checks": [], "results": {},
        }
        require(1 <= limit <= 50 and mode in {"works", "creators", "both"}, "每轮候选上限为 1 至 50，搜索类型须有效")
        atomic_json(self.path(search_id), session)
        return self.view(session)

    def record(self, search_id, data):
        session = self.load(search_id)
        require(isinstance(data, dict), "搜索交接须为对象")
        checks = data.get("checks", [])
        rows = data.get("results", [])
        require(isinstance(checks, list) and isinstance(rows, list) and (checks or rows),
                "须提供来源检查或真实结果")
        require(len(checks) <= 30 and len(rows) <= 50, "本次保存条数过多")
        observations = [checked_source(self.store, session, row) for row in checks]
        findings = [reading(self.store, session, row) for row in rows]
        new_ids = {key for key, _ in findings if key not in session["results"]}
        require(len(session["results"]) + len(new_ids) <= session["limit"], "候选数超出本轮上限，可另开搜索")
        for obs in observations:
            if obs not in session["checks"]:
                session["checks"].append(obs)
        for key, evidence in findings:
            result = session["results"].setdefault(key, {"result_id": key, "number": len(session["results"]) + 1,
                                                         "observations": []})
            if evidence not in result["observations"]:
                result["observations"].append(evidence)
        atomic_json(self.path(search_id), session)
        return self.view(session)

    def result(self, item):
        options = item["observations"]
        best = max(reversed(options), key=lambda row: (READ_LEVELS.index(row["read_level"]), row["observed_at"]))
        metric_rows = [row for row in options if any(value is not None for value in row["metrics"].values())]
        latest_metrics = max(reversed(metric_rows), key=lambda row: row["observed_at"]) if metric_rows else None
        content = {key: value for key, value in best.items() if key != "metrics"}
        return {"result_id": item["result_id"], "number": item["number"], **content,
                "metric_observation": {key: latest_metrics[key] for key in ("metrics", "observed_at", "method")}
                if latest_metrics else None}

    def view(self, session):
        results = [self.result(row) for row in session["results"].values()]
        status = "awaiting-sources"
        if session["checks"] or results:
            status = "recorded"
        return {**session, "results": results, "status": status,
                "path": self.store.relative(self.path(session["search_id"]))}

    def sessions(self):
        if not self.directory.exists():
            return []
        sessions = [self.load(item.stem) for item in self.directory.glob("research-*.json")]
        return sorted(sessions, key=lambda row: (row["created_at"], row["search_id"]), reverse=True)

    def list(self):
        return [{k: s[k] for k in ("search_id", "query", "target_url", "created_at", "platforms", "status")}
                | {"result_count": len(s["results"])}
                for s in map(self.view, self.sessions())]

    def choose(self, session, keys, require_read=True):
        options = {key: item for item in session["results"].values() for key in (item["result_id"], str(item["number"]))}
        selected = {}
        for key in keys:
            require(key in options, f"此搜索记录没有编号 {key}")
            row = self.result(options[key])
            require(not require_read or row["read_level"] != "unavailable", f"来源 {key} 尚未取得可引用的信息")
            selected[row["result_id"]] = row
        require(selected, "请选择至少一个作品或博主")
        return list(selected.values())

    def bundle(self, session, picks):
        return {"schema_version": "1.0", "search_id": session["search_id"],
                "query": session["query"], "target_url": session["target_url"],
                "creator": session["creator"], "checks": session["checks"],
                "references": self.choose(session, picks)}

    def save(self, search_id, picks, note=None):
        note = compact_text(note, "对标笔记", 1000)
        session = self.load(search_id)
        bundle = self.bundle(session, picks)
        bundle["note"] = note
        digest = bytes_hash(json_text(bundle).encode())[:16]
        folder = (safe_child(self.store.account_dir(self.account_id), "research", "references")
                  if self.account_id else safe_child(self.store.data_root, "knowledge", "viral-content-cases", "references"))
        target = safe_child(folder, f"{search_id}-{digest}.md")
        structured = target.with_suffix(".json")
        require(structured.resolve() == structured, "对标数据路径不能含符号链接")
        lines = [f"# {bundle['query'] or '公开链接'}的对标参考", "", f"搜索记录 `{search_id}`", ""]
        if note:
            lines += [note, ""]
        for item in bundle["references"]:
            lines += [f"## {item['number']}. {item['title']}", "",
                      f"{PLATFORM_NAMES[item['platform']]} · {item['author'] or '作者待核实'}"
                      f" · {LEVEL_NAMES[item['read_level']]} · {METHOD_NAMES[item['method']]}",
                      f"观察于 {item['observed_at']}", ""]
            if item["summary"]:
                lines += [item["summary"], ""]
            observed = item["metric_observation"]
            if observed:
                fields = {"views": "播放", "reads": "阅读", "likes": "点赞", "favorites": "收藏",
                          "comments": "评论", "shares": "分享", "followers": "粉丝"}
                values = [f"{fields[key]} {value}" for key, value in observed["metrics"].items() if value is not None]
                lines += [" · ".join(values), f"数据观察于 {observed['observed_at']}", ""]
            lines += [f"[查看来源](<{item['url']}>)", ""]
        if bundle["checks"]:
            lines += ["## 来源检查", ""]
            for check in bundle["checks"]:
                label = f"{PLATFORM_NAMES[check['platform']]} {METHOD_NAMES[check['method']]} · {CHECK_NAMES[check['status']]}"
                detail = f"。{check['detail']}" if check["detail"] else ""
                lines.append(f"- {label}{detail}")
            lines.append("")
        immutable(target, ("\n".join(lines)).encode())
        immutable(structured, json_text(bundle).encode())
        return {"search_id": search_id, "report": self.store.relative(target), "evidence": self.store.relative(structured)}

    def topics(self, account_id, search_id, picks, brief=None, task_id=None):
        require(account_id, "请用 --account 指定要做选题的目标账号")
        require(self.account_id in {None, account_id}, "搜索记录不属于当前账号")
        session = self.load(search_id)
        bundle = self.bundle(session, picks)
        brief = compact_text(brief, "选题要求", 1000)
        state = self.store.account(account_id)
        encoded = json_text(bundle).encode()
        signature = bytes_hash(encoded)[:16]
        label = "reference-" + signature
        target_task = task_id or "task-search-" + bytes_hash((signature + (brief or "")).encode())[:16]
        identifier(target_task, "task_id")
        existing = state["tasks"].get(target_task)
        if existing:
            require(existing["workflow"] == "topic-selection" and existing["input_assets"] == [label]
                    and existing["options"].get("brief") == brief, "任务 ID 已用于其他选题")
            return existing
        source_file = safe_child(self.directory, "references", label + ".json")
        immutable(source_file, encoded)
        self.store.import_asset(state, source_file, label, "public-platform",
                                provenance={"type": "public-research", "search_id": search_id})
        options = {"keyword": session["query"] or "对标内容", "brief": brief,
                   "constraints": ["注明原始来源，借鉴受众问题、结构与切口，使用账号自身的观点、案例和素材创作。"]}
        task = engine.start(self.store, state, "topic-selection", target_task, None, None, options, [label])
        self.store.save(state)
        return task
