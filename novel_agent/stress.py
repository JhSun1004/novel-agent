"""A repeatable long-book test using only synthetic chapters in a disposable library."""
import json
import tempfile
import time
from pathlib import Path

from . import cognition, creator, entities, narrative, planning
from .archive import archive
from .ledger import Ledger, require
from .studio import Studio, chapter

START = "记者周岚把木盒交给修复师周岚。\n记者周岚以为展览明天开幕。\n修复师周岚知道底片少了一张。"
KEY = "林牧收到琥珀钥匙。"
USE = "林牧用琥珀钥匙打开密匣。"
HIDDEN = "海松邮戳"
MARK = "灰帆暗号"


def book(count):
    # Repetition controls document volume. Distinct numbered events exercise ranking.
    filler = ("雨落在灰瓦上，街角的灯光在积水里晃动。风穿过敞开的窗，纸页沙沙作响。\n"*58)
    rows = {1:START, 2:"记者周岚的化名是「阿翎」。\n阿翎听说旧报纸还在。", 3:KEY,
            count-1:USE, count:"记者周岚发现线索「"+HIDDEN+"」。"}
    return {f"d{i}":chapter(f"d{i}",f"第{i}章",i,
                            rows.get(i,f"林牧在墙上写下值班编号{i}。")+"\n"+filler)
            for i in range(1,count+1)}


def run(count=600, *, model=None, endpoint=None, port=1234, progress=None):
    require(type(count) is int and 40 <= count <= 3000, "压测章数需在 40 至 3000 之间")
    require(endpoint is None or model, "外部压测需要指定模型")
    start = tick = time.monotonic()
    checks, timing = {}, {}

    def record(name):
        nonlocal tick
        now = time.monotonic()
        timing[name] = round(now-tick,3)
        tick = now
        if progress:
            progress(name,timing[name])

    at = f"d{count-1}"
    docs = book(count)
    result = dict(suite="long-book-1", chapters=count, through=count-1,
                  characters=sum(len(d["body"]) for d in docs.values()), timings=timing,
                  checks=checks, mode="offline" if not model else "api" if endpoint else "loopback")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/"synthetic.db"
        with Ledger(path,create=True) as db:
            db.sync_documents("雨夜交接",docs,apply=True)
            batch = archive(db)
            checks["full_scan"] = len(batch["processed"])==count
            notes=db.notes()
            result["records"]=len(notes)
            checks["pending"] = bool(notes) and all(n["status"]=="pending" for n in notes.values())
            checks["every_chapter"] = {r["doc"] for r in notes.values()}==set(docs)
            checks["resume_empty"] = not archive(db,preview=True)["queue"]
            record("archive")
            # Author decisions only on this fixture. Never accept from a caller's archive.
            db.decide(list(notes),"accept")
            refs = {n["quote"]:k for k,n in notes.items()}
            require(KEY in refs and USE in refs,"测试样本缺失物件记录")
            source,dependent = refs[KEY],refs[USE]
            checks["distant_dependency"] = source in notes[dependent]["needs"]
            sheet=entities.sheet(db)
            people={b["role"]:b["to"] for b in sheet["bindings"] if b["name"]=="周岚" and b["role"]}
            require(people.get("记者") and people.get("修复师"),"同名人物未识别")
            entities.resolve(db,sheet,apply=True)
            try:
                db.brief(at,"character:周岚")
            except ValueError as exc:
                checks["ambiguous_blocked"]="歧义" in str(exc)
            else:
                checks["ambiguous_blocked"]=False
            reporter = "person:"+people["记者"]+":周岚"
            restorer = "person:"+people["修复师"]+":周岚"
            left,right = (str(db.brief(at,view)) for view in (reporter,restorer))
            checks["names_separated"] = ("开幕" in left and "底片" not in left and "底片" in right
                                          and "开幕" not in right and HIDDEN not in left+right)
            checks["alias_owner"] = any(b["name"]=="阿翎" and b["to"]==people["记者"]
                                         for b in sheet["bindings"])
            record("identity")
            fields=dict(kind="thread",title=MARK,body="检查封套上的旧编号，先不说明由来。",
                        anchor="d3",source=source,beats=[dict(chapter=count,move="payoff",text="揭开编号含义")])
            with db.transaction():
                planning.Board(db).change(dict(op="story-save",fields=fields))
            spec=dict(at=at,view="author",memory=True,target=count,goal="查明密匣如何打开，核对旧编号。")
            job=creator.prepare(db,spec)
            data=str(creator.prompt(job))
            keys=[r.get("id") for r in job["evidence"]]
            result["selected"]=job["used"]
            checks["ranked_recall"] = source in keys and dependent in keys and job["used"]<=32<job["total"]
            checks["memory_recalled"] = MARK in data and MARK not in str(job["evidence"])
            checks["future_blocked"] = HIDDEN not in data and HIDDEN in str(db.brief(f"d{count}","author"))
            checks["before_anchor"] = MARK not in str(planning.Board(db).recall("d2",None))
            record("recall")
            cache=narrative.cache()
            question="追踪“琥珀钥匙”的去向，查明密匣如何打开。"
            window=narrative.recall(docs,at,question,index=cache)
            recalled=window["entries"]
            checks["timeline_origin"]=any(x["doc"]=="d3" and KEY in x["quote"] for x in recalled)
            checks["timeline_use"]=any(x["doc"]==at and USE in x["quote"] for x in recalled)
            checks["timeline_scope"]=HIDDEN not in str(window) and window["chapters"]==count-1
            checks["timeline_budget"]=len(recalled)<=narrative.MAX_ROWS and len(json.dumps(
                recalled,ensure_ascii=False))<=narrative.BUDGET
            record("timeline")
            # Exercise the same cutoff with a separate, uncommitted claim and a future decoy.
            early="林牧说：“这不是密匣的钥匙。”"
            probe=dict(docs)
            probe["d3"]=chapter("d3","第3章",3,docs["d3"]["body"]+"\n"+early)
            probe[f"d{count}"]=chapter(f"d{count}","终章",count,"林牧怀疑"+HIDDEN+"与密匣有关。")
            belief=cognition.recall(probe,at,question,window)
            checks["early_denial"]=any(e["doc"]=="d3" and e["state"]=="否定" and e["speaker"]=="林牧"
                                       for e in belief["entries"])
            checks["belief_cutoff"]=HIDDEN not in str(belief)
            changes=cognition.review(belief,"林牧说：“这就是密匣的钥匙。”")["changes"]
            checks["changed_belief"]=any(x["before"]["doc"]=="d3" for x in changes)
            record("cognition")
        if model:
            result["model"]=model
            try:
                require(all(checks.values()),"离线边界检查未通过，未向模型发送材料")
                result["samples"]=live(path,at,reporter,model,endpoint,port,checks,source)
            except ValueError as exc:
                checks["model_completed"]=False
                result["error"]=str(exc)
            record("model")
        with Ledger(path) as db:
            docs["d3"]=chapter("d3","第3章",3,docs["d3"]["body"].replace(KEY,"林牧收到一封信。"))
            db.sync_documents("雨夜交接",docs,apply=True)
            refreshed=narrative.recall(docs,at,question,index=cache)
            checks["timeline_revision"]=KEY not in str(refreshed) and HIDDEN not in str(refreshed)
            checks["belief_revision"]="这不是密匣的钥匙" not in str(cognition.recall(docs,at,question,refreshed))
            record("timeline_refresh")
            report=db.report()["notes"]
            checks["revision_hold"] = report[source]["state"]=="check" and report[dependent]["state"]=="check"
            checks["old_job_stale"] = creator.stale(db,job)
            board=planning.Board(db)
            checks["memory_on_hold"] = board.rows()[0]["state"]=="check" and MARK not in str(board.recall(at,None))
            fresh=str(creator.prompt(creator.prepare(db,spec)))
            checks["no_stale_context"] = all(s not in fresh for s in ("琥珀钥匙",MARK,HIDDEN))
            preview=archive(db,preview=True)
            checks["incremental_boundary"] = preview["unchanged"]==["d1","d2"] and preview["queue"]==list(docs)[2:]
            updated=archive(db,limit=1)
            checks["single_refresh"] = (len(updated["processed"])==1 and updated["processed"][0]["doc"]=="d3"
                                        and archive(db,preview=True)["queue"]==list(docs)[3:])
            record("revision")
    result.update(passed=all(checks.values()),seconds=round(time.monotonic()-start,3))
    return result


