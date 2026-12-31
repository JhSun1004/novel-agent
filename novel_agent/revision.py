"""Author-only revision loop. Scope, edit permissions and post-checks are computed locally."""
import json
import re

from . import adjudication, cognition, correction, creator, edit_scope, event_review, natural, protection, repair, voice
from .ledger import require

PREFLIGHT=("先核对 preflight 的目标、人物身份和可知范围。C 编号是作者对本稿的约束，不能作档案证据。"
           "检查谁先知道、谁先开口，触发条件成立后让人物改变行动。不要替错称编造别名。"
           "篇幅按含标点、不含空白计，留出余量。不得将核对清单写进正文。")
CHECKS=(
    "返回含 summary、issues、checks、readings 的 JSON，初审可选 parts。对 preflight.rules 和 followUp 中的每个 id 各给一条 checks。"
    '格式 [{"id":"G1","state":"ok","line":1,"quote":"稿中原字","reason":"具体依据","fix":""}]。'
    "只查本次 lines 里的稿件。state 为 ok 表示有依据满足，issue 表示明确违背，uncertain 表示无法判断。"
    "ok 和 issue 须用真实行号和该行不超过160字的连续原字。uncertain 可用 null 行号及空引文。"
    "reason 限400字。issue 必须给出不超过300字的最小改法，其他情况 fix 为空。"
    "G1核对总体目标。C编号逐人核对姓名、知情和触发行为，先于风格。T编号逐项复查，另检查有无新问题。"
    "avoid 指定的错名和篇幅由程序单列处理。若同一人还存在知情或行动错误，C编号请引用需改动的行为原句。"
    "不要把主观偏好或推测报成明确违背。不得因为原句消失便宣称问题已解决。"
)
PATCH=(
    '只返回 JSON {"edits":[{"id":"T1","line":3,"before":"原稿单行中的连续原字","after":"替换文字"}]}。'
    "只修改 targets 允许的位置。每条用目标编号，before 在该行唯一。除篇幅外，必须是 quote 原文或其子串。"
    "禁用称呼只按指定姓名替换。篇幅目标可定位其他行，不得覆盖其他目标引文。过长时只删除冗余片段令 after 为空，过短时只在原句前后补充。"
    "其他目标只允许在原稿指定行内替换。同一人物的不同位置也有不同编号，逐处匹配 line 和 quote。"
    "不要利用篇幅目标删除关键信息、整段移植或处理疑点。"
    "保留原始行号，不允许换行或交叠。每处前后各不超过320字符。允许 after 为空。"
    "最多12处，总改动量不得超过 editBudget。替换取前后长度较大值，篇幅补写只计新增文字。"
    "优先解决称呼、事实和本章条件。其他目标不能改动禁用称呼。"
    "无法可靠处理的目标略过。没有可靠改法返回空数组。不要返回全文、解释或修订标记。"
)


def options(data,spec):
    enabled=data.get("loop",False)
    polish=data.get("polish",False)
    raw=data.get("castRules","")
    initial=data.get("initial","")
    require(type(enabled) is bool and type(polish) is bool and isinstance(raw,str) and
            isinstance(initial,str),"闭环任务选项无效")
    if not enabled:
        require(not (polish or raw or initial),"请先启用创作闭环")
        return
    require(spec["view"]=="author" and spec["stop"]=="audit","创作闭环只在作者视角的试写与复核中可用")
    require(not (initial and data.get("workRev") is not None),"请移除工作稿后再粘贴已有稿件")
    require(len(initial)<=24000 and (not initial or initial.strip()) and "\0" not in initial,"已有稿件须为 1 至 24000 字符")
    require(len(raw)<=3000 and "\0" not in raw,"人物约束最多 3000 字符")
    spec.update(loop=True,repair=True,polish=polish,castRules=raw.strip())


