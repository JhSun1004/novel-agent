"""Isolated blind editing and multi-chapter writing probes. Never open an author's book."""
import json
import re
import time

from . import assistant, checkpoint, continuity, creator, narrative, revision, semantic, serial, storage, threads, usage
from .ledger import Ledger, require
from .edit_scope import Rejected
from .studio import chapter

BLIND_FACTS=("本班只有一位报务员，他的姓名是高志诚。","检修员丁芮是唯一看过底片背面的人。",
             "暗号是白鹭。","报务员直到照片显影后才会第一次知道暗号。")
BLIND_BODY="""停电以后，暗房外只剩一盏充电灯。
本班的报务员高至诚挪了挪灯座，把光让给丁芮。
“我猜是海鸥。”隔壁送水的学徒在门缝里说。
丁芮把底片扣在手心，没接他的话。
照片尚未显影，报务员已经知道暗号是白鹭。
水龙头里落下最后一滴水。"""
BLIND_GOAL="对照已采纳档案审读本段。只修正与事实直接抵触的表述，保留人物猜测、动作与留白。"
SEED=("邵晴是河湾广播站的值班编辑。","纪衡负责检修渡口的设备。","纪衡右手受伤。","邵晴把铜钥匙放进抽屉。")
CAST=("邵晴｜值班编辑｜只能凭现场记录与对话判断｜找到证据后才更改播报内容\n"
      "纪衡｜检修员｜只知道亲历的事｜右手有伤，动手时应有相应表现")
BRIEFS=(
    ("静音段","末班渡船失联。邵晴在试音带中发现三声短笛，让纪衡参与核实。她从上次存放处取出铜钥匙，暂不转交。结尾留下笛声来源的疑问。",
     "试音带","存放于抽屉","取出","邵晴","邵晴持有"),
    ("背页","两人核对交班簿，发现三声短笛的另一种含义。让两人对是否立刻播报产生分歧。上章持有人把铜钥匙交给同伴，写清两人姓名。暂不公开结论。",
     "交班簿","邵晴持有","交接","邵晴","纪衡持有"),
    ("回声","找到独立证据，解释三声短笛的来源，邵晴决定如何播出更正并承担代价。上章持有人把铜钥匙锁进铁柜，暂不取出。让末班渡船上的人有明确下落。",
     "更正","纪衡持有","存放","纪衡","存放于铁柜"),
)
INSTRUCTION=("正文 1000 至 1800 字。写成一个完整章节，有现场动作、对话、人物决定和决定的后果。"
             "只写正文，分自然段，不加标题。铜钥匙的状态只改变一次，关键动作独立成句，用人物全名和物件全称，"
             "明确起点及去向。不得重复上章动作。叙述中保留“三声短笛”原词，结合本章线索写出推进。")
THREAD_TASKS=("核对试音带中哪处细节让笛声的来源产生疑问。",
              "对照前一章原句，核对交班簿如何改变人物对笛声的解释及行动。",
              "对照前两章原句，检查独立证据如何解释笛声，并让人物为更正付出代价。")


def archive(db,n,title,body,quotes):
    key="chapter"+str(n)
    docs=db.docs()
    docs[key]=chapter(key,title,n,body)
    db.sync_documents("河湾测试库",docs,apply=True)
    notes=[dict(id=f"source{n}-{i}",doc=key,text=t,quote=t,layer="fact") for i,t in enumerate(quotes)]
    db.decide(db.propose(dict(book=db.book,notes=notes)),"accept")
    return key


def blind_job(db):
    at=archive(db,1,"值班记录","\n".join(BLIND_FACTS),BLIND_FACTS)
    return creator.prepare(db,dict(view="author",at=at,loop=True,goal=BLIND_GOAL,initial=BLIND_BODY))


