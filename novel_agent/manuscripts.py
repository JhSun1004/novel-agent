"""One-way manuscript intake. Only the native launcher can bind a source."""
from collections import Counter
import json
from pathlib import Path
import re
import stat

from .archive import archive
from . import longtext
from .ledger import digest, label, require

LIMIT = 24 * 1024 * 1024


def natural(value):
    return [(1, int(s)) if s.isdecimal() else (0, s.casefold()) for s in re.split(r"(\d+)", value)]


def linked(path):
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


class Folder:
    kind = "folder"
    hint = "每个文件一章，按文件名中的数字排序。只读取当前目录。"
    def __init__(self, path):
        folder = Path(path)
        require(folder.is_absolute() and not linked(folder) and folder.is_dir(), "请指定实际稿件目录，不能选链接")
        self.root = folder.resolve(strict=True)
        self.label = "目录 · " + self.root.name
        self.namespace = "folder:" + str(self.root)

    def paths(self):
        require(not linked(self.root) and self.root.resolve(strict=True) == self.root, "稿件目录位置已改变")
        files = []
        for p in self.root.iterdir():
            if p.name.startswith((".", "~")) or p.suffix.lower() not in (".md", ".txt") or linked(p):
                continue
            attr = p.stat(follow_symlinks=False)
            if (not stat.S_ISREG(attr.st_mode) or getattr(attr, "st_file_attributes", 0) &
                    (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_REPARSE_POINT)):
                continue
            files.append(p)
            require(len(files) <= 2000, "单个目录最多 2000 章，请按卷分开")
        return sorted(files, key=lambda p: (natural(p.name), p.name))

    def read(self):
        total = 0
        for p in self.paths():
            require(not linked(p) and p.resolve(strict=True).parent == self.root, "稿件位置已改变")
            with p.open("rb") as f:
                raw = f.read(LIMIT - total + 1)
            total += len(raw)
            require(total <= LIMIT, "目录稿件合计超过 24 MiB，请按卷分开")
            try:
                yield p.name, p.stem, raw.decode("utf-8-sig")
            except UnicodeError:
                raise ValueError("请将稿件另存为 UTF-8 后重试　" + p.name) from None


