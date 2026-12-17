"""Storage and account boundaries for the local studio."""
from contextlib import contextmanager
from datetime import datetime
import fcntl
from hashlib import file_digest, sha256
import json
from pathlib import Path
import os
import re
from tempfile import NamedTemporaryFile, TemporaryDirectory
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT = Path(__file__).resolve().parents[1]
ACCOUNT_DIRS = ("profile", "research", "topics", "production", "publishing", "analytics", "assets")
FORMATS = ("video", "graphic")
SPECIALTIES = ("general", "book", "quote", "fiction")


class StudioError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise StudioError(message)


def identifier(value, label):
    require(isinstance(value, str) and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", value)
            and len(value) <= 64, f"{label} 必须为不超过 64 字符的小写字母、数字或连字符标识")
    return value


def nonempty(value, label):
    require(isinstance(value, str) and value.strip(), f"{label} 缺失或为空")
    return value.strip()


def token():
    return uuid4().hex[:16]


def zone(name):
    try:
        return ZoneInfo(name)
    except (ValueError, TypeError, ZoneInfoNotFoundError) as error:
        raise StudioError(f"无效的 IANA 时区 {name}") from error


def timestamp(name, value=None):
    tz = zone(name)
    if value is None:
        return datetime.now(tz).isoformat(timespec="seconds")
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError) as error:
        raise StudioError("时间须为带时区偏移的 ISO 8601 日期时间") from error
    require(parsed.tzinfo is not None, "时间须写明时区偏移")
    return parsed.astimezone(tz).isoformat(timespec="seconds")


def read_json(path):
    with path.open(encoding="utf-8-sig") as stream:
        return json.load(stream, parse_constant=lambda value: reject_constant(value))


def reject_constant(value):
    raise StudioError(f"非法 JSON 数值 {value}")


