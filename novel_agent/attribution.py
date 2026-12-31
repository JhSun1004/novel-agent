"""Trace questions to narrative evidence in two line-aligned versions, without editing either."""
from difflib import SequenceMatcher
import re
from . import causality, part_events

NUMBERS=re.compile(r"第\s*([0-9]{1,5}(?:\s*[、,，]\s*[0-9]{1,5})*)\s*行")
QUOTES=re.compile(r'[“「『"]([^”」』"\n]{3,160})[”」』"]')
# A changed transition can matter even when its wording differs from the reviewer's.
ACTIONS=tuple(re.compile(s) for s in (
    "播[放音](?!机)|放音(?!机)|播放键|暂停|停机|停下|停转|倒带|倒回|快进|(?<!往)回放|重播|开机|录音(?!机)",
    "解锁|上锁|开锁|落锁|锁孔|挂锁|锁住|锁闭|反锁|锁扣|锁门|撬开|开门|关门",
    "递给|递过|交给|交到|接过|转交|交还|归还|收下|取回|接手",
    "通知|告知|告诉|知晓|知道|听见|得知|透露|转述|听到|获悉|传话",
    "送电|来电|断电|通电|停电|合闸|拉闸|供电|电源|开关",
    "出发|抵达|到达|离开|折返|返回|赶到",
    "受伤|伤势|伤口|痊愈|包扎|康复|止血",
))
SKIP={"这个","一个","没有","仍然","已经","动作","之后","之前","后面","随后","需要","原文","前文","重新","这里",
      "现在","这一","再次","上文","她把","他把","直接","交代","此处","接着","出现","却又","说明","突然","第几","仍在"}


def numbers(item):
    refs={item["line"]} if item.get("line") else set()
    for group in NUMBERS.findall(item.get("reason","")):
        refs.update(int(n) for n in re.findall("[0-9]+",group))
    return refs


def locations(lines,quote):
    return [i for i,s in enumerate(lines,1) if quote and quote in s]


def locate(lines,quote,reason,line=None):
    """Identify a reading, never an edit permission. Do not fall back to the first duplicate."""
    hits=locations(lines,quote)
    refs=numbers(dict(reason=reason))
    selected=set(hits)&refs
    basis="唯一原句"
    support={}
    if line is not None:
        basis="指定行及原句"
    elif len(hits)==1:
        line=hits[0]
    elif len(selected)==1:
        line=selected.pop()
        basis="理由中的行号与重复引文唯一相交"
    elif not selected:
        # Accept an extended verbatim citation, never approximate semantic similarity.
        context={n:q for q in QUOTES.findall(reason) if quote in q and len(q)>len(quote)
                 for n in hits if q in lines[n-1]}
        if len(context)==1:
            line,fragment=context.popitem()
            support=dict(contextLine=line,contextQuote=fragment)
            basis="理由中的完整引文唯一匹配"
        elif not context and 1<len(hits)<=32:
            # Only a literal, uniquely located cue in an explicitly described
            # adjacent sentence can pick an occurrence without a line number.
            anchors={}
            for cue in re.finditer(r'[“「『"]([^”」』"\n]{4,120})[”」』"](?:这句)?(?:紧接着|之后|以后|后面|后)',reason):
                fragment=cue[1]
                if fragment in quote or quote in fragment:
                    continue
                at=locations(lines,fragment)
                if len(at)!=1:
                    continue
                n=at[0]
                source=lines[n-1]
                if source.find(fragment)!=source.rfind(fragment):
                    continue
                for h in hits:
                    if ((h==n and source.index(fragment)+len(fragment)<=source.index(quote)) or
                            (n<h<=n+2 and not any(s.strip() for s in lines[n:h-1]))):
                        anchors[h]=(n,fragment)
            if len(anchors)==1:
                line,(n,fragment)=anchors.popitem()
                support=dict(contextLine=n,contextQuote=fragment)
                basis="理由中的前句与相邻引文唯一匹配"
    ambiguous=(type(line) is not int or line not in hits or lines[line-1].find(quote)!=lines[line-1].rfind(quote))
    return dict(line=None if ambiguous else line,ambiguous=ambiguous,candidateLines=hits[:32],
                location="引文缺失或无法唯一定位" if ambiguous else basis,**support)


