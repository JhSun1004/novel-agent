"""Local revision ledger. Only an explicit human decision can promote a note."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import unicodedata
from contextlib import contextmanager
from pathlib import Path

LAYERS = {"fact": "正文事实", "reader": "读者", "character": "人物", "plan": "未定方案"}
KINDS = {"final": "正文", "draft": "草稿", "outline": "提纲"}
STATES = {"ready": "可用", "pending": "候选", "check": "待核", "superseded": "已换批",
          "corrected": "已裁定", "rejected": "已拒绝", "retired": "已归档"}
APP_ID = 0x4E564C31
SCHEMA = """
CREATE TABLE metadata(book TEXT NOT NULL);
CREATE TABLE chapters(id TEXT PRIMARY KEY, title TEXT, kind TEXT, pos INTEGER,
                      body TEXT, digest TEXT);
CREATE TABLE notes(seq INTEGER PRIMARY KEY, id TEXT UNIQUE, doc TEXT, layer TEXT,
                   who TEXT, text TEXT, quote TEXT, proof TEXT, needs TEXT,
                   status TEXT DEFAULT 'pending');
CREATE TABLE decisions(seq INTEGER PRIMARY KEY, target TEXT REFERENCES notes(id),
                       action TEXT, replacement TEXT, reason TEXT,
                       at TEXT DEFAULT CURRENT_TIMESTAMP);
