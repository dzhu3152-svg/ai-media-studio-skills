"""Spreadsheet exports from the saved research observations."""

import csv
import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from io import StringIO
from zoneinfo import ZoneInfo

from studio_research import LEVEL_NAMES, METHOD_NAMES, PLATFORM_NAMES, READ_LEVELS
from studio_store import atomic_bytes, bytes_hash, immutable, require, safe_child


WORK_COUNTERS = {
    "likes": "视频点赞数",
    "comments": "评论数",
    "favorites": "收藏数",
    "shares": "分享数",
    "views": "播放量",
    "reads": "阅读量",
}
COLUMNS = (
    "作品标题", "正文", "话题标签", "作者名", "发布时间", "作者粉丝数",
    "视频点赞数", "评论数", "收藏数", "分享数", "点赞粉丝比", "新增粉丝数",
    "播放量", "阅读量", "作品ID", "平台", "内容类型", "作品链接", "作者主页",
    "内容摘要", "读取级别", "内容来源", "采集时间", "本轮搜索时间", "点赞采集时间", "点赞核验范围", "指标采集明细",
    "点赞粉丝比口径", "新增粉丝统计窗口", "数据状态", "待核公开字段", "缺项填0字段", "搜索关键词",
)
DOUYIN_COLUMNS = tuple(column for column in COLUMNS if column not in {"播放量", "阅读量"})
ZERO_DISPLAY_FIELDS = ("作者粉丝数", *WORK_COUNTERS.values(), "点赞粉丝比", "新增粉丝数")
WORK_IDENTITY_FIELDS = ("作品标题", "作者名", "发布时间", "作品链接")
PUBLIC_WORK_FIELDS = (
    "作品标题", "作者名", "发布时间", "作者粉丝数", "视频点赞数", "评论数", "收藏数", "分享数",
)
DEFAULT_RECENT_DAYS = 30
MIN_DOUYIN_LIKES = 100
DOUYIN_VIDEO_PREFIX = "https://www.douyin.com/video/"
KIND_NAMES = {"work": "作品", "creator": "博主", "page": "网页", "share-link": "分享链接"}
BEIJING_TIME = ZoneInfo("Asia/Shanghai")
TOPIC_PATTERN = re.compile(
    r"(?<![a-zA-Z])[CFcf][#＃](?=\w)|"
    r"[#＃](?:(?P<note>[^#＃\r\n]{1,80}?)\[话题\][#＃]?|(?P<tag>\w+(?:[-.]\w+)*))"
)
CAPTION_BREAK = re.compile(r"\r?\n|[。！？!?]+[”’」』）]*")


def post_parts(text, platform):
    """Keep source wording while separating social post text and hashtag labels."""
    if not text or platform not in {"douyin", "xiaohongshu"}:
        return text, None, []
    tags, parts = [], []
    end = 0
    for match in TOPIC_PATTERN.finditer(text):
        label = match["note"] or match["tag"]
        if label:
            parts.append(text[end:match.start()].strip())
            tags.append("#" + label.strip())
            end = match.end()
    parts.append(text[end:].strip())
    tags = list(dict.fromkeys(tags))
    parts = [part for part in parts if part.strip(" \t\r\n、，,")]
    if not parts:
        return text, None, tags

    title, *body = parts
    # Douyin's public heading is the caption. Keep its opening sentence as the
    # title and retain the rest verbatim, even when it follows the hashtags.
    if platform == "douyin" and (boundary := CAPTION_BREAK.search(title)) and title[boundary.end():].strip():
        body.insert(0, title[boundary.end():].strip())
        title = title[:boundary.end()].strip()
    return title, "\n".join(body) or None, tags


def csv_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def display_time(value):
    if not value:
        return None
    if len(value) == 10:
        return f"{value}（仅日期）"
    instant = datetime.fromisoformat(value).astimezone(BEIJING_TIME)
    timespec = "seconds" if instant.second else "minutes"
    local_time = instant.replace(tzinfo=None).isoformat(sep=" ", timespec=timespec)
    return f"{local_time}（北京时间）"