def prior_gap(item,cognition):
    """Use a pre-existing local warning only for the very same question and original anchor."""
    reason=item.get("reason","")
    for link in cognition.get("draft",{}).get("prerequisites",[]):
        if (link["state"]!="待核" or link not in cognition.get("revise",{}).get("prerequisites",[])
                or link["after"]["line"]!=item["line"] or not item.get("quote")
                or item["quote"] not in link["after"]["quote"]):
            continue
        previous=link.get("before")
        topic=link["topic"]
        source=next(((act,hold) for name,_,act,hold,_ in causality.RULES if name==topic),None)
        if not source or not terms(topic)&terms(reason):
            continue
        ref=re.match(r"R\d+\b",(previous or {}).get("title",""))
        if ref and item.get("refs") and ref[0] not in item["refs"]:
            continue
        if previous and (previous["quote"].strip("，。！？；") in reason or source[1].search(reason)):
            return link
        if not previous and re.search("此前|先前|前次|前提|之前",reason) and re.search("未|没有|缺|不明",reason):
            return link
    return None


def terms(text):
    return {word[i:i+2] for word in re.findall(r"[\u3400-\u9fffA-Za-z0-9]{2,}",text)
            for i in range(len(word)-1)}-SKIP


def cross(a,b):
    """Two different quotations must point at the same evidence, not merely name the same object."""
    if a["group"]!="question" or b["group"]!="question" or sorted(a["refs"])!=sorted(b["refs"]):
        return False
    if not a["line"] or not b["line"] or a["line"]==b["line"] or any(
            x["key"].startswith("local/") or not x.get("quote") for x in (a,b)):
        return False
    x,y=a["quote"],b["quote"]
    left,right=a.get("reason",""),b.get("reason","")
    def cites(reason,quote):
        return any(t in quote or quote in t for t in QUOTES.findall(reason) if min(len(t),len(quote))>=4)
    ab,ba=cites(left,y),cites(right,x)
    if not ((ab or b["line"] in numbers(a)) and (ba or a["line"] in numbers(b))):
        return False
    if ab and ba:
        return True
    # Require lexical support in both directions and a shared action, in addition to line links.
    return bool(terms(x)&terms(right) and terms(y)&terms(left) and
                any(p.search(left) and p.search(right) for p in ACTIONS))


def clauses(s):
    return [t for part in re.split(r"[。！？；，,;!?]",s) if (t:=part.strip(' \t“”「」『』"'))]


def modifications(before,after):
    """Align intact clauses, including when commas become full stops. Bound pathological runs."""
    changes={}
    for i in range(max(len(before),len(after))):
        a=before[i] if i<len(before) else ""
        b=after[i] if i<len(after) else ""
        if a==b:
            continue
        x,y=clauses(a),clauses(b)
        if len(x)*len(y)>40000:
            changes[i+1]=([a,b],[])
            continue
        touched,kept=[],[]
        for tag,u,v,s,t in SequenceMatcher(None,x,y,autojunk=False).get_opcodes():
            if tag=="equal":
                kept.extend(x[u:v])
            else:
                touched.extend(x[u:v]+y[s:t])
        changes[i+1]=(touched,kept)
    return changes


