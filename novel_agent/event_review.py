"""Optional joint event reading during an audit. Never turn a model annotation into a fact or edit."""
import re
from . import causality, cognition
from .ledger import require

STATES=("询问","意向","尝试","完成","否定","推测","判断","改判","转述","待核")
RULE=('在同一份 JSON 顶层另给 events 数组，最多 12 项，优先检查指定物件、人物改判及尚未完成的动作。'
      '每项严格包含 line、quote、actor、action、object、state。line 为本稿行号，quote 为该行唯一连续原句，'
      '至多 160 字。actor、action、object 均从 quote 原样摘录。actor 不明确填空串，不猜代词。'
      'state 只能取'+'、'.join(STATES)+'。请独立判断，按原文区分谁说了什么和实际发生了什么。'
      '锁进容器要看到锁闭证据。与程序提示不一致时保留你的判断，在相应 checks 的 reason 解释。'
      '无可定位的事件填 []。events 不能代替 checks、issues 或 readings。')
FIELDS={"line","quote","actor","object","action","state"}


def validate(raw,lines,model):
    """Null placeholders preserve rejected row counts across checkpoint replay without importing arbitrary data."""
    if not isinstance(raw,list) or len(raw)>12:
        require(model,"events 必须是最多 12 条的数组")
        return [None]
    result=[]
    seen=set()
    for item in raw:
        try:
            require(isinstance(item,dict) and set(item)==FIELDS,"事件字段不匹配")
            n,q=item["line"],item["quote"]
            require(type(n) is int and isinstance(q,str) and 2<=len(q)<=160 and q.strip()==q and
                    lines.get(n,"").count(q)==1 and lines[n].find(q)==lines[n].rfind(q),
                    "事件引文和当前稿件行号不匹配")
            require(item["state"] in STATES,"未知事件状态")
            for k in ("actor","action","object"):
                word=item[k]
                require(isinstance(word,str) and len(word)<=32 and word in q and word.strip()==word
                        and (bool(re.search(r"\w",word)) or (k=="actor" and not word)),
                        "行动者、动作和对象均须引用原字")
            key=tuple(item[k] for k in sorted(FIELDS))
            require(key not in seen,"重复事件")
            seen.add(key)
            result.append(item)
        except ValueError:
            if not model:
                raise
            result.append(None)
    return result


def reconcile(report,trace,body):
    """A grounded explicit disagreement on the required transition holds handoff for review."""
    supplied="events" in report
    raw=report.get("events",[])
    notes=[]
    events=[]
    lines=body.split("\n")
    for item in raw:
        if item is None:
            continue
        n,q=item["line"],item["quote"]
        line=lines[n-1]
        local=""
        contrary=False
        note=""
        change=next((r for r in (trace or {}).get("changes",[]) if r["line"]==n
                    and item["object"]==r["name"] and (q in r["text"] or r["text"] in q)
                    and item["action"] in r["text"]),None)
        if change:
            local="完成"
            contrary=item["state"]!="完成" or bool(item["actor"] and item["actor"]!=change["actor"])
            if contrary:
                note="指定动作的完成状态或行动者有分歧，交接待核。"
            elif not trace["valid"]:
                note="审稿定位了动作，程序尚未验证全部约束。"
        else:
            # Check the surrounding clause as well, so a cropped quote cannot erase a negation.
            local=causality.local_action(item,line,cognition.phase)
            if local in ("询问","意向","尝试","否定","推测","转述") and item["state"]=="完成":
                note="模型标为完成，原句包含"+local+"，请核实行动结果。"
            elif trace and item["object"]==trace["name"] and item["state"]=="完成" and not trace["valid"]:
                note="只有模型定位到该动作，仍需核实原文和约束。"
        entry=dict(item,local=local or "未判定",note=note,disputed=contrary)
        events.append(entry)
        if note:
            notes.append(dict(line=n,quote=q,level="block" if contrary else "review",text=note))
    count=len(raw)-len(events)
    goal=next((c["state"] for c in report.get("checks",[]) if c["id"]=="G1"),None)
    if trace and not trace["valid"] and goal=="ok":
        notes.append(dict(level="block",text="模型认为目标满足，程序未确认指定物件变化。"))
    if count:
        notes.append(dict(level="review",text=f"{count} 条事件的引文或格式未通过校验，已排除。"))
    return dict(supplied=supplied,events=events,excluded=count,notes=notes,
                disputed=any(n["level"]=="block" for n in notes))


def keep_unresolved(first,last,body):
    """Silence on recheck cannot resolve an explicit dispute over an unchanged sentence."""
    lines=body.split("\n")
    for event in first["events"]:
        n=event["line"]
        if (not event["disputed"] or n>len(lines)
                or event["quote"] not in lines[n-1]):
            continue
        if any(r["line"]==n and r["object"]==event["object"] and r["local"]=="完成"
               and r["action"]==event["action"] for r in last["events"]):
            continue
        last["notes"].append(dict(line=n,quote=event["quote"],level="block",
                                   text="初审对指定动作有分歧，当前原句仍在，复核未重新确认。"))
        last["disputed"]=True