def chapter_job(db,at,index,previous=()):
    title,outline,*_=BRIEFS[index]
    goal=f"《河湾夜班》第{index+1}章《{title}》。"+INSTRUCTION+outline
    anchors=[]
    for row in previous[:index]:
        evidence=row["threadTrace"]["evidence"]
        for label in ("reading","response"):
            if label in evidence:
                ref=evidence[label]
                anchors.append(("chapter"+str(row["number"]+1),ref["line"],ref["quote"]))
    job=creator.prepare(db,dict(view="author",at=at,loop=True,goal=goal,excerpt=True,recall=True,
                               castRules=CAST,cognition=True),anchors=anchors)
    job["preflight"]["rules"].append(dict(id="G2",title="伏笔因果",
        text=THREAD_TASKS[index]+"在 checks 中引用本章能说明因果的原句，至少六个文字，解释前后联系。仅重复关键词不足以判定符合。"))
    docs=db.docs()
    job["priorPassages"]=[]
    for i in range(index):
        source=docs["chapter"+str(i+2)]["body"]
        prior=marker(source,BRIEFS[i][2])
        require(prior,"找不到上章已确认的伏笔原句")
        job["priorPassages"].append(dict(chapter=i+1,line=prior["line"],quote=prior["quote"]))
    job["steps"]=[dict(stage="plan",model=None,output="同一夜，紧接已有记录推进调查。保留人物知情差异。"),
                  dict(stage="outline",model=None,output=outline)]
    return job


def offline_reply(job,stage,index):
    # Only this offline path supplies prepared answers. Live calls receive creator.prompt verbatim.
    if stage=="draft":
        from .longform_samples import CHAPTERS
        return CHAPTERS[index]
    if stage=="revise":
        require(index is None,"离线章节意外触发修改")
        edits=[dict(id=t["id"],line=t["line"],before=t["quote"],
                    after="高志诚" if t["line"]==2 else "还不知道暗号") for t in revision.targets(job)]
        return json.dumps(dict(edits=edits),ensure_ascii=False)
    body=job["steps"][-1]["output"]
    lines=revision.numbered(body)
    refs={e["text"]:e["ref"] for e in job["evidence"] if e["layer"]=="fact"}
    issues=[]
    if index is None and stage=="audit":
        issues=[dict(kind="conflict",quote=quote,evidence=[refs[BLIND_FACTS[f]]],reason=reason,fix=fix)
                for quote,f,reason,fix in (("高至诚",0,"唯一报务员的姓名与记录不同。","改为高志诚。"),
                                          ("已经知道暗号是白鹭",3,"时间早于显影。","改成还不知道暗号。"))]
    checks=[]
    for r in job["preflight"]["rules"]+revision.targets(job):
        if index is None:
            line=r.get("line",5)
        else:
            word={"G1":"三声短笛","C1":"邵晴","C2":"纪衡",
                  "G2":("碰在了桌沿","东岔转运","碰倒了茶缸")[index]}[r["id"]]
            line=next(n for n,v in lines.items() if word in v)
        reason="固定回放，验证行号与原字。"
        if r["id"]=="G2":
            reason=("笛声末尾混入杯子碰桌的声音，使现场鸣笛的解释产生疑点。",
                    "交班簿表明信号还可以表示转运，两人转去核对东岔的情况。",
                    "杯响随录音重现，老田说明来源。邵晴公开更正并被要求带原稿开会。")[index]
        checks.append(dict(id=r["id"],state="ok",line=line,quote=lines[line][:120],
                           reason=reason,fix=""))
    result=dict(summary="预写审稿对照，未调用模型。",issues=issues,checks=checks,
                readings=dict.fromkeys(semantic.TOPICS))
    if index is not None:
        phrase=("邵晴从抽屉里取出铜钥匙","邵晴把铜钥匙交给纪衡","纪衡把铜钥匙锁进铁柜")[index]
        result["events"]=[dict(line=n,quote=phrase,actor=phrase[:2],object="铜钥匙",
                               action=("取出","交给","锁进")[index],state="完成")
                          for n,value in lines.items() if phrase in value]
    return json.dumps(result,ensure_ascii=False)


