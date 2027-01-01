"""Single-book loopback workbench. Files on the server are never selected by an HTTP client."""
import json
import secrets
import sqlite3
import tempfile
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import dossier, entities, learning, planning, voice, workflow
from .archive import archive
from .creator import Creator
from .editor import Editor
from .creator_example import seed_example
from .ledger import Ledger, digest, ident, label, read_catalog, require
from .signals import VERBS
from .writing import Writer
from .smart_archive import SmartArchive
from . import backups, usage, manuscripts

HERE = Path(__file__).resolve().parent
MAX_REQUEST = 24 * 1024 * 1024
ASSETS = {"/": ("index.html", "text/html"), "/studio.js": ("studio.js", "text/javascript"),
          "/studio.css": ("studio.css", "text/css"), "/art.js": ("art.js", "text/javascript"),
          "/writer.js": ("writer.js", "text/javascript"), "/writer.css": ("writer.css", "text/css"),
          "/creator.js": ("creator.js", "text/javascript"), "/creator.css": ("creator.css", "text/css"),
          "/planning.js": ("planning.js", "text/javascript"), "/planning.css": ("planning.css", "text/css"),
          "/voice.js": ("voice.js", "text/javascript"), "/voice.css": ("voice.css", "text/css"),
          "/editions.js": ("editions.js", "text/javascript"), "/editions.css": ("editions.css", "text/css"),
          "/learning.js": ("learning.js", "text/javascript"), "/learning.css": ("learning.css", "text/css"),
          "/editor.js": ("editor.js", "text/javascript"), "/editor.css": ("editor.css", "text/css"),
          "/desk.js": ("desk.js", "text/javascript"), "/desk.css": ("desk.css", "text/css"),
          "/paragraphs.js": ("paragraphs.js", "text/javascript"),
          "/workshop.js": ("workshop.js", "text/javascript"), "/workshop.css": ("workshop.css", "text/css"),
          "/intake.js": ("intake.js", "text/javascript"), "/intake.css": ("intake.css", "text/css"),
          "/smart.js": ("smart.js", "text/javascript"), "/smart.css": ("smart.css", "text/css"),
          "/tasks.js": ("tasks.js", "text/javascript"), "/tasks.css": ("tasks.css", "text/css"),
          "/models.js": ("models.js", "text/javascript"), "/models.css": ("models.css", "text/css")}


def chapter(key, title, pos, text, kind="final"):
    require(isinstance(text, str), "请提供章节正文")
    body = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    require(body.strip() and "\0" not in body, "空章或非文本文件未导入")
    return dict(id=key, title=label(title, "标题"), kind=kind, pos=pos, body=body, digest=digest(body))


def seed(path):
    """All sample decisions live only in a new temporary database."""
    book, docs = read_catalog(HERE.parent / "examples/atelier/catalog.json")
    lines = "林牧收到黄铜钥匙。\n林牧用黄铜钥匙打开暗格。\n林牧发现抽屉已经空了。\n记者周岚听说仓库昨夜断了电。"
    docs["drawer"] = chapter("drawer", "空抽屉", len(docs)+1, lines)
    with Ledger(path, create=True) as db:
        db.sync_documents(book, docs, apply=True)
        archive(db)
        entities.resolve(db, entities.sheet(db), apply=True, reason="演示档案")
        db.decide([k for k, n in db.notes().items()
                   if n["doc"] != "drawer" or "钥匙" in n["quote"]], "accept")
        docs["drawer"] = chapter("drawer", "空抽屉", len(docs), lines.replace("收到", "没有收到"))
        db.sync_documents(book, docs, apply=True)
        archive(db)
        db.propose(dict(book=book, notes=[dict(id="demo-reader", doc="arrival", layer="reader",
            text="木盒交到了修复师手中。", quote="把木盒交给修复师")]))
        db.decide(["demo-reader"], "accept")
        seed_example(db)
        planning.seed_example(db)


def revision(db):
    return digest(json.dumps([db.version(), entities.journal(db.db), planning.version(db.db),voice.version(db.db),
                              workflow.version(db.db), manuscripts.links(db.db), learning.version(db.db)],
                             ensure_ascii=False, sort_keys=True))


def snapshot(db, demo, at=None):
    docs = db.docs()
    require(at is None or at in docs, "章节断点无效")
    data = entities.index(db, at=at) if db.book else dict(
        mentions={}, events={}, cards={}, conflicts=[], issues=[], stale=[], detached=[])
    data.pop("evidence", None)
    notes = {}
    for key, n in db.report()["notes"].items():
        if at and (n["doc"] not in docs or docs[n["doc"]]["pos"] > docs[at]["pos"]):
            continue
        notes[key] = {k: n[k] for k in ("id","doc","layer","who","text","quote","needs","state","line","reasons","via")}
        if n.get("smart"):
            notes[key].update(smart=n["smart"], people=n["people"])
    return dict(version=revision(db), demo=demo, book=db.book, at=at, index=data, notes=notes,
                chapters=[dict(id=k,title=d["title"],kind=d["kind"],pos=d["pos"],size=len(d["body"]))
                          for k,d in docs.items()],
                queue=archive(db, preview=True)["queue"] if db.book else [],
                verbs=VERBS,voices=voice.directory(db.db,docs))


