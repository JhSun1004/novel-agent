"""Fixed, public, synthetic manuscript. Uses the same validation as the studio."""
import json
import time

from . import assistant, creator, revision, semantic, usage
from .ledger import Ledger, require

GOAL="正文 80 至 140 字。只修正错名和抢先知情。保持四行，先由林牧读出柜号，最后停在铃声。"
CAST="林牧｜值班员｜只有他看了背面的柜号｜翻过寄存单后才能读出号码｜林木\n陆遥｜取件人｜没看见背面｜听到号码后才能说出柜号"
SAMPLE=("玻璃窗下，陆遥把寄存单推了过去。纸背贴着台面，露出的一面只有一枚蓝章。\n"
        "“是七号柜吧？”陆遥问。她向前倾了倾身子。\n"
        "林木翻过寄存单，眯起眼睛。“七号柜。”\n"
        "陆遥刚想伸手，墙上的电铃响了。")
FIRST="是七号柜吧？"


def fixture(job,stage):
    if stage=="revise":
        obj=dict(edits=[dict(id="T1",line=3,before="林木",after="林牧"),
                        dict(id="T2",line=2,before=FIRST,after="能看清吗？")])
    else:
        first=stage=="audit"
        name="林木" if first else "林牧"
        def row(key,line,quote,reason,fix=""):
            return dict(id=key,line=line,quote=quote,reason=reason,fix=fix,state="issue" if fix else "ok")
        checks=[row("G1",4,"墙上的电铃响了","铃声收尾。"),
                row("C1",3,name+"翻过寄存单","翻单后才读号，称呼有误。" if first else "翻单后才读号。",
                    "改为林牧。" if first else ""),
                row("C2",2,FIRST if first else "能看清吗？","提前说出柜号。" if first else "只问字迹。",
                    "改为询问能否看清。" if first else "")]
        if not first:
            checks.extend([row("T1",3,"林牧翻过寄存单","姓名与作者给定的值班员相符。"),
                           row("T2",3,"“七号柜。”","第一次报号发生在翻单以后。")])
        readings=dict.fromkeys(semantic.TOPICS)
        readings["exchange"]=dict(beforeLine=2,before=checks[2]["quote"],line=3,quote="七号柜。",
                                  reason="回答给出柜号，接住取件人的提问。",fix="")
        obj=dict(summary="固定样例，检验修订流程。",issues=[],checks=checks,readings=readings)
    return json.dumps(obj,ensure_ascii=False)


def run(model=None,port=1234,endpoint=None,prices=None,progress=None):
    require(not endpoint or model,"联网修订需要模型")
    prices=usage.rates(prices)
    start=time.monotonic()
    result=dict(suite="revision-2",mode="api" if endpoint else "loopback" if model else "offline",
                model=model,goal=GOAL,original=SAMPLE,
                interpretation="离线使用预写审稿和补丁。联网只提供原稿和约束。流程检查通过后仍需作者复读两版。")
    with usage.capture() as events, Ledger() as db:
        job=creator.prepare(db,dict(view="author",at=None,goal=GOAL,loop=True,castRules=CAST,initial=SAMPLE))
        checks=result["checks"]=dict(bounded=creator.budget(job)==3)
        result["steps"]=job["steps"]
        result["preflight"]=job["preflight"]
        try:
            for _ in range(3):
                if not creator.remaining(job):
                    break
                stage=creator.remaining(job)[0]
                tick=time.monotonic()
                messages=creator.prompt(job)
                raw=assistant.complete(messages,model,port,endpoint=endpoint) if model else fixture(job,stage)
                step=creator.make_step(job,stage,raw)
                job["steps"].append(dict(stage=stage,model=model,**step))
                if progress:
                    progress("repair",round(time.monotonic()-tick,3))
        except ValueError as exc:
            result["error"]=str(exc)
            if hasattr(exc,"detail"):
                result["repairFailure"]=exc.detail
                job["repairFailure"]=exc.detail
        report=result["comparison"]=creator.status(job)["loopReport"]
        result["revised"]=body=revision.step(job,"revise").get("output","")
        lines=body.split("\n")
        reviews=[s["output"] for s in job["steps"] if s["stage"] in creator.AUDITS]
        checks.update(completed=len(reviews)==2 and not creator.remaining(job),
            original_preserved=revision.step(job,"draft")["output"]==SAMPLE,
            caught_knowledge=any(t.get("rule")=="C2" and t["line"]==2 for t in revision.targets(job)),
            name=len(lines)==4 and "林木" not in body and "林牧" in lines[2],
            first_number=len(lines)==4 and "七号柜" in lines[2] and not any(k in lines[1] for k in ("七","7")),
            unrelated_lines=len(lines)==4 and [lines[0],lines[-1]]==SAMPLE.split("\n")[::3],
            length=80<=creator.measure(body)<=140,
            valid_reviews=len(reviews)==2 and report["quality"]["formatValid"] and all(
                any(x["key"]=="exchange" and x["state"]=="located" for x in r["readings"]) for r in reviews),
            resolved=len(report["outcomes"])>=2 and all(x["resolved"] for x in report["outcomes"]),
            no_regression=report["quality"]["checked"],
            coverage=len(reviews)==2 and all(c["state"]=="ok" for c in reviews[-1]["checks"]),
            no_unresolved_conflicts=len(reviews)==2 and not creator.conflicts(reviews[-1]))
    result.update(usage=usage.summary(events,prices),passed=all(checks.values()),seconds=round(time.monotonic()-start,3))
    if not result["passed"] and not result.get("error"):
        result["error"]="请复查未通过的 checks 和 comparison 中的修改及引文。"
    return result