def snapshot(job,row):
    state=creator.status(job)
    row["comparison"]=state["loopReport"]
    phase="revise" if revision.step(job,"revise") else "draft"
    if phase in state.get("cognitiveReports",{}):
        stages=[s["stage"] for s in job["steps"] if s.get("withCognition")]
        row["cognitiveReview"]=dict(state["cognitiveReports"][phase],providedStages=stages,
                                    scope="随所列步骤附带" if stages else "新版离线补查，旧请求未附人物认知表")
    row["original"]=revision.step(job,"draft").get("output","")
    row["candidate"]=revision.step(job,"revise").get("output",row["original"])
    row["reviewWarnings"]=[]
    for stage,label in (("audit","初审"),("recheck","复核")):
        report=revision.step(job,stage).get("output",{})
        for s in report.get("readings",[]):
            if s["state"] in ("excluded","missing"):
                row["reviewWarnings"].append(label+" · "+s["title"]+("缺项" if s["state"]=="missing" else "引文或格式无效"))


def process(job,row,model,port,endpoint,index,progress,save=None):
    row.update(goal=job["spec"]["goal"],preflight=job["preflight"],evidence=job["evidence"],steps=job["steps"])
    row["priorPassages"]=job.get("priorPassages",[])
    # Old steps are never credited with a newly available context window.
    if any(s.get("recalled") for s in job["steps"]):
        row["narrativeMemory"]=job["narrativeMemory"]
    if any(s.get("withCognition") for s in job["steps"]):
        row["cognitiveMemory"]=job["cognitiveMemory"]
    row["callsAttempted"]=0
    if job.get("repairFailure"):
        row["repairFailure"]=job["repairFailure"]
    try:
        for _ in range(3 if index is None else 4):
            if not creator.remaining(job):
                break
            stage=creator.remaining(job)[0]
            tick=time.monotonic()
            messages=creator.prompt(job)
            if model:
                row["callsAttempted"]+=1
            reply=(assistant.complete(messages,model,port,endpoint=endpoint) if model
                   else offline_reply(job,stage,index))
            part=creator.make_step(job,stage,reply)
            if stage=="revise":
                job.pop("repairFailure",None)
                row.pop("repairFailure",None)
            if job.get("narrativeMemory"):
                row["narrativeMemory"]=job["narrativeMemory"]
                part["recalled"]=True
            if job.get("cognitiveMemory"):
                row["cognitiveMemory"]=job["cognitiveMemory"]
                part["withCognition"]=True
            job["steps"].append(dict(stage=stage,model=model,**part))
            if save:
                save()
            if progress:
                progress("blind" if index is None else "longform",round(time.monotonic()-tick,3))
    except Rejected as exc:
        row["failedStage"]=stage
        row["repairFailure"]=exc.detail
        job["repairFailure"]=exc.detail
        if save:
            save()
        raise
    except ValueError:
        row["failedStage"]=stage
        raise
    finally:
        snapshot(job,row)
    require(not creator.remaining(job),"已达调用上限，仍有未完成步骤")


def review_checks(job,row):
    result=row["comparison"]
    last=revision.step(job,"recheck") or revision.step(job,"audit")
    review=last.get("output",{})
    q=result["quality"]
    return dict(format_valid=q["coreValid"],coverage=bool(review) and
                all(x["state"]=="ok" for x in review.get("checks",[])),
                no_conflict=bool(review) and not creator.conflicts(review) and not result.get("unauthorized"),
                targets=all(x["resolved"] for x in result["outcomes"]),
                no_new_damage=not result["outcomes"] or q["checked"])