def evidence(item,prior,before,after,changes,gap=None):
    """An unchanged main quote alone cannot clear missing intervening actions."""
    pair=[item]+([prior] if prior else [])
    refs=set().union(*(numbers(q) for q in pair))
    refs.update(q["contextLine"] for q in pair if q.get("contextLine"))
    lines=sorted(refs)
    def result(basis,hit=()):
        detail=dict(lines=lines,editedLines=sorted(refs&changes.keys()),impactLines=sorted(hit),basis=basis)
        if item.get("candidateLines") and (item.get("ambiguous") or len(item["candidateLines"])>1):
            detail.update(location=item["location"],candidateLines=item["candidateLines"])
        if item.get("contextLine"):
            detail.update(contextLine=item["contextLine"],contextQuote=item["contextQuote"])
        return detail
    if any(q.get("ambiguous") for q in pair):
        return result("原句有多处或缺失，无法确认所指位置",item.get("candidateLines") or [0])
    if not refs or min(refs)<1 or max(refs)>min(len(before),len(after)) or len(refs)>32:
        return result("关联行无法核实",refs or {0})
    for row in pair:
        n,quote=row["line"],row.get("quote","")
        if row.get("contextLine"):
            anchor=row["contextLine"]
            cue=row["contextQuote"]
            if (locations(before,cue)!=locations(after,cue) or
                    any(s[anchor-1].count(cue)!=1 for s in (before,after))):
                return result("用于定位的上下文发生变化",[anchor])
        if (not n or not quote or locations(before,quote)!=locations(after,quote) or
                any(s[n-1].find(quote)<0 or s[n-1].find(quote)!=s[n-1].rfind(quote) for s in (before,after))):
            return result("原引文改变、缺失或位置不唯一",[n or 0])
    if not gap and (not prior or prior["line"]==item["line"]):
        event=part_events.transition(item,before,after,refs,changes)
        if event:
            return {**result(event["basis"]),**event}
    text="。".join(q.get("quote","")+"。"+q.get("reason","") for q in pair)
    vocabulary=terms(text)
    actions=[p for p in ACTIONS if p.search(text)]
    impacted=set()
    if gap:
        _,trigger,source,held,_=next(rule for rule in causality.RULES if rule[0]==gap["topic"])
        # A still-unresolved premise is not a free pass for deleting a bridge elsewhere.
        for n,(touched,_) in changes.items():
            if n<=lines[-1] and any(p.search(s) for s in touched for p in (trigger,source,held)):
                impacted.add(n)
    # A reviewer sometimes only cites the consequence. Look for a nearby removed
    # prerequisite of the same action family, even without an explicit line reference.
    first=lines[0]
    if len(refs)==1 and actions and re.search("未见|没有|缺少|缺了|未交代|漏掉|中断|断开|跳过|跳步",text):
        first=max(1,first-8)
    for n,(touched,kept) in changes.items():
        if not first<=n<=lines[-1]:
            continue
        if n<lines[0]:
            if any(p.search(s) for s in touched for p in actions):
                impacted.add(n)
            continue
        if n in refs:
            # Establish an unchanged anchor on each edited reference, including secondary lines.
            if not any(terms(s)&vocabulary for s in kept):
                impacted.add(n)
                continue
        def incidental(s):
            # An object name in an intervening physical beat may match the missing
            # premise lexically. Never exempt a changed condition or delivery verb.
            return (gap and n==item["line"] and re.search("翻过|翻开|放下|摊开|搁下|按住|握住|折起",s)
                    and not re.search("播|发出|收到|消息|通知|传达|通行|警报|命令|封路|如果|假如|原来|曾经",s))
        if any(any(p.search(s) for p in actions) or
               (terms(s)&vocabulary and (not prior or not actions) and not incidental(s)) or
               any(q["line"]==n and any(part in s for part in clauses(q["quote"])) for q in pair)
               for s in touched):
            impacted.add(n)
    if impacted:
        return result("改动触及引文、相关动作或无法分离的上下文",impacted)
    if gap:
        return result("原稿已提示「"+gap["topic"]+"」缺少前提，两版的前提证据与后续原句一致")
    if prior and prior["line"]!=item["line"]:
        return result("两轮意见相互引用，相关原句及中间动作保留")
    if refs&changes.keys():
        return result("同段改了其他分句，所引动作保留")
    return result("所引原句和关联动作保留")
