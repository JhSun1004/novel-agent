"""Read-only adjudication. Only local measurements can assert objective violations."""
import re
from collections import Counter
from . import attribution as trace

LABELS={"objective":"实测不符","conflict":"有依据的冲突","question":"推断待核",
        "suggestion":"文学建议","unknown":"依据不足","protocol":"审稿格式或引用异常"}
GUIDE=(
    "objective 为程序实测，按含标点、不含空白计数。篇幅以 objective.characters 和 lengthState 为准，"
    "不得重估、怀疑未统计或把篇幅报为剧情错误。"
    "档案编号只能从本次 evidence 的 ref 选择。G、C、T 开头的编号永远不是档案引用。"
    "引用编号不合法的意见会被隔离。保留人物猜测、误信和有意隐瞒，叙述未交代的部分只可列为疑点。"
)
LOOP_GUIDE=(
    "G1 只核对情节、叙事和结构等非篇幅目标，即使篇幅未达标也单独判断这些目标。"
    "G/C/T 的违例只写在 checks，不得再写入 issues。没有可用档案时不得报告 conflict。"
    "followUp 是原稿中待复查的问题，须说明当前稿如何解决，不能当成当前稿的事实。"
    "对照修改处的前因与后果，检查人物动作是否中断，伏笔、物件和必要回应有无被删掉。"
    "若疑点涉及多处，在 reason 中注明第几行及相关短引文，尤其是动作的起点和后果。不要编造行号。"
    "引文重复时在 reason 给出目标行号或唯一的较长原句，区分计划、书面记录和实际行动。"
)


def measure(body,bounds=None,avoid=None):
    size=sum(not c.isspace() for c in body)
    state="unspecified"
    if bounds:
        state="short" if size<bounds[0] else "long" if size>bounds[1] else "ok"
    return dict(characters=size,lines=len(body.split("\n")),bounds=bounds,lengthState=state,
                forbidden=[dict(text=word,count=body.count(word)) for word in (avoid or {}) if word in body])


def screen_conflicts(body,items):
    """Do not authorize an archive rewrite solely on quoted speech, guesses or hearsay."""
    lines=body.split("\n")
    for item in items:
        if item["kind"]!="conflict":
            continue
        quote=item["quote"]
        line=lines[item["line"]-1] if item.get("line") else body
        start=line.find(quote)
        if start<0 or start!=line.rfind(quote):
            why="引文缺失或有多个位置"
        else:
            prefix=line[:start]
            sentence=re.split(r"[。！？!?\n]",prefix)[-1]+quote
            if (any(prefix.count(a)>prefix.count(b) for a,b in (("“","”"),("「","」"),("『","』"))) or
                    prefix.count('"')%2 or re.search('[“”「」『』"]',quote)):
                why="涉及人物原话"
            elif re.search("如果|假如|假设|要是|以为|猜测|我猜|也许|或许|说不定|听说|据说|传闻|梦见|仿佛|好像|可能是",sentence):
                why="涉及假设、推测或转述"
            else:
                continue
        item.update(kind="question",reportedKind="conflict",hold=why,
                    reason=why+"，保留给作者核对。模型原判断为冲突。"+item["reason"])