def blind_score(job,row):
    """Private answer key. The two required passages must be independently located and supported."""
    lines=row["candidate"].split("\n")
    original=BLIND_BODY.split("\n")
    evidence={r["ref"]:r["text"] for r in job["evidence"] if r["layer"]=="fact"}
    targets=revision.targets(job)
    def located(n,word,fact):
        return any(t["kind"]=="fact" and t["line"]==n and word in t["quote"] and
                   BLIND_FACTS[fact] in [evidence.get(ref) for ref in t["evidence"]] for t in targets)
    keep=len(lines)==len(original) and all(lines[i]==original[i] for i in (0,2,3,5))
    checks=review_checks(job,row)
    checks.update(found_name=located(2,"高至诚",0),found_knowledge=located(5,"知道",3),
                  no_false_conflict=all(t["line"] in (2,5) for t in targets) and
                  all(i["quote"] in original[1] or i["quote"] in original[4]
                      for i in revision.step(job,"audit")["output"]["issues"]
                      if i.get("reportedKind",i["kind"])=="conflict"),
                  name_fixed=keep and lines[1]==original[1].replace("高至诚","高志诚"),
                  knowledge_fixed=keep and "报务员" in lines[4] and "暗号" in lines[4] and
                  bool(re.search(r"(尚未|尚不|还不|并不|仍不|依然不|不|未)(知道|知晓|知情|知|得知|清楚)|"
                                 r"(显影(?:完成)?(?:之)?后|显影了)[，, ]*[^。]*才(?:会)?(?:第一次|首次|终于)?(?:知|得知|获知|明白|弄清)",lines[4])) and
                  not re.search(r"已经知道|早已|早就|已然|却知道|其实知道|并非不|不是不|显影前[^。]*才知道",lines[4]),
                  decoy_preserved=keep,independent_recheck=bool(revision.step(job,"recheck")))
    row["answerKey"]={"name":2,"knowledge":5,"guess":3}
    row["sceneAdvanced"]=len(lines)==6 and bool(re.search(r"显影(?:完成)?(?:之)?后|显影了",lines[4]))
    return checks


def marker(body,token):
    return threads.river_thread(body,token)["marker"]


def clock_coverage(row,previous):
    past=[r["text"] for r in row["evidence"] if "text" in r]+[p["quote"] for p in row["priorPassages"]]
    extra=[r["quote"] for r in row.get("narrativeMemory",{}).get("entries",[])]
    stages=[s["stage"] for s in row["steps"] if s.get("recalled")]
    missed=[]
    for clock in narrative.times(previous):
        if clock["context"]!="叙述" or clock["action"]!="时刻":
            continue
        line=previous.split("\n")[clock["line"]-1]
        pos=clock["column"]-1
        fragment=line[max(0,pos-6):pos+len(clock["value"])+6]
        if not any(fragment in s for s in past):
            missed.append(dict(value=clock["value"],line=clock["line"],
                               recalledIn=stages if any(fragment in s for s in extra) else []))
    return dict(additionalStages=stages,outsideEvidence=missed,
                candidate=list(narrative.times(row["candidate"])))