def csv_bytes(rows, columns=COLUMNS):
    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, columns)
    writer.writeheader()
    for row in rows:
        values = {key: row.get(key) for key in columns}
        if "话题标签" in values:
            values["话题标签"] = "、".join(values["话题标签"] or [])
        missing = [key for key in ZERO_DISPLAY_FIELDS if key in values and values[key] in (None, "")]
        for key in missing:
            values[key] = 0
        values["缺项填0字段"] = "、".join(missing)
        for key in ("发布时间", "采集时间", "本轮搜索时间", "点赞采集时间"):
            if key in values:
                values[key] = display_time(values[key])
        writer.writerow({key: csv_cell(value) for key, value in values.items()})
    return buffer.getvalue().encode("utf-8-sig")


def source_label(row):
    method = METHOD_NAMES[row["method"]]
    return f"{method}（{row['provider']}）" if row.get("provider") else method


def latest_counter(observations, field):
    actual = (row for row in observations if row["metrics"].get(field) is not None)
    return max(actual, key=lambda row: row["observed_at"], default=None)


def numeric_count(raw):
    if isinstance(raw, int) or isinstance(raw, str) and raw.isdecimal():
        return Decimal(raw), False
    units = {"万": 10_000, "亿": 100_000_000, "k": 1_000, "m": 1_000_000}
    unit = units.get(raw[-1].lower())
    return (Decimal(raw[:-1]) * unit, True) if unit else (None, False)


def comparable_likes(raw):
    if raw is None:
        return None
    return numeric_count(raw.rstrip("+") if isinstance(raw, str) else raw)[0]


def like_follower_ratio(likes, followers):
    if not likes or not followers or likes["observed_at"][:10] != followers["observed_at"][:10]:
        return None, None
    numerator, like_rounded = numeric_count(likes["metrics"]["likes"])
    denominator, followers_rounded = numeric_count(followers["metrics"]["followers"])
    if numerator is None or not denominator:
        return None, None
    scope = "同一观察日的作品点赞数÷作者粉丝数"
    if like_rounded or followers_rounded:
        scope += "，按页面缩写换算的约数"
    return format(numerator / denominator, ".4f"), scope


def private_growth(store, account_id):
    if not account_id:
        return {}
    state = store.account(account_id)
    snapshots = {}
    for item in state["contents"].values():
        release = item.get("publication")
        if not release or release["platform"] != "douyin":
            continue
        actual = (row for row in item["metrics"] if row["metrics"].get("new_followers") is not None)
        latest = max(actual, key=lambda row: row["observed_at"], default=None)
        if latest:
            snapshots[release["work_id"]] = latest
    return snapshots


def collect_observations(research, sessions=None):
    evidence = {}
    queries = {}
    if sessions is None:
        sessions = research.sessions()
    for session in sessions:
        for item in session["results"].values():
            url = item["observations"][0]["url"]
            evidence.setdefault(url, []).extend(item["observations"])
            if session["query"]:
                queries.setdefault(url, set()).add(session["query"])
    return evidence, queries


