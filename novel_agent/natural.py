"""Grounded, advisory prose notes. Preserve dialogue and deliberate repetition."""
import re
from . import craft, continuity

DRAFT=("把禁止发生的事留在约束里。若行动或回应已能说明选择，不要再反复否认同一动作。"
       "按要求在关键动作句点明全名和去向，其他句注意指代清楚，保留作者指定的反复和悬念。")
PATCH=("逐项看 naturalContext。shown 是附近原文已经表达的动作，只供对读，不扩大可改范围。"
       "同一限制只交代到读者能够理解为止。后续动作推动对话或呈现后果，避免重复否定、复述指令或解释潜台词。"
       "优先保留原句节奏、口吻和具体细节。关键动作及去向须明确，不添加新事实。"
       "若某个多余分句可删，在授权范围内处理，检查两侧标点。保留有意重复。")
REVIEW=("naturalContext 是局部表达提示，须对照前文判断是否有意反复。"
        "只在 readings 讨论冗余。不要因文学偏好否定已完成的动作或给出事实冲突。")

INTENT=re.compile("刻意反复|刻意重复|有意反复|有意重复|反复强调|排比|重复句式|逐字|原样|照抄|一字不改|必须出现|保留原话|保留原句")
HAND=re.compile(r"(?:没(?:有)?|并未|不曾|始终没(?:有)?)(?:把[\w·]{1,12}?)?(?:递过去|递出去|递给|交给|交出|交到|转交|交接|交还|送过去)")
EXPLAIN=re.compile(r"^(?:这(?:也|就|恰恰|正)?(?:说明|表明|意味着)|很显然|显而易见)[^。！？]{0,30}"
                   r"(?:心里|害怕|担心|在意|犹豫|紧张|愤怒|不愿|不肯|拒绝|不想|难过|戒备|信任|决定)")
ACTION=re.compile("攥紧|捏紧|握紧|缩回|躲开|避开|收回|松开|按住|压低|摇头|摇了摇头|后退|低下头|咬住|抿紧")


def observations(body,goal,preflight):
    """Record literal echoes of a negative requirement in a short scene, at most once per line."""
    if INTENT.search(goal):
        return []
    patterns=dict(craft.echo_targets(goal))
    if re.search(r"(?:暂不|先不|不要|不得|别|禁止|暂时不|不能)(?:把[\w·]{1,12}?)?(?:转交|交出|交接|交给|递给|递出)",goal):
        patterns["转交"]=HAND
    if re.search(r"(?:暂不|先不|不要|不得|禁止|暂时不|不能)(?:公开|公布|发布|宣布|播报)",goal):
        patterns["公开"]=re.compile(r"(?:没(?:有)?|并未|不曾|始终没(?:有)?)(?:公开|公布|发布|宣布|播报)(?:结论|消息|结果|答案|真相)?")
    if not patterns:
        return []
    names=[r["title"] for r in preflight.get("rules",[]) if r["id"].startswith("C")]
    obj=(preflight.get("objectRule") or {}).get("name")
    history={}
    found=[]
    lines=body.split("\n")
    for unit in craft.units(body):
        plain,n=unit["plain"],unit["line"]
        if continuity.BREAK.match(plain):
            history.clear()
        if not plain or continuity.QUALIFIED.search(plain):
            continue
        for topic,pattern in patterns.items():
            hit=pattern.search(plain)
            if not hit or lines[n-1].count(hit[0])!=1:
                continue
            if topic=="转交" and obj and obj not in plain:
                continue
            actor=craft.first_name(plain,names)
            old=history.get(topic)
            if old and (n-old["line"]>24 or (actor and old["actor"] and actor!=old["actor"])):
                old=None
            if old and old["line"]==n:
                continue
            row=dict(topic=topic,line=n,quote=hit[0],actor=actor)
            # A suggestion may only apply to a clearly delimited dependent clause.
            # No implicit deletion of a recipient, condition, or distinct second action.
            if old:
                row.update(firstLine=old["line"],firstQuote=old["quote"])
                if hit.start()>0 and plain[hit.start()-1]=="，" and re.match("[，。！？；]|$",plain[hit.end():]):
                    anchor="，"+hit[0]
                    if lines[n-1].count(anchor)==1 and not plain[hit.end():].startswith(("，也","，却","，但","，反而")):
                        row["anchor"]=anchor
                        row["shorter"]=plain.replace(anchor,"",1).strip("，, ")[:120]
            else:
                history[topic]=row
            found.append(row)
            if len(found)>=24:
                return found
    return found


def explanations(body,goal):
    """Ask about a gloss after a concrete gesture. An explanation alone never grants edit scope."""
    if INTENT.search(goal) or re.search("直接说明|直抒胸臆|明确解释|解释动机|点明心理",goal):
        return []
    previous=None
    notes=[]
    for unit in craft.units(body):
        plain=unit["plain"]
        if (previous and unit["line"]-previous["line"]<=2 and EXPLAIN.search(plain)
                and ACTION.search(previous["plain"]) and not continuity.QUALIFIED.search(previous["plain"])):
            notes.append(dict(topic="解释动机",title="动作后解释动机",line=unit["line"],quote=plain[:80],
                              firstLine=previous["line"],firstQuote=previous["plain"][:80],
                              reason="具体动作之后紧接着解释人物心意。",
                              fix="试读只留动作的版本。若解释补充了新信息或属于人物误判，保留这句。"))
            if len(notes)>=4:
                break
        previous=unit
    return notes


def compare(before,after,goal,pf):
    old=observations(before,goal,pf)+explanations(before,goal)
    saved={(x["line"],x["topic"],x["quote"]) for x in old if x.get("firstLine")}
    notes=[]
    for row in observations(after,goal,pf):
        if not row.get("firstLine"):
            continue
        earlier=row["firstLine"]
        added=(row["line"],row["topic"],row["quote"]) not in saved
        notes.append(dict(row,added=added,title="重复交代限制",
                          reason=f"第 {earlier} 行已有「{row['firstQuote']}」，这里再次否认「{row['topic']}」。",
                          fix="对读两处。若后一句没有改变人物选择，可省去重复解释，让读者从动作或对方的回应判断。"))
    for row in explanations(after,goal):
        notes.append(dict(row,added=(row["line"],row["topic"],row["quote"]) not in saved))
    return notes


def context(body,goal,pf,targets):
    hits=observations(body,goal,pf)
    notes=[dict(line=r["line"],earlier=r["firstLine"],quote=r["quote"]) for r in hits if r.get("firstLine")]
    shown=[]
    for target in targets:
        if not target["line"] or target["kind"] not in ("object","goal","constraint","literary"):
            continue
        previous=next((r for r in reversed(hits) if 0<target["line"]-r["line"]<=24),None)
        if previous:
            shown.append(dict(id=target["id"],line=previous["line"],quote=previous["quote"]))
    return dict(shown=shown,echoes=notes,
                explanations=[dict(line=r["line"],earlier=r["firstLine"]) for r in explanations(body,goal)])