class Single:
    kind = "file"
    hint = "根据独立成行的章标题识别章节。"

    def __init__(self, path):
        p = Path(path)
        require(p.is_absolute() and p.is_file() and not linked(p) and p.suffix.lower() in (".txt", ".md"),
                "请选取一本 TXT 或 Markdown 稿件")
        self.root = p.resolve(strict=True)
        self.namespace = "file:" + str(self.root)
        self.label = "整本 · " + p.name

    def paths(self):
        p = self.root
        require(not linked(p) and p.resolve(strict=True) == p and p.is_file() and
                not getattr(p.stat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                "所选文件已移动或变成链接，请重新关联")
        return [p]

    def read(self):
        p = self.paths()[0]
        with p.open("rb") as stream:
            raw = stream.read(LIMIT + 1)
        require(len(raw) <= LIMIT, "稿件超过 24 MiB，请按卷拆分")
        try:
            text, encoding = longtext.decode(raw)
        except UnicodeError:
            raise ValueError("无法完整解码，请另存为 UTF-8 文字文件") from None
        require(text.strip() and "\0" not in text, "文件为空或含非文本数据")
        rows, hint = longtext.split(text, p.stem, p.suffix.lower() == ".md")
        self.hint = encoding + " · " + hint
        return rows


def local_source(path):
    return Folder(path) if Path(path).is_dir() else Single(path)


def status(source, probe=False):
    if source is None:
        return None
    watch = isinstance(source, (Folder, Single))
    result = dict(label=source.label, kind=getattr(source, "kind", "active"), watch=watch,
                  scope=digest(source.namespace), hint=getattr(source, "hint", "只读取选中的妙笔文档。"))
    if watch and probe:
        try:
            values = []
            for p in source.paths():
                attr = p.stat(follow_symlinks=False)
                values.append((p.name,attr.st_size,attr.st_mtime_ns,attr.st_ctime_ns,attr.st_ino))
            result["stamp"] = digest(json.dumps(values))
        except OSError:
            raise ValueError("稿件来源不可用，请检查文件位置或重新关联") from None
    return result


def links(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='source_links'").fetchone():
        return {}
    return {r["origin"]: dict(r) for r in db.execute("SELECT * FROM source_links ORDER BY origin")}


def snapshot(source):
    require(source is not None, "请在启动器中关联稿件目录或连接妙笔")
    try:
        initial = status(source, True)
        scope = initial["scope"]
        rows = []
        seen = set()
        for name, title, body in source.read():
            key = digest(scope + "\0" + name)
            require(key not in seen, "来源出现重复编号，请核对")
            seen.add(key)
            body = body.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
            rows.append(dict(key=key, title=label(title), body=body, size=len(body), hash=digest(body)))
        if initial["watch"]:
            require(status(source, True)["stamp"] == initial["stamp"], "稿件正在保存，请稍后重新检查")
        signature = digest(json.dumps([scope, [(r["key"], r["title"], r["hash"]) for r in rows]]))
        return scope, signature, rows, getattr(source, "complete", True)
    except OSError:
        raise ValueError("无法读取稿件来源，请核对目录、文件权限或本机连接") from None


def compare(ledger, files):
    scope, signature, rows, complete = files
    docs, bindings = ledger.docs(), links(ledger.db)
    titles = Counter(r["title"] for r in rows)
    hashes = Counter(r["hash"] for r in rows)
    bound = {link["doc"] for link in bindings.values()}
    by_title, by_hash = {}, {}
    for doc in docs.values():
        by_title.setdefault(doc["title"], []).append(doc)
        by_hash.setdefault(doc["digest"], []).append(doc)
    result = []
    present = set()
    for row in rows:
        key, title, body, checksum = (row[k] for k in ("key", "title", "body", "hash"))
        present.add(key)
        link = bindings.get(key)
        old = docs.get(link["doc"]) if link else None
        matches = by_title.get(title, [])
        same = by_hash.get(checksum, [])
        status, reason = "hold", ""
        if not body.strip() or "\0" in body:
            reason = "空白或非文本，保留原档"
        elif titles[title] > 1 or hashes[checksum] > 1:
            reason = "来源有重名或重复正文"
        elif link:
            if not old or old["kind"] != "final" or old["title"] != title or link["title"] != title:
                reason = "已改名或类型变化，请核对原章节"
            elif old["digest"] == checksum:
                status = "same" if checksum == link["hash"] else "link"
            elif old["digest"] != link["hash"]:
                reason = "本机档案也改过，请先核对两个版本"
            elif same:
                reason = "与其他章正文重复"
            else:
                status = "edit"
        elif len(matches) == len(same) == 1 and matches[0]["id"] == same[0]["id"] and (
                matches[0]["kind"] == "final" and matches[0]["id"] not in bound):
            status, old = "link", matches[0]
        elif same:
            reason = "正文已存在，可能改名或移动"
        elif matches:
            reason = "已有同名章节，未建立关联"
        else:
            status = "add"
        result.append(dict(key=key, title=title, status=status, reason=reason, size=len(body),
                           sample=body[:100] if status not in ("same","hold") else "",
                           doc=old["id"] if old else "", prior=len(old["body"]) if old else 0))
    for key, link in bindings.items():
        if complete and link["scope"] == scope and key not in present:
            result.append(dict(key=key, title=link["title"], status="hold", reason="来源缺失，保留原档", size=0))
    # Never mistake an inserted earlier chapter for an append-only update.
    last_link = max((i for i,r in enumerate(result) if r.get("doc")), default=-1)
    for i, r in enumerate(result):
        if r["status"] == "add" and i < last_link:
            r["reason"] = "排在已有章之前，勾选后将追加到末尾"
    eligible = [r for r in result if r["status"]=="add" and not r["reason"]]
    old_ids = [r["doc"] for r in result if r["status"]=="same"]
    finals = [k for k,d in docs.items() if d["kind"]=="final"]
    safe = (bool(old_ids) and old_ids == finals and len(old_ids)+len(eligible)==len(result)
            and not archive(ledger,preview=True)["queue"])
    return dict(signature=signature, rows=result, canAppend=safe)


def sync(ledger, action, files, chapter):
    require(ledger.book, "请先创建作品")
    require(action.get("signature") == files[1], "稿件来源已变化，请重新检查")
    selected = action.get("keys")
    require(isinstance(selected, list) and 0 < len(selected) <= 2000
            and all(isinstance(k, str) for k in selected) and len(set(selected)) == len(selected), "请勾选待同步章节")
    picked = set(selected)
    check = compare(ledger, files)
    entries = [row for row in check["rows"] if row["key"] in picked]
    if action.get("automatic"):
        require(action["automatic"] is True and action.get("build") is True and check["canAppend"]
                and selected == [r["key"] for r in check["rows"] if r["status"]=="add"],
                "自动收录仅允许完整、无冲突的末尾新增章，请手动核对")
    require(len(entries) == len(selected) and all(r["status"] in ("edit", "add", "link") for r in entries),
            "存在未核对的冲突，请重新选择")
    docs, db = ledger.docs(), ledger.db
    db.execute("""CREATE TABLE IF NOT EXISTS source_links (
        origin TEXT PRIMARY KEY, scope TEXT, doc TEXT UNIQUE, title TEXT, hash TEXT)""")
    incoming = {r["key"]: r for r in files[2]}
    for item in entries:
        row = incoming[item["key"]]
        doc = item["doc"] or "source-" + item["key"][:32]
        require(item["doc"] or doc not in docs, "章节编号已占用")
        pos = docs[doc]["pos"] if item["doc"] else len(docs) + 1
        if item["status"] == "edit":
            old = docs[doc]["body"]
            different = next((i for i,(a,b) in enumerate(zip(old,row["body"])) if a != b),
                             min(len(old),len(row["body"])))
            start = max(0, different - 45)
            item.update(line=old.count("\n",0,different)+1, before=old[start:different+100],
                        after=row["body"][start:different+100])
        elif item["status"] == "add":
            item["after"] = row["body"][:100]
        docs[doc] = chapter(doc, row["title"], pos, row["body"])
        db.execute("""INSERT INTO source_links VALUES (?,?,?,?,?)
                    ON CONFLICT(origin) DO UPDATE SET hash=excluded.hash""",
                   (item["key"], files[0], doc, row["title"], row["hash"]))
    ledger.sync_documents(ledger.book, docs, apply=True)
    return dict(count=len(entries), entries=entries, warnings=[], queue=archive(ledger, preview=True)["queue"])
