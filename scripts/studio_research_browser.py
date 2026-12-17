"""Route public browser reads into the existing research handoff."""

import json
import os
from pathlib import Path
import re
from shutil import which
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen
from unicodedata import normalize

from studio_research import PLATFORM_NAMES, counter_value, identify_url
from studio_store import ROOT, StudioError, json_text, require


def node_command(script):
    node = which("node")
    if not node and sys.platform == "darwin":
        node = next((path for path in ("/opt/homebrew/bin/node", "/usr/local/bin/node")
                     if os.access(path, os.X_OK)), None)
    return [node or "node", str(ROOT / "scripts" / script)]


def research_browser_profile():
    local = Path.home() / "Library/Application Support" if sys.platform == "darwin" else Path.home() / ".local/share"
    return local / "AI-Media-Studio" / "research-browser"


def login_for_research():
    profile = research_browser_profile()
    profile.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        execution = subprocess.run(
            node_command("studio_xiaohongshu_account.cjs"),
            input=json_text({"storage": str(profile)}), text=True, capture_output=True, timeout=310,
        )
        result = json.loads(execution.stdout.splitlines()[-1])
    except (OSError, subprocess.SubprocessError, IndexError, ValueError):
        return {"status": "unavailable", "detail": "小红书扫码窗口未能正常完成。"}
    # The public research result only needs the sign-in status.
    return {key: result[key] for key in ("status", "detail") if key in result}


def lookup(url):
    try:
        return identify_url(url)
    except (StudioError, ValueError, TypeError):
        return None


def douyin_topic(url):
    address = lookup(url)
    if address and re.fullmatch(r"https://www\.douyin\.com/shipin/\d+", address[0].rstrip("/")):
        return address[0].rstrip("/")
    return None


class NoSearchRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def official_douyin_search(session, days):
    """Use only a configured, application-authorized Douyin video search token."""
    token = os.environ.get("STUDIO_DOUYIN_SEARCH_TOKEN")
    device = os.environ.get("STUDIO_DOUYIN_SEARCH_DEVICE_ID", "")
    if not token or not session["query"] or session["platforms"] != ["douyin"]:
        return None
    url = "https://open.douyin.com/dy_open_api/v1/search/video/"
    check = {"url": url, "provider": "抖音开放平台", "platform": "douyin", "method": "authorized-api"}

    def outcome(status, detail, rows=()):
        return {"checks": [check | {"status": status, "detail": detail}], "results": list(rows)}

    if not (device.isascii() and device.isdigit() and 0 < len(device) <= 19 and 0 < int(device) < 2**63):
        return outcome("unavailable", "缺少已授权应用配置的有效设备标识。")
    query = urlencode({"keyword": session["query"], "device_id": device, "count": min(session["limit"], 20),
                       "cursor": 0, "sort_type": 1, "publish_time": 1 if days == 1 else 7 if days <= 7 else 180 if days <= 180 else 0})
    try:
        request = Request(url + "?" + query, headers={"access-token": token, "Content-Type": "application/json"})
        with build_opener(NoSearchRedirect).open(request, timeout=7) as response:
            payload = json.loads(response.read(1_000_000))
        code = payload.get("err_no", (payload.get("data") or {}).get("err_no"))
        if code != 0:
            return outcome("blocked" if code in {28001003, 28001008, 28001014, 28001018, 28001019, 28003017} else "unavailable",
                           "开放平台未返回可用结果。请检查应用视频搜索权限及授权有效期。")
        items = payload["data"]["data"]["video_list"] or []
    except HTTPError as error:
        return outcome("blocked" if error.code in {401, 403, 429} else "unavailable", f"开放平台返回 HTTP {error.code}。")
    except (URLError, TimeoutError, ValueError, TypeError, AttributeError, KeyError):
        return outcome("unavailable", "未取得可读的开放平台响应。")

    results = []
    for item in items[:session["limit"]]:
        if not isinstance(item, dict):
            continue
        address = lookup(item.get("link"))
        title, author = item.get("title"), item.get("nickname")
        if not address or address[1:] != ("douyin", "work") or not isinstance(title, str) or not title.strip():
            continue
        try:
            published = datetime.fromtimestamp(item["create_time"], timezone(timedelta(hours=8))).isoformat()
            statistics = item.get("statistics") or {}
            raw_likes = statistics.get("digg_count")
            likes = counter_value(raw_likes) if raw_likes is not None else None
        except (KeyError, OSError, OverflowError, AttributeError, ValueError, TypeError, StudioError):
            continue
        results.append({"url": address[0], "title": title[:1500], "author": author[:150] if isinstance(author, str) else None,
                        "published_at": published, "metrics": {"likes": likes}, "read_level": "metadata",
                        "method": "authorized-api", "provider": check["provider"]})
    return outcome("available" if results else "empty", f"开放平台返回 {len(results)} 条可读取作品。", results)