"""


def require(ok, message):
    if not ok:
        raise ValueError(message)


def label(value, field="字段"):
    require(isinstance(value, str) and value.strip() and value.strip().replace("\u3000", " ").isprintable(),
            f"{field} 需要一行非空文字")
    return value.strip()


def ident(key):
    require(isinstance(key, str) and re.fullmatch(r"[\w][\w.-]{0,95}", key),
            "标识只能包含字母、汉字、数字、点、下划线或短横线，并以文字、数字或下划线开头")
    return key


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def read_object(path):
    value = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    require(isinstance(value, dict), "输入需要 JSON 对象")
    return value


def read_catalog(path):
    path = Path(path).resolve()
    raw = read_object(path)
    book = label(raw.get("book"), "book")
    entries = raw.get("chapters")
    require(isinstance(entries, list) and entries, "缺少章节，保留上一次版本")
    docs, files = {}, set()
    for pos, item in enumerate(entries, 1):
        require(isinstance(item, dict), "章节格式有误")
        key = ident(item.get("id"))
        require(key not in docs, f"章节标识重复 {key}")
        kind = item.get("kind")
        require(isinstance(kind, str) and kind in KINDS, f"{key} 需要标明 final、draft 或 outline")
        require(("body" in item) != ("file" in item), f"{key} 只能提供 body 或 file 之一")
        if "file" in item:
            name = Path(label(item["file"], "file"))
            target = (path.parent / name).resolve()
            require(not name.anchor and path.parent in target.parents and target.is_file()
                    and target.suffix.lower() in {".txt", ".md"} and target != path,
                    f"{key} 只能读取清单目录下的 txt 或 md 文件")
            require(target not in files, f"{key} 重复引用同一文件")
            files.add(target)
            body = target.read_text(encoding="utf-8-sig")
        else:
            body = item["body"]
        require(isinstance(body, str), f"{key} 缺少文本")
        body = body.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
        docs[key] = dict(id=key, pos=pos, kind=kind, title=label(item.get("title", key)),
                         body=body, digest=digest(body))
    return book, docs


def differences(before, after):
    shared = before.keys() & after.keys()
    old = [k for k in before if k in shared]
    new = [k for k in after if k in shared]
    return {
        "added": [k for k in after if k not in before],
        "missing": [k for k in before if k not in after],
        "edited": [k for k in new if before[k]["digest"] != after[k]["digest"]],
        "renamed": [k for k in new if before[k]["title"] != after[k]["title"]],
        "retyped": [k for k in new if before[k]["kind"] != after[k]["kind"]],
        "moved": [b for a, b in zip(old, new) if a != b],
        "blank": [k for k in after if not after[k]["body"].strip()],
    }


def locate(doc, quote):
    """Anchor to the whole line. '没有听到' must not validate a former '听到'."""
    if not doc:
        return None, None
    body = doc["body"]
    idx = body.find(quote)
    if idx == -1 or body.find(quote, idx + 1) != -1:
        return None, None
    start = body.rfind("\n", 0, idx) + 1
    stop = body.find("\n", idx)
    line = body[start:stop if stop >= 0 else len(body)]
    return body.count("\n", 0, idx) + 1, digest(line)


def claim_key(row):
    plain = re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", row["text"]).casefold())
    return row["layer"], row["who"], plain


def prefixes(docs):
    """A chapter may have been interpreted using any earlier nonempty final text."""
    result, previous = {}, ""
    for key, doc in docs.items():
        if doc["kind"] == "final" and doc["body"].strip():
            previous = digest(previous + ":" + key + ":" + doc["digest"])
            result[key] = previous
    return result


def evaluate(docs, notes):
    """Parents are inserted before children. Propagate holds in one pass, without recursion."""
    result, fingerprints = {}, prefixes(docs)
    corrected = {claim_key(n): k for k, n in notes.items() if n["status"] == "corrected"}
    for key, n in notes.items():
        doc = docs.get(n["doc"])
        line, proof = locate(doc, n["quote"])
        status = n["status"]
        reasons, via = [], []
        if status in {"accepted", "pending"}:
            if n.get("entity_hold"):
                reasons.append("前提中的人物或物件虽同名，但作者指定了不同实体")
                via.extend(n["entity_hold"])
            if (status == "pending" and "prefix" in n
                    and n["prefix"] != fingerprints.get(n["doc"])):
                reasons.append("建档时的正文或前文已改变，需重新运行 AI 智能建档" if n.get("smart")
                               else "建档时的正文或前文已改变，需重新运行 archive")
            if claim_key(n) in corrected:
                via.append(corrected[claim_key(n)])
                reasons.append("旧判断已有作者裁定")
            if doc is None:
                reasons.append("本次目录缺少来源")
            elif (n["layer"] == "plan") != (doc["kind"] != "final"):
                reasons.append("来源类型发生变化，需要重新举证")
            elif not line:
                reasons.append("引文已消失或不再唯一")
            elif proof != n["proof"]:
                reasons.append("引文所在行已改写")
            for parent in n["needs"]:
                prior = result[parent]
                if prior["state"] != "ready":
                    if parent not in via:
                        via.append(parent)
                elif doc and docs[prior["doc"]]["pos"] > doc["pos"]:
                    reasons.append(f"前提 {parent} 在阅读顺序中后移")
                elif doc and prior["doc"] == n["doc"] and line and prior["line"] > line:
                    reasons.append(f"前提 {parent} 现在出现在本行之后")
            if any(result[k]["state"] != "ready" for k in n["needs"]):
                reasons.append("前提待核或未采纳")
            status = "check" if status == "accepted" and reasons else (
                "ready" if status == "accepted" else "pending")
        result[key] = dict(n, state=status, line=line, reasons=reasons, via=via)
    return result


class Ledger:
    def __init__(self, path=":memory:", *, create=False):
        memory = str(path) == ":memory:"
        fresh = memory
        if not memory:
            path = Path(path)
            require(path.suffix.lower() in {".db", ".sqlite", ".sqlite3"}, "请指定独立的 .db 档案文件")
            if not path.exists():
                require(create, "档案尚未建立，请先执行 sync --apply")
                with path.open("xb"):
                    pass
                fresh = True
        self.db = sqlite3.connect(str(path), isolation_level=None)
        self.db.row_factory = sqlite3.Row
        try:
            self.db.execute("PRAGMA foreign_keys=ON")
            if fresh:
                self.db.executescript(f"BEGIN; PRAGMA application_id={APP_ID};\n" + SCHEMA + "COMMIT;")
            require(self.db.execute("PRAGMA application_id").fetchone()[0] == APP_ID,
                    "目标文件不属于本程序，已停止")
        except Exception:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.db.close()

    @contextmanager
    def transaction(self):
        nested = self.db.in_transaction
        self.db.execute("SAVEPOINT ledger_step" if nested else "BEGIN IMMEDIATE")
        try:
            yield
            if nested:
                self.db.execute("RELEASE ledger_step")
            else:
                self.db.commit()
        except BaseException:
            if nested:
                self.db.execute("ROLLBACK TO ledger_step")
                self.db.execute("RELEASE ledger_step")
            else:
                self.db.rollback()
            raise

    @property
    def book(self):
        row = self.db.execute("SELECT book FROM metadata").fetchone()
        return row[0] if row else None

    def docs(self):
        return {r["id"]: dict(r) for r in self.db.execute("SELECT * FROM chapters ORDER BY pos")}

    def notes(self):
        rows = {r["id"]: dict(r, needs=json.loads(r["needs"]))
                for r in self.db.execute("SELECT * FROM notes ORDER BY seq")}
        if self.has_archive():
            for r in self.db.execute("SELECT * FROM archive_tags"):
                rows[r["note"]].update(prefix=r["prefix"], people=json.loads(r["people"]))
        if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='smart_notes'").fetchone():
            for r in self.db.execute("SELECT * FROM smart_notes"):
                rows[r["note"]].update(prefix=r["prefix"], people=json.loads(r["people"]), smart=r["topic"])
        if any(r["needs"] for r in rows.values()):
            from .entities import journal, mark_conflicts
            bindings = {r["ref"]: r["value"]["to"] for r in journal(self.db) if "to" in r["value"]}
            if bindings:
                mark_conflicts(rows, bindings, self.docs())
        return rows

    def has_archive(self):
        return bool(self.db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='archive_tags'").fetchone())

    def rulings(self):
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM decisions WHERE action='correct' ORDER BY seq")]

    def report(self):
        docs = self.docs()
        return {"book": self.book, "chapters": len(docs),
                "notes": evaluate(docs, self.notes()), "rulings": self.rulings()}

    def review_items(self, at, *, plans=False):
        """Author-only suspect claims. Do not use as input to drafting."""
        docs = self.docs()
        require(at in docs, "断点不在当前目录中")
        rows = []
        for n in evaluate(docs, self.notes()).values():
            d = docs.get(n["doc"])
            if n["state"] != "check" or not d or d["pos"] > docs[at]["pos"]:
                continue
            if (n["layer"] == "plan" or d["kind"] != "final") and not plans:
                continue
            rows.append({"id": n["id"], "doc": n["doc"], "old_claim": n["text"],
                         "old_quote": n["quote"], "why": n["reasons"], "via": n["via"]})
        return rows

    def sync(self, catalog, *, apply=False, allow_missing=False):
        book, docs = read_catalog(catalog)
        return self.sync_documents(book, docs, apply=apply, allow_missing=allow_missing)

    def sync_documents(self, book, docs, *, apply=False, allow_missing=False):
        """Apply a normalized snapshot produced by a trusted reader."""
        with self.transaction():
            require(self.book in (None, book), "作品标识不符，请另选档案")
            old, notes = self.docs(), self.notes()
            diff = differences(old, docs)
            before, after = evaluate(old, notes), evaluate(docs, notes)
            impact = {k: {"from": before[k]["state"], "to": v["state"],
                          "doc": v["doc"], "via": v["via"], "reasons": v["reasons"]}
                      for k, v in after.items() if v["state"] != before[k]["state"]
                      or v["reasons"] != before[k]["reasons"] or v["via"] != before[k]["via"]}
            if apply:
                require(allow_missing or not diff["missing"],
                        "缺章 " + "、".join(diff["missing"]) + "。已保留旧版，核实后可加 --allow-missing")
                if not self.book:
                    self.db.execute("INSERT INTO metadata VALUES (?)", (book,))
                self.db.executemany("DELETE FROM chapters WHERE id=?", [(k,) for k in diff["missing"]])
                self.db.executemany(
                    "INSERT OR REPLACE INTO chapters VALUES (:id,:title,:kind,:pos,:body,:digest)",
                    [d for k, d in docs.items() if old.get(k) != d])
            return {"book": book, "applied": apply, "changes": diff, "impact": impact}

    def propose(self, bundle, expected=None):
        """Validate everything first. No partial import or model-controlled approval."""
        with self.transaction():
            require(isinstance(bundle, dict) and self.book and bundle.get("book") == self.book,
                    "候选与当前作品不匹配")
            items = bundle.get("notes")
            require(isinstance(items, list), "候选需要 notes 数组")
            docs, existing = self.docs(), self.notes()
            if expected is not None:
                require(self.version() == expected, "模型运行期间资料已变动，请重新生成")
            blocked = {claim_key(r) for r in existing.values()
                       if r["status"] in {"corrected", "rejected"}}
            return self._insert(items, docs, existing, blocked)

    def _insert(self, items, docs, existing, blocked):
        """An open transaction and its private snapshot are required by both import paths."""
        require(self.db.in_transaction, "候选写入需要事务")
        inserted = []
        for item in items:
            require(isinstance(item, dict) and set(item) <= {
                "id", "doc", "layer", "who", "text", "quote", "needs"}, "候选字段不合法")
            key, src = ident(item.get("id")), ident(item.get("doc"))
            layer = label(item.get("layer"), "layer")
            require(layer in LAYERS and src in docs, f"{key} 层次或来源有误")
            doc = docs[src]
            require((layer == "plan") == (doc["kind"] != "final"),
                    f"{key} 草稿和提纲只能作为 plan，正文需另行举证")
            who = label(item.get("who"), "who") if layer == "character" else ""
            require(who or not item.get("who"), "仅人物认知使用 who")
            text, quote = label(item.get("text"), "text"), label(item.get("quote"), "quote")
            line, proof = locate(doc, quote)
            require(line, f"{key} 需要在 {src} 中唯一出现的单行原文")
            needs = item.get("needs", [])
            require(isinstance(needs, list), "needs 需要数组")
            for dep in needs:
                require(ident(dep) in existing and dep != key, f"{key} 的前提 {dep} 尚未登记")
                require(layer == "plan" or existing[dep]["layer"] != "plan", "正式记录不能依赖提案")
            require(len(set(needs)) == len(needs), "前提标识重复")
            data = dict(id=key, doc=src, layer=layer, who=who, text=text, quote=quote,
                        proof=proof, needs=needs)
            require(claim_key(data) not in blocked, f"{key} 与已裁定或拒绝的旧判断重复")
            if key in existing:
                require(all(existing[key][k] == v for k, v in data.items()),
                        f"{key} 已有记录，复核后请用新标识")
                continue
            self.db.execute(
                "INSERT INTO notes (id,doc,layer,who,text,quote,proof,needs) "
                "VALUES (:id,:doc,:layer,:who,:text,:quote,:proof,:needs)",
                dict(data, needs=json.dumps(needs)))
            existing[key] = dict(data, status="pending")
            inserted.append(key)
        return inserted

    def decide(self, keys, action, *, text="", reason=""):
        require(action in ("accept", "reject", "correct", "retire"), "未知裁定")
        require(keys and len(set(keys)) == len(keys), "请提供不重复的记录编号")
        if action == "correct":
            require(len(keys) == 1, "每次纠正一条判断")
            text, reason = label(text, "裁定"), label(reason, "依据")
        elif action == "retire":
            text, reason = "", label(reason, "归档说明")
        else:
            text = reason = ""
        with self.transaction():
            notes, docs = self.notes(), self.docs()
            fingerprints = prefixes(docs)
            for key in keys:
                require(key in notes, f"没有记录 {key}")
                if action == "accept" and "prefix" in notes[key]:
                    require(notes[key]["prefix"] == fingerprints.get(notes[key]["doc"]),
                            f"{key} 建档后正文或前文有变化，请重新运行 archive")
                if action == "retire":
                    require(notes[key]["status"] == "accepted", "仅可归档已采纳的旧记录")
                elif action == "correct":
                    require(notes[key]["status"] == "accepted", "仅可纠正已采纳的判断")
                    require(claim_key(notes[key]) != claim_key(dict(notes[key], text=text)), "请给出不同的判断")
                else:
                    require(notes[key]["status"] == "pending", f"{key} 已处理")
                notes[key]["status"] = {"correct": "corrected", "retire": "retired", "accept": "accepted",
                                       "reject": "rejected"}[action]
            results = evaluate(docs, notes)
            for key in keys:
                if action == "accept":
                    require(results[key]["state"] == "ready", f"{key} 证据已变或前提尚未成立")
                self.db.execute("UPDATE notes SET status=? WHERE id=?", (notes[key]["status"], key))
                self.db.execute("INSERT INTO decisions(target,action,replacement,reason) VALUES(?,?,?,?)",
                                (key, action, text, reason))
            if action != "accept" and self.has_archive():
                # Other rows in this chapter and the following chapters may need new premises.
                pos = min(docs.get(notes[k]["doc"], {}).get("pos", 0) for k in keys)
                self.db.execute("DELETE FROM archive_jobs WHERE doc IN "
                                "(SELECT id FROM chapters WHERE pos>=?)", (pos,))
            return [k for k, n in results.items() if n["state"] == "check"]

    def version(self):
        # Used to reject an out-of-date model response before storing candidates.
        doc_state = [(r["id"], r["title"], r["kind"], r["digest"]) for r in self.db.execute(
            "SELECT id,title,kind,digest FROM chapters ORDER BY pos")]
        return digest(json.dumps([self.book, doc_state, self.notes(), self.rulings()], sort_keys=True))

    def brief(self, at, view="reader", *, plans=False):
        docs = self.docs()
        require(at in docs, "断点不在当前目录中")
        require(view in {"reader", "author"} or view.startswith("person:") or
                (view.startswith("character:") and view[10:].strip()),
                "视角需要 reader、author、character:姓名 或 person:编号:原称")
        require(view == "author" or not plans, "只有作者可查看提案")
        require(view == "author" or docs[at]["kind"] == "final", "读者与人物的断点只能选正文")
        if view.startswith(("person:", "character:")):
            from .entities import character_brief
            isolated = character_brief(self, at, view)
            if isolated is not None:
                return isolated
        notes = evaluate(docs, self.notes())
        limit = docs[at]["pos"]
        rows = []
        for n in notes.values():
            if n["state"] != "ready" or docs[n["doc"]]["pos"] > limit:
                continue
            if n["layer"] == "plan" and not plans:
                continue
            if view != "author" and not ((view == "reader" and n["layer"] == "reader")
                    or (view.startswith("character:") and n["layer"] == "character"
                        and n["who"] == view[10:])):
                continue
            # Do not include raw quotes, chapter titles or other audiences' IDs in restricted views.
            row = {"pos": docs[n["doc"]]["pos"], "text": n["text"]}
            if view == "author":
                row.update(id=n["id"], doc=n["doc"], layer=n["layer"], who=n["who"], line=n["line"])
            rows.append(row)
        rows.sort(key=lambda r: r["pos"])
        result = {"view": view, "through": limit, "records": rows}
        if view == "author":
            result["author_only"] = [
                {"target": r["target"], "ruling": r["replacement"], "reason": r["reason"]}
                for r in self.rulings() if notes[r["target"]]["doc"] in docs and
                docs[notes[r["target"]]["doc"]]["pos"] <= limit and
                (plans or (notes[r["target"]]["layer"] != "plan" and
                           docs[notes[r["target"]]["doc"]]["kind"] == "final"))]
        return result