def json_text(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def json_input(value):
    path = Path(value[1:]).expanduser() if value.startswith("@") else None
    result = read_json(path) if path is not None else json.loads(value, parse_constant=reject_constant)
    require(isinstance(result, dict), "需要 JSON 对象或 @文件")
    return result


def bytes_hash(value):
    return sha256(value).hexdigest()


def file_hash(path):
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def safe_child(root, *parts):
    path = root.joinpath(*parts)
    require(path.is_relative_to(root) and path.resolve() == path,
            f"路径超出范围或包含符号链接 {path}")
    return path


def atomic_bytes(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, prefix=".write-", delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def atomic_json(path, value):
    atomic_bytes(path, json_text(value).encode())


def immutable(path, data):
    if path.exists():
        require(path.is_file() and path.read_bytes() == data, f"成果快照冲突 {path}")
        return
    atomic_bytes(path, data)


def copy_snapshot(source, target, checksum):
    if target.exists():
        require(target.is_file() and file_hash(target) == checksum, f"素材快照冲突 {target}")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, prefix=".asset-", delete=False) as stream:
        pending = Path(stream.name)
        try:
            digest = sha256()
            with source.open("rb") as incoming:
                for block in iter(lambda:incoming.read(1024*1024),b""):
                    digest.update(block)
                    stream.write(block)
            require(digest.hexdigest() == checksum, f"素材在导入过程中发生改变 {source.name}")
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(pending,target)
        finally:
            if pending.exists():
                pending.unlink()


class Store:
    def __init__(self, data_root=None):
        self.root = ROOT
        self.data_root = Path(data_root).expanduser().resolve() if data_root else ROOT
        self.accounts = safe_child(self.data_root, "accounts")
        self.logs = safe_child(self.data_root, "logs")
        self.config = read_json(ROOT / "config/studio.json")
        self.workflows = read_json(ROOT / "config/workflows.json")["workflows"]
        self.platforms = read_json(ROOT / "config/platforms.json")["platforms"]
        self.agents = {item["agent_id"]: item for item in read_json(ROOT / "config/agents-registry.json")["agents"]}

    @contextmanager
    def locked(self):
        self.logs.mkdir(parents=True, mode=0o700, exist_ok=True)
        with safe_child(self.logs, "state.lock").open("a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def account_dir(self, account_id):
        return safe_child(self.accounts, identifier(account_id, "account_id"))

    def relative(self, path):
        return str(path.relative_to(self.data_root))

    def pointer(self):
        path = safe_child(self.logs, "workspace-state.json")
        return read_json(path) if path.is_file() else {"active_account": None}

    def switch(self, account_id):
        state = self.account(account_id)
        atomic_json(safe_child(self.logs, "workspace-state.json"), {"active_account": state["account_id"]})
        return state["profile"]

    def account(self, account_id=None):
        account_id = account_id or self.pointer()["active_account"]
        require(account_id, "尚未选择账号。请创建账号或指定 --account")
        path = safe_child(self.account_dir(account_id), "state.json")
        require(path.is_file(), f"账号不存在 {account_id}")
        state = read_json(path)
        require(state["schema_version"] == "1.0" and state["account_id"] == account_id, f"账号状态版本或 ID 不匹配 {path}")
        return state

    def list_accounts(self):
        if not self.accounts.exists():
            return []
        return [self.account(p.name) for p in sorted(self.accounts.iterdir())
                if not p.is_symlink() and (p / "state.json").is_file()
                and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", p.name)]

    def create(self, account_id, name, platforms, profile, *, prepare=None):
        target = self.account_dir(account_id)
        require(not target.exists(), f"账号已存在或路径已被占用 {account_id}")
        require(set(profile) <= set(self.config["profile_fields"]), "账号资料含未知字段")
        profile = dict(profile)
        profile["name"] = nonempty(name, "账号名称")
        profile["platforms"] = list(dict.fromkeys(platforms))
        require(profile["platforms"] and set(profile["platforms"]) <= self.platforms.keys(), "平台不在 config/platforms.json 中")
        profile.setdefault("launch_platform", profile["platforms"][0])
        require(profile["launch_platform"] in profile["platforms"], "首发平台须属于本账号")
        profile.setdefault("timezone", self.config["timezone"])
        zone(profile["timezone"])
        state = read_json(ROOT / "accounts/_template/state.json")
        state.update(account_id=account_id, profile={"version":1, "details":profile, "artifacts":{}},
                     created_at=timestamp(profile["timezone"]))
        state["profile_history"].append(state["profile"])
        self.accounts.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=self.accounts, prefix=".account-") as directory:
            pending = Path(directory) / "account"
            pending.mkdir(mode=0o700)
            for name in ACCOUNT_DIRS:
                safe_child(pending, name).mkdir()
            state["updated_at"] = self.now(state)
            atomic_json(safe_child(pending, "state.json"), state)
            if prepare:
                prepare(pending, state)
            pending.rename(target)
        if self.pointer()["active_account"] is None:
            self.switch(account_id)
        return state

    def save(self, state):
        state["updated_at"] = self.now(state)
        atomic_json(safe_child(self.account_dir(state["account_id"]), "state.json"), state)

    @staticmethod
    def now(state):
        return timestamp(state["profile"]["details"]["timezone"])

    def private_path(self, state, raw):
        require(isinstance(raw, (str, Path)), "成果路径须为字符串")
        path = Path(raw).expanduser()
        path = path if path.is_absolute() else self.data_root / path
        owner = self.account_dir(state["account_id"])
        require(path.is_relative_to(owner) and path.resolve() == path,
                "成果及私有资料路径须位于当前账号且不能含符号链接")
        return path

    def assert_ref(self, state, ref):
        path = self.private_path(state, ref["path"])
        require(path.is_file() and file_hash(path) == ref["sha256"],
                f"成果不存在或内容已被改动 {ref['path']}")
        return path

    def input_file(self, state, raw):
        path = Path(raw).expanduser().resolve()
        for accounts in {self.accounts, ROOT / "accounts"}:
            if path.is_relative_to(accounts):
                require(path.is_relative_to(self.account_dir(state["account_id"])),
                        "其他账号的私有文件须通过 asset share 且写明授权范围")
        personal_config = Path.home() / ".codex"
        require(not path.is_relative_to(personal_config), "用户级 Codex 配置不能作为账号资料导入")
        require(path.is_file(), f"文件不存在 {path}")
        require(not any(p in {".env", "auth.json", "id_rsa", "id_ed25519"} or p.startswith(".env.")
                        for p in path.parts), "配置及密钥文件不能作为账号资料导入")
        return path

    def import_asset(self, state, path, label, kind, *, provenance=None):
        identifier(label, "资料标识")
        require(kind in self.config["source_defaults"], "未知来源类型")
        require(path.stat().st_size > 0, "资料文件为空")
        digest = file_hash(path)
        extension = path.suffix.lower()
        require(not extension or re.fullmatch(r"\.[a-z0-9]{1,10}", extension), "文件扩展名需为普通字母或数字")
        ref = {
            "name":label,"kind":kind,"sha256":digest,"original_name":path.name,
            "imported_at":self.now(state),"provenance":provenance or {"type":"user-supplied"},
        }
        dest = safe_child(self.account_dir(state["account_id"]), "assets", "imports", label,
                          digest + extension)
        ref["path"] = self.relative(dest)
        if label in state["imports"]:
            prior = state["imports"][label]
            require({k:v for k,v in prior.items() if k != "imported_at"} ==
                    {k:v for k,v in ref.items() if k != "imported_at"},
                    f"同名资料已存在，请使用新标识 {label}")
            self.assert_ref(state,prior)
            return prior
        copy_snapshot(path,dest,digest)
        state["imports"][label] = ref
        return ref

    def read_skill(self, agent_id):
        require(agent_id in self.agents, f"未知智能体 {agent_id}")
        agent = self.agents[agent_id]
        require(agent["enabled"], f"智能体未启用 {agent_id}")
        path = safe_child(ROOT, agent["skill_path"])
        require(path.is_file(), f"技能文件不可用 {path}")
        data = path.read_bytes()
        require(not agent.get("source_sha256") or bytes_hash(data) == agent["source_sha256"],
                f"原始技能校验失败 {agent_id}")
        return data.decode("utf-8-sig")

    def emit_event(self, state, task, reason, previous, current, *, agent=None, artifacts=None, approval=None):
        event = {
            "at":self.now(state),"task_id":task["task_id"] if task else None,
            "content_id":task.get("content_id") if task else None,
            "previous_state":previous,"current_state":current,
            "agent_id":agent or self.config["orchestrator"],"reason":reason,
            "output_artifacts":[a["path"] for a in artifacts or []],"user_confirmation":approval,
        }
        state["events"].append(event)
        if task is not None:
            task["updated_at"] = event["at"]
        return event
