"""Single-book chapter desk. Only explicit confirmation can append a final chapter."""
import json
from difflib import SequenceMatcher

from . import creator, editor, planning, voice, workshop
from .archive import archive
from .ledger import digest, label, prefixes, require
from .writing import encode


def version(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='chapter_log'").fetchone():
        return 0
    return db.execute("SELECT coalesce(max(seq),0) FROM chapter_log").fetchone()[0]


def read(db,rev):
    require(type(rev) is int and 0<rev<=version(db),"找不到工作稿版本")
    row=db.execute("SELECT * FROM chapter_log WHERE seq=?",(rev,)).fetchone()
    require(row,"工作稿版本不存在")
    return dict(json.loads(row["snapshot"]),rev=rev,created=row["created"],doc=row["doc"])


def record(db,fields,doc=None):
    db.execute("""CREATE TABLE IF NOT EXISTS chapter_log (
        seq INTEGER PRIMARY KEY, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        title TEXT NOT NULL, doc TEXT UNIQUE, snapshot TEXT NOT NULL)""")
    row=db.execute("INSERT INTO chapter_log(title,doc,snapshot) VALUES (?,?,?)",
                   (fields["title"],doc,encode(fields)))
    return read(db,row.lastrowid)


def progress(docs):
    finals=[k for k,d in docs.items() if d["kind"]=="final"]
    return dict(at=finals[-1] if finals else None,number=len(finals)+1,
                prefix=digest(encode([finals,prefixes(docs)])))


def clean_fields(data):
    require(isinstance(data,dict) and set(data)=={"title","goal","body","style","memory"},"工作稿字段不完整")
    title=label(data["title"],"本章标题")
    goal,body=data["goal"],data["body"]
    require(len(title)<=80 and isinstance(goal,str) and "\0" not in goal and len(goal)<=1500,
            "标题最多 80 字符，目标最多 1500 字符")
    require(isinstance(body,str) and "\0" not in body and len(body)<=160000,"工作稿最多 16 万字符")
    require(type(data["memory"]) is bool and isinstance(data["style"],str),"检查记忆与文风选项")
    body=body.removeprefix("\ufeff").replace("\r\n","\n").replace("\r","\n")
    return dict(data,title=title,goal=goal.strip(),body=body)


def edits(old,new):
    """Small preview only. Retain full text in the immutable version, including blank lines."""
    if old==new:
        return None
    a,b=old.splitlines(),new.splitlines()
    changes=[]
    for op,i,j,k,m in SequenceMatcher(None,a,b).get_opcodes():
        if op=="equal":
            continue
        changes.append(dict(before="\n".join(a[i:j])[:420],after="\n".join(b[k:m])[:420],
                            oldLine=i+1,newLine=k+1,removed=j-i,added=m-k))
    return dict(net=len(new)-len(old),count=len(changes),examples=changes[:6])


def summarize(ledger,work):
    if not work or not work["body"].strip() or not editor.exists(ledger.db):
        return None
    # A report describes the exact candidate text. Never attach one using a shared title.
    for row in ledger.db.execute("SELECT id,body,rev FROM editor_reports ORDER BY rowid DESC"):
        report=json.loads(row["body"])
        if report["body"]!=work["body"]:
            continue
        issues=report["issues"]
        return dict(id=row["id"],rev=row["rev"],stale=editor.stale(ledger,report),
                    cutoff=report["cutoff"],at=report["spec"]["at"],model=report["model"],
                    open=sum(i["decision"]=="open" for i in issues),count=len(issues),
                    accepted=sum(i["decision"]=="accept" for i in issues),excluded=len(report.get("excluded",[])),
                    conflicts=sum(i["kind"]=="conflict" and i["decision"]=="open" for i in issues))


def board(ledger):
    db,docs=ledger.db,ledger.docs()
    point=progress(docs)
    rev=version(db)
    last=read(db,rev) if rev else None
    current=last if last and not last["doc"] else None
    recent=None
    if rev:
        hit=db.execute("SELECT seq FROM chapter_log WHERE doc IS NOT NULL ORDER BY seq DESC LIMIT 1").fetchone()
        if hit:
            r=read(db,hit["seq"])
            recent=dict(doc=r["doc"],title=r["title"],rev=r["rev"],number=r["number"],
                        present=r["doc"] in docs and docs[r["doc"]]["kind"]=="final",
                        warnings=r.get("warnings",[]))
    plans=[]
    if planning.version(db):
        for row in planning.Board(ledger).rows():
            if row["state"] in ("archived","done"):
                continue
            if row["state"]=="check" or row["due"] and row["due"]<=point["number"]:
                beat=next((b for b in row["beats"] if not b["proof"]),None)
                plans.append(dict(id=row["id"],title=row["title"],state=row["state"],due=row["due"],
                                  text=beat["text"] if beat else "",kind=planning.KINDS[row["kind"]]))
    plans.sort(key=lambda r:(r["due"] or 0,r["title"]))
    runs=[]
    if creator.exists(db):
        for row in db.execute("SELECT id,title,progress,total FROM creative_runs ORDER BY rowid DESC LIMIT 4"):
            runs.append(dict(row))
    return dict(**point,rev=rev,current=current,recent=recent,plans=plans,runs=runs,report=summarize(ledger,current),
                changed=bool(current and current["prefix"]!=point["prefix"]),
                chars=sum(len(d["body"]) for d in docs.values() if d["kind"]=="final"))


def query(ledger,payload):
    route=payload["route"]
    if route=="desk-board":
        return board(ledger)
    if route=="desk-markdown":
        return workshop.export(ledger,payload.get("mode"))
    if route=="desk-read":
        return read(ledger.db,payload.get("rev"))
    if route=="desk-history":
        rows=ledger.db.execute("SELECT seq,created,title,doc FROM chapter_log ORDER BY seq DESC") if version(ledger.db) else []
        return dict(rows=[dict(row) for row in rows])
    if route=="desk-export":
        docs=[d for d in ledger.docs().values() if d["kind"]=="final"]
        require(docs,"还没有正式章节")
        return dict(book=ledger.book,count=len(docs),text="\n\n".join(d["title"]+"\n\n"+d["body"] for d in docs))
    raise ValueError("未知工作稿请求")


def extract(ledger,result):
    """Runs inside the studio transaction. The preview rolls back even the worker's savepoints."""
    batch=archive(ledger)
    processed=batch["processed"]
    result.update(processed=[row["doc"] for row in processed],
                  added=sum(len(row["added"]) for row in processed),
                  replaced=sum(len(row["replaced"]) for row in processed),queue=[])
    result["warnings"].extend(w for row in processed for w in row["warnings"])


def change(ledger,action,ingest):
    db=ledger.db
    op=action["op"]
    if op=="desk-create":
        require(not ledger.book and not ledger.docs(),"已有作品，请另建档案库")
        title=label(action.get("book"),"作品名")
        require(len(title)<=120,"作品名最多 120 字符")
        ledger.sync_documents(title,{},apply=True)
        return dict(book=title,count=1)
    require(ledger.book,"请先为作品命名或导入章节")
    rev=version(db)
    require(type(action.get("rev")) is int and action["rev"]==rev,"工作稿已变化，请先刷新")
    docs=ledger.docs()
    point=progress(docs)
    old=read(db,rev) if rev else None
    if op=="desk-save":
        fields=clean_fields(action.get("fields"))
        if fields["style"]:
            require(point["at"],"已有正文后才能引用文风")
            voice.attach(db,docs,fields["style"],point["at"])
        snapshot=dict(**fields,**point)
        require(not old or old["doc"] or any(snapshot[k]!=old[k] for k in snapshot),"本章没有新的改动")
        item=record(db,snapshot)
        prior=old if old and not old["doc"] else None
        return dict(count=1,item=item,changed=bool(prior and prior["prefix"]!=point["prefix"]),
                    edits=edits(prior["body"],item["body"]) if prior and prior["body"] else None)
    require(op=="desk-final" and old and not old["doc"],"请先保存本章工作稿")
    require(set(action)=={"op","rev","build","review"} and type(action["build"]) is bool,"请核对定稿选项")
    require(old["prefix"]==point["prefix"],"前文或章序已经变化，请核对工作稿并重新保存")
    body=old["body"]
    require(body.strip(),"不能将空白工作稿定稿")
    same=next((d for d in docs.values() if d["kind"]=="final" and d["body"].strip()==body.strip()),None)
    require(not same,"相同内容已经是正式章节，请检查是否重复定稿")
    report=summarize(ledger,old)
    tag=[report["id"],report["rev"]] if report else None
    require(action["review"]==tag,"相关审稿报告已变化，请刷新后重新核对")
    entry={k:old[k] for k in ("body","title")}
    result=ingest(ledger,dict(chapters=[entry]))
    appended=ledger.docs()
    key=next(k for k in appended if k not in docs)
    require(appended[key]["body"]==body,"文本格式已变化，请核对工作稿")
    if action["build"]:
        extract(ledger,result)
    if any(d["kind"]=="final" and d["title"]==old["title"] for d in docs.values()):
        result["warnings"].append("已有同名章节，本次会另加一章。")
    pending=[n for n in ledger.report()["notes"].values() if n["doc"]==key and n["state"]=="pending"]
    snapshot={k:v for k,v in old.items() if k not in ("rev","created","doc")}
    log=record(db,dict(snapshot,review=tag,warnings=result["warnings"],built=action["build"]),key)
    return dict(result,item=log,report=report,candidates=[n["text"] for n in pending],
                due=[p["title"] for p in planning.Board(ledger).rows() if p["state"]=="late" and
                     p["due"]==old["number"]] if planning.version(db) else [])
