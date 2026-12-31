"""Grounded literary safeguards for local patches. No generated text or edit authority."""
from collections import Counter
import re
from . import craft, natural, part_events

GUIDE=(
    "收到 compression 时，need 是原稿超出上限的字符数。算出其他目标的净减量后再安排篇幅删减。"
    "优先试读 candidates 中动作后的解释、重复说明，再找无新信息的铺陈。候选不授予权限。"
    "篇幅删减不可碰 keep 中的原字，不删对话间动作、情绪停顿、行动条件和后果。"
    "dialogueLines 中有同一行的多段引语。保留行内完整句，删后通读主谓、标点与说话人。宁可少删，也不要拼接两段台词。"
)
SEAM=re.compile(r'”\s*“|」\s*「|』\s*『')
BROKEN=re.compile(r'(?:^|[。！？；：，、])\s*[，、；：]|[，、；：]\s*[。！？]|'
                  r'(?:(?:^|[，。！？；：她他它我你们])(?:把|被|向|从|将|让)|为了|因为|所以|但是|于是|如果|正要|只好|不得不)'
                  r'\s*(?=[。！？；]|$)')
BEAT=re.compile(r'哽咽|咬住|攥紧|指节发白|哆嗦|颤抖|欲言又止|屏住呼吸|停了停|声音发颤|沉默了片刻|咽了回去')
GLOSS=re.compile(r'^(?:换句话说|也就是说|这也?就?意味着|这也?就?说明|简而言之|总而言之|说白了|很显然|显而易见|由此可见)')
TRIM='，,。！？；;：: \t'
KINDS={"choice":"人物选择","scene":"情绪与场景","exchange":"对话回应","subtext":"潜台词","habit":"人物习惯"}


def overlaps(line,start,end,quote):
    """If a protected passage repeats in one line preserve every possible occurrence."""
    pos=line.find(quote,max(0,start-len(quote)+1))
    return bool(quote and 0<=pos<end)


def suggestions(body,goal,pf,keep,targets,audit):
    if natural.INTENT.search(goal) or re.search("直接说明|直抒胸臆|明确解释|解释动机|点明心理",goal):
        return []
    lines=body.split("\n")
    found=[]
    def offer(n,text,why):
        s=lines[n-1]
        pos=s.find(text)
        if (len(found)>=12 or pos<0 or pos!=s.rfind(text) or not text.strip()
                or len(text)>160 or (not s.replace(text,"",1).strip())
                or any(x["line"]==n and overlaps(s,pos,pos+len(text),x["quote"]) for x in keep+targets+found)
                or re.search('[“”「」『』"]',text) or BEAT.search(text)):
            return
        candidate=s.replace(text,"",1)
        if (Counter(BROKEN.findall(candidate))-Counter(BROKEN.findall(s))
                or len(SEAM.findall(candidate))>len(SEAM.findall(s))):
            return
        found.append(dict(line=n,quote=text,reason=why))
    for row in natural.explanations(body,goal):
        if row["quote"].endswith(("。","！","？","；","!","?")):
            offer(row["line"],row["quote"],"动作后解释动机")
    for row in natural.observations(body,goal,pf):
        if row.get("anchor"):
            offer(row["line"],row["anchor"],"重复交代限制")
    for row in audit.get("readings",[]):
        if row["state"]!="located" or not re.search("重复|多余|再次|冗余|第[二三四五两]次|又一次|反复",row["reason"]):
            continue
        # Only extract a verified literal. Do not forward the reviewer's instructions.
        for q in re.findall(r'(?:删去|删掉|删除|省去|略去)[“「]([^”」]{2,100})[”」]',row["fix"]):
            if q in row["quote"] and q!=row["quote"]:
                offer(row["line"],q,"初审指出的重复交代")
    seen=set()
    for unit in craft.units(body):
        text=unit["quote"].strip()
        if len(text)>=6 and text==unit["plain"].strip():
            if text in seen:
                offer(unit["line"],text,"重复叙述")
            elif GLOSS.search(text):
                offer(unit["line"],text,"可能的总结性解释")
            seen.add(text)
    return found