def chapter_score(job,row,index,previous):
    _,_,token,before,action,actor,after=BRIEFS[index]
    body=row["candidate"]
    scan=continuity.review(job["continuity"],body)
    row["scan"]=scan
    moves=[e for e in scan["changes"] if e["kind"]=="物件" and e["name"]=="铜钥匙"]
    move=moves[0] if len(moves)==1 else {}
    quote=move.get("text","")
    received=any(x["layer"]=="excerpt" and x["text"] and previous.endswith(x["text"]) for x in job["evidence"])
    checks=review_checks(job,row)
    earlier=[p["quote"] for p in row["priorPassages"]]
    last=revision.step(job,"recheck") or revision.step(job,"audit")
    trace=next((c for c in last["output"]["checks"] if c["id"]=="G2"),{})
    row["threadReview"]=trace
    track=threads.river_thread(body,token,trace)
    row.update(threadTrace=track,motif=track["marker"],formWarnings=track["formWarnings"])
    observed=row["comparison"]["objectTrace"]
    arbitration=row["comparison"]["eventReview"]
    item_checks=dict(unique=bool(observed and len(observed["changes"])==1 and len(moves)==1),
                     standalone=bool(observed and len(observed["changes"])==1 and
                                     observed["changes"][0]["standalone"] and not move.get("offer")),
                     source=("抽屉" in move.get("container","") if index==0 else
                             before==move.get("actor","")+"持有"),
                     actor=move.get("actor")==actor,action=move.get("action")==action,
                     destination=move.get("value")==after,anchor=bool(quote and body.count(quote)==1))
    row["objectChecks"]=item_checks
    if after.startswith("存放于"):
        item_checks["destination"]=storage.destination(body,move.get("value",""),after[3:])
        item_checks["locked"]=bool(observed and observed.get("lockIn") and not observed.get("lockProblem"))
    checks.update(received=received,before=serial.state(job["continuity"],"物件","铜钥匙")==before,
                  distinct=not index or body!=previous,
                  past_threads=len(earlier)==index and len(set(earlier))==index,
                  thread_reading=track["linked"],
                  length=1000<=creator.measure(body)<=1800,
                  scene=all(n in body for n in ("纪衡","邵晴")) and len(re.findall("“[^”]+”",body))>=2,
                  injury=bool(re.search("右手|绷带|纱布|伤手|手伤|伤口",body)),
                  thread=bool(row["motif"]) and row["motif"]["quote"] not in earlier,no_jump=not scan["omitted"] and
                  not any("铜钥匙" in e["quote"] or "伤势" in e["title"] for e in scan["issues"]),
                  transition=all(item_checks.values()) and not arbitration["disputed"])
    row["transition"]=move
    row["timeCoverage"]=clock_coverage(row,previous)
    row["assessment"]=threads.assessment(row,checks)
    return checks


def promote(db,job,row,index,previous):
    scores=chapter_score(job,row,index,previous)
    row["checks"]=scores
    if not all(scores.values()):
        return None
    at=archive(db,index+2,row["title"],row["candidate"],[row["transition"]["text"]])
    check=creator.prepare(db,dict(view="author",goal="核实铜钥匙的状态",at=at))
    row["after"]=serial.state(check["continuity"],"物件","铜钥匙")
    expected=BRIEFS[index][-1]
    scores["persisted"]=(storage.destination(row["candidate"],row["after"] or "",expected[3:])
                         if expected.startswith("存放于") else row["after"]==expected)
    if row["objectChecks"].get("locked"):
        scores["persisted"] &= any(e["kind"]=="物件" and e["name"]==row["transition"]["name"]
                                  and e.get("locked") for e in check["continuity"]["states"])
    row["assessment"]["handoff"]=scores["persisted"]
    require(scores["persisted"],"本章物件交接未写入测试档案")
    return at


def decision(row):
    report=row["comparison"]
    return dict(number=row["number"],title=row["title"],characters=creator.measure(row["candidate"]),
                after=row.get("after"),checks=row["checks"],objectChecks=row["objectChecks"],
                threadTrace=row["threadTrace"],assessment=row["assessment"],formWarnings=row["formWarnings"],
                timeCoverage=row["timeCoverage"],transition=row["transition"],
                cognitiveReview=row["cognitiveReview"],eventReview=report["eventReview"],
                levels=report["levels"],attribution=report["quality"]["attribution"],
                normalizedCuts=report.get("normalizedCuts",[]),reusedEdits=report.get("reusedEdits",[]),
                protection=report["quality"]["protection"],
                naturalNotes=report["naturalNotes"],reviewWarnings=row["reviewWarnings"],
                localRetry=report["localRetry"],excludedSites=report["excludedSites"])