def classify(body,report,bounds=None,avoid=None,continuity=(),prose=()):
    """Keep a stable identity separate from the reviewer's wording and severity."""
    facts=measure(body,bounds,avoid)
    rows=[]
    lines=body.split("\n")
    def put(group,key,text,line=None,refs=()):
        rows.append(dict(group=group,key=key,text=text,line=line,refs=list(refs)))
    if facts["lengthState"] in ("short","long"):
        put("objective","length","正文篇幅超出目标范围")
    for hit in facts["forbidden"]:
        put("objective","name/"+hit["text"],"仍有禁用称呼「"+hit["text"]+"」")
    for row in report.get("issues",[]):
        if row.get("decision","open")!="open":
            continue
        key=row["kind"]
        refs=row.get("evidence",row.get("refs",[]))
        quote=row["quote"]
        reason=row.get("reason","")
        place=trace.locate(lines,quote,reason,row.get("line"))
        location=""
        if place["ambiguous"]:
            location=" · 定位待核"
        elif len(place["candidateLines"])>1:
            location=f" · 第 {place['line']} 行"
        put(key,"/".join([key,*sorted(refs),quote])+location,row.get("title",LABELS[key])+" · "+quote[:100]+location,refs=refs)
        rows[-1].update(quote=quote,reason=reason,**place)
    if report.get("invalidParts"):
        put("protocol","parts",f"隔离了 {report['invalidParts']} 条无效的目标分项")
    for row in report.get("excluded",[]):
        put("protocol","excluded/"+str(row["index"]),f"意见 {row['index']} · "+row["error"],
            row.get("line"),row.get("refs",[]))
    for row in report.get("checks",[]):
        if row["state"]=="ok":
            continue
        group={"issue":"conflict","uncertain":"unknown","unverified":"protocol"}[row["state"]]
        put(group,"rule/"+row["id"],row["id"]+" "+row["title"]+" · "+row["reason"],row.get("line"))
    absent=[]
    for row in report.get("readings",[]):
        if row["state"] in ("missing","excluded"):
            put("protocol","reading/"+row["key"],row["title"]+" · 缺项或引文未通过校验")
            if row["state"]=="missing":
                rows[-1]["level"]="review"
        elif row["state"]=="insufficient":
            absent.append(row["title"])
        elif row.get("fix") and "spec" not in report:
            put("suggestion","style/"+row["key"],row["title"]+" · "+row["quote"],row["line"])
    for group,local in (("question",continuity),("suggestion",prose)):
        for item in local:
            put(group,"local/"+item["title"]+"/"+item["quote"],item["title"]+" · "+item["quote"][:80],
                item["line"],item.get("refs",[]))
            rows[-1]["quote"]=item["quote"]
    for item in rows:
        item.setdefault("level",{"question":"review","suggestion":"literary"}.get(item["group"],"block"))
    counts=Counter(r["group"] for r in rows)
    return dict(objective=facts,items=rows,groups=[dict(key=k,title=v,count=counts[k]) for k,v in LABELS.items()],
                insufficient=absent,formatValid=not counts["protocol"],uncertain=bool(counts["unknown"]),
                readingDiagnostic=report.get("readingDiagnostic"),
                coreValid=not any(r["group"]=="protocol" and not r["key"].startswith("reading/")
                                  for r in rows) and not any(x["state"]=="excluded" for x in report.get("readings",[])))


def related(a,b):
    """A different excerpt can describe the same question. Never merge rules or unrelated refs."""
    if a["group"]!=b["group"] or a["group"]!="question" or a["line"]!=b["line"] or not a["line"]:
        return False
    if sorted(a["refs"])!=sorted(b["refs"]) or any(x["key"].startswith("local/") for x in (a,b)):
        return False
    x,y=a.get("quote",""),b.get("quote","")
    if min(len(x),len(y))>=4 and (x in y or y in x):
        return True
    clock=r"[零一二三四五六七八九十两\d]+点|[0-2]?\d[:：]\d\d"
    return bool(re.search(clock,x) and re.search(clock,y) and
                set(re.findall(clock,a.get("reason",""))) & set(re.findall(clock,b.get("reason",""))))


def original_context(item,before,after):
    return not trace.evidence(item,None,before,after,trace.modifications(before,after))["impactLines"]