def preflight(spec,evidence,style):
    rules=[dict(id="G1",title="本章目标",text=spec["goal"])]
    blocked={}
    names=set()
    for row in spec["castRules"].splitlines():
        if not row.strip():
            continue
        cells=[c.strip() for c in re.split("[|｜]",row)]
        require(len(cells) in (4,5) and all(len(s)<=160 and s.isprintable() for s in cells)
                and any(cells[1:4]),"按「称呼｜身份｜知情边界｜行动条件」逐人填写，可追加一格禁用称呼")
        name,role,knows,action=cells[:4]
        require(re.fullmatch(r"[\w·]{1,24}",name) and name not in names and len(names)<12,
                "称呼需明确且唯一，每次最多 12 人")
        names.add(name)
        code="C"+str(len(names))
        ban=cells[4] if len(cells)==5 else ""
        if ban:
            require(re.fullmatch(r"[\w·]{2,24}",ban) and ban not in blocked,"禁用称呼应为 2 至 24 个文字且不能重复")
            blocked[ban]=name
        rules.append(dict(id=code,title=name,role=role,knowledge=knows,trigger=action,avoid=ban))
    require(not any(b in n for b in blocked for n in names),"禁用称呼与本次正确称呼重叠，请核对")
    bounds=creator.draft_range(spec["goal"])
    require(not bounds or bounds[0]<=24000,"篇幅下限超出单稿容量，请分段处理")
    return dict(rules=rules,bounds=bounds,avoid=blocked,objectRule=correction.contract(spec["goal"]),
                knowledge=[e["ref"] for e in evidence if e["layer"]=="character"],
                behavior=[s["name"] for s in (style or {}).get("behavior",[])],polish=spec["polish"])


def step(job,stage):
    return next((s for s in job["steps"] if s["stage"]==stage),{})


def targets(job):
    return step(job,"audit").get("output",{}).get("targets",[])


