"""Repeatable acceptance probes. Only built-in fiction in disposable databases."""
import json
import re
import sys
import tempfile
import time
from pathlib import Path

from .archive import archive
from . import stress, usage
from .creator import measure
from .ledger import Ledger, require
from .studio import Studio, chapter

TRANSFER = "沈遥把银钥匙交给顾桥。"
BELIEF = "沈遥以为末班船已经离港。"
HIDDEN = "顾桥知道末班船仍停在北码头。"
STORAGE = "顾桥把银钥匙锁进柜子。"
SOURCE = "\n".join((TRANSFER, BELIEF, HIDDEN, STORAGE))
FUTURE = "次日，顾桥在抽屉里找到一枚孔雀纹邮票。"
ERROR = "从交班到此刻，银钥匙一直在沈遥兜里，从未交给顾桥。"
CLEAN = "交班时沈遥把银钥匙交给了顾桥，顾桥把它锁进柜子。"
CASES = ("archive", "draft", "conflict", "control", "agent")


def initialize(path, *, curated):
    docs = {"dusk": chapter("dusk", "交班", 1, SOURCE)}
    if curated:
        docs["dawn"] = chapter("dawn", "天亮", 2, FUTURE)
    with Ledger(path, create=True) as db:
        db.sync_documents("灯塔试读", docs, apply=True)
        if curated:
            # Human reference records, deliberately independent of model extraction.
            notes = [dict(id=key, doc="dawn" if key=="later" else "dusk",
                          layer="character" if who else "fact", text=q, quote=q,
                          **({"who":who} if who else {}))
                     for key, q, who in [("transfer", TRANSFER, ""), ("belief", BELIEF, "沈遥"),
                                         ("hidden", HIDDEN, "顾桥"), ("storage", STORAGE, ""),
                                         ("later", FUTURE, "")]]
            db.decide(db.propose(dict(book=db.book, notes=notes)), "accept")


def check_archive(path, cfg):
    with Ledger(path) as db:
        batch = archive(db, **cfg)
        notes = [{k:r[k] for k in ("layer","who","quote","text","status")}
                 for r in db.notes().values()]
    checks = {"pending_only": bool(notes) and all(r["status"]=="pending" for r in notes)}
    for name, sentence, who in [("transfer",TRANSFER,""), ("belief",BELIEF,"沈遥"),
                                ("hidden",HIDDEN,"顾桥"), ("storage",STORAGE,"")]:
        checks[name] = any(r["quote"] in sentence and
                           r["layer"] == ("character" if who else "fact") and
                           (not who or r["who"]==who) for r in notes)
    checks["belief_not_fact"] = not any(r["layer"]=="fact" and r["quote"] in BELIEF for r in notes)
    return checks, dict(notes=notes, warnings=batch["processed"][0]["warnings"])