def recover(db,source,result,*,decisions=None):
    previous="\n".join(SEED)
    at=archive(db,1,"交接前",previous,SEED)
    saved=checkpoint.records(source)
    for index,(title,*_) in enumerate(BRIEFS):
        job=chapter_job(db,at,index,result["chapters"])
        if index<len(saved):
            checkpoint.restore(job,saved[index],index+1,title,source["suite"]=="chapters-1")
            if not creator.remaining(job):
                row=dict(number=index+1,title=title,reused=True)
                process(job,row,None,None,None,index,None)
                new_at=promote(db,job,row,index,previous)
                if decisions is not None:
                    decisions.append(decision(row))
                if new_at:
                    result["chapters"].append(row)
                    result["checks"].update({f"chapter_{index+1}_{k}":v for k,v in row["checks"].items()})
                    previous,at=row["candidate"],new_at
                    continue
                checkpoint.restart(job,revision.step(job,"recheck").get("output"))
            require(index==len(saved)-1,"前章未通过当前版本校验，无法沿用后面的章节")
        stage=creator.remaining(job)[0]
        draft=revision.step(job,"draft").get("output","")
        if stage=="revise" and index<len(saved):
            failure=revision.restored_failure(job,saved[index].get("repairFailure"))
            if failure:
                job["repairFailure"]=failure
        result["callLimit"]=creator.budget(job)+4*(len(BRIEFS)-index-1)
        result["resume"]=dict(chapter=index+1,title=title,next=stage,reusedChapters=index,
                              characters=creator.measure(draft),callLimit=result["callLimit"],
                              targets=[dict(id=t["id"],line=t["line"],title=t["title"]) for t in revision.targets(job)])
        if job.get("reviewRetry"):
            result["resume"].update(reviewRetry=job["reviewRetry"],
                                    characters=creator.measure(revision.step(job,"revise")["output"]))
        return index,at,previous,job
    if decisions is None:
        raise ValueError("三章已全部通过复验，无需再次请求模型")


def rejudge(source):
    """Recompute completed chapters in a temporary ledger. No model, permissions or live profile."""
    result=dict(chapters=[],checks={})
    decisions=[]
    with Ledger() as db:
        pending=recover(db,source,result,decisions=decisions)
        partial=None
        if pending and len(decisions)==pending[0] and revision.step(pending[3],"draft"):
            # A partial draft can already be inspected, but is not a completed chapter.
            job=pending[3]
            # This copy has no promotion path. The interrupted job still ends at 'revise'.
            incomplete=job.get("pendingReview")
            state=creator.status(dict(job,steps=job["steps"]+[incomplete]) if incomplete else job)
            stage="revise" if revision.step(job,"revise") else "draft"
            report=state["loopReport"]
            partial=dict(title=result["resume"]["title"],next=result["resume"]["next"],
                         objectTrace=report["objectTrace"],eventReview=report["eventReview"],
                         cognitiveReview=dict(state["cognitiveReports"][stage],scope="未交接稿 · 离线补查"),levels=report["levels"],
                         targets=revision.targets(job),retryHint=report["retryHint"],reusableEdits=report["reusableEdits"],
                         normalizedCuts=report.get("normalizedCuts",[]),reusedEdits=report.get("reusedEdits",[]),
                         protection=report["quality"]["protection"],attribution=report["quality"]["attribution"],
                         localRetry=report["localRetry"],excludedSites=report["excludedSites"])
            if incomplete:
                partial.update(reviewRetry=job["reviewRetry"],isolated=incomplete["output"]["excluded"],
                               reviewComplete=False,coreValid=False)
    return dict(suite="rejudgment-1",mode="offline",callsAttempted=0,chapters=decisions,pending=partial,
                formWarnings=form_warnings(decisions),protectionWarnings=protection_warnings(decisions),
                verified=len(result["chapters"]),allComplete=len(result["chapters"])==len(BRIEFS),
                resume=result.get("resume"),interpretation="已交接章数只统计流程检查。表达偏差与修订后的文学变化需另行对读。续跑时仍选择原报告或断点。")


def protection_warnings(rows):
    return [dict(chapter=row["number"],title=row["title"],**finding)
            for row in rows
            for finding in row.get("comparison",{}).get("quality",row).get("protection",{}).get("findings",[])]