def search_jobs(session):
    mode = session["mode"]
    for request in session["requests"]:
        platform = request["platform"]
        if request["native_url"]:
            yield {"platform": platform, "mode": mode, "url": request["native_url"],
                   "operation": "native", "provider": f"{PLATFORM_NAMES[platform]}站内"}
        queries = request["web_queries"]
        if platform == "douyin" and mode == "works" and session["query"]:
            queries = [*queries, f'site:douyin.com/shipin {session["query"]}']
        for query in queries:
            for provider, endpoint in (("Bing", "https://www.bing.com/search?"), ("Google", "https://www.google.com/search?")):
                url = endpoint + urlencode({"q": query})
                yield {"platform": platform, "mode": mode, "url": url, "operation": "index", "provider": provider,
                       "query": query}


def page_jobs(research, session, picks):
    if not picks and session["target_url"]:
        url = session["target_url"]
        if identify_url(url)[2] == "creator":
            return [{"platform": session["platforms"][0], "url": url, "mode": "works", "operation": "profile"}]
        return [{"platform": session["platforms"][0], "url": url, "operation": "detail"}]
    require(picks, "请选择要打开的结果编号，或先用 research link 保存分享链接")
    results = research.choose(session, picks, require_read=False)
    return [{"platform": row["platform"], "url": row["url"], "operation": "detail"} for row in results]


def run_browser(jobs, limit, headed, storage=None, *, verify=False):
    try:
        execution = subprocess.run(
            node_command("studio_playwright.cjs"),
            input=json_text({"jobs": jobs, "limit": limit, "headed": headed, "verify": verify,
                             "storage": str(storage) if storage else None}),
            encoding="utf-8", capture_output=True, check=False,
            timeout=395 if verify else 65 if limit > 40 and any(job.get("operation") == "profile" for job in jobs) else 34,
        )
        if execution.returncode == 0:
            return json.loads(execution.stdout)["pages"]
        detail = "Playwright 运行失败。请检查 Node.js、Playwright 和 Chrome 能否在当前环境启动"
    except FileNotFoundError:
        detail = "当前环境未找到 Node.js"
    except subprocess.TimeoutExpired:
        detail = "Playwright 查询超时"
    except (KeyError, ValueError):
        detail = "Playwright 未返回可用的搜索响应"
    return [{**job, "rows": [], "status": "unavailable", "detail": detail} for job in jobs]


def publication_date(row, platform):
    if not row.get("date"):
        return None
    try:
        day = date(*map(int, row["date"])).isoformat()
    except (ValueError, TypeError):
        return None
    if platform in {"douyin", "xiaohongshu"} and row.get("time"):
        return f"{day}T{row['time']}:00+08:00"
    return day


def candidate(session, page, row):
    identified = lookup(row.get("url"))
    if not identified:
        return None
    url, platform, kind = identified
    if platform != page["platform"] or not row.get("title"):
        return None
    operation = page["operation"]
    if operation == "topic" and session["query"]:
        words = re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", normalize("NFKC", session["query"]).casefold())
        title = re.sub(r"\s+", "", normalize("NFKC", row["title"]).casefold())
        if not all(word in title for word in words):
            return None
    if operation == "detail":
        start = lookup(page["url"])
        if not start or (url != start[0] and (not session["target_url"] or start[2] != "share-link")):
            return None
        if kind == "share-link":
            return None
    else:
        mode = page["mode"]
        if platform == "web" and mode == "creators":
            return None
        if platform != "web" and kind not in {"work", "creator"}:
            return None
        if (mode == "works" and kind == "creator") or (mode == "creators" and kind != "creator"):
            return None
    method = "web-index" if operation == "index" else "public-page"
    author_url = lookup(row.get("author_url"))
    if author_url and (author_url[1] != platform or platform != "web" and author_url[2] != "creator"):
        author_url = None
    provider = f"{PLATFORM_NAMES[platform]}原帖 · Playwright" if row.get("original") else page.get("provider", "Playwright")
    result = {"url": url, "title": row["title"], "method": method, "provider": provider,
              "read_level": "snippet" if method == "web-index" else "metadata",
              "author": row.get("author"), "author_url": author_url[0] if author_url else None,
              "published_at": publication_date(row, platform), "summary": row.get("summary") or None,
              "metrics": row.get("metrics", {})}
    if operation == "detail" and url != start[0]:
        result["resolved_from"] = start[0]
    return result


def brave_index(jobs, limit):
    key = os.environ.get("STUDIO_BRAVE_SEARCH_API_KEY")
    if not key:
        return []
    plans = {job["query"]: job for job in jobs if job["operation"] == "index"}
    pages = []
    for query, original in plans.items():
        endpoint = "https://api.search.brave.com/res/v1/web/search?" + urlencode({
            "q": query, "count": min(limit, 20), "search_lang": "zh-hans", "text_decorations": "false",
        })
        page = {**original, "url": endpoint, "provider": "Brave Search", "rows": []}
        try:
            request = Request(endpoint, headers={"X-Subscription-Token": key, "Accept": "application/json"})
            with urlopen(request, timeout=8) as response:
                payload = json.load(response)
            page["rows"] = [{"url": row.get("url"), "title": str(row.get("title") or "")[:320],
                             "summary": str(row.get("description") or "")[:140]}
                            for row in payload.get("web", {}).get("results", [])]
            page["status"] = "available"
        except HTTPError as error:
            page.update(status="blocked" if error.code in {401, 403, 429} else "unavailable",
                        detail=f"已配置的搜索接口返回 HTTP {error.code}")
        except (URLError, TimeoutError, ValueError):
            page.update(status="unavailable", detail="已配置的搜索接口没有返回可用响应")
        pages.append(page)
    return pages