def source(db, key):
    n = db.report()["notes"].get(ident(key))
    require(n, "原记录已变化，请刷新")
    doc = db.docs().get(n["doc"])
    if not doc:
        return dict(lines=[], current=False, start=0)
    lines = doc["body"].split("\n")
    # A missing quote must never highlight an estimated line as evidence.
    center = (n["line"] or 1) - 1
    start = max(0, center - 3)
    return dict(lines=lines[start:center+4] if n["line"] else lines[:80],
                current=bool(n["line"]), start=start+1)


def ingest(db, action):
    """Only inline UTF-8 text from the author's browser. No path or deletion API."""
    docs = db.docs()
    book = db.book or label(action.get("book"), "作品名")
    files = action.get("chapters")
    require(isinstance(files, list) and 1 <= len(files) <= 2000, "请先选择章节")
    for row in files:
        require(isinstance(row, dict) and set(row) <= {"id", "title", "body", "kind"}, "章节字段无效")
        if row.get("id"):
            key = ident(row["id"])
            require(key in docs and len(files)==1, "仅可逐篇替换现有快照")
            old = docs[key]
            docs[key] = chapter(key, old["title"], old["pos"], row.get("body"), old["kind"])
        else:
            pos = len(docs)+1
            number = pos
            while f"part-{number}" in docs:
                number += 1
            kind = row.get("kind","final")
            require(kind in ("final","draft","outline"), "未知文稿类型")
            key = f"part-{number}"
            docs[key] = chapter(key, row.get("title"), pos, row.get("body"), kind)
    result = db.sync_documents(book, docs, apply=True)
    return dict(count=len(result["changes"]["added"])+len(result["changes"]["edited"]),
                warnings=[], queue=archive(db, preview=True)["queue"])


def resolve(db, action):
    bundle = entities.sheet(db)
    change = action.get("changes")
    require(isinstance(change, dict) and 1 <= len(change) <= 2000, "请先选中要处理的条目")
    section, field = ("bindings","to") if action["op"]=="bind" else ("events","vote")
    rows = [dict(row, **{field:change[row["ref"]]}) for row in bundle[section] if row["ref"] in change]
    require(len(rows) == len(change), "找不到对应条目，请刷新")
    bundle.update(bindings=[], events=[])
    bundle[section] = rows
    result = entities.resolve(db, bundle, apply=True, reason=action.get("reason") or "工作台审核")
    return dict(count=result["changes"], warnings=result["warnings"], changes=result["decisions"])


