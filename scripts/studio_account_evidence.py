"""Read the same account-scoped evidence for workbench views and diagnosis."""
from studio_store import read_json, require, safe_child

MAX_DIAGNOSIS_WORKS = 12
DIAGNOSIS_SOURCE = "本轮诊断采用的账号作品数据"
DIAGNOSIS_SOURCES = {"creator-dashboard": "抖音创作者后台", "public-profile": "抖音公开主页", "account-export": "账号后台导出表"}


def catalog_path(store, state):
    return safe_child(store.account_dir(state["account_id"]), "analytics", "douyin-catalogue.json")


def read_catalog(store, state):
    path = catalog_path(store, state)
    return read_json(path) if path.is_file() else {"profile": None, "entries": {}, "imports": [], "sync": None}


def latest_visibility(samples):
    known = [sample for sample in samples if sample.get("visibility")]
    return max(reversed(known), key=lambda sample: sample["source"]["recorded_at"])["visibility"] if known else None


def catalogue_view(store, state, work=None):
    catalog = read_catalog(store, state)
    entries = dict(catalog["entries"])
    for item in state["contents"].values():
        release = item.get("publication") or {}
        if release.get("platform") != "douyin" or release["work_id"] in entries:
            continue
        samples = item.get("metrics", [])
        latest = max(samples, key=lambda row: row["observed_at"], default={})
        source = {"kind": "studio-publication", "title": "工作台登记的公开作品", "recorded_at": release["recorded_at"]}
        entries[release["work_id"]] = [{
            "key": release["work_id"], "work_id": release["work_id"], "title": release["title"], "url": release["url"],
            "published_at": release["published_at"], "author": (catalog.get("profile") or {}).get("author"),
            "observed_at": latest.get("observed_at"), "source": source, "visibility": "public",
            "period": f"发布后{latest['window_hours']}小时" if latest.get("window_hours") else None,
            "metrics": {key: value for key, value in latest.get("metrics", {}).items() if value is not None},
        }]
    if work:
        samples = entries.get(work, [])
        require(samples and latest_visibility(samples) not in {"private", "friends"}, "在当前账号中没有找到该公开作品。")
        return {"account": state["account_id"], "work": work,
                "snapshots": [row for row in reversed(samples) if row.get("visibility") not in {"private", "friends"}]}
    rows = []
    for samples in entries.values():
        visibility = latest_visibility(samples)
        if not samples or visibility in {"private", "friends"}:
            continue
        samples = [row for row in samples if row.get("visibility") not in {"private", "friends"}]
        def newest(group):
            return max(group, key=lambda row: (row["observed_at"] or "", row["source"]["recorded_at"]))
        chosen = newest(samples)
        measured = [row for row in samples if row["metrics"]]
        exports = [row for row in measured if row["source"]["kind"] in {"account-export", "creator-dashboard"}]
        latest_metrics = newest(exports or measured) if measured else chosen
        identity = {key: next((row.get(key) for row in reversed(samples) if row.get(key)), None)
                    for key in ("work_id", "title", "url", "published_at", "author")}
        rows.append(chosen | identity | {"visibility": visibility, "metrics": latest_metrics["metrics"],
                     "metricsSource": latest_metrics["source"], "metricsAt": latest_metrics["observed_at"],
                     "metricsPeriod": latest_metrics.get("period"),
                     "observationCount": len(samples)})
    rows.sort(key=lambda row: (row["published_at"] or "", row["work_id"] or row["key"]), reverse=True)
    return {"account": state["account_id"], "profile": catalog["profile"], "sync": catalog["sync"],
            "imports": list(reversed(catalog["imports"])), "rows": rows,
            "creatorOverview": catalog.get("creator_overview"), "creatorSync": catalog.get("creator_sync")}


def diagnosis_evidence(store, state, platform, *, limit=MAX_DIAGNOSIS_WORKS):
    rows = {}
    profile = {}
    excluded = set()
    platform_scope = False
    if platform == "douyin":
        catalogue = catalogue_view(store, state)
        public_profile = catalogue["profile"] or {}
        profile = {key: public_profile[key] for key in ("author", "handle", "url", "followers", "totalLikes", "publicCount", "videoCount", "bio") if key in public_profile}
        if profile and catalogue.get("creatorSync"):
            profile["last_sync_at"] = catalogue["creatorSync"].get("at")
        platform_scope = bool(profile or catalogue.get("creatorSync") or catalogue.get("sync"))
        catalog = read_catalog(store, state)
        excluded = {key for key, samples in catalog["entries"].items() if latest_visibility(samples) in {"private", "friends"}}
        for row in catalogue["rows"]:
            if row["key"] in excluded:
                continue
            source = row["metricsSource"] if row["metrics"] else row["source"]
            rows[row["key"]] = {"work_id": row["work_id"], "title": row["title"], "url": row["url"], "published_at": row["published_at"],
                                "source": DIAGNOSIS_SOURCES.get(source["kind"], source.get("title")), "source_kind": source["kind"],
                                "observed_at": row["metricsAt"] or source.get("recorded_at"),
                                "metric_period": row["metricsPeriod"], "metrics": row["metrics"]}
    for item in state["contents"].values():
        release = item.get("publication")
        if not release or item["platform"] != platform or release["work_id"] in excluded:
            continue
        key = release["work_id"]
        if platform_scope and key not in rows:
            continue
        samples = item.get("metrics", [])
        observed = max(samples, key=lambda row: row["observed_at"], default={})
        window = observed.get("window_hours")
        stored = rows.get(key)
        if stored:
            if not stored["title"]:
                stored["title"] = release["title"]
            if stored["metrics"] or not observed:
                continue
        rows[key] = {"work_id": key, "title": release["title"], "url": release["url"], "published_at": release["published_at"],
                     "observed_at": observed.get("observed_at"), "metric_period": f"发布后 {window} 小时" if window else None,
                     "source": (observed.get("source") or release.get("source") or {}).get("title", "工作台已登记发布记录"),
                     "source_kind": (observed.get("source") or release.get("source") or {}).get("kind"),
                     "metrics": {key: value for key, value in observed.get("metrics", {}).items() if value is not None}}
    ordered = sorted(rows.values(), key=lambda row: row["published_at"] or "", reverse=True)
    works = [{**row, "label": f"样本{i:02d}", "title": row["title"][:500] if row["title"] else None}
             for i, row in enumerate(ordered[:limit], 1)]
    return {"account_id": state["account_id"], "platform": platform, "profile": profile,
            "available_works": len(ordered), "works": works}