def plan(body,audit,goal,pf,targets,reading,trace):
    lines=body.split("\n")
    keep=[]
    def mark(n,quote,kind):
        if not quote or not n or n>len(lines) or quote not in lines[n-1]:
            return
        if not any(x["line"]==n and quote in x["quote"] for x in keep):
            keep.append(dict(line=n,quote=quote,kind=kind))
    for row in audit.get("readings",[]):
        if row["state"]=="located" and not row.get("fix"):
            kind=KINDS.get(row["key"],"文学细节")
            mark(row["line"],row["quote"],kind)
            mark(row.get("beforeLine"),row.get("before"),kind+"的铺垫")
    if trace and trace["valid"]:
        for move in trace["changes"]:
            mark(move["line"],move["text"],"关键物件流转")
    for chain in reading.get("chains",[]):
        for key in ("before","during","after"):
            point=chain[key]
            mark(point["line"],point["quote"].rstrip(TRIM),"行动"+point["state"])
    for link in reading.get("prerequisites",[]):
        for point in (link["before"],link["after"]):
            if point and not any(k in point for k in ("title","doc")):
                mark(point["line"],point["quote"].rstrip(TRIM),"事件前提与后果")
    for row in audit.get("checks",[]):
        if row["state"]=="ok" and row["id"].startswith(("C","G")):
            mark(row["line"],row["quote"],"已核对的"+row["id"])
    for _,(n,event),_ in part_events.bridges(lines):
        mark(n,event["quote"],event["part"]+"开合动作")
    bounds=pf.get("bounds")
    need=max(0,sum(not c.isspace() for c in body)-bounds[1]) if bounds else 0
    for q in re.findall(r'(?:保留|出现|写出|必须包含)[“「]([^”」]{2,80})[”」]',goal):
        if body.count(q)==1:
            mark(body.count("\n",0,body.index(q))+1,q,"作者指定原词")
    dialogue=[n for n,s in enumerate(lines,1) if re.search(r'”[^“\n]+“|」[^「\n]+「|』[^『\n]+『',s)]
    return dict(keep=keep,need=need,dialogueLines=dialogue[:64],
                candidates=suggestions(body,goal,pf,keep,targets,audit) if need else [])


def inspect(before,after,plan,cognition):
    """Compare both versions. Only new damage is reported. Historical style losses stay visible."""
    findings=[]
    def add(n,kind,reason,level="review",quote=""):
        if not any(x["line"]==n and x["kind"]==kind for x in findings):
            findings.append(dict(line=n,kind=kind,level=level,quote=quote,origin="修订后出现",
                                 message=f"第 {n} 行 · {kind} · "+reason))
    for n,(a,b) in enumerate(zip(before,after),1):
        if a==b:
            continue
        if len(SEAM.findall(b))>len(SEAM.findall(a)):
            add(n,"对话衔接","两段引语直接相接，核对说话人和中间动作。")
        if Counter(BROKEN.findall(b))-Counter(BROKEN.findall(a)):
            add(n,"句法衔接","出现悬空词尾或异常标点，请检查删改处。")
        if Counter(BEAT.findall(a))-Counter(BEAT.findall(b)):
            add(n,"情绪节奏","停顿或身体反应减少，核对人物情绪是否仍有落点。","literary")
    for n,event,start,end in part_events.lost_bridges(before,after):
        add(n,"物件动作变化",f"第 {start} 至 {end} 行间的{event['part']}关闭动作改变或消失，请对读。","block",event["quote"])
    for x in plan["keep"]:
        n,q=x["line"],x["quote"]
        if before[n-1].count(q)>after[n-1].count(q):
            add(n,"保留段落变化",x["kind"]+"原句已改变，请对读。","literary",q)
    original=cognition.get("draft",{})
    current=cognition.get("revise",{})
    for chain in original.get("chains",[]):
        keys=("before","during","after")
        if any(other["topic"]==chain["topic"] and all(other[k]["line"]==chain[k]["line"] for k in keys)
               for other in current.get("chains",[])):
            continue
        for key in keys:
            point=chain[key]
            n,q=point["line"],point["quote"].rstrip(TRIM)
            if q not in after[n-1]:
                add(n,"行动链待核",chain["topic"]+"的"+point["state"]+"原句消失，未能重新连接意向、执行与结果。","block",q)
    for link in current.get("prerequisites",[]):
        if link["state"]!="待核":
            continue
        for prior in original.get("prerequisites",[]):
            if (prior["topic"]==link["topic"] and prior["state"]!="待核" and prior["before"]
                    and prior["after"]["line"]==link["after"]["line"]):
                point=prior["before"]
                if not any(k in point for k in ("title","doc")) and point["quote"].rstrip(TRIM) not in after[point["line"]-1]:
                    add(point["line"],"行动链待核",link["topic"]+"的已定位前提消失，结果仍在。","block",point["quote"])
    findings.sort(key=lambda x:x["line"])
    return dict(plan,findings=findings)


def unsafe(before,after,cuts,plan):
    """Reject the entire submitted batch, never improvise a substitute or remove an edit."""
    for n,start,end in cuts:
        a,b=before[n-1],after[n-1]
        for row in plan["keep"]:
            if row["line"]==n and overlaps(a,start,end,row["quote"]):
                return n,"篇幅删减触及"+row["kind"]
        if not b.strip():
            return n,"篇幅删减会删空整行"
        if any(a.count(left)-a.count(right)!=b.count(left)-b.count(right)
               for left,right in (("“","”"),("「","」"),("『","』"))):
            return n,"篇幅删减破坏引号配对"
        if len(SEAM.findall(b))>len(SEAM.findall(a)):
            return n,"篇幅删减会直接拼接两段台词"
        if Counter(BROKEN.findall(b))-Counter(BROKEN.findall(a)):
            return n,"篇幅删减可能留下悬空词尾或异常标点"
        if Counter(BEAT.findall(a))-Counter(BEAT.findall(b)):
            return n,"篇幅删减移除了情绪停顿或身体反应"
    return None