def run_change(db, action, apply, files=None):
    """Outer write lock covers the version comparison and every nested ledger operation."""
    require(isinstance(action, dict), "操作格式无效")
    op = action.get("op")
    if op in ("study-add","study-remove"):
        return learning.change(db,action)
    if op in ("desk-create","desk-save","desk-final"):
        return workflow.change(db,action,ingest)
    if op in ("voice-save","voice-archive"):
        return voice.change(db,action)
    if op in ("story-save","story-archive"):
        return planning.Board(db).change(action)
    if op == "archive":
        queue = archive(db, preview=True)["queue"]
        require(queue, "正文没有待建档的章节")
        if not apply:
            return dict(count=len(queue), queue=queue, warnings=[])
        result = archive(db)
        return dict(count=sum(len(r["added"]) for r in result["processed"]),
                    warnings=[w for r in result["processed"] for w in r["warnings"]])
    before = db.report()["notes"]
    prior = {r["id"]:r["state"] for r in planning.Board(db).rows()} if planning.version(db.db) else {}
    old_events = entities.index(db)["events"] if db.book else {}
    styles=voice.directory(db.db,db.docs()) if op in ("import","source-sync") and voice.version(db.db) else []
    if op in ("import","source-sync"):
        if op=="source-sync":
            require(files, "请先关联稿件来源")
            result=manuscripts.sync(db,action,files,chapter)
        else:
            result = ingest(db, action)
        if action.get("build") is True and result["queue"]:
            workflow.extract(db,result)
    elif op == "reader-note":
        fact = before.get(ident(action.get("id")))
        require(fact and fact["layer"] == "fact" and fact["state"] == "ready",
                "请先选择已采纳且依据有效的正文事实")
        text = label(action.get("text"), "读者已知内容")
        require(len(text) <= 1000, "请把读者信息控制在 1000 字以内")
        key = "reader-" + digest(json.dumps([fact["id"],text]))[:20]
        require(key not in before, "这条读者信息已有记录，请查看候选审核")
        db.propose(dict(book=db.book,notes=[dict(id=key, doc=fact["doc"], layer="reader",
                        text=text, quote=fact["quote"], needs=[fact["id"]])]))
        result = dict(count=1,warnings=["这是新候选，请在候选审核中采纳后再模拟读者。"])
    elif op in ("bind","vote"):
        result = resolve(db, action)
    elif op in ("accept","reject","correct","retire"):
        keys = action.get("ids")
        require(isinstance(keys, list) and 1 <= len(keys) <= 2000, "请选择要处理的判断")
        db.decide([ident(k) for k in keys], op, text=action.get("text",""), reason=action.get("reason",""))
        result = dict(count=len(keys), warnings=[])
    else:
        raise ValueError("未知操作")
    after = db.report()["notes"]
    result["impact"] = [dict(id=k, state=n["state"], text=n["text"], doc=n["doc"], reasons=n["reasons"])
                        for k,n in after.items() if k not in before or (n["state"],n["reasons"]) !=
                        (before[k]["state"],before[k]["reasons"])]
    events = entities.index(db)["events"]
    result["held"] = [v["note"] for k,v in old_events.items() if v["state"]=="ready"
                      and events.get(k,{}).get("state")!="ready"]
    if prior:
        result["tracking"] = ["剧情规划《"+r["title"]+"》"+("的依据需要复核" if r["state"]=="check" else "已到期，请核对兑现情况")
                              for r in planning.Board(db).rows()
                              if r["state"] in ("check","late") and prior.get(r["id"])!=r["state"]]
    if styles:
        valid={s["id"] for s in styles if s["state"]=="ready"}
        result.setdefault("tracking",[]).extend(
            "文风档案《"+s["title"]+"》样本变化，将暂停引用"
            for s in voice.directory(db.db,db.docs()) if s["id"] in valid and s["state"]=="check")
    return result


class Conflict(ValueError):
    pass


