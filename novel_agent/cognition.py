"""Attributed, revisable observations from the allowed prose. No automatic fact promotion."""
import json
import re
from . import causality, continuity

GUIDE=("cognitiveMemory 保存人物说法与待核行动，随附出处。speaker 为空表示说话者未确认，同段提名不能确定归属。"
       "续写时保留推测、排除、改判与客观事实的区别。推翻旧判断时交代谁从哪里得到了新依据。"
       "询问、意向、尝试都不等于行动完成。cognitiveHints 只定位待对读的原句，不能作为 R 引用或修改授权。")
QUESTION=re.compile(r"要不要|能不能|是否|可否|会不会|有没有|该不该|[？?]|能否")
INTENT=re.compile(r"可以|打算|计划|想要|准备|决定|将要|正要|愿意|答应|想去|我要|我去|拟将|想把|愿把")
ATTEMPT=re.compile(r"试图|尝试|试着|试了试|险些|差点|差一点")
DENIAL=re.compile(r"不是|不像|不可能|并非|否认|排除|没(?:有|能|在|见|听|看|动|去|把|收|锁|接|拿|说|做|到|来|开|关|回)|并未|尚未|未曾|从未|绝非|不该|不在|不曾|未回")
GUESS=re.compile(r"可能|仿佛|似乎|大概|应该|猜(?:测|想)?|怀疑|以为|好像|或许|说不定|恐怕|不确定|像是")
CHANGE=re.compile(r"原来|这才(?:知道|明白|发现|听明白)|改口|改判|改了主意|推翻|先前.{0,6}错|(?:猜|认|看|想|听|判断)错|误判|弄错|误会了|才意识到")
ASSERT=re.compile(r"断定|认定|判断|确信|确定|确认|相信|认为|证实|肯定|对得上|说明|查明|认出|一字不差|就是|是.{1,16}的")
FINISHED=re.compile(r"已经|已然|终于|确实|完成|办妥|成功|[\u4e00-\u9fff]了(?:[\u4e00-\u9fff]|[。，]|$)")
REPORT=re.compile(r"听说|据说|转述|告诉|传言|据称|声称|有人说|报告")
CUES=(("询问",QUESTION),("改判",CHANGE),("否定",DENIAL),("尝试",ATTEMPT),("意向",INTENT),
      ("推测",GUESS),("判断",ASSERT),("转述",REPORT),("完成",FINISHED))
THOUGHT=re.compile(rf"(?P<name>{continuity.WHO})(?:曾经|一直|原本|仍然|现在|终于|又|也|这才|才)?"
                   r"(?:表示|说道|说|回答|问|承认|断定|认定|判断|确信|确定|确认|相信|认为|证实|认出|怀疑|以为|猜|排除|否认|改口|打算|准备|决定|试图|尝试|告诉)")
CLOSERS={"“":"”","「":"」","『":"』",'"':'"'}
EXCLUSION=re.compile(r"不是|并非|不像|不可能|否认|排除|绝非")
DATED=re.compile(r"昨天|昨日|昨晚|今天|当晚|前天|去年|前年|上月|上个月|年前")
MAX_ITEMS=8
BUDGET=2800


def phase(text):
    return next((name for name,pattern in CUES if pattern.search(text)),"")


def passages(body):
    """Split off dialogue without guessing alternating speakers or resolving pronouns."""
    closing=""
    for n,raw in enumerate(body.split("\n"),1):
        start=0
        for i,ch in enumerate(raw):
            if (closing and ch==closing) or (not closing and ch in CLOSERS):
                if i>start:
                    yield n,raw,start,i,bool(closing)
                closing="" if closing else CLOSERS[ch]
                start=i+1
        if start<len(raw):
            yield n,raw,start,len(raw),bool(closing)


