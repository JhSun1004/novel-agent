"""Split explicit requirements into locally bounded actions. Never grant a whole goal as an edit."""
import re
from . import adjudication, continuity, storage
from .ledger import require

RULE=(
    "若 G1 明确违背目标中以必须、不得、严禁、禁止、只能或务必开头的硬性要求，可在顶层另加 parts 数组，"
    "每项只含 requirement（从该词起逐字引用目标中的一条完整分句）、line、quote、fix。"
    "最多四项，仅列能定位、具体且必要的最小修改，不列篇幅、风格、推断。没有则省略。"
    "objectRule 中明确限定的物件动作由程序另行检查。"
)
HARD=re.compile(r"(?:必须|不得|严禁|禁止|只能|务必).{2,97}")


def contract(goal):
    match=re.search(r"(?:^|[。；，\n])\s*([\w·]{2,14}?)(?:的)?状态只(?:能)?改变一(?:次|回)",goal)
    if match:
        rule=dict(name=match[1],standalone="独立成句" in goal)
        target=storage.requested(goal,rule["name"])
        if target:
            rule["lockIn"]=target
        return rule
    return None


def split(raw,goal,review,lines,model):
    requirements={s.strip() for s in re.split("[。；，！？\n]",goal) if HARD.fullmatch(s.strip())}
    issue=next((s for s in review["checks"] if s["id"]=="G1" and s["state"]=="issue"),None)
    valid=[]
    if not isinstance(raw,list) or len(raw)>4:
        require(model,"parts 应为最多 4 项的数组")
        return [],1
    for entry in raw:
        try:
            require(issue and isinstance(entry,dict) and set(entry)=={"requirement","line","quote","fix"},
                    "分项修改须有可定位的 G1 违例")
            clause,line,quote,fix=(entry[k] for k in ("requirement","line","quote","fix"))
            require(isinstance(clause,str) and clause in requirements and not re.search("字数|篇幅|风格|字以内|不超过",clause),
                    "须引用本章明确的硬性要求")
            require(type(line) is int and isinstance(quote,str) and 0<len(quote)<=160 and
                    re.search(r"\w",quote) and lines.get(line,"").count(quote)==1 and
                    isinstance(fix,str) and 0<len(fix.strip())<=300 and "\0" not in fix,"修改位置或改法无效")
            # Require the verified offending line or a line explicitly linked by the G1 reviewer.
            require((line==issue["line"] and (quote in issue["quote"] or issue["quote"] in quote))
                    or (line!=issue["line"] and re.search(rf"第\s*{line}\s*行",issue["fix"]+issue["reason"])
                        and quote in issue["fix"]+issue["reason"]),
                    "分项不在 G1 指定的行中")
            probe=dict(kind="conflict",quote=quote,reason=clause)
            adjudication.screen_conflicts(lines[line],[probe])
            require(probe["kind"]=="conflict","推测和人物原话只作待核项")
            valid.append(entry)
        except ValueError:
            if not model:
                raise
    return valid,len(raw)-len(valid)


def standalone(line,text):
    return bool(re.search(r"(?:^|[。！？!?])\s*"+re.escape(text)+r"\s*(?:[。！？!?]|$)",line))


def trace(body,rule):
    if not rule:
        return None
    name=rule["name"]
    lines=body.split("\n")
    changes=[]
    for i,event in continuity.events(body):
        if not event or event["kind"]!="物件" or event["name"]!=name:
            continue
        if event["action"] in ("仍存放","持有","使用","随身收存"):
            continue
        changes.append(dict(event,line=i,standalone=standalone(lines[i-1],event["text"])))
    single=len(changes)==1
    result=dict(name=name,changes=changes,valid=single and bool(changes[0]["actor"]) and changes[0]["action"]!="放下" and
                (not rule["standalone"] or changes[0]["standalone"]))
    if rule.get("lockIn"):
        problem=storage.confirm(body,changes[0] if single else None,rule["lockIn"])
        result.update(lockIn=rule["lockIn"],lockProblem=problem,valid=result["valid"] and not problem)
    return result