def compare(before,after,old,current,changed,outcomes,completed,*,cognition=None,protection=None):
    """A warning changing wording is not a new defect. Unknowns never constitute a pass."""
    pending=list(old["items"])
    added,attribution,risks=[],[],[]
    edits=trace.modifications(before,after) if changed else {}
    # Match exact identities first, then subquotes. A new question on unedited evidence
    # stays visible without being counted as damage. A conflict always blocks promotion.
    for item in sorted(current["items"],key=lambda x:not any(x["key"]==p["key"] for p in old["items"])):
        if not changed:
            break
        prior=next((p for p in pending if (item["group"],item["key"])==(p["group"],p["key"])
                    and (item["group"]!="question" or p["line"]==item["line"])),None)
        prior=prior or next((p for p in pending if related(p,item)),None)
        if not prior and item["group"]=="question":
            candidates=[p for p in pending if trace.cross(p,item)]
            if len(candidates)==1:
                prior=candidates[0]
        gap=trace.prior_gap(item,cognition or {}) if item["group"]=="question" else None
        if prior:
            pending.remove(prior)
        if item["group"] not in ("conflict","question"):
            if not prior:
                added.append(item)
            continue
        if item["group"]=="question":
            detail=trace.evidence(item,prior,before,after,edits,gap)
            affected=bool(detail["impactLines"])
            if gap:
                detail["priorEvidence"]=gap
        else:
            detail=dict(lines=[item["line"]] if item["line"] else [],editedLines=[],impactLines=[],
                        basis="按同一规则或档案依据复查" if prior else "复核报告了新的硬性冲突")
            affected=not prior
        original_gap=detail.get("eventEvidence",{}).get("priorGap")
        if not prior and not gap and not original_gap:
            added.append(item)
        state=("定位证据不足" if item.get("ambiguous") else "可能与改动有关" if affected else "持续存在" if prior else
               "原稿已有疑点" if gap or original_gap else "复核新发现")
        if affected:
            risks.append(item["text"])
            if prior or gap:
                added.append(item)
        attribution.append(dict(state=state,text=item["text"],line=item["line"],previous=prior["key"] if prior else None,
                                previousLine=prior["line"] if prior else gap["after"]["line"] if gap else None,
                                level="block" if affected or item["group"]=="conflict" else "review",**detail))
    previous,current_facts=old["objective"],current["objective"]
    def gap(m):
        if not m["bounds"]:
            return 0
        lo,hi=m["bounds"]
        return max(lo-m["characters"],m["characters"]-hi,0)
    regression=[]
    if changed:
        if gap(current_facts)>gap(previous):
            regression.append("篇幅偏差扩大")
        initial={x["text"]:x["count"] for x in previous["forbidden"]}
        for hit in current_facts["forbidden"]:
            if hit["count"]>initial.get(hit["text"],0):
                regression.append("新增禁用称呼「"+hit["text"]+"」")
    warnings=[]
    if changed:
        deleted=[i+1 for i,s in enumerate(before) if s.strip() and (i>=len(after) or not after[i].strip())]
        if deleted:
            warnings.append("整行删空，请核对动作与铺垫 · "+ "、".join(map(str,deleted[:12])))
        for a,b in (("“","”"),("「","」"),("『","』")):
            def imbalance(lines):
                return abs(sum(t.count(a)-t.count(b) for t in lines))
            if imbalance(after)>imbalance(before):
                warnings.append("引号配对需核对 · "+a+b)
        if any(re.search("“|「|『",s) for s in before) and not any(re.search("“|「|『",s) for s in after):
            warnings.append("原有直接引语全部消失，请核对人物回应")
    findings=(protection or {}).get("findings",[])
    warnings.extend(note["message"] for note in findings if note["level"]=="block")
    clear=completed and not regression and not risks and not warnings
    resolved=sum(bool(x["resolved"]) for x in outcomes)
    if not changed:
        assessment="没有两版可比较"
    elif not completed:
        assessment="等待复核"
    elif regression:
        assessment="新增实测问题"
    elif risks or warnings:
        assessment="存在新的内容风险，需对读"
    elif resolved!=len(outcomes) or any(r["group"] in ("objective","conflict") for r in current["items"]):
        assessment="仍有未解决的问题"
    elif findings:
        assessment="修订目标已核对，仍有表达或叙事变化待对读"
    elif not old["formatValid"] or not current["formatValid"] or current["uncertain"]:
        assessment="未发现新增实测问题，审稿仍需核对"
    else:
        assessment="目标已核对，未发现新增实测问题"
    return dict(assessment=assessment,resolved=resolved,total=len(outcomes),
                unchanged=sum(a==b and bool(a.strip()) for a,b in zip(before,after)),
                originalLines=sum(bool(t.strip()) for t in before),regressions=regression,
                risks=risks,structural=warnings,checked=bool(clear and changed),attribution=attribution,
                protection=protection or {},
                coreValid=old["coreValid"] and current["coreValid"],
                formatValid=old["formatValid"] and current["formatValid"],uncertain=current["uncertain"],
                newFlags=[x["text"] for x in added if x["group"] in ("objective","question","conflict")]+warnings)


def levels(first,last,quality,notes,trace,outcomes,unauthorized):
    """Separate blocking checks from questions and optional style work, retaining earlier holds."""
    groups={"block":[],"review":[],"literary":[]}
    def add(level,text):
        if text not in groups[level]:
            groups[level].append(text)
    for row in last["items"]:
        add("block" if row["text"] in quality["risks"] else row["level"],row["text"])
    seen={r["key"] for r in last["items"]}|{x["previous"] for x in quality["attribution"]}
    for row in first["items"]:
        if row["key"] in seen:
            continue
        if row["group"]=="protocol":
            add(row["level"],"初审 · "+row["text"])
        elif row["group"] in ("question","unknown"):
            add("review","初审 · "+row["text"])
    for text in quality["regressions"]+quality["structural"]:
        add("block",text)
    for note in quality.get("protection",{}).get("findings",[]):
        add(note["level"],note["message"])
    for quote in unauthorized:
        add("block","未获准修改的事实冲突 · "+quote[:100])
    for target in outcomes:
        if not target["resolved"]:
            add("block",target["id"]+" 未确认解决 · "+target["title"])
    if trace and not trace["valid"]:
        add("block",trace["name"]+" · "+(trace.get("lockProblem") or "状态变化未确认"))
    for note in notes:
        add("literary",f"第 {note['line']} 行 · "+note["reason"])
    return groups