def extract(body):
    rows=[]
    for n,raw,start,end,quoted in passages(body):
        passage=raw[start:end]
        speaker=""
        if quoted:
            left=raw[max(0,start-20):start-1].rstrip("，,:： ")
            right=raw[end+1:end+20]
            matches=[m["name"] for m in THOUGHT.finditer(left) if m.end()==len(left)]
            following=THOUGHT.match(right)
            if following:
                matches.append(following["name"])
            if len(set(matches))==1:
                speaker=matches[0]
        for m in re.finditer(r"[^。！？!?；;]+[。！？!?；;]*",passage):
            statement=m[0].strip()
            state=phase(statement)
            if not state or len(statement)<3:
                continue
            who=speaker
            if not quoted:
                said=THOUGHT.match(statement)
                if said:
                    who=said["name"]
            context="引语" if quoted else "转述" if REPORT.search(statement) else "叙述"
            cue=dict(CUES)[state].search(statement)
            offset=max(0,cue.start()-44) if len(statement)>144 else 0
            snippet=statement[offset:offset+144]
            rows.append(dict(line=n,column=start+m.start()+1+m[0].find(statement)+offset,quote=snippet,
                             speaker=who,state=state,context=context))
    return rows


def recall(docs,at,query,memory):
    """Reserve contrasting claims near a retrieved passage even if they lack the search term."""
    from .narrative import chapters,terms
    scope=chapters(docs,at)
    keys=terms(query)
    refs={}
    for r in memory["entries"]:
        refs.setdefault(r["doc"],[]).append(r["line"])
        if r["kind"]=="线索":
            keys.update(terms(r["quote"]))
    ranked=[]
    cast=re.findall(r"^([^\n|｜]{1,24})[|｜]",query,re.M)[:12]
    for doc in scope:
        lines=refs.get(doc["id"],[])
        text=doc["body"].split("\n")
        for row in extract(doc["body"]):
            state=row["state"]
            if state=="完成":
                continue
            if state=="判断" and not row["speaker"] and row["context"]=="叙述" and not re.search(
                    r"判断|相信|确信|认定|认为|确认|证实|断定|对得上|查明",row["quote"]):
                continue
            hits=terms(row["quote"]) & keys
            distance=min((abs(n-row["line"]) for n in lines),default=10000)
            nearby=distance<=6
            named=bool(row["speaker"] and row["speaker"] in query)
            if not (nearby or hits or named):
                continue
            priority=(6 if state=="改判" else 4 if state=="否定" else 3 if state in ("推测","判断") else 0)
            if state in ("判断","推测","否定") and DATED.search(row["quote"]):
                priority+=9
            if state=="否定" and EXCLUSION.search(row["quote"]):
                priority+=4
                if re.search(r"^(?:这|那|它)(?:绝|肯定|一定)?(?:不|并非)",row["quote"]):
                    priority+=5
            if row["context"]=="引语":
                priority+=2
            score=priority+min(7,len(hits))+4*named+4*nearby+2*(distance<=2)
            info=dict(row,doc=doc["id"],title=doc["title"],pos=doc["pos"],
                      reason="原句邻段" if nearby else "相关人物" if named else "关联用词")
            info["mentioned"]=[name for name in cast if name in text[row["line"]-1]]
            ranked.append((score,info))
    ordered=sorted(ranked,key=lambda x:(x[0],x[1]["pos"],x[1]["line"]),reverse=True)
    picked=[]
    used=2
    for _,row in ordered:
        if len(picked)>=MAX_ITEMS:
            break
        if any((r["doc"],r["line"])==(row["doc"],row["line"]) for r in picked):
            continue
        cost=len(json.dumps(row,ensure_ascii=False))+2
        if used+cost<=BUDGET:
            picked.append(row)
            used+=cost
    return dict(at=at,entries=sorted(picked,key=lambda r:(r["pos"],r["line"])))


