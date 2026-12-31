"""Conservative evidence links. Never use a matched phrase to grant edits or write a fact."""
import re
from . import continuity

GUIDE=("先判断行动需要什么前提。更正前交代谁曾发出或听到哪条错误消息，解除前交代此前生效的措施。"
       "对照人物当时能接触的证据，区分听闻、意向、执行和结果。缺少前提时不要编造已发生的事件。")
AUDIT=("cognitiveHints.prerequisites 和 chains 是本稿与已提供前文中的候选证据。核对行动者、对象、"
       "发生顺序和消息来源。片段未覆盖不等于情节不存在，不可据此单独授权改写。")

# trigger, earlier public act, evidence of a held or denied act, question to resolve
SCHEMES=(
    ("公开更正",r"更正(?:启事|声明|公告|通告|通知|广播|一条)|(?:播出?|加播|发布|刊登|发出|收到|宣读)(?:了|过|一份|一条|的|的是|这份|那份|公开){0,3}更正|(?:广播站|本台|电台|报社)更正",
     r"(?:播出|发布|发出|刊登|宣读|传开|散布|转发|误报|错报|广播了|已播|刚播|刚才播|先前播|播过|播了).{0,20}(?:消息|通告|通知|报道|启事|公告|失联|预警|传言|误报|简报)|"
     r"(?:谣言|错误消息|误报|传言|消息).{0,10}(?:已传开|传开了|传遍|传到了|传到|已经传开)|(?:误报了|错报了)|(?:广播站|电台|本台)(?:夜班)?(?:启事|公告|通告)",
     r"先不播|没有播|未播|没播|不许播|尚未发出|暂不发布|没有发出",
     "更正针对哪条已传出的消息？谁曾收到它，人物如何得知？"),
    ("解除警报",r"解除(?:了)?(?:全城|防空|火灾|一级|紧急)?警报|警报(?:已经|已|终于)?解除",
     r"(?:拉响|发出|启动|响起|发布)了?.{0,6}警报|警报(?:声)?(?:已经|已|突然)?(?:响起|响了|大作)",
     r"没有拉响|未发出警报|警报没响|先不拉响","哪一次警报已生效，谁获知可以解除？"),
    ("恢复通行",r"恢复(?:了)?(?:正常)?通行|解除(?:了)?封路|道路解封",
     r"封锁了?.{0,6}(?:道路|路口|公路)|封了路|封路了|道路(?:已经|被|已)?封闭|禁止通行|停止通行",
     r"没有封路|暂不封路|未封锁","此前哪段路被封闭，通行条件何时恢复？"),
    ("撤销命令",r"(?:撤销|撤回|取消|收回)(?:了|刚才的|先前的|那道|这道|原){0,3}命令",
     r"(?:下达|发出|收到|传达|宣读)了?.{0,8}命令|(?:已经|刚才|先前)下令",
     r"没有下令|命令尚未下达|未曾下令","哪道命令已下达，什么时候传到了执行者手上？"),
)
RULES=tuple((topic,re.compile(trigger),re.compile(source),re.compile(hold),question)
            for topic,trigger,source,hold,question in SCHEMES)
WEAK=re.compile(r"假如|如果|若是|是否|要不要|有无|有没有|万一|差点|据说|听说|似乎|猜测|以为|可能|计划|想要|打算|准备|建议|暂缓|尝试|试图|还没|未曾|尚未|没有|并未|没能|不能|不曾|别再|不会|不用|想过|要是|明天|天亮|待会|将要|即将|不要|未能|没|[？?]")
FUTURE=re.compile(r"明天|明早|明晚|待会儿?|稍后|天亮(?:后)?|等会儿?|过会儿?|回头我|下次|下一班|即将|将要|届时")
PART=re.compile(r"[^。！？!?；;，,“”「」：:\n]+[。！？!?；;，,：:]*")


def snippets(body):
    section=0
    for n,line in enumerate(body.split("\n"),1):
        if continuity.BREAK.match(line.strip()):
            section+=1
        for part in PART.finditer(line):
            yield section,n,part[0]


def excerpt(n,text,state,old=None):
    out=dict(line=n,quote=text[:144],state=state)
    if old:
        out.update({k:old[k] for k in ("doc","title","speaker","context") if k in old})
    return out


def prior(memory,context):
    """Only reuse evidence already selected for this request. Excerpt lines are relative."""
    context=context or {}
    entries=list((memory or {}).get("entries",[]))
    entries.extend((context.get("narrativeMemory") or {}).get("entries",[]))
    entries.extend(dict(p,title=f"第{p['chapter']}章",pos=p["chapter"])
                   for p in context.get("priorPassages",[]))
    for ref in context.get("evidence",[]):
        if ref["layer"]=="excerpt":
            entries.extend(dict(line=i,quote=q,title=ref.get("ref","")+" 前文片段")
                           for i,q in enumerate(ref["text"].split("\n"),1) if q.strip())
    return entries