def phrase(line,word,extended=False):
    """Return the narrative clause, stopping before dialogue and unrelated sentences."""
    start=line.find(word)
    if start<0 or start!=line.rfind(word):
        return ""
    left=max([line.rfind(ch,0,start) for ch in "。！？；：“”「」"])+1
    right=re.search("[。！？；：“”「」]",line[start:])
    end=start+right.start() if right else len(line)
    if not extended:
        left=max(left,line.rfind("，",0,start)+1)
    return line[left:end].strip().strip("，,")


def corrections(job,review,body):
    rule=job["preflight"].get("objectRule")
    scan=trace(body,rule)
    if not scan:
        return []
    changes=scan["changes"]
    name=rule["name"]
    lines=body.split("\n")
    violation=next((s for s in review["checks"] if s["id"]=="G1" and s["state"]=="issue"
                    and name in s["quote"]+s["reason"]+s["fix"]),None)
    if scan["valid"] and not violation:
        return []
    items=[]
    def point(line,span,reason,fix,**constraints):
        if not span or len(span)>160 or lines[line-1].count(span)!=1 or any(s["line"]==line for s in items):
            return
        probe=dict(kind="conflict",quote=span,reason=reason)
        adjudication.screen_conflicts(lines[line-1],[probe])
        if probe["kind"]!="conflict" or continuity.QUALIFIED.search(span):
            return
        items.append(dict(line=line,quote=span,reason=reason,fix=fix,**constraints))
    # If the wrong action is repeated or its identity is ambiguous, let the reviewer locate it.
    for idx,event in enumerate(changes):
        line=event["line"]
        if len(changes)==1 and scan.get("lockProblem")=="缺少已上锁的证据" and event.get("locked") is None:
            point(line,event["text"],"存放动作未交代上锁结果","按目标将存放和上锁写在同一句内。保留原有物件、位置和行动者。")
        if idx==0 and rule["standalone"] and not event["standalone"]:
            prior=next((r for r in (job.get("continuity") or {}).get("states",[])
                        if r["kind"]=="物件" and r["name"]==name),None)
            origin=""
            if event["action"]=="取出" and prior and prior["value"].startswith("存放于"):
                origin="取出时写明断点存放处「"+prior["value"][3:]+"」。"
            point(line,phrase(lines[line-1],event["text"],True),"关键动作未独立成句",
                  origin+"用完整姓名、来源、动作和物件全称独立成句，保留必要的前后动作。")
        if idx==0 or not violation:
            continue
        if event["text"] in violation["quote"] or name in violation["reason"]+violation["fix"]:
            point(line,phrase(lines[line-1],event["text"]),"限定一次变化，后文又改变了物件状态",
                  "保留目标要求的交接结果，改去多余动作并保持语句通顺。")
            place=event["value"].removeprefix("存放于")
            if event["action"]!="存放" or len(place)<2:
                continue
            for n,text in enumerate(lines[line:],line+1):
                if continuity.BREAK.match(text.strip()):
                    break
                if name not in text or not any(place[-k:] in text for k in (3,4) if len(place)>=k):
                    continue
                span=phrase(text,name,True)
                location=re.search(re.escape(place[-3:])+r"的?"+re.escape(name)+"|"+
                                   re.escape(name)+r"(?:还|仍|依然)?在\w{0,8}"+re.escape(place[-3:]),span)
                if not location:
                    continue
                point(n,span,"此处沿用了多余的存放地点","只修正物件位置及依赖该位置的动作，保留其余情节。",
                      staleLocation=location[0])
                if len(items)>=6:
                    break
    if (violation and not items and name in violation["quote"] and
            re.search("交给|递给|取出|拿出|放进|锁进|搁在|放在|放下|搁下",violation["quote"])):
        n=violation["line"]
        probe=dict(kind="conflict",quote=violation["quote"],reason=violation["reason"])
        adjudication.screen_conflicts(lines[n-1],[probe])
        if probe["kind"]=="conflict":
            point(n,violation["quote"],violation["reason"],violation["fix"])
    return items[:6]