def browser_handoff(session, jobs, headed, storage=None, *, allow_brave=True, verify=False):
    checks, results = [], {}
    read_originals = set()
    if not jobs:
        return {"checks": checks, "results": []}
    if verify:
        pages = run_browser(jobs, session["limit"], True, storage, verify=True)
    elif storage:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=2) as pool:
            primary = pool.submit(run_browser, [job for job in jobs if job["operation"] != "index"],
                                  session["limit"], headed, storage)
            index_jobs = [job for job in jobs if job["operation"] == "index"]
            indexed = pool.submit(run_browser, index_jobs, session["limit"], headed) if index_jobs else None
            pages = primary.result() + (indexed.result() if indexed else [])
    else:
        pages = run_browser(jobs, session["limit"], headed)
    if allow_brave and not any(page["rows"] and any(candidate(session, page, row) for row in page["rows"]) for page in pages):
        pages.extend(brave_index(jobs, session["limit"]))
    visited_topics = {job["url"] for job in jobs if job["operation"] == "topic"}
    if not verify and session["query"] and "douyin" in session["platforms"]:
        discovered = {topic for page in pages if page["operation"] == "index" and page["platform"] == "douyin"
                      for row in page["rows"] if (topic := douyin_topic(row.get("url")))}
        known = sorted(discovered - visited_topics)[:max(0, 2 - len(visited_topics))]
        if known:
            topic_jobs = [{"platform": "douyin", "url": url, "mode": "works", "operation": "topic", "provider": "抖音公开专题"}
                          for url in known]
            pages.extend(run_browser(topic_jobs, session["limit"], False))
    originals = []
    for page in pages:
        if page.get("followup"):
            originals.append(page)
            continue
        rows = []
        opened_from_cards = 0
        for row in page["rows"]:
            if result := candidate(session, page, row):
                rows.append(result)
                if row.get("original"):
                    read_originals.add(result["url"])
                    opened_from_cards += 1
        status = page["status"]
        detail = page.get("detail")
        if status == "available" and not rows:
            status = "empty"
            detail = "已打开页面，其中没有符合本次平台和类型的可核验结果"
        elif rows:
            detail = f"浏览器返回 {len(rows)} 条符合平台和类型的可引用结果"
        checks.append({
            "platform": page["platform"], "provider": page.get("provider", "Playwright"),
            "method": "web-index" if page["operation"] == "index" else "public-page",
            "status": status, "detail": detail, "url": page["url"],
        })
        if opened_from_cards:
            checks.append({
                "platform": page["platform"], "provider": f"{PLATFORM_NAMES[page['platform']]}原帖 · Playwright",
                "method": "public-page", "status": "available", "detail": f"从搜索卡片打开并读取 {opened_from_cards} 条原帖。",
            })
        for row in rows:
            if row["url"] not in results or results[row["url"]]["read_level"] == "snippet":
                results[row["url"]] = row
    followups = []
    # The native list's first matches can be old or low engagement. Confirm a
    # limited set of original posts from this round before applying UI filters.
    for row in list(results.values())[:session["limit"]]:
        if row["url"] in read_originals:
            continue
        _, platform, kind = identify_url(row["url"])
        if verify and platform == "douyin":
            continue  # The human verification pass already checked originals in its own browser.
        if platform in {"douyin", "xiaohongshu"} and kind == "work" and (
                any(row["metrics"].get(metric) is None for metric in ("likes", "comments", "favorites"))
                or not row["author"] or not row["published_at"]):
            followups.append({"platform": platform, "url": row["url"], "operation": "detail",
                              "provider": f"{PLATFORM_NAMES[platform]}原帖 · Playwright"})
    if followups and any(job["operation"] != "detail" for job in jobs):
        originals.extend(run_browser(followups[:12], 1, headed and not verify, storage))
    for platform in dict.fromkeys(page["platform"] for page in originals):
        opened = [page for page in originals if page["platform"] == platform]
        read = sum(page["status"] == "available" for page in opened)
        restricted = sum(page["status"] == "blocked" for page in opened)
        checks.append({"platform": platform, "provider": opened[0]["provider"], "method": "public-page",
                       "status": "available" if read else "blocked" if restricted else "unavailable",
                       "detail": f"打开 {len(opened)} 条原帖，读取 {read} 条，{restricted} 条出现访问限制。"})
    for page in originals:
        for raw in page["rows"]:
            row = candidate(session, page, raw)
            if row:
                original = results.get(row["url"], {})
                results[row["url"]] = {**row, "summary": row["summary"] or original.get("summary")}
    return {"checks": checks, "results": list(results.values())[:session["limit"]]}