class Studio:
    def __init__(self, path, demo=False):
        self.path, self.demo = Path(path), demo
        self.token = secrets.token_urlsafe(32)
        self.previews = {}
        self.source = None
        self.start = None
        self.release = lambda: None
        self.writer = Writer(self.path, revision, Conflict)
        self.smart = SmartArchive(self.path,revision,Conflict)
        self.creator = Creator(self.path, revision, Conflict)
        self.editor = Editor(self.path, revision, Conflict)

    def request(self, payload):
        if isinstance(payload, dict) and payload.get("route") in ("write-send","agent-step","editor-save","smart-step"):
            with usage.capture() as events:
                try:
                    return self.dispatch(payload)
                finally:
                    usage.persist(self.path,events)
        return self.dispatch(payload)

    def dispatch(self, payload):
        require(isinstance(payload, dict), "需要 JSON 对象")
        route = payload.get("route")
        if route=="release-info":
            # Only read the desktop launcher's snapshot. No network or settings changes.
            return dict(release=self.release())
        if route=="smart-preview":
            return self.smart.preview(payload)
        if route=="smart-step":
            return self.smart.step(payload)
        if route in ("backup-info","backup-save"):
            require(not self.demo,"临时示例不创建持久备份")
            try:
                if route=="backup-save":
                    with Ledger(self.path) as db:
                        require(payload.get("version")==revision(db),"档案已变更，请刷新后重试")
                    backups.save(self.path)
                return backups.status(self.path)
            except (OSError,sqlite3.Error):
                raise ValueError("备份未完成，请检查档案目录权限、磁盘空间和数据库状态") from None
        if isinstance(route, str) and route.startswith("write-"):
            return self.writer.handle(payload)
        if isinstance(route, str) and route.startswith("agent-"):
            return self.creator.handle(payload)
        if isinstance(route, str) and route.startswith("editor-"):
            return self.editor.handle(payload)
        if route=="source-status":
            origin = None if self.demo else self.source
            return dict(origin=manuscripts.status(origin, True), progress=getattr(origin, "progress", None))
        files = None
        action = payload.get("action")
        if route=="source-scan" or (route in ("preview","apply") and isinstance(action,dict)
                                   and action.get("op")=="source-sync"):
            origin = self.source
            require(not self.demo, "示例不能关联外部稿件")
            if route != "source-scan" and action.get("automatic"):
                require(isinstance(origin, (manuscripts.Folder, manuscripts.Single)),
                        "仅支持自动收录本机文件和目录")
            files = manuscripts.snapshot(origin)
        with Ledger(self.path) as db, db.transaction():
            if route == "state":
                result = snapshot(db, self.demo, payload.get("at"))
                result.update(start=self.start,origin=manuscripts.status(self.source) if not self.demo else None)
                self.start = None
                return result
            if payload.get("version") != revision(db):
                raise Conflict("档案已被其他窗口更新。请刷新后重新核对。")
            if files and origin is not self.source:
                raise Conflict("稿件来源已切换，请重新检查")
            if route=="task-run":
                from . import tasks
                return tasks.run(db,payload.get("query"))
            if route=="source-scan":
                return dict(manuscripts.compare(db,files), label=origin.label, origin=manuscripts.status(origin))
            if route == "source":
                return source(db, payload.get("id"))
            if isinstance(route,str) and route.startswith("desk-"):
                return workflow.query(db,payload)
            if route == "study-board":
                return learning.review(db)
            if route == "voice-diff":
                from . import editions
                return editions.compare(db, payload)
            if route in ("voice-get","voice-source","voice-compare"):
                return voice.read(db,payload,self.demo)
            if route == "story-board":
                return planning.Board(db).board()
            if route == "story-history":
                return dict(rows=planning.records(db.db,ident(payload.get("id"))))
            if route == "story-parse":
                return dict(fields=planning.parse(payload.get("text")))
            if route == "export":
                require(db.book, "请先导入章节")
                return dict(text=dossier.markdown(entities.index(db, at=payload.get("at"),key=payload.get("id"))))
            require(route in ("preview","apply"), "未知请求")
            action = payload.get("action")
            signature = digest(json.dumps([payload["version"],action], sort_keys=True))
            if route == "preview":
                output = run_change(db, action, False, files)
                db.db.rollback()
                token = secrets.token_urlsafe(20)
                if len(self.previews) >= 16:
                    self.previews.pop(next(iter(self.previews)))
                self.previews[token] = signature
                output["ticket"] = token
                return output
            if self.previews.pop(payload.get("ticket"), None) != signature:
                raise Conflict("预览已过期或内容有变化，请重新预览。")
            return run_change(db, action, True, files)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Do not log requests, manuscript material or session data.

    def send_data(self, body, mime="application/json", status=200):
        if isinstance(body, dict):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime+"; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; "
                         "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Content-Type-Options","nosniff")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass  # The browser stopped waiting for generation.

    def local(self):
        return self.headers.get("Host") == self.server.host

    def do_GET(self):
        if not self.local() or self.path not in ASSETS:
            return self.send_data({},status=404)
        filename, mime = ASSETS[self.path]
        raw = (HERE/"ui"/filename).read_bytes()
        if self.path == "/":
            raw = raw.replace(b"SESSION_KEY",self.server.studio.token.encode())
        self.send_data(raw, mime)

    def do_POST(self):
        if not (self.local() and self.path=="/api" and self.headers.get("Origin")=="http://"+self.server.host
                and self.headers.get("X-Studio")==self.server.studio.token
                and self.headers.get_content_type()=="application/json"):
            return self.send_data({"error":"仅接受本机工作台请求，请重新打开页面"},status=403)
        try:
            size = int(self.headers.get("Content-Length","0"))
            require(0 < size <= MAX_REQUEST, "请求过大或为空，请分批导入")
            result = self.server.studio.request(json.loads(self.rfile.read(size).decode("utf8")))
            self.send_data(result)
        except Conflict as err:
            self.send_data({"error":str(err)},status=409)
        except ValueError as err:
            self.send_data({"error":str(err)},status=400)
        except (KeyError, TypeError, RecursionError, OverflowError):
            self.send_data({"error":"请求内容有误，请刷新后重试"},status=400)
        except sqlite3.Error:
            self.send_data({"error":"档案库忙或无法写入，请稍后再试"},status=503)


def make_server(path, port=0, demo=False, *, fresh=False):
    require(0 <= port < 65536, "端口无效")
    if not demo and not fresh:
        backups.save(path,automatic=True)
    with Ledger(path):
        pass
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.studio = Studio(path, demo)
    server.host = "127.0.0.1:" + str(server.server_port)
    return server


def serve(path=None, new=None, port=0, launch=False):
    demo = path is None and new is None
    with tempfile.TemporaryDirectory(prefix="novel-studio-") as tmp:
        if demo:
            path = Path(tmp)/"sample.db"
            seed(path)
        elif new is not None:
            require(not new.exists(), "目标已存在，请选择新文件名或打开已有档案")
            with Ledger(new, create=True):
                pass
            path = new
        with make_server(path, port, demo, fresh=new is not None) as server:
            url = "http://" + server.host + "/"
            print("Novel Agent · 本地工作台", url, flush=True)
            print("按 Ctrl+C 退出。"+("示例中的更改将在退出后清除。" if demo else "更改只写入所选档案。"), flush=True)
            if launch:
                webbrowser.open(url)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