def spreadsheet_row(url, evidence, queries, growth, *, round_observations=(), round_at=None):
    observed = evidence[url]
    ordered = sorted(observed, key=lambda item: (READ_LEVELS.index(item["read_level"]), item["observed_at"]), reverse=True)
    best = ordered[0]
    if best["read_level"] == "unavailable":
        return None

    identity = {}
    for field in ("title", "author", "author_url", "published_at"):
        identity[field] = next((item[field] for item in ordered if item.get(field)), None)
    if best["kind"] == "creator":
        identity["author"] = identity["author"] or best["title"]
        identity["author_url"] = url
    title, body, tags = post_parts(identity["title"], best["platform"] if best["kind"] == "work" else "web")
    source_id = url.rsplit("/", 1)[-1] if best["kind"] == "work" and best["platform"] != "web" else None
    overrides = {"douyin": "dy", "xiaohongshu": "xhs"}
    row = {
        "作品标题": title, "正文": body, "话题标签": tags, "作者名": identity["author"], "发布时间": identity["published_at"],
        "作品ID": f"{overrides[best['platform']]}:{source_id}" if source_id else None,
        "平台": PLATFORM_NAMES[best["platform"]], "内容类型": KIND_NAMES.get(best["kind"]),
        "作品链接": url if best["kind"] != "creator" else None, "作者主页": identity["author_url"],
        "内容摘要": best["summary"], "读取级别": LEVEL_NAMES[best["read_level"]],
        "内容来源": source_label(best), "采集时间": best["observed_at"],
        "本轮搜索时间": round_at,
        "搜索关键词": "；".join(sorted(queries.get(url, ()))),
    }
    metrics_used = []
    creator_data = evidence.get(identity["author_url"], [])
    followers = latest_counter(observed + creator_data, "followers")
    if followers:
        row["作者粉丝数"] = followers["metrics"]["followers"]
        metrics_used.append(f"作者粉丝数 {followers['observed_at']} {source_label(followers)}")
    if best["kind"] != "creator":
        for field, label in WORK_COUNTERS.items():
            counter = latest_counter(observed, field)
            if counter:
                row[label] = counter["metrics"][field]
                metrics_used.append(f"{label} {counter['observed_at']} {source_label(counter)}")
                if field == "likes":
                    row["点赞采集时间"] = counter["observed_at"]
                    row["点赞核验范围"] = "本轮核验" if counter in round_observations else "历史核验"
    if best["kind"] == "work":
        row["点赞粉丝比"], row["点赞粉丝比口径"] = like_follower_ratio(latest_counter(observed, "likes"), followers)
    if best["platform"] == "douyin" and source_id in growth:
        snapshot = growth[source_id]
        row["新增粉丝数"] = snapshot["metrics"]["new_followers"]
        hours = snapshot["window_hours"]
        row["新增粉丝统计窗口"] = f"发布后 {hours} 小时" if hours is not None else "临时观察"
        metrics_used.append(f"新增粉丝数 {snapshot['observed_at']} {snapshot['source']['title']}")
    row["指标采集明细"] = " | ".join(metrics_used)
    if best["kind"] == "work" and best["platform"] == "douyin":
        missing = [field for field in PUBLIC_WORK_FIELDS if row.get(field) in (None, "")]
        row["待核公开字段"] = "、".join(missing)
        row["数据状态"] = "待核公开字段" if missing else "公开字段已核"
    return row


def audit_rows(rows):
    included, pending = [], []
    for row in rows:
        is_douyin_work = (row["平台"], row["内容类型"]) == ("抖音", "作品")
        if is_douyin_work:
            likes = comparable_likes(row.get("视频点赞数"))
            if likes is None or likes < MIN_DOUYIN_LIKES:
                continue
        if row.get("待核公开字段"):
            pending.append(row)
        if not is_douyin_work or all(row.get(field) for field in WORK_IDENTITY_FIELDS):
            included.append(row)
    return included, pending


def export_search(research, search_id, picks=(), account_id=None):
    session = research.load(search_id)
    selected = research.choose(session, picks, require_read=False) if picks else research.view(session)["results"]
    evidence, queries = collect_observations(research)
    round_evidence, _ = collect_observations(research, [session])
    growth = private_growth(research.store, account_id)
    rows = [row for item in selected if (row := spreadsheet_row(item["url"], evidence, queries, growth,
            round_observations=round_evidence.get(item["url"], ()), round_at=session["created_at"]))]
    included, pending = audit_rows(rows)
    columns = DOUYIN_COLUMNS if session["platforms"] == ["douyin"] else COLUMNS
    base = research.store.account_dir(account_id) / "research" if account_id else research.directory
    data = csv_bytes(included, columns)
    target = safe_child(base, "exports", f"{search_id}-{bytes_hash(data)[:12]}.csv")
    immutable(target, data)
    result = {"search_id": search_id, "csv": research.store.relative(target), "rows": len(included),
              "verified_rows": sum(not row.get("待核公开字段") for row in included), "pending_rows": len(pending)}
    if pending:
        pending_data = csv_bytes(pending, columns)
        pending_target = safe_child(base, "exports", f"{search_id}-{bytes_hash(pending_data)[:12]}-待核.csv")
        immutable(pending_target, pending_data)
        result["pending_csv"] = research.store.relative(pending_target)
    return result


