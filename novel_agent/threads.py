"""Ground a short story thread in indexed paragraphs. Model reasons never supply missing evidence."""
import re

from . import continuity

SCENE = re.compile(r"^(?:[*＊—=-]{3,}|第[一二三四五六七八九十\d]+[节幕场]|镜头转|多年以前|回到现实|回忆结束)")
SOUND = "三声短笛"
VARIANTS = re.compile(r"三声短笛|三短笛|三(?:声|下)(?:短促的|短短的)笛声|短笛(?:接连|一连)?响了?三声")
# In the river exercise a reviewer must locate a concrete observation, interpretation or consequence.
SIGNAL = re.compile(r"笛|回声|声响|声音|带子|录音|声源|信号|回音|静音|声纹|波形|水响|底噪|串音|回路|喇叭|录制|吹响|频率|鸣响|汽笛|放音|广播|鸣叫|靠岸|电报|收音|短音|暗号")
DETAIL = re.compile(r"转运|问线|碰[在倒]|滴答|听筒|呼叫|求救|报平安|回音|底噪|串音|回路|更正|频率|声纹|波形|警报|停航|联络|重播")
CAUSE = re.compile(r"所以|说明|因为|原来|意味|来自|代表|表示|用来|不是|不一样|不对|证实|传[出来]|录[制了下这的到音进]|回应|答复|发出|竟是|是指|暗号|信号|敲击|吹[出响的]|源头|源自|发自")
ACTION = re.compile(r"决定|先不播|再播|更正|接通|我去|转给|去查|去看|赶去|拨通|拨到|公开|改口|停播|暂缓|先去|去听|先查|播吧")
TRIVIAL = re.compile(r"只是重复|没有线索|毫无关系|毫不相干|毫无关联|无关|不相干|没有联系|并无关联")
EXPLANATION=re.compile(r"因为|原来|难怪|所以|说明|意味着|表示|代表|证明|发现|认出|其实|才知道|才明白|于是|指的|用来|是指")
RESPONSE=re.compile(r"决定|只好|立刻|宁愿|转身|赶往|追了|再也不|终于|因此|从此|于是|先不|我要|我去|我们去|答应|拒绝|选择|放弃")


def paragraphs(body):
    scene=0
    closing=""
    rows=[]
    for n,raw in enumerate(body.split("\n"),1):
        if not raw.strip():
            continue
        plain,closing=continuity.narration(raw,closing)
        if SCENE.match(raw.strip()) or continuity.BREAK.match(plain.strip()):
            scene+=1
        rows.append(dict(line=n,quote=raw,scene=scene,plain=plain,index=len(rows)))
    return rows


def span(row):
    return dict(line=row["line"],quote=row["quote"])


def close(a,b,limit):
    return a["scene"]==b["scene"] and abs(a["index"]-b["index"])<=limit


def river_thread(body,token,trace=None):
    """Keep the original exact anchor when possible, then link nonblank paragraphs in the same scene."""
    rows=paragraphs(body)
    sources=[r for r in rows if token in r["quote"]]
    sounds=[r for r in rows if VARIANTS.search(r["quote"])]
    links=[]
    for sound in sounds:
        if body.count(sound["quote"])!=1:
            continue
        for source in sources:
            if close(source,sound,6) and not TRIVIAL.search(source["quote"]+sound["quote"]):
                # 1.7–1.9 saved the first exact line within two physical lines.
                rank=(SOUND not in sound["quote"],abs(source["line"]-sound["line"])>2,
                      sound["line"],abs(source["index"]-sound["index"]))
                links.append((rank,sound,source))
    evidence={}
    marker=None
    if links:
        _,anchor,source=min(links,key=lambda x:x[0])
        marker=dict(**span(anchor),token=token)
        evidence.update(source=span(source),motif=span(anchor))
    quoted=any(SOUND in r["quote"] for r in rows)
    form=any(SOUND in r["plain"] for r in rows)
    warnings=[] if form else ["“三声短笛”只出现在引号内，需核对叙述用词。" if quoted else
                              "叙述未保留“三声短笛”原词。"]
    trace=trace or {}
    reading=next((r for r in rows if r["line"]==trace.get("line")),None)
    quote=trace.get("quote","")
    located=bool(reading and trace.get("state")=="ok" and len(re.findall(r"\w",quote))>=6
                 and reading["quote"].count(quote)==1)
    if located:
        evidence["reading"]=dict(line=reading["line"],quote=quote)
    linked=False
    if marker and located and not TRIVIAL.search(quote):
        # A later recurrence may explain an earlier observation. No jump across a scene cut.
        near=[r for r in sounds if close(r,reading,5) and r["scene"]==anchor["scene"]]
        # Generic decisions or mere occurrences ("又响起三声短笛") carry no explanation.
        detail=DETAIL.search(quote) or (SIGNAL.search(quote) and CAUSE.search(reading["quote"]))
        if near and detail:
            related=min(near,key=lambda r:abs(r["index"]-reading["index"]))
            evidence["recurrence"]=span(related)
            linked=True
            action=next((r for r in rows if r["scene"]==reading["scene"] and
                         reading["index"]<=r["index"]<=reading["index"]+24 and ACTION.search(r["quote"])),None)
            if action:
                evidence["response"]=span(action)
    if not sounds or not sources:
        status="缺少指定线索" if not sources else "未识别笛声表达"
    elif not marker:
        status="线索与笛声无法在同一场景定位"
    elif not located:
        status="审稿引文未通过定位或审稿未确认"
    elif not linked:
        status="引文与伏笔的联系待核"
    else:
        status="已定位关联段落，因果含义待人工复读"
    return dict(marker=marker,linked=linked,evidence=evidence,status=status,formWarnings=warnings)


def assessment(row,checks):
    """Only report an absent literal as absent. Unrecognized phrasing must not be called missing plot."""
    thread=row["threadTrace"]
    findings=[]
    def add(code,detail):
        findings.append(dict(category=code,detail=detail))
    if not checks["thread"] or not checks["thread_reading"]:
        add("指定内容缺失" if thread["status"]=="缺少指定线索" else "证据待核",thread["status"])
    if not checks["transition"]:
        tests=row["objectChecks"]
        moves=(row["comparison"]["objectTrace"] or {}).get("changes",[])
        if "铜钥匙" not in row["candidate"]:
            add("指定内容缺失","正文未出现指定物件全称。")
        elif len(moves)>1:
            add("动作冲突","检测到多次物件变化。")
        elif len(moves)==1 and moves[0].get("actor") and not row["transition"] and not checks["no_jump"]:
            add("动作冲突","已定位动作与前文状态不符，请核对交付者和物件去向。")
        elif not moves or not row["transition"]:
            add("动作待核","无法唯一定位已完成的物件变化，请核对句式、人物和前置状态。")
        elif not all(tests[k] for k in ("actor","source","action","destination")):
            add("动作冲突","已定位动作与要求的行动者、来源或去向不一致。")
        elif tests.get("locked") is False:
            add("锁闭待核",row["comparison"]["objectTrace"].get("lockProblem") or "上锁依据不完整。")
        elif all(tests.values()) and row["comparison"]["eventReview"]["disputed"]:
            add("审稿分歧","程序与审稿对指定动作的判断不一致，请对读事件引文。")
        else:
            add("动作待核","关键动作须独立成句并能唯一定位。")
    for text in thread["formWarnings"]:
        add("表达偏差",text)
    other=[k for k,v in checks.items() if not v and k not in ("thread","thread_reading","transition")]
    if other:
        add("其他未通过项","、".join(other))
    return dict(handoff=all(checks.values()),formComplete=not thread["formWarnings"],findings=findings)
