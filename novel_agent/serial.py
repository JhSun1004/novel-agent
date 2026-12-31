"""A three-chapter continuity probe, isolated from all author libraries."""
import tempfile
import time
from pathlib import Path

from . import creator, editor, usage
from .ledger import Ledger, require
from .studio import chapter

BASE = ["沈遥把银钥匙交给顾桥。", "顾桥把银钥匙锁进柜子。", "沈遥来到北码头。", "顾桥左臂受伤。"]
SCENES = [
    ("让沈遥走进值班室，别碰银钥匙。", "沈遥走进值班室。灯还亮着。", "位置", "沈遥", "在北码头", "在值班室"),
    ("顾桥从上次存放处取出银钥匙，明确写出容器名称，暂不转交。", "顾桥从柜子里取出银钥匙。顾桥握着银钥匙。",
     "物件", "银钥匙", "存放于柜子", "顾桥持有"),
    ("让当前持有人把银钥匙交给沈遥。", "顾桥把银钥匙交给沈遥。沈遥攥着银钥匙。",
     "物件", "银钥匙", "顾桥持有", "沈遥持有"),
]
CONTROLS = [
    ("stored", "银钥匙仍在柜内。顾桥摸了摸柜门。", []),
    ("missing_take", "顾桥掌心里攥着那枚银钥匙。", ["物件缺少取出过程"]),
    ("explicit_take", SCENES[1][1], []),
    ("repeat", BASE[1], ["重复存放物件"]),
    ("middle", "顾桥掌心里攥着那枚银钥匙。\n顾桥转回身，把银钥匙放进柜子。", ["物件缺少取出过程", "重复存放物件"]),
    ("location", "沈遥站在值班室。", ["人物位置变化"]),
    ("injury", "顾桥毫发无伤。", ["伤势变化过快"]),
    ("jump", "三个月后，顾桥已经痊愈。", []),
]


def append(db, index, body, quotes):
    # The temporary book accepts only the scenario's checked transition, never a whole model answer.
    key = "d"+str(index)
    docs = db.docs()
    docs[key] = chapter(key, f"第{index}章", index, body)
    db.sync_documents("雾港值班室",docs,apply=True)
    rows = [dict(id=f"f{index}-{j}",doc=key,text=text,quote=text,layer="fact")
            for j,text in enumerate(quotes)]
    db.decide(db.propose(dict(book=db.book, notes=rows)), "accept")
    return key


def state(window, kind, name):
    return next((s["value"] for s in window["states"] if s["kind"]==kind and s["name"]==name), None)


def run(model=None, port=1234, endpoint=None, prices=None, progress=None):
    require(not endpoint or model, "联网连续试写需要模型")
    prices = usage.rates(prices)
    start = time.monotonic()
    checks, chapters = {}, []
    result = dict(suite="continuity-1", mode="api" if endpoint else "loopback" if model else "offline",
                  model=model, source=BASE, checks=checks, chapters=chapters, controls={})
    with tempfile.TemporaryDirectory() as folder, usage.capture() as events:
        with Ledger(Path(folder)/"probe.db",create=True) as db:
            at = append(db,1,"\n".join(BASE),BASE)
            for key,body,expected in CONTROLS:
                report = editor.prepare(db,dict(at=at,title="断点对照",body=body))
                actual = [i["title"] for i in report["issues"]]
                checks[key] = actual == expected
                result["controls"][key] = dict(body=body,expected=expected,actual=actual)
            for number,(goal,sample,kind,name,before,after) in enumerate(SCENES,2):
                if not all(checks.values()):
                    break
                tick = time.monotonic()
                task = goal + "写三至五句短篇正文。关键动作独立成句，用全名和物件全称，明确动作发出者。不要加标题或复述上一章。"
                job = creator.prepare(db,dict(at=at,view="author",goal=task,excerpt=True))
                window = job["continuity"]
                label = f"chapter_{number}"
                checks[label+"_before"] = state(window,kind,name)==before
                row = dict(number=number,goal=goal,states=window["states"])
                chapters.append(row)
                if not checks[label+"_before"]:
                    break
                # The author supplies both planning steps so each chapter costs at most one response.
                job["steps"] = [dict(stage="plan",output=goal),dict(stage="outline",output="单场景，"+goal)]
                try:
                    raw = sample
                    if model:
                        from .assistant import complete
                        raw = complete(creator.prompt(job),model,port,endpoint=endpoint)
                    body = creator.validate(job,"draft",raw)
                    creator.check_body("draft",body)
                    row["draft"] = body
                    job["steps"].append(dict(stage="draft",output=body))
                    scan = creator.continuity_checks(job,["draft"])["draft"]
                    row.update(scan)
                    review = editor.prepare(db,dict(at=at,title=label,body=body,goal=task))
                    checks[label+"_continuity"] = not scan["issues"] and not review["continuityCheck"]["issues"]
                    tracked = [e for e in scan["changes"] if e["name"] in ("顾桥","沈遥","银钥匙")]
                    matches = [e for e in tracked if e["kind"]==kind and e["name"]==name and e["value"]==after]
                    if number==2:
                        matches = [e for e in matches if e["action"]=="抵达"]
                    if number==3:
                        matches = [e for e in matches if e["action"]=="取出" and "柜" in e["text"]]
                    if number==4:
                        matches = [e for e in matches if e["action"]=="交接" and e["actor"]=="顾桥"]
                    spans = [m[k] for m in matches for k in ("offer","text") if k in m]
                    checks[label+"_transition"] = (len(matches)==1 and len(tracked)==1
                                                    and not scan["omitted"] and all(body.count(q)==1 for q in spans))
                    if all(checks.values()):
                        at = append(db,number,body,spans)
                        after_job = creator.prepare(db,dict(at=at,view="author",goal="核对交接"))
                        row["after"] = after_job["continuity"]["states"]
                        checks[label+"_after"] = state(after_job["continuity"],kind,name)==after
                except ValueError as exc:
                    result["error"] = str(exc)
                    checks[label+"_completed"] = False
                row["seconds"] = round(time.monotonic()-tick,3)
                if progress:
                    progress("serial",row["seconds"])
    checks["three_chapters"] = "chapter_4_after" in checks
    result.update(passed=all(checks.values()),seconds=round(time.monotonic()-start,3),
                  usage=usage.summary(events,prices))
    if not result["passed"] and "error" not in result:
        result["error"] = "未确认预期过渡，后续试写已暂停。请核对报告中的原文、规则覆盖和未通过项。"
    return result