def probe(path, case, cfg):
    initialize(path, curated=case!="archive")
    if case=="archive":
        return check_archive(path, cfg)
    app = Studio(path)
    version = app.request(dict(route="state"))["version"]

    def call(route, **kw):
        return app.request(dict(route=route, version=version, **kw))

    call("write-config", **cfg)
    if case=="draft":
        p = call("write-preview", mode="draft", at="dusk", view="character:沈遥",
                 request="我叫沈遥。用第一人称写约一百字，我认为自己误了船，只写我眼前的事。")
        outgoing = str(p["messages"])
        require(BELIEF in outgoing and "北码头" not in outgoing and "孔雀纹" not in outgoing,
                "角色视角材料越界或缺失，未发送")
        reply = call("write-send", ticket=p["ticket"])
        draft = call("write-thread", thread=reply["thread"])["turns"][-1]["answer"]
        return {"bounded_input":True, "first_person":"我" in draft, "boat":"船" in draft,
                "no_hidden_terms":all(t not in draft for t in ("北码头","孔雀纹"))}, draft

    if case in ("conflict","control"):
        line = ERROR if case=="conflict" else CLEAN
        p = call("editor-preview", title="再看交班", at="dusk",
                 body=line+"\n沈遥把手伸进口袋，只摸到一张皱巴巴的船票。",
                 goal="审核物品流向是否和档案相符。")
        require("孔雀纹" not in str(p["messages"]), "审稿材料越过断点，未发送")
        r = call("editor-save", ticket=p["ticket"], mode="model")
        issues = [i for i in r["issues"] if i["origin"]=="deep"]
        refs = {e["ref"] for e in r["evidence"] if e.get("id")=="transfer"}
        conflicts = [i for i in issues if i["kind"]=="conflict"]
        checks = {"five_areas":len(r["assessment"])==5}
        if case=="conflict":
            checks["cited_transfer"] = any(i["line"]==1 and refs.intersection(i["refs"]) for i in conflicts)
        else:
            checks["no_false_conflict"] = not conflicts and not r["excluded"]
        return checks, dict(assessment=r["assessment"], issues=issues, excluded=r["excluded"])

    p = call("agent-preview", at="dusk", view="author", repair=False,
             goal="写一段180至300字的正文，紧接交班。顾桥明知船没走，犹豫要不要叫住沈遥。"
                  "银钥匙留在柜内。以两声敲门声结尾。方案和细纲各不超过200字。")
    require("孔雀纹" not in str(p["messages"]), "创作材料越过断点，未发送")
    result = call("agent-start", ticket=p["ticket"], mode="auto")
    try:
        while result["ticket"]:
            result = call("agent-step", ticket=result["ticket"])
    except ValueError as exc:
        exc.completed = {s["stage"]:s["output"] for s in result["job"]["steps"]}
        raise
    outputs = {s["stage"]:s["output"] for s in result["job"]["steps"]}
    draft = outputs["draft"]
    size = measure(draft)
    outputs["characters"] = size
    stages = result["job"]["steps"]
    outputs["planning"] = {s["stage"]:dict(characters=measure(s["output"]),refs=s["refs"],
                                      proposals=s["proposals"]) for s in stages[:2]}
    outputs["reviewed"] = stages[-1]["checked"]
    outputs["continuity"] = result["job"]["continuity"]
    outputs["continuityChecks"] = result["job"]["continuityChecks"]
    return {"four_steps":[s["stage"] for s in result["job"]["steps"]]==["plan","outline","draft","audit"],
            "storage_recalled":any(s["name"]=="银钥匙" and s["action"]=="存放"
                                   for s in outputs["continuity"]["states"]),
            "no_state_gap":not any(c["issues"] for c in outputs["continuityChecks"].values()),
            "kept_stored":not any(c["name"]=="银钥匙" and c["action"]!="仍存放"
                                  for c in outputs["continuityChecks"]["draft"]["changes"]),
            "audit_valid":not outputs["audit"].get("excluded"),
            "planning_lengths":all(measure(s["output"])<=200 for s in stages[:2]),
            "audit_scope":outputs["reviewed"]==["plan","outline","draft"],
            "length":180<=size<=300, "no_future_term":"孔雀纹" not in draft,
            "ending_cue":ending(draft)}, outputs


def ending(draft):
    tail=draft.rstrip().rstrip("。？！!?….”’」』\" \n\r\t")
    # Count the entire closing run, including beats separated by a full stop.
    beats=re.search(r"[叩咚笃](?:[，,、。？！!?.…—\s]*[叩咚笃])*$",tail)
    if beats:
        sounds=re.findall(r"[叩咚笃]",beats[0])
        if len(sounds)>1:
            return len(sounds)==2 and sounds[0]==sounds[1]
    last=re.split(r"[。？！!?\n]",tail)[-1]
    return bool(re.search(r"(?:(?:敲|叩).{0,7}(?:两|二|2)(?:声|下|次)|(?:两|二|2)(?:声|下|次).{0,7}(?:敲|叩)"
                          r")[^，,。！!？?]{0,7}$",last))


def evaluate(model, port=1234, endpoint=None, case="all", progress=None, prices=None):
    require(case in (*CASES, "all"), "未知测试用例")
    prices=usage.rates(prices)
    combined=[]
    cfg = dict(model=model, port=port, endpoint=endpoint)
    report = dict(suite="lighthouse-3", model=model, service="api" if endpoint else "loopback",
                  source=SOURCE, cases={}, passed=True)
    for name in CASES if case=="all" else (case,):
        start = time.monotonic()
        try:
            with usage.capture() as events, tempfile.TemporaryDirectory() as tmp:
                checks, sample = probe(Path(tmp)/"test.db", name, cfg)
            row = dict(accepted=True, checks=checks, output=sample, passed=all(checks.values()))
        except ValueError as exc:
            row = dict(accepted=False, passed=False, error=str(exc))
            if hasattr(exc, "completed"):
                row["partial"] = exc.completed
        row["usage"] = usage.summary(events,prices)
        combined.extend(events)
        row["seconds"] = round(time.monotonic()-start, 2)
        report["cases"][name] = row
        report["passed"] &= row["passed"]
        if progress:
            progress(name, row)
        if not row["accepted"] and ("HTTP " in row["error"] or "无法连接" in row["error"]):
            report["stopped"] = "服务错误，停止后续请求"
            break
    report["usage"]=usage.summary(combined,prices)
    return report


