"""Read only the explicitly chosen WonderPen library using the vendor's local CLI."""
import base64
import binascii
import json
import os
from pathlib import Path, PureWindowsPath
import subprocess
import threading

from .ledger import digest, require
from .manuscripts import LIMIT

LIST_LIMIT = 1000


def failure(reply, specified=False):
    # The CLI's raw error can include paths, library keys and document text.
    error = ((reply.stderr or b"")[:4096] + (reply.stdout or b"")[:4096]).lower()
    if b"not currently open" in error:
        if specified:
            return "妙笔未识别指定的库。请将作品切到前台，再选择「妙笔当前文档库」，无需填写路径"
        return "妙笔没有识别到当前库。请在妙笔打开目标作品，点进其中一章，保持该库打开后重试"
    if b"limit" in error and (b"integer" in error or b"between" in error):
        return "妙笔拒绝了清单数量参数。请改用分章目录导入"
    if b"cli" in error and any(x in error for x in (b"disabled", b"not enabled", b"enable cli")):
        return "请在妙笔「设置 → 高级 → API」启用 CLI 服务，再点「重新检查」"
    if any(x in error for x in (b"econnrefused", b"not running", b"fetch failed", b"connection refused")):
        return "未连上妙笔。请保持妙笔运行并开启 API HTTP 服务，再点「重新检查」"
    if any(x in error for x in (b"unauthorized", b"permission", b"forbidden", b"not allowed")):
        return "妙笔未允许本次读取。请检查目标库和 API 权限，只读即可"
    return "妙笔未能执行读取命令。请核对前台文档库、HTTP 和 CLI 服务，或改用分章目录"


def library_title(key):
    """A local key can supply a display hint. Never use its path to open files."""
    if not key.startswith("local:") or len(key)>4096:
        return ""
    try:
        raw = base64.b64decode(key[6:]+"="*(-len(key[6:])%4), altchars=b"-_", validate=True)
        path = PureWindowsPath(raw.decode("utf-8"))
    except (ValueError, binascii.Error):
        return ""
    name = path.stem.strip()
    if path.suffix.lower()==".wplibrary" and name.isprintable() and 0 < len(name) <= 120:
        return name
    return ""


def installed():
    for key in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(key)
        if base:
            for rel in ("Programs/WonderPen/WonderPen.exe", "WonderPen/WonderPen.exe"):
                p = Path(base)/rel
                if p.is_file():
                    return p
    return None


def unwrap(data):
    for _ in range(5):
        if not isinstance(data, dict):
            break
        require(not data.get("error") and data.get("success") is not False and data.get("ok") is not False,
                "妙笔未授权读取。请检查 API、CLI 服务和已打开的文档库")
        if any(key in data for key in ("items","rows","docs","documents","title","id","_id")):
            break
        key = next((k for k in ("result","data","item","doc","document") if k in data), None)
        if key is None:
            break
        data = data[key]
    return data


def items(payload):
    obj = unwrap(payload)
    if isinstance(obj, list):
        rows = obj
    else:
        require(isinstance(obj,dict), "妙笔未返回文档列表")
        rows = next((obj[k] for k in ("items","docs","rows","documents","list") if k in obj), None)
        require(isinstance(rows,list), "无法识别妙笔文档列表，未导入")
    for layer in (payload, obj):
        if isinstance(layer, dict):
            total = layer.get("total")
            require(not any(layer.get(k) for k in ("hasMore","has_more","nextCursor","truncated"))
                    and (total is None or str(total) == str(len(rows))),
                    "妙笔返回的清单不完整。请改用分卷目录导入")
    require(rows, "妙笔文档库为空，请核对前台文档库")
    # item list has no offset. A full page alone is not proof of a complete list.
    complete = any(isinstance(layer, dict) and
                   (str(layer.get("total")) == str(len(rows)) or
                    layer.get("hasMore") is False or layer.get("has_more") is False)
                   for layer in (payload, obj))
    require(len(rows) < LIST_LIMIT or (len(rows) == LIST_LIMIT and complete),
            "妙笔清单达到 1000 篇上限，无法确认是否完整。请按卷导出到分章目录")
    require(all(isinstance(row,dict) for row in rows),"妙笔文档记录无法识别")
    return rows


def item_id(row):
    require(isinstance(row,dict),"妙笔文档格式无法识别")
    uid = next((row[k] for k in ("id","_id","itemId","docId","uuid") if k in row), None)
    require(type(uid) in (str,int) and 0 < len(str(uid)) <= 256 and str(uid).isprintable()
            and not str(uid).startswith("-"), "妙笔文档缺少有效编号，请改用目录导入")
    return str(uid)


def body(row, *, empty_hint=False):
    if not any(row.get(k) for k in ("truncated","isTruncated","is_truncated","hasMore")):
        text = next((row[k] for k in ("content","body","markdown","text") if isinstance(row.get(k),str)), None)
        # Some versions omit content entirely for an empty volume heading.
        # Only accept this when both the listing and detail report zero words.
        if (empty_hint and text is None and row.get("content") is None
                and row.get("word_count") == 0 and not row.get("is_locked")
                and not row.get("is_conflicted") and not row.get("char_all_count")):
            return ""
        return text


def revision(row):
    return row.get("updated_at_ms") or row.get("updated_at") or row.get("updatedAt") or row.get("revision")


