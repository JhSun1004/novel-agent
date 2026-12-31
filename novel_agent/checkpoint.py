"""Bounded recovery of the independent three-chapter experiment. No database or API settings imported."""
import json
import os
import tempfile
from pathlib import Path

from . import creator, repair, review_items, revision
from .ledger import require

MAX_BYTES=4*1024*1024
FIELDS=("number","title","goal","preflight","priorPassages","evidence","steps")
STAGES=("draft","audit","revise","recheck")


def load(path):
    path=Path(path)
    require(path.suffix.lower()==".json" and path.is_file(),"请选择三章验证的 JSON 报告或断点")
    try:
        with path.open("rb") as stream:
            data=stream.read(MAX_BYTES+1)
        require(len(data)<=MAX_BYTES,"断点过大")
        result=json.loads(data.decode("utf-8-sig"))
    except (OSError,ValueError,RecursionError):
        raise ValueError("无法读取断点，请选择完整的 UTF-8 JSON 报告（最多 4 MiB）") from None
    records(result)
    return result


def records(report):
    require(isinstance(report,dict) and report.get("suite") in ("chapters-1","chapters-2")
            and report.get("mode") in ("api","loopback"),"只可恢复模型生成的三章验证报告，不混用离线对照或其他样本")
    rows=report.get("chapters")
    require(isinstance(rows,list) and 1<=len(rows)<=3 and all(isinstance(r,dict) for r in rows),
            "找不到可恢复的章节")
    return rows


def writer(output,secret=""):
    """One new sidecar for this invocation. Never reuse another run's checkpoint."""
    path=Path(output).with_name(Path(output).stem+"-checkpoint.json")
    require(not path.exists(),"断点文件已存在，请换一个新报告名")
    started=False
    def save(report):
        nonlocal started
        doc=dict(suite="chapters-2",mode=report["mode"],
                 chapters=[{k:r[k] for k in FIELDS} for r in report["chapters"]])
        for saved,row in zip(doc["chapters"],report["chapters"]):
            if "narrativeMemory" in row:
                saved["narrativeMemory"]=row["narrativeMemory"]
            if "cognitiveMemory" in row:
                saved["cognitiveMemory"]=row["cognitiveMemory"]
            if "repairFailure" in row:
                saved["repairFailure"]=row["repairFailure"]
        text=json.dumps(doc,ensure_ascii=False,indent=2)
        require(not secret or secret not in text,"断点包含凭据，已停止保存")
        data=text.encode("utf-8")
        require(len(data)<=MAX_BYTES,"断点容量超限")
        tmp=None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as stream:
                tmp=Path(stream.name)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            if not started:
                path.touch(exist_ok=False)
            os.replace(tmp,path)
            started=True
        except OSError:
            raise ValueError("无法安全保存断点，已停止后续请求，请检查输出目录") from None
        finally:
            if tmp:
                tmp.unlink(missing_ok=True)
    return save


def review_input(review,*,again=False):
    """Only reconstruct model input fields. Never reuse the stored permissions or pass flags."""
    require(not review.get("excluded") and not review.get("invalidParts"),"有未校验的审稿项")
    issues=[{k:r[k] for k in ("kind","quote","evidence","reason","fix")} for r in review["issues"]]
    checks=[{k:r[k] for k in ("id","line","state","quote","reason","fix")} for r in review["checks"]
            if not (again and r["id"].startswith("T"))]
    readings={}
    for r in review["readings"]:
        if r["state"]=="located":
            readings[r["key"]]={k:r[k] for k in ("line","quote","beforeLine","before","reason","fix")}
        elif r["state"]=="insufficient":
            readings[r["key"]]=None
        else:
            require(r["state"]=="missing","语义引文需重新核对")
    data=dict(summary=review["summary"],issues=issues,checks=checks,readings=readings)
    if "events" in review:
        data["events"]=review["events"]
    if "sites" in review and not again:
        sites=review["sites"]
        excluded=review.get("invalidSites",0)
        require(type(excluded) is int and 0<=excluded<=4 and isinstance(sites,list)
                and len(sites)+excluded<=4,"断点关联位置数量异常")
        data["sites"]=sites+[None]*excluded
    if review.get("parts") and not again:
        data["parts"]=review["parts"]
    return json.dumps(data,ensure_ascii=False)


def append(job,stage,raw):
    require(creator.remaining(job)[:1]==[stage],"断点步骤顺序与当前可执行动作不符")
    # Reconstruct saved text using the original permissions and budget. Current
    # literary checks run on the reconstructed pair, never on a rewritten past.
    part=creator.make_step(job,stage,raw,replay=True)
    if stage in creator.AUDITS:
        out=part["output"]
        require(not out.get("excluded") and not out.get("invalidParts") and
                all(r["state"]!="unverified" for r in out["checks"]),"断点引用或核对项未通过校验")
    job["steps"].append(dict(stage=stage,model=None,reused=True,**part))