def action_links(body,chains=None):
    """Match a concrete verb phrase, allowing a perfective 了 within it."""
    if chains is None:
        chains=causality.progress(body,phase)
    waiting={}
    links=[]
    for n,line in enumerate(body.split("\n"),1):
        if continuity.BREAK.match(line.strip()):
            waiting.clear()
        for part in re.split(r"[。；，,：:！“”]",line):
            part=part.strip()
            if not part:
                continue
            state=phase(part)
            if state in ("询问","尝试","意向"):
                cue=dict(CUES)[state].search(part)
                obj=part[cue.end():].strip("了吧吗呢？? ")
                if 2<=len(obj)<=12:
                    waiting[obj]=dict(line=n,quote=part[:144],state=state)
            elif state=="完成":
                for obj,earlier in list(waiting.items()):
                    if obj in part.replace("了","") and earlier["line"]<=n:
                        del waiting[obj]
                        if any(link["before"]["line"]==earlier["line"] and link["topic"] in obj
                               and link["after"]["line"]<=n for link in chains):
                            continue
                        links.append(dict(topic=obj,before=earlier,after=dict(line=n,quote=part[:144],state=state),
                                          reason="前文只写了"+earlier["state"]+"，请核对何时、由谁证实行动完成。"))
            if len(links)>=6:
                return links
    return links


def review(memory,body,context=None):
    """Point out candidate reversals, never certify that a statement is true or false."""
    from .narrative import terms
    changes={}
    current=extract(body)
    by_line=body.split("\n")
    for old in (memory or {}).get("entries",[]):
        if old["state"] not in ("推测","判断","否定","改判","转述"):
            continue
        previous=old["quote"]
        before=terms(previous)-terms(old["speaker"])
        choices=[]
        for new in current:
            if new["state"] not in ("判断","改判","完成","否定"):
                continue
            if old["speaker"] and new["speaker"] and old["speaker"]!=new["speaker"]:
                continue
            phrase=new["quote"]
            if phrase==previous:
                continue
            date=bool(re.search(r"昨天|昨日|昨晚|今天|当晚",previous) and re.search(r"去年|前年|上月|上个月|年前",phrase))
            if date and not CHANGE.search(phrase) and any(t in previous and t in phrase for t in
                    ("昨天下午","昨天上午","昨晚","今天上午","今天下午","昨日傍晚")):
                date=False
            shared=before & terms(by_line[new["line"]-1] if date else phrase)
            shared-=set(old.get("mentioned",[]))
            shared-={"不是","一个","就是","没有","这里","已经","知道","他的","那个","时候","她的","肯定","这次","今天","我们","怎么","什么","他们"}
            # A salient noun in two qualified names can be the only shared character.
            heads=set(re.findall(r"的([\u4e00-\u9fff])(?=[。，！？、]|$)",previous))
            shared.update(h for h in heads if h in phrase and h not in "人事话手心时候东西")
            if not shared:
                continue
            shift=(bool(EXCLUSION.search(previous)) and new["state"] in ("判断","改判") or
                   bool(EXCLUSION.search(phrase)) and old["state"]=="判断")
            if not (shift or date or new["state"]=="改判" or old["state"]=="推测" and new["state"]=="判断"):
                continue
            nearby="\n".join(by_line[max(0,new["line"]-3):new["line"]])
            topic=sorted(shared,key=lambda t:(-len(t),t))[0]
            reason="时间说法变化" if date else "判断可能变化"
            reason+="，附近有改判提示，请核对依据。" if CHANGE.search(nearby) else "，请核对说话者及新证据。"
            shown=new
            if date and topic not in phrase:
                line=by_line[new["line"]-1]
                start=max(0,line.find(topic)-20)
                shown=dict(new,column=start+1,quote=line[start:start+144])
            choices.append((10*date+len(shared),dict(topic=topic,before=old,after=shown,reason=reason)))
        if choices:
            score,link=max(choices,key=lambda x:x[0])
            location=link["after"]["line"]
            if location not in changes or score>=changes[location][0]:
                changes[location]=(score,link)
    chains=causality.progress(body,phase)
    return dict(claims=[r for r in current if r["state"]!="完成"][:12],chains=chains,
                prerequisites=causality.prerequisites(body,causality.prior(memory,context)),
                changes=[changes[n][1] for n in sorted(changes)[:6]],actions=action_links(body,chains))