def identity_of(payload, rows):
    keys = {str(r[k]) for r in (payload, unwrap(payload), *rows) if isinstance(r,dict)
            for k in ("libKey","libraryKey") if r.get(k)}
    require(len(keys) <= 1, "妙笔返回了多个文档库，请指定一个库")
    return next(iter(keys), "")


class Library:
    kind = "library"
    label = "妙笔 · 已打开的文档库"
    hint = "按创建时间排列，可能含设定和草稿。请核对顺序，只勾选正式章节。"

    def __init__(self, exe, library=""):
        exe = Path(exe)
        require(exe.is_absolute() and exe.name.lower() == "wonderpen.exe" and exe.is_file(),
                "请选择已安装的 WonderPen.exe")
        require(not library or (library.isprintable() and not library.startswith("-") and len(library)<=1024),
                "文档库标识无效")
        self.exe, self.library = exe, library
        self.namespace = "wonderpen:library:" + digest(library or "single-open")
        self._cache = {}
        self._lock = threading.Lock()
        self._pinned = None
        self.progress = None
        self.suggested_title = ""

    def probe(self):
        """Pin the selected library before offering to open or create an archive."""
        rows = self._listing()
        self.suggested_title = library_title(self._pinned)
        name = f"《{self.suggested_title}》" if self.suggested_title else "已连接的文档库"
        self.label = f"妙笔 · {name} · {len(rows)} 条目录记录"
        return self

    def _request(self, uid=None):
        args = (["list", "--type", "doc", "--sort-by", "created_at", "--order", "asc", "--limit", str(LIST_LIMIT)]
                if uid is None else ["get", "--id", uid])
        if self.library:
            args.extend(["--lib", self.library])
        try:
            reply = subprocess.run([str(self.exe), "--cli", "item", *args, "--json"], stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if reply.returncode:
                raise ValueError(failure(reply, bool(self.library)))
            require(len(reply.stdout) <= LIMIT*3, "妙笔返回内容过大，请按卷导出后关联目录")
            return json.loads(reply.stdout.decode("utf-8-sig"))
        except subprocess.TimeoutExpired:
            raise ValueError("等待妙笔响应超过 30 秒。请检查妙笔是否正在加载文档库，再重新检查") from None
        except (OSError, subprocess.SubprocessError):
            raise ValueError("无法启动妙笔命令。请重新选择已安装的 WonderPen.exe") from None
        except (UnicodeError, json.JSONDecodeError, RecursionError):
            raise ValueError("未能读取妙笔 JSON。请核对妙笔版本、只读权限及 CLI 服务") from None

    def _listing(self):
        payload = self._request()
        rows = items(payload)
        identity = identity_of(payload, rows) or self.library
        require(identity, "无法核实妙笔前台库的标识，请指定文档库或改用分章目录")
        if self.library.startswith(("local:", "cloud:")):
            require(identity == self.library, "妙笔返回的库标识与指定库不符，请重新关联")
        require(self._pinned in (None, identity), "妙笔已切换文档库，请重新关联")
        self._pinned = identity
        return rows

    def read(self):
        require(self._lock.acquire(blocking=False), "妙笔正在读取，请等待本次检查完成")
        try:
            rows = self._listing()
            fetched = False
            current, total = {}, 0
            for index, row in enumerate(rows):
                self.progress = (index, len(rows))
                if row.get("type") in ("board","folder","trash") or any(
                        row.get(k) for k in ("deleted","deleted_at","isDeleted","inTrash","isTrash","is_folder")):
                    continue
                uid = item_id(row)
                require(uid not in current, "妙笔返回了重复文档编号")
                stamp = revision(row)
                title, text = row.get("title") or row.get("name"), body(row)
                if text is None or not title:
                    cached = self._cache.get(uid)
                    if stamp and cached and cached[:2] == (stamp,title):
                        text = cached[2]
                    else:
                        reply = self._request(uid)
                        fetched = True
                        doc = unwrap(reply)
                        require(identity_of(reply, []) in ("", self._pinned), "妙笔已切换文档库，请重新关联")
                        require(item_id(doc) == uid, "妙笔返回的正文编号不一致，请重新检查")
                        require(not stamp or not revision(doc) or revision(doc) == stamp,
                                "妙笔文档在读取时已更新，请重新检查")
                        require(not title or not doc.get("title") or doc["title"] == title,
                                "妙笔文档标题发生变化，请重新检查")
                        text = body(doc, empty_hint=row.get("word_count") == 0)
                        title = doc.get("title") or doc.get("name") or title
                require(isinstance(text,str) and isinstance(title,str), "妙笔未返回完整的标题和正文")
                total += len(text.encode("utf-8"))
                require(total<=LIMIT, "正文超过 24 MiB，请改用分卷目录")
                current[uid] = (stamp,title,text)
            require(current, "未找到可用的文档")
            self.progress = (len(rows), len(rows))
            if fetched and not self.library:
                # Active-window item get may omit libKey. Recheck identity and order
                # without comparing volatile metadata such as viewed_at_ms.
                def signature(records):
                    return [(r.get("id"), r.get("_id"), r.get("itemId"), r.get("docId"), r.get("uuid"),
                             r.get("title"), r.get("name"), revision(r)) for r in records]
                require(signature(rows) == signature(self._listing()), "妙笔清单在读取时已改变，请重新检查")
            self._cache = current
            return [(digest(self._pinned + "\0" + uid), title.strip() or "未命名文档", text)
                    for uid, (_,title,text) in current.items()]
        finally:
            self.progress = None
            self._lock.release()