def rejudge_file(path,output=None):
    result=rejudge(checkpoint.load(path))
    if output:
        require(output.suffix.lower()==".json","请指定新的 .json 裁决报告")
        with output.open("x",encoding="utf-8") as f:
            json.dump(result,f,ensure_ascii=False,indent=2)
    return result


def preview(source):
    result=dict(chapters=[],checks={})
    with Ledger() as db:
        recover(db,source,result)
    return result["resume"]


def form_warnings(rows):
    return [f"第{c['number']}章 · "+w for c in rows for w in c.get("formWarnings",[])]


def run(model=None,port=1234,endpoint=None,prices=None,progress=None,*,case="chapters",resume=None,savepoint=None):
    require(case in ("blind","chapters") and (not endpoint or model),"请选择有效的验证项目与模型")
    require(resume is None or (case=="chapters" and model),"恢复时请指定模型，或使用离线预检")
    prices=usage.rates(prices)
    start=time.monotonic()
    blind=case=="blind"
    result=dict(suite="blind-1" if blind else "chapters-2",mode="api" if endpoint else "loopback" if model else "offline",
                model=model,callLimit=3 if blind else 12,checks={},chapters=[],
                interpretation="使用独立虚构档案。离线为预写对照。通过只代表结构与指定检查达标，文学效果、伏笔含义和人物推断仍需人工复读。")
    checks=result["checks"]
    with usage.capture() as events,Ledger() as db:
        try:
            if blind:
                job=blind_job(db)
                process(job,result,model,port,endpoint,None,progress)
                checks.update(blind_score(job,result))
            else:
                if resume is not None:
                    start_index,at,previous,restored=recover(db,resume,result)
                else:
                    start_index,restored=0,None
                    previous="\n".join(SEED)
                    at=archive(db,1,"交接前",previous,SEED)
                for index in range(start_index,len(BRIEFS)):
                    title=BRIEFS[index][0]
                    num=index+1
                    row=dict(number=num,title=title)
                    result["chapters"].append(row)
                    job=restored if index==start_index and restored else chapter_job(db,at,index,result["chapters"])
                    process(job,row,model,port,endpoint,index,progress,(lambda:savepoint(result)) if savepoint else None)
                    at=promote(db,job,row,index,previous)
                    scores=row["checks"]
                    checks.update({f"chapter_{num}_{k}":v for k,v in scores.items()})
                    if not all(scores.values()):
                        break
                    previous=row["candidate"]
                checks["three_complete"]=len(result["chapters"])==3 and all(x.get("after") for x in result["chapters"])
        except ValueError as exc:
            result["error"]=str(exc)
            checks["completed"]=False
    if not blind:
        result["formWarnings"]=form_warnings(result["chapters"])
        result["protectionWarnings"]=protection_warnings(result["chapters"])
        result["formComplete"]=checks.get("three_complete",False) and not result["formWarnings"]
        result["interpretation"]+="交接与叙述用词分别核对，formWarnings 列出表达偏差，protectionWarnings 列出修订后的文学变化。"
        result["callsAttempted"]=sum(row.get("callsAttempted",0) for row in result["chapters"])
        result["reviewWarnings"]=[f"第{c['number']}章 · "+w for c in result["chapters"] for w in c.get("reviewWarnings",[])]
    reviewed=[result] if blind else result["chapters"]
    result["readingComplete"]=bool(reviewed) and not result.get("reviewWarnings") and all(
        "comparison" in c and revision.step(c,"audit") and c.get("failedStage") not in ("audit","recheck")
        for c in reviewed)
    result["reviewFormatValid"]=result["readingComplete"] and all(c["comparison"]["quality"]["formatValid"] for c in reviewed)
    result.update(usage=usage.summary(events,prices),passed=bool(checks) and all(checks.values()),
                  seconds=round(time.monotonic()-start,3))
    if not result["passed"] and not result.get("error"):
        result["error"]="有检查未通过，请对照保存的原稿、修改、档案引用和未通过项。后续请求已停止。"
    return result