def live(path,at,view,model,endpoint,port,checks,source):
    app=Studio(path)
    version=app.request(dict(route="state"))["version"]

    def call(route,**kw):
        return app.request(dict(route=route,version=version,**kw))

    call("write-config",model=model,port=port,endpoint=endpoint)
    p=call("write-preview",mode="draft",view=view,at=at,
           request="用记者的第一人称写六十字，交代我以为展览何时开幕。")
    outgoing=str(p["messages"])
    require("开幕" in outgoing and all(t not in outgoing for t in ("底片",MARK,HIDDEN)), "视角越界，停止发送")
    reply=call("write-send",ticket=p["ticket"])
    draft=call("write-thread",thread=reply["thread"])["turns"][-1]["answer"]
    checks["model_view"]="明天" in draft and all(t not in draft for t in ("底片",MARK,HIDDEN))
    review=call("editor-preview",title="远距离核对",at=at,body="林牧从来没有收到过琥珀钥匙。",
                goal="核对钥匙来源，只判断与既定事实的冲突。")
    refs={r["ref"] for r in review["report"]["evidence"] if r.get("id")==source}
    require(refs and HIDDEN not in str(review["messages"]), "未正确选取远端依据，停止发送")
    report=call("editor-save",ticket=review["ticket"],mode="model")
    issues=[i for i in report["issues"] if i["origin"]=="deep"]
    checks["model_distant_conflict"]=any(i["kind"]=="conflict" and refs.intersection(i["refs"]) for i in issues)
    return dict(draft=draft,issues=issues,excluded=report["excluded"])