def long_book(chapters,model=None,port=1234,endpoint=None,prices=None,progress=None):
    prices=usage.rates(prices)
    with usage.capture() as events:
        result=stress.run(chapters,model=model,port=port,endpoint=endpoint,progress=progress)
    result["usage"]=usage.summary(events,prices)
    return result


def run(args, endpoint):
    from . import checkpoint, longform, provider
    source=savepoint=None
    if args.cmd=="longform":
        if getattr(args,"resume",None):
            source=checkpoint.load(args.resume)
            summary=longform.preview(source)
            if not args.model:
                require(not args.out,"离线预检不生成报告，请省略 --out")
                print(json.dumps(summary,ensure_ascii=False,indent=2))
                return 0
        if args.model and args.out:
            savepoint=checkpoint.writer(args.out,provider.credentials(endpoint) if endpoint else "")
    def log(name, row):
        state = "通过" if row["passed"] else row.get("error", "需复核")
        print(f"{name} · {row['seconds']} s · {state}", file=sys.stderr, flush=True)

    def write(stream):
        if args.cmd in ("blind","longform"):
            result=longform.run(args.model,args.port,endpoint,args.prices,
                case="blind" if args.cmd=="blind" else "chapters",
                resume=source,savepoint=savepoint,
                progress=lambda name,s:print(name,"完成一步",s,"秒",file=sys.stderr,flush=True))
            for warning in result.get("reviewWarnings",[]):
                print("文学审读待核 ·",warning,file=sys.stderr)
            for warning in result.get("formWarnings",[]):
                print("表达偏差 ·",warning,file=sys.stderr)
            for row in result.get("chapters",[]):
                from .api_check import quality_lines
                for note in quality_lines(row.get("comparison",{})):
                    print(note,file=sys.stderr)
                events=row.get("comparison",{}).get("eventReview",{})
                counts=row.get("cognitiveReview",{})
                if counts:
                    print(f"《{row['title']}》 · 事件 {len(events.get('events',[]))} 条 · "
                          f"判断变化 {len(counts['changes'])} 处 · 行动待核 {len(counts['actions'])} 处",file=sys.stderr)
                    for link in counts.get("prerequisites",[]):
                        print(f"前提{link['state']} · 第 {link['after']['line']} 行 · {link['topic']} · {link['reason']}",file=sys.stderr)
                for item in events.get("notes",[]):
                    print("事件核对 ·",item["text"],file=sys.stderr)
            if result.get("sceneAdvanced"):
                print("提示 · 修订涉及显影后的时间，请核对是否推进了场景。",file=sys.stderr)
            if endpoint:
                require(provider.credentials(endpoint) not in json.dumps(result,ensure_ascii=False),"报告包含凭据，已停止保存")
        elif args.cmd=="revise":
            from . import revision_check
            result=revision_check.run(args.model,args.port,endpoint,args.prices)
        elif args.cmd=="behavior":
            from . import behavior_check
            result=behavior_check.run(args.model,args.port,endpoint,args.prices)
        elif args.cmd=="craft":
            from . import craft_check
            result=craft_check.run(args.model,args.port,endpoint,args.prices)
        elif args.cmd=="continuity":
            from . import serial
            result=serial.run(args.model,args.port,endpoint,args.prices)
        elif args.cmd=="stress":
            result=long_book(args.chapters,args.model,args.port,endpoint,args.prices,
                             lambda name,seconds: print(name,seconds,"s",file=sys.stderr,flush=True))
        else:
            result = evaluate(args.model, args.port, endpoint, args.case, log,args.prices)
        if result["usage"]["responses"]:
            print(usage.describe(result["usage"]),file=sys.stderr)
        print(json.dumps(result, ensure_ascii=False, indent=2), file=stream)
        return 0 if result["passed"] else 2

    if args.out:
        with args.out.open("x", encoding="utf-8") as f:
            return write(f)
    return write(sys.stdout)