def restart(job,review=None):
    """Open a fresh bounded pass on the last validated text. Only reuse actionable failures."""
    body=(revision.step(job,"revise") or revision.step(job,"draft"))["output"]
    del job["steps"][2:]
    append(job,"draft",body)
    if review and any(r["state"]=="issue" and not r["id"].startswith("T") for r in review["checks"]):
        append(job,"audit",review_input(review,again=True))
        if not revision.targets(job):
            job["steps"].pop()


def restore(job,row,number,title,legacy):
    stages=row.get("steps")
    pf=json.loads(json.dumps(job["preflight"]))
    if legacy:
        pf.pop("objectRule",None)
    # 2.0 and older derived only the name and the sentence constraint. Always enforce
    # the new lock requirement from the unchanged original goal during rejudgment.
    elif (pf.get("objectRule") or {}).get("lockIn") and row.get("preflight")!=pf:
        pf["objectRule"].pop("lockIn")
    require(row.get("number")==number and row.get("title")==title and row.get("goal")==job["spec"]["goal"]
            and row.get("evidence")==job["evidence"] and row.get("priorPassages")==job["priorPassages"]
            and row.get("preflight")==pf and isinstance(stages,list) and 2<=len(stages)<=6
            and stages[:2]==job["steps"],"断点与本章目标、提纲或前章档案不一致")
    try:
        actions=stages[2:]
        recalled=any(s.get("recalled") for s in actions)
        cognitive=any(s.get("withCognition") for s in actions)
        require(row.get("cognitiveMemory")== (job.get("cognitiveMemory") if cognitive else None)
                and all(type(s.get("withCognition",False)) is bool for s in actions),
                "断点人物认知引文与正文不一致")
        require(row.get("narrativeMemory")== (job.get("narrativeMemory") if recalled else None)
                and all(type(s.get("recalled",False)) is bool for s in actions),
                "断点的前文检索快照与正文不一致")
        require([s["stage"] for s in actions]==list(STAGES[:len(actions)]),"断点步骤缺失或乱序")
        draft=actions[0]["output"] if actions else ""
        current=actions[2]["output"] if len(actions)>=3 else draft
        require(row.get("original",draft)==draft and row.get("candidate",current)==current,
                "报告正文和步骤不一致")
        # Recreate 1.7 edit numbering only while replaying its historical patch.
        original=job["preflight"]
        if legacy and len(actions)>=3:
            job["preflight"]=pf
        for s in actions:
            stage=s["stage"]
            if stage=="draft":
                require(isinstance(s["output"],str),"断点缺少有效正文")
                raw=s["output"]
            elif stage=="revise":
                raw=json.dumps(dict(edits=s["edits"]),ensure_ascii=False)
            else:
                try:
                    require(not legacy or not s["output"].get("parts"),"旧版断点含未知分项")
                    if stage=="recheck" and not legacy and s["output"].get("excluded"):
                        # Replay the surviving findings for offline inspection only. Preserve
                        # the validated patch and leave the last step unfilled for a fresh review.
                        rejected=review_items.retry_rows(s["output"],job["evidence"])
                        checked=dict(s["output"],excluded=[])
                        append(job,stage,review_input(checked))
                        partial=job["steps"].pop()
                        partial["output"]["excluded"]=rejected
                        job["pendingReview"]=partial
                        job["reviewRetry"]=len(rejected)
                        return
                    append(job,stage,review_input(s["output"]))
                    if s.get("withCognition"):
                        job["steps"][-1]["withCognition"]=True
                    if s.get("recalled"):
                        job["steps"][-1]["recalled"]=True
                except (KeyError,ValueError):
                    require(s is actions[-1],"历史审稿不完整，无法校验后续修改")
                    job["preflight"]=original
                    restart(job)
                    return
                continue
            append(job,stage,raw)
            if s.get("withCognition"):
                job["steps"][-1]["withCognition"]=True
            if s.get("recalled"):
                job["steps"][-1]["recalled"]=True
            require(job["steps"][-1]["output"]==s["output"],"断点正文与逐项修改结果不符")
            if stage=="revise":
                rebuilt=job["steps"][-1]
                if "normalizedCuts" in s or "reusedEdits" in s:
                    # Re-run today's literary gate on the canonical batch. A saved
                    # normalization or reuse label is never an edit permission.
                    revision.revise(job,raw,protect=True,replay=True)
                rebuilt.update(repair.annotations(dict(s,edits=rebuilt["edits"])))
        job["preflight"]=original
        if legacy and len(actions)>=3:
            # A restored chapter must also be replayable as 1.8 using the current permissions.
            last=revision.step(job,"recheck").get("output")
            clear=last and all(r["state"]=="ok" for r in last["checks"]) and not creator.conflicts(last)
            if clear:
                comparison=creator.status(job)["loopReport"]
                clear=comparison["quality"]["checked"] and all(r["resolved"] for r in comparison["outcomes"])
            restart(job,last)
            if clear:
                append(job,"audit",review_input(last,again=True))
    except (KeyError,TypeError,AttributeError,IndexError,RecursionError):
        raise ValueError("断点格式异常，无法还原步骤") from None