def local_action(item,line,phase):
    """Isolate the clause containing this action, including omitted negations before the quote."""
    q=item["quote"]
    word=item["action"]
    anchor=line.find(q)+q.rfind(word)
    clause=next((m[0] for m in PART.finditer(line) if m.start()<=anchor<m.end()),q)
    if re.search(r"没|未|不曾|不准|不能|不要|并非|不会",clause):
        return "否定"
    if word in ("说","说着","说道","回答") and item["object"] not in clause:
        return phase(item["object"])
    if FUTURE.search(clause) and not re.search(r"已经|当时|那天|那年|事后|之后|终于",clause):
        return "意向"
    if re.search(r"听说|据说|转述|有人说|的人说|据称|传言",clause) or re.search(
            r"(?:的人说|转述|据称|听说|传言)[，,:：]?$",line[:line.find(clause)]):
        return "转述"
    if re.search(r"待查|待核|尚待",clause):
        return "待核"
    if re.search(r"按下了?|拨通了?|挂断了?|播完|接通了",clause) and not WEAK.search(clause):
        return "完成"
    return phase(clause)


def prerequisites(body,entries=()):
    """Earlier retrieved text may suggest a source, never conclusively clear a current question."""
    seen=set()
    result=[]
    sources={}
    def inspect(n,part,old=None):
        for topic,trigger,source,hold,question in RULES:
            if topic in seen:
                continue
            hit=trigger.search(part)
            stop=hit.start() if hit else len(part)
            start=part[:stop]
            if hold.search(start):
                sources[topic]=excerpt(n,part,"暂缓或否定",old)
            elif source.search(start) and not WEAK.search(part) and "更正" not in start:
                sources[topic]=excerpt(n,part,"前文候选" if old else "前提候选",old)
            if not old and hit and not WEAK.search(part) and not FUTURE.search(part) and not re.search(
                    r"不(?:再)?(?:播|发布|解除|撤销|恢复)|无需|拒绝",part):
                prior=sources.get(topic)
                state="待核" if not prior or prior["state"]=="暂缓或否定" else "有候选"
                result.append(dict(topic=topic,state=state,before=prior,after=excerpt(n,part,"后续事件"),
                                   reason=question if state=="待核" else "请核对两处是否对应同一事件和对象。"))
                seen.add(topic)
    for entry in sorted(entries,key=lambda e:(e.get("pos",float("inf")),e["line"])):
        for m in PART.finditer(entry["quote"]):
            inspect(entry["line"],m[0],entry)
    last=0
    for section,n,part in snippets(body):
        if section!=last:
            sources.clear()
            seen.clear()
            last=section
        inspect(n,part)
        if len(result)>=6:
            break
    return result


# Multiple signals are required. A key press alone cannot establish a completed broadcast.
STAGES=(
    (re.compile(r"(?:加播|播报|广播|播出|播音)"),re.compile(r"按下了?(?:播音|广播|话筒)键|打开了?话筒|开始播报"),
     re.compile(r"播完|播报完毕|播音结束|广播结束|播送完毕|播报结束|播出了")),
    (re.compile(r"拨号|打电话|拨通|联系"),re.compile(r"拿起了?听筒|拨了|拨通了?|拨出|按下了?号码"),
     re.compile(r"电话接通|对方接了|接起了?电话|通话结束|挂断了?电话")),
    (re.compile(r"发信|发送|发报"),re.compile(r"按下了?发送键|拍发了?|开始发报"),
     re.compile(r"发送成功|传送完毕|发送完毕|收到了?回执|对方收到")),
)
LEADER=re.compile(rf"^(?P<name>{continuity.WHO})(?=说|打算|准备|想要|计划|要|决定|按下|打开|开始|拿起|拨|拍发|已经|发报|播完)")
SPEAKER=re.compile(rf"(?P<name>{continuity.WHO})(?:说|问|说道|回答)")


def progress(body,phase):
    """Join intention, execution and result in order within one scene and a bounded window."""
    pending={}
    chains=[]
    lines=body.split("\n")
    last=0
    for section,n,part in snippets(body):
        if section!=last:
            pending.clear()
            last=section
        state=phase(part)
        leader=LEADER.match(part)
        named=leader["name"] if leader else ""
        if state in ("询问","尝试","意向"):
            for i,(topic,_,_) in enumerate(STAGES):
                m=topic.search(part)
                if m:
                    speakers=set(SPEAKER.findall(lines[n-1]))
                    speaker=named or (speakers.pop() if len(speakers)==1 else "")
                    pending[i]=dict(topic=m[0],before=dict(excerpt(n,part,state),speaker=speaker))
            continue
        if WEAK.search(part) or FUTURE.search(part) or state in ("否定","推测","转述"):
            continue
        for i,chain in list(pending.items()):
            _,start,end=STAGES[i]
            if n-chain["before"]["line"]>48:
                del pending[i]
                continue
            speaker=chain["before"]["speaker"] or chain.get("during",{}).get("speaker")
            if named and speaker and named!=speaker and (start.search(part) or end.search(part)):
                del pending[i]
                continue
            if "during" not in chain:
                if start.search(part):
                    chain["during"]=dict(excerpt(n,part,"执行"),speaker=named)
                continue
            if end.search(part):
                chain["after"]=dict(excerpt(n,part,"结果"),speaker=named)
                chains.append(chain)
                del pending[i]
                if len(chains)>=6:
                    return chains
    return chains