def export_douyin_library(research, account_id=None):
    evidence, queries = collect_observations(research)
    growth = private_growth(research.store, account_id)
    rows = []
    for url, observed in evidence.items():
        source = observed[0]
        if (source["kind"], source["platform"]) == ("work", "douyin"):
            row = spreadsheet_row(url, evidence, queries, growth)
            if row:
                rows.append(row)
    rows.sort(key=lambda row: (row["发布时间"] or "", row["作品ID"]), reverse=True)
    included, pending = audit_rows(rows)
    store = research.store
    base = store.account_dir(account_id) / "research" if account_id else store.data_root / "knowledge" / "viral-content-cases"
    target = safe_child(base, "抖音内容库.csv")
    pending_target = safe_child(base, "抖音待核作品.csv")
    for path, items in ((target, included), (pending_target, pending)):
        data = csv_bytes(items, DOUYIN_COLUMNS)
        if not path.is_file() or path.read_bytes() != data:
            atomic_bytes(path, data)
    return {"csv": store.relative(target), "rows": len(included),
            "verified_rows": sum(not row.get("待核公开字段") for row in included),
            "pending_csv": store.relative(pending_target), "pending_rows": len(pending)}


def export_recent_douyin(research, search_id=None, *, days=DEFAULT_RECENT_DAYS, min_likes=MIN_DOUYIN_LIKES, limit=12):
    today = datetime.now(BEIJING_TIME).date()
    require(0 < days <= today.toordinal(), "近期筛选天数须为有效正整数")
    require(min_likes >= MIN_DOUYIN_LIKES, f"抖音入榜点赞下限至少为 {MIN_DOUYIN_LIKES}")
    require(limit > 0, "结果数量须为正整数")
    since = today - timedelta(days=days - 1)
    evidence, queries = collect_observations(research)
    if search_id:
        candidates = [item["url"] for item in research.view(research.load(search_id))["results"]]
    else:
        candidates = evidence
    ranked = []
    for url in candidates:
        if not url.startswith(DOUYIN_VIDEO_PREFIX):
            continue
        row = spreadsheet_row(url, evidence, queries, {})
        if not row or not all(row.get(field) for field in WORK_IDENTITY_FIELDS):
            continue
        published = date.fromisoformat(row["发布时间"][:10])
        record = latest_counter(evidence[url], "likes")
        if not since <= published <= today or record is None:
            continue
        score = comparable_likes(record["metrics"]["likes"])
        if score is not None and score >= min_likes:
            row["点赞采集时间"] = record["observed_at"]
            ranked.append((score, row))
    ranked.sort(key=lambda pair: (pair[0], pair[1]["发布时间"], pair[1]["作品ID"]), reverse=True)
    rows = [{"排名": index, **row} for index, (_, row) in enumerate(ranked[:limit], start=1)]
    data = csv_bytes(rows, ("排名", *DOUYIN_COLUMNS, "点赞采集时间"))
    scope = search_id or "douyin"
    target = safe_child(research.directory, "exports", f"{scope}-近期高赞-{bytes_hash(data)[:12]}.csv")
    immutable(target, data)
    return {"search_id": search_id, "csv": research.store.relative(target), "rows": len(rows),
            "days": days, "since": since.isoformat(), "through": today.isoformat(), "min_likes": min_likes}