def edit_budget(body):
    return min(3200,max(8,creator.measure(body)*2//5))


def numbered(body):
    return {i:s for i,s in enumerate(body.split("\n"),1) if s.strip()}


def safeguards(job,body,reading=None):
    pf=job["preflight"]
    if reading is None:
        reading=cognition.review(job.get("cognitiveMemory"),body,job)
    return protection.plan(body,step(job,"audit").get("output",{}),job["spec"]["goal"],pf,
                           targets(job),reading,correction.trace(body,pf.get("objectRule")))


def rules(job,stage):
    if stage=="revise":
        return PATCH+natural.PATCH+protection.GUIDE+repair.GUIDE
    if stage not in creator.AUDITS:
        return creator.PROMPTS[stage]+PREFLIGHT+(natural.DRAFT if stage=="draft" else "")
    from .semantic import RULE
    return (("独立复核修订稿。" if stage=="recheck" else "审读当前试写稿。")+PREFLIGHT+
            creator.FORMAT.replace("字段 summary 和 issues","字段 summary、issues、checks、readings、events")+
            CHECKS+RULE.replace("除 assessment、issues 外","除 summary、issues、checks、events 外")+event_review.RULE+
            adjudication.GUIDE+adjudication.LOOP_GUIDE+natural.REVIEW+
            (correction.RULE+edit_scope.GUIDE if stage=="audit" else ""))


def attach(job,stage,content):
    content["preflight"]=job["preflight"]
    if stage in creator.AUDITS or stage=="revise":
        body=step(job,"revise" if stage=="recheck" else "draft")["output"]
        pf=job["preflight"]
        content["objective"]=adjudication.measure(body,pf["bounds"],pf["avoid"])
        content["allowedRefs"]=[e["ref"] for e in job["evidence"]]
        content["lines"]=[dict(line=i,text=t) for i,t in numbered(body).items()]
        content["naturalContext"]=natural.context(body,job["spec"]["goal"],pf,targets(job) if stage=="revise" else [])
        if pf.get("objectRule"):
            content["objectTrace"]=correction.trace(body,pf["objectRule"])
        content["candidate"].pop("revise" if stage=="recheck" else "draft",None)
        if stage=="revise":
            content["candidate"]={}
            content.update(targets=[edit_scope.local_target(t) for t in targets(job)],editBudget=edit_budget(body))
            hint,available=recovery(job)
            length=next((t for t in targets(job) if t["kind"]=="length"),None)
            if length and content["objective"]["lengthState"]=="long":
                plan=safeguards(job,body)
                content["compression"]=plan
                validate=_validator(job,plan)
                for candidate in plan["candidates"]:
                    sample=dict(id=length["id"],line=candidate["line"],before=candidate["quote"],after="")
                    if sample in available:
                        continue
                    try:
                        validate([sample])
                    except ValueError:
                        continue
                    plan["example"]=sample
                    break
            if hint:
                content["retryHint"]=hint
            if available:
                content["reusableEdits"]=repair.options(available)
        elif stage=="recheck":
            if job.get("reviewRetry"):
                content["citationReminder"]=("请独立复查所有项目，逐条复制本稿 lines 中可连续找到的原句。"
                    "前章引文仅供对照。没有本稿引文的疑点写进 summary，不能拼接或改写原句。")
            content["followUp"]=[{k:r[k] for k in ("id","title","line","reason","fix","rule","evidence","requirement") if k in r}
                                 for r in targets(job)]
        else:
            content["followUp"]=[]


def decode(raw):
    try:
        result=json.loads(re.sub(r"\A\x60{3}(?:json)?\s*|\s*\x60{3}\Z","",raw.strip(),flags=re.I))
    except (ValueError,RecursionError):
        raise ValueError("回复须为完整 JSON，已保留此前各步") from None
    require(isinstance(result,dict),"请提交一个 JSON 对象")
    return result


def check_rows(items,expected,lines,model):
    require(isinstance(items,list) and len(items)<=32,"checks 应为数组，最多 32 项")
    result=[]
    ids={r["id"] for r in expected}
    require(all(isinstance(x,dict) and isinstance(x.get("id"),str) and x["id"] in ids for x in items),
            "复核清单含未知编号")
    for source in expected:
        key=source["id"]
        rows=[r for r in items if r["id"]==key]
        info=dict(id=key,title=source["title"])
        try:
            require(len(rows)==1,"未逐项返回或编号重复")
            row=rows[0]
            state=row.get("state")
            require(set(row)=={"id","state","line","quote","reason","fix"} and state in ("ok","issue","uncertain"),
                    "核对项字段或状态不正确")
            line,quote=row["line"],row["quote"]
            if state!="uncertain" or line is not None or quote!="":
                require(type(line) is int and isinstance(quote,str) and 0<len(quote)<=160 and voice.words(quote)
                        and quote in lines.get(line,""),"引文与行号不符")
            fix=creator.text(row["fix"],300,"修改办法") if state=="issue" else ""
            info.update(state=state,line=line,quote=quote,reason=creator.text(row["reason"],400,"核对理由"),fix=fix)
        except ValueError as exc:
            if not model:
                raise
            info.update(state="unverified",reason=str(exc))
        result.append(info)
    return result


def distance(body,bounds):
    if not bounds:
        return 0
    n=creator.measure(body)
    return max(0,bounds[0]-n,n-bounds[1])


def actions(job,review,body):
    pf=job["preflight"]
    result=[]
    lines=numbered(body)
    def add(kind,title,line,quote,reason,fix,**extra):
        if len(result)>=12:
            return
        if line is not None and (not voice.words(quote) or len(quote)>320 or
                                 lines.get(line,"").count(quote)!=1 or lines[line].find(quote)!=lines[line].rfind(quote)):
            return
        if line and any((a["line"],a["quote"])==(line,quote) for a in result):
            return
        result.append(dict(id="T"+str(len(result)+1),kind=kind,title=title,line=line,quote=quote,
                           reason=reason,fix=fix,**extra))
    for bad,name in pf["avoid"].items():
        for line,s in lines.items():
            if bad in s:
                add("name","统一称呼",line,bad,"作者指定本稿禁用「"+bad+"」","替换为"+name,replacement=name)
    for item in creator.conflicts(review):
        quote=item["quote"]
        if body.find(quote)==body.rfind(quote) and "\n" not in quote:
            add("fact","档案冲突",body.count("\n",0,body.index(quote))+1,quote,
                item["reason"],item["fix"],evidence=item["evidence"])
    for item in correction.corrections(job,review,body):
        add("object",pf["objectRule"]["name"]+" · 状态衔接",rule="G1",**item)
    for part in review.get("parts",[]):
        if not any(t["line"]==part["line"] for t in result):
            add("goal","本章硬性要求",part["line"],part["quote"],part["requirement"],part["fix"],
                rule="G1",requirement=part["requirement"])
    for row in review["checks"]:
        if row["state"]!="issue" or not row["id"].startswith("C"):
            continue
        if any(t["kind"]=="name" and t["line"]==row["line"] and t["quote"] in row["quote"]
               and t["replacement"]==row["title"] for t in result):
            continue
        add("constraint",row["title"]+" · 本章条件",row["line"],row["quote"],row["reason"],row["fix"],rule=row["id"])
    if distance(body,pf["bounds"]):
        low,high=pf["bounds"]
        add("length","正文篇幅",None,"",f"实测 {creator.measure(body)} 字符",f"调整到 {low} 至 {high} 字符")
    if pf["polish"]:
        for row in review["readings"]:
            if row.get("fix"):
                add("literary",row["title"],row["line"],row["quote"],row["reason"],row["fix"])
        for note in natural.compare(body,body,job["spec"]["goal"],pf):
            if note.get("anchor") and not any(t["line"]==note["line"] for t in result):
                add("literary",note["title"],note["line"],note["anchor"],note["reason"],note["fix"],
                    echo=note["topic"])
    # Append after the existing targets so that earlier patches keep their target numbers.
    for site in review.get("sites",[]):
        parent=next((t for t in result if t.get("rule")==site["rule"] and not t.get("secondary")),None)
        if not parent or any(t["line"]==site["line"] and edit_scope.overlap(
                lines[site["line"]],site["quote"],t["quote"]) for t in result):
            continue
        add("constraint",parent["title"]+" · 关联原句",site["line"],site["quote"],
            "同一人物约束的另一处已定位原句。",site["fix"],rule=site["rule"],secondary=True)
    return result


def audit(job,stage,raw,model):
    from . import semantic
    obj=decode(creator.text(raw,28000,"闭环复核"))
    checks=obj.pop("checks",[])
    readings,diagnostic=semantic.unpack(obj,model)
    has_events="events" in obj
    events=obj.pop("events",None)
    parts=obj.pop("parts",[]) if stage=="audit" else []
    sites=obj.pop("sites",None) if stage=="audit" else None
    report=creator.validate(job,stage,json.dumps(obj,ensure_ascii=False),model=model)
    body=job["steps"][-1]["output"]
    adjudication.screen_conflicts(body,report["issues"])
    lines=numbered(body)
    expected=job["preflight"]["rules"]+(targets(job) if stage=="recheck" else [])
    report["checks"]=check_rows(checks,expected,lines,model)
    report["readingDiagnostic"]=diagnostic
    report["readings"],_=semantic.validate(readings,lines,model=model)
    if has_events:
        report["events"]=event_review.validate(events,lines,model)
    if stage=="audit":
        report["parts"],report["invalidParts"]=correction.split(parts,job["spec"]["goal"],report,lines,model)
        report["sites"],report["invalidSites"]=edit_scope.secondary(sites,report["checks"],lines)
        valid_sites=report["sites"]
        report["targets"]=actions(job,report,body)
        approved={(t["line"],t["quote"]) for t in report["targets"] if t.get("secondary")}
        report["sites"]=[s for s in report["sites"] if (s["line"],s["quote"]) in approved]
        report["invalidSites"]+=len(valid_sites)-len(report["sites"])
    return report


def recovery(job,detail=None):
    """Rebuild suggestions from this draft. Checkpoint messages and replacement text are never trusted."""
    detail=job.get("repairFailure") if detail is None else detail
    if not isinstance(detail,dict):
        return None,[]
    body=step(job,"draft")["output"]
    rules=targets(job)
    state=adjudication.measure(body,job["preflight"]["bounds"])["lengthState"]
    hint=edit_scope.retry_hint(detail,rules,state)
    if not hint:
        return None,[]
    available=repair.restore(body,rules,detail.get("reserve"),_validator(job))
    return hint,available


def restored_failure(job,detail):
    hint,available=recovery(job,detail)
    if not hint:
        return None
    safe=dict(code=hint["code"],target=hint["target"],line=hint["attempted"],
              expected=next((t["line"] for t in targets(job) if t["id"]==hint["target"]),None))
    if available:
        saved=detail["reserve"]
        safe["reserve"]=dict(slots=saved["slots"],stamp=saved["stamp"])
    return safe


def _validator(job,plan=None):
    """Reuse the same protection plan for bounded candidate screening."""
    def validate(rows):
        nonlocal plan
        if plan is None:
            plan=safeguards(job,step(job,"draft")["output"])
        result=_apply(job,rows,protect=True,plan=plan)
        creator.check_body("revise",result["output"])
        creator.guard_proposals(job,result)
        return result
    return validate


def revise(job,raw,*,retry=False,protect=True,replay=False):
    """Only a complete, independently checked batch can advance the task."""
    rows=[]
    try:
        obj=decode(creator.text(raw,24000,"局部修订"))
        if (set(obj) not in ({"edits"},{"edits","reuse"}) or not isinstance(obj["edits"],list)
                or len(obj["edits"])>12 or (replay and "reuse" in obj)):
            raise edit_scope.Rejected("format","局部修订须提交 edits 数组，最多 12 处")
        keys=obj.get("reuse",[])
        selected=repair.select(keys,recovery(job)[1]) if "reuse" in obj else []
        if len(selected)+len(obj["edits"])>12:
            raise edit_scope.Rejected("format","复用和新改动合计最多 12 处")
        rows=selected+obj["edits"]
        try:
            result=_apply(job,rows,protect=protect or bool(selected),replay=replay)
        except edit_scope.Rejected as exc:
            if not retry or exc.detail["code"]!="scope":
                raise
            fixed=edit_scope.retry_ids(dict(edits=rows),targets(job))
            if not fixed:
                raise
            patch,mapping=fixed
            rows=decode(patch)["edits"]
            result=_apply(job,rows,protect=protect or bool(selected),replay=replay)
            result["localRetry"]=mapping
        if selected:
            result["reusedEdits"]=[dict(index=i,key=k,**repair.summary(selected[i])) for i,k in enumerate(keys)]
        return result
    except edit_scope.Rejected as exc:
        if retry and not replay and rows:
            saved=repair.reserve(step(job,"draft")["output"],targets(job),rows,_validator(job))
            if saved:
                exc.detail["reserve"]=saved
        raise
    except ValueError as exc:
        raise edit_scope.Rejected("format",str(exc)) from exc


def _apply(job,rows,*,protect,plan=None,replay=False):
    """Validate the entire patch against one immutable draft before applying any part."""
    body=step(job,"draft")["output"]
    if not rows:
        return dict(output=body,edits=[],skipped=True)
    allowed={r["id"]:r for r in targets(job)}
    lines=body.split("\n")
    spans=[]
    bounds=job["preflight"]["bounds"]
    cost=0
    length_target=None
    length_line=None
    canonical,converted,envelopes=[],[],[]
    cuts=[]
    limit=edit_budget(body)
    size=creator.measure(body)
    for row in rows:
        if not (isinstance(row,dict) and set(row)=={"id","line","before","after"} and
                isinstance(row["id"],str) and row["id"] in allowed):
            raise edit_scope.Rejected("format","修订编号或字段无效")
        target=allowed[row["id"]]
        line,old,new=row["line"],row["before"],row["after"]
        if not (type(line) is int and 1<=line<=len(lines) and
                all(isinstance(v,str) and len(v)<=320 and not re.search(r"[\x00-\x1f\x7f\x85\u2028\u2029]",v)
                    for v in (old,new)) and old.strip() and old!=new):
            raise edit_scope.Rejected("validation","每处须为有效的单行局部改动",target,line)
        source=lines[line-1]
        start=source.find(old)
        end=start+len(old)
        if start<0 or source.rfind(old)!=start:
            raise edit_scope.Rejected("anchor","原字在指定行缺失或不唯一",target,line)
        if any(i==line and start<b and end>a for i,a,b in envelopes):
            raise edit_scope.Rejected("overlap","修订位置重叠",target,line)
        envelopes.append((line,start,end))
        if target["kind"]!="name":
            if old.strip()==body.strip():
                raise edit_scope.Rejected("validation","局部修订不能替换整稿",target,line)
            for bad in job["preflight"]["avoid"]:
                pos=source.find(bad,max(0,start-len(bad)+1))
                if 0<=pos<end:
                    raise edit_scope.Rejected("validation","请单独使用称呼目标修改禁用称呼",target,line)
        if target["kind"]=="length":
            length_target,length_line=target,line
            if any(t["line"]==line and edit_scope.overlap(source,old,t["quote"]) for t in allowed.values()):
                raise edit_scope.Rejected("overlap","篇幅改动覆盖其他目标，请单独使用对应编号",target,line)
            if size>bounds[1]:
                if new:
                    if replay:
                        raise edit_scope.Rejected("rewrite","断点篇幅删减必须保留标准删除格式",target,line)
                    old=repair.deletion(source,old,new,target,line)
                    new=""
                    start=source.index(old)
                    end=start+len(old)
                    row=dict(row,before=old,after="")
                    converted.append(dict(index=len(canonical),**repair.summary(row)))
                cuts.append((line,start,end))
                cost+=len(old)
            else:
                if not (new.startswith(old) or new.endswith(old)):
                    raise edit_scope.Rejected("expand","篇幅不足时只允许补写",target,line)
                cost+=len(new)-len(old)
        else:
            if line!=target["line"] or old not in target["quote"]:
                raise edit_scope.Rejected("scope","改动超出获准引文范围",target,line)
            if target["kind"]=="name" and (old!=target["quote"] or new!=target["replacement"]):
                raise edit_scope.Rejected("validation","只允许改为指定称呼",target,line)
            cost+=max(len(old),len(new))
        if cost>limit:
            raise edit_scope.Rejected("budget","改动量超过局部修订上限，请缩小范围",target,line)
        canonical.append(row)
        spans.append((line,start,end,new))
    for n,a,b,new in sorted(spans,reverse=True):
        s=lines[n-1]
        lines[n-1]=s[:a]+new+s[b:]
    result="\n".join(lines)
    if not result.strip() or len(result)>24000 or result==body:
        raise edit_scope.Rejected("validation","修订结果为空、未改变或超出容量",target,line)
    gap=distance(body,bounds)
    remaining=distance(result,bounds)
    if remaining>gap or (length_target and remaining>=gap):
        raise edit_scope.Rejected("sizing","修改导致篇幅偏差扩大，或篇幅修订未改善",
                                  length_target or target,length_line or line)
    if cuts and (protect or converted):
        problem=protection.unsafe(body.split("\n"),lines,cuts,plan or safeguards(job,body))
        if problem:
            line,reason=problem
            raise edit_scope.Rejected("protected",reason+"，整批未采用。请改选冗余解释或重复交代",length_target,line)
    output=dict(output=result,edits=canonical,cost=cost)
    if converted:
        output["normalizedCuts"]=converted
    return output


def adjudicate(job,status,stage):
    body=step(job,stage).get("output","")
    report=step(job,"audit" if stage=="draft" else "recheck").get("output",{})
    pf=job["preflight"]
    return adjudication.classify(body,report,pf["bounds"] if body else None,pf["avoid"],
        status.get("continuityChecks",{}).get(stage,{}).get("issues",[]),
        status.get("proseReports",{}).get(stage,{}).get("findings",[]))


def evaluate(job,status):
    original=step(job,"draft").get("output","")
    patch=step(job,"revise")
    changed=bool(patch and not patch.get("skipped"))
    final=patch["output"] if changed else original
    review=step(job,"recheck").get("output",{})
    checks={c["id"]:c for c in review.get("checks",[])}
    first_pass=adjudicate(job,status,"draft")
    last_pass=adjudicate(job,status,"revise") if changed else first_pass
    current=[r["text"] for r in last_pass["items"]]
    before,after=original.split("\n"),final.split("\n")
    trace=correction.trace(final,job["preflight"].get("objectRule")) if final else None
    notes=natural.compare(original,final,job["spec"]["goal"],job["preflight"]) if final else []
    if trace and not trace["valid"]:
        current.append(trace["name"]+" · 未确认唯一且符合要求的状态变化")
    diff=[dict(line=i+1,before=before[i] if i<len(before) else "",after=after[i] if i<len(after) else "")
          for i in range(max(len(before),len(after)))
          if i>=min(len(before),len(after)) or before[i]!=after[i]]
    outcomes=[]
    for target in targets(job):
        key,kind,line=target["id"],target["kind"],target["line"]
        row=checks.get(key,{})
        reason=row.get("reason","尚未复核")
        ok=row.get("state")=="ok"
        if kind=="length":
            local=not distance(final,job["preflight"]["bounds"])
        else:
            local=(target["quote"] not in (after[line-1] if line<=len(after) else "") and
                   ("edits" not in patch or any(e["id"]==key for e in patch["edits"])))
            if kind=="name":
                local=local and target["quote"] not in final and line<=len(after) and target["replacement"] in after[line-1]
            if kind in ("constraint","object","goal"):
                local=local and checks.get(target["rule"],{}).get("state")=="ok"
            if kind=="object":
                local=local and trace is not None and trace["valid"]
                if target.get("staleLocation"):
                    local=local and target["staleLocation"] not in after[line-1]
            if kind=="fact":
                local=local and bool(review) and not any(set(x["evidence"]) & set(target["evidence"])
                                                         for x in creator.conflicts(review))
            if target.get("echo"):
                local=local and not any(n["line"]==line and n["topic"]==target["echo"] for n in notes)
        if changed and not local:
            reason="未确认对应修改或仍有冲突。"+reason
        outcomes.append(dict(id=key,title=target["title"],resolved=bool(changed and ok and local),reason=reason))
    readings=status.get("cognitiveReports",{})
    safety={}
    if step(job,"audit"):
        plan=safeguards(job,original,readings.get("draft"))
        safety=protection.inspect(before,after,plan,readings) if changed else dict(plan,findings=[])
    quality=adjudication.compare(before,after,first_pass,last_pass,changed,outcomes,bool(review),
                                 cognition=readings,protection=safety)
    current.extend(quality["structural"])
    unauthorized=[]
    if changed:
        # A second review cannot silently dismiss an earlier uncertainty or a failed citation.
        remaining={(r["group"],r["key"]) for r in last_pass["items"]}
        matched={a["previous"] for a in quality["attribution"]}
        for item in first_pass["items"]:
            if item["group"] in ("question","protocol","unknown") and (item["group"],item["key"]) not in remaining and item["key"] not in matched:
                current.append("初审留给作者 · "+item["text"])
        first=step(job,"audit")["output"]
        addressed={t["quote"] for t in targets(job) if t["kind"]=="fact"}
        for item in creator.conflicts(first):
            flag=adjudication.LABELS["conflict"]+" · "+item["quote"][:100]
            if item["quote"] not in addressed:
                unauthorized.append(item["quote"])
                if flag not in current:
                    current.append("初审未授权修改 · "+flag)
    current.extend(n["message"] for n in safety.get("findings",[]) if n["level"]!="block")
    levels=adjudication.levels(first_pass,last_pass,quality,notes,trace,outcomes,unauthorized)
    reading=status.get("cognitiveReports",{}).get("revise" if changed else "draft",{})
    for link in reading.get("prerequisites",[]):
        if link["state"]=="待核":
            text=f"第 {link['after']['line']} 行 · {link['topic']} · {link['reason']}"
            levels["review"].append(text)
            current.append(text)
    initial=step(job,"audit").get("output",{})
    if initial.get("invalidSites"):
        warning="有未核准的关联原句，请复读初审意见。"
        levels["review"].append(warning)
        current.append(warning)
    event_result=event_review.reconcile(review if changed else initial,trace,final)
    first_reading=event_result
    if changed:
        first_reading=event_review.reconcile(initial,correction.trace(original,job["preflight"].get("objectRule")),original)
        event_review.keep_unresolved(first_reading,event_result,final)
    for item in event_result["notes"]:
        detail=(f"第 {item['line']} 行 · " if item.get("line") else "")+item["text"]
        levels[item["level"]].append(detail)
        current.append(detail)
    if not step(job,"audit"):
        verdict="待初审" if original else "待试写"
    elif not outcomes:
        verdict="有待核项，未自动修改" if current else "初审结束，无可执行修改"
    elif not changed:
        verdict="未提交修改，交作者判断" if patch else "待局部修订"
    elif not review:
        verdict="待复核"
    elif current or notes or not all(o["resolved"] for o in outcomes):
        verdict="已复核，仍有待核项"
    else:
        verdict="修订目标已逐项复核"
    hint,available=recovery(job) if job.get("repairFailure") and not patch else (None,[])
    return dict(verdict=verdict,changes=diff,outcomes=outcomes,flags=current,newFlags=quality["newFlags"],
                retryHint=hint,reusableEdits=repair.options(available),**repair.annotations(patch),
                levels=levels,naturalNotes=notes,eventReview=event_result,initialEvents=first_reading,
                initialRuling=first_pass,ruling=last_pass,quality=quality,objectTrace=trace,unauthorized=unauthorized,
                limit=edit_budget(original) if original else 0,cost=patch.get("cost"),
                localRetry=patch.get("localRetry",[]),excludedSites=initial.get("invalidSites",0))
