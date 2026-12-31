"""Read-only author requests. Only explicit previews may proceed to a model."""
from collections import Counter
import json
import re

from . import archive, editor, entities, planning, reading, signals
from .ledger import claim_key, require, digest

NUM=r"[零〇一二两三四五六七八九十百千万0-9]+"
PATTERNS={
    "people":r"人物关系|角色关系|人际关系|关系网|谁和谁|什么关系|师徒|别名|化名|出场人物|人物档案|人物卡|角色档案|人物表|人物|角色|关系",
    "threads":r"伏笔|未解|未回收|悬念|线索|埋的坑|填坑|没填的坑",
    "search":r"检索|查找|搜索|搜一下|原句|提到过|出现在哪|哪[一几]章|找出.{0,30}出现|在哪.{0,6}出现",
    "review":r"审稿|审读|审查|校对|检查|矛盾|漏洞|连续性|穿帮|错名|逻辑问题",
    "archive":r"建档|建立档案|整理档案|生成档案|补充档案|提取档案",
    "discuss":r"构思|剧情走向|剧情方向|后续剧情|剧情规划|怎么写|下一章写什么|设计剧情|剧情建议|如何发展|接下来写什么|想想|想一想|两个走向|剧情思路",
    "outline":r"大纲|细纲|提纲|场景安排|列纲",
    "draft":r"试写|续写|写一段|写出|写正文|写下[一1]?章|写第"+NUM+r"章|起草|草稿|初稿"
}
TITLES=dict(people="人物与关系",threads="待回收的伏笔",search="正文检索",review="离线审稿",
            archive="补充档案",discuss="构思后续",outline="准备细纲",draft="试写正文",consistency="跨章连续性")
TASKS=("people","threads","search","review","archive")
LIMIT=40
NO_MODEL=r"(?:不|别|禁止|无需|勿)(?:需要|要|得|用|再|许|使用|调用|接入|请求|发送到|发给|让|开启|动用|走|向)?(?:调用|使用|发往)?\s*(?:模型|大模型|外部|AI|API|联网|发送|上传)|(?:只|仅)(?:在)?(?:做|用)?(?:离线|本机|本地)|离线(?:完成|分析|处理|整理|审稿|运行|模式)"
QUOTED=r'[「『“"‘\u300a]([^」』”"’\u300b\n]{1,64})[」』”"’\u300b]'


def number(value):
    if value.isdecimal():
        return int(value[:8])
    digits="零一二三四五六七八九"
    total=cur=group=0
    for c in value.replace("两","二").replace("〇","零"):
        if c in digits:
            cur=cur*10+digits.index(c)
        elif c in "十百千":
            group+=(cur or 1)*{"十":10,"百":100,"千":1000}[c]
            cur=0
        elif c=="万":
            total+=(cur+group or 1)*10000
            group=cur=0
        else:
            raise ValueError("请用数字指定章序，例如第 3 至 8 章。")
    return total+group+cur


def bounds(text,total):
    """Numbers refer to the displayed order of final chapters, not source IDs."""
    s=re.sub(r"(最近|最后|近)几章",r"\g<1>3章",re.sub(r"\s+","",text))
    require(not re.search(r"第"+NUM+r"章(?:和|与|、|及|或|，第)第?"+NUM+r"章",s),
            "目前一次只读取一段连续章序。请分别查询，或写成第 2 至 4 章。")
    span=re.search(r"第?("+NUM+r")章?(?:到|至|[-—~～])第?("+NUM+r")章",s)
    cutoff=re.search(r"(?:截至|截止|读到|看到|写到|到|前)第?("+NUM+r")章",s)
    recent=re.search(r"(?:最近|最后|近|末尾)(?:的)?("+NUM+r")章",s)
    one=re.search(r"第("+NUM+r")章",s)
    start,end=1,total
    if span:
        start,end=map(number,span.groups())
    elif cutoff:
        end=number(cutoff[1])
    elif one:
        n=number(one[1])
        if not (n==total+1 and re.search(r"(?:写|构思|设计|准备|规划|起草|列出)第",s)):
            start=end=n
    elif re.search("最新一章|最后一章|最新章|本章|上一章|最后一回",s):
        start=end=total
    if recent:
        n=number(recent[1])
        require(n>0,"最近章数应大于零。")
        start=max(start,end-n+1)
    if total or (span or cutoff or one and not re.search(r"(?:写|构思|设计|准备|规划|起草|列出)第[一1]章",s)):
        require(1<=start<=end<=total,f"当前有 {total} 章正式正文，请核对起止章序。")
    return start,end


def parse(request,total):
    require(isinstance(request,str) and 0<len(request.strip())<=1200 and "\0" not in request,
            "请用 1 至 1200 个字符描述任务。")
    ask=request.strip()
    text=re.sub(QUOTED,"关键词",ask)
    found=set()
    for clause in re.split(r"[，,。；;！!\n]|然后|再帮我|接着|最后帮我|但(?:是)?|并且",text):
        for key,pattern in PATTERNS.items():
            for match in re.finditer(pattern,clause):
                prefix=clause[:match.start()].rstrip()
                if re.search(r"(?:不要|不用|不必|不需要|无需|别|禁止|暂不|先不|勿|不)(?:再|去|帮我|生成|整理|写|检查|做|进行|输出|列|设计|看|查|提取|任何|补充|处理|正文|章节|的|直接|\s)*$",prefix):
                    continue
                found.add(key)
    if re.search(r"不(?:要|用|必|需要)?(?:生成|写|试写|续写)?(?:正文|草稿|初稿)|只(?:要|写|列|给)(?:细纲|大纲|提纲|思路)",text):
        found.discard("draft")
    if "review" in found and re.search("检查.{0,15}(关系|伏笔|线索)",text) and not re.search("审稿|审读|矛盾|错名|漏洞|连续性|穿帮",text):
        found.discard("review")
    if re.search(QUOTED,ask) and re.search(r"(?:查|找|搜)\s*关键词|关键词.{0,6}出现",text) and not re.search(
            r"(?:不要|不用|不必|别|无需|不需要|不)(?:查|搜|找|检索)",text):
        found.add("search")
    mode=next((k for k in ("draft","outline","discuss") if k in found),None)
    scope=text
    tails=3
    recent=re.search(r"(?:根据|结合|参考|接续|依据)\s*(?:最近|近|最后)\s*("+NUM+r"|几)章",text)
    if recent and mode:
        if found.intersection(TASKS) and re.search(r"[，。；,;]|然后|接着|再",text[:recent.start()]):
            # A distinct final clause can constrain the creative excerpts alone.
            scope=text[:recent.start()]+text[recent.end():]
        tails=3 if recent[1]=="几" else number(recent[1])
        require(1<=tails<=10,"创作衔接最多引用 10 个章末，请缩小范围。")
    start,end=bounds(scope,total)
    keyword=re.search(QUOTED,ask)
    if not keyword:
        keyword=re.search(r"(?:检索|搜索|查找|搜一下)(?:一下)?\s*([^，。；,\s]{1,40})",ask)
    if "search" in found and len(found)>1 and (not keyword or not re.search(QUOTED,ask)
          and re.search(r"关系|伏笔|线索|悬念|人物",keyword[1])):
        found.discard("search")
    limited=bool(re.search(r"截至|截止|读到|看到|只看|仅看|只查|仅查|只根据|不剧透|不要剧透|"
                           r"不(?:需要|要|用)?(?:参考|引用|附带|使用)?(?:作者|剧情|后续)?(?:规划|计划|记忆)",scope))
    return dict(query=ask,steps=[k for k in TASKS if k in found],mode=mode,first=start,last=end,tails=tails,
                keyword=keyword[1].strip() if keyword else "",limited=limited,
                offline=bool(re.search(NO_MODEL,text,re.I)),
                omitText=bool(re.search(r"不(?:要|用|必|得)?(?:附带|引用|发送|带上|提供|附上)(?:正文|原文)",text)))


def row(tag,text,doc=None,line=None,quote="",note=None):
    return dict(tag=tag,text=text,doc=doc,line=line,quote=quote,note=note)


def proof(n,tag,text=None):
    return row(tag,text or n["text"],n["doc"],n["line"],n["quote"],n["id"])


def section(key,items,empty,total=None):
    return dict(key=key,title=TITLES[key],items=items[:LIMIT],total=len(items) if total is None else total,empty=empty)


def people(index,notes,query):
    """Keep distinct cards distinct, including people with identical display names."""
    names={}
    for key,c in index["cards"].items():
        if c["kind"]!="person":
            continue
        base="、".join(c["names"])
        names[key]=base+("（"+"、".join(c["roles"])+"）" if c["roles"] else "")
    same={name for name,n in Counter(names.values()).items() if n>1}
    for key in names:
        if names[key] in same:
            names[key]+=" · "+key[-4:]
    targets={k for k in names if any(n in query for n in index["cards"][k]["names"])}
    focused={k for k in targets if any(role+n in query for role in index["cards"][k]["roles"]
                                        for n in index["cards"][k]["names"])}
    targets=focused or targets
    matches=set()
    facts,interactions,tentative=[],[],[]
    def selected(n):
        return bool(matches.intersection(n["mentions"])) if targets else True
    for k in targets:
        matches.update(index["cards"][k]["mentions"])
    seen=set()
    for event in index["events"].values():
        key=event["note"]
        n=notes.get(key)
        if not n or event["state"]=="ignored" or not selected(index["evidence"][key]):
            continue
        verb=event["verb"]
        if verb not in ("relation","alias","transfer","exchange"):
            continue
        seen.add(key)
        if event["state"]!="ready" or n["state"]!="ready" or n["layer"]!="fact":
            tentative.append(proof(n,"待核对"))
            continue
        ids=event["ids"]
        a,b=names.get(ids.get("actor")),names.get(ids.get("other"))
        if verb=="relation" and a and b:
            facts.append(proof(n,"关系",a+"是"+b+"的"+event["relation"]))
        elif verb=="alias":
            facts.append(proof(n,"别名"))
        else:
            interactions.append(proof(n,"互动"))
    for key,n in notes.items():
        if key in seen or n.get("smart") not in ("人物","别名","关系"):
            continue
        if targets and not selected(index["evidence"].get(key,{"mentions":[]})):
            continue
        if n["state"]=="ready" and n["layer"]=="fact":
            facts.append(proof(n,n["smart"]))
        else:
            tentative.append(proof(n,"待审核"))
    cards=[]
    for k in sorted(targets or names.keys(),key=lambda k:names[k]):
        mids=[index["mentions"][mid] for mid in index["cards"][k]["mentions"]]
        basis=next((notes[n] for m in mids for n in m["notes"] if n in notes and notes[n]["state"]=="ready"),None)
        if basis:
            cards.append(proof(basis,"人物卡",names[k]))
    unassigned={}
    for m in index["mentions"].values():
        if m["kind"]!="person" or m["entity"] or (targets and m["name"] not in query):
            continue
        n=next((notes[k] for k in m["notes"] if k in notes),None)
        if n:
            unassigned.setdefault(m["name"],[]).append(n)
    for name,items in sorted(unassigned.items(),key=lambda x:-len(x[1])):
        tentative.append(proof(items[0],"身份待核",f"{name} · {len(items)} 处提及"))
    return section("people",facts+interactions+cards+tentative,
                   "所选范围还没有可列出的关系。先按名字整理人物，或用智能建档提取关系。")


def unresolved(index,notes,plans):
    rows=[]
    known=set()
    pending=set()
    for event in index["events"].values():
        if event["verb"] in ("plant","payoff"):
            if event["state"]=="ready":
                known.add(event["note"])
            elif event["state"]!="ignored":
                pending.add(event["note"])
    for c in index["cards"].values():
        stage=c["state"]
        if c["kind"]=="thread" and stage.get("stage")=="open":
            key=index["events"][stage["last"]]["note"]
            if key in notes and notes[key]["state"]=="ready":
                rows.append(proof(notes[key],"尚未回收","、".join(c["names"])))
    for p in plans:
        if p["kind"]=="thread" and p["state"] in ("next","late","live"):
            todo=next((b for b in p["beats"] if not b["proof"]),None)
            detail="第 "+str(todo["chapter"])+" 章 · "+todo["text"] if todo else p["body"]
            rows.append(row("作者计划",p["title"]+" · "+detail))
    for key,n in notes.items():
        if key in known:
            continue
        if key in pending:
            rows.append(proof(n,"事件待核"))
        elif n.get("smart")=="伏笔":
            rows.append(proof(n,"回收状态待核" if n["state"]=="ready" else "待审核"))
    return section("threads",rows,"当前范围没有已登记的未解线索或待兑现计划。未登记的伏笔仍可能存在。")


def search(docs,term):
    hits=[]
    total=0
    if term:
        for key,doc in docs.items():
            for i,line in enumerate(doc["body"].splitlines(),1):
                at=line.find(term)
                if at<0:
                    continue
                total+=1
                if len(hits)<LIMIT:
                    hits.append(row("原文",term,key,i,line[max(at-68,0):at+len(term)+100]))
    return section("search",hits,"未找到包含该关键词的行。" if term else "请将要查的原词放在引号内，例如「旧信」。",total)


def pending_chapters(book,docs,notes,steps,sections):
    """Preview rule extraction without persisting identities or changing old rulings."""
    queue=archive.archive(book,preview=True)["queue"] if docs else []
    scope=[k for k in queue if k in docs]
    if not scope and "archive" not in steps:
        return
    blocked={claim_key(n) for n in notes.values() if n["status"] in ("rejected","retired","corrected")}
    existing={(n["doc"],n["quote"]) for n in notes.values() if n["status"] in ("accepted","pending")}
    items=[]
    total=0
    for key in scope:
        d=docs[key]
        candidates,_=reading.rules(d,{})
        for n in candidates:
            if (key,n["quote"]) in existing or claim_key(dict(n,who=n.get("who",""))) in blocked:
                continue
            signal=signals.parse(n["quote"])
            verb=signal["verb"] if signal else None
            if "archive" not in steps and not ("threads" in steps and verb in ("plant","payoff")
                or "people" in steps and (n["people"] or verb in ("relation","alias"))):
                continue
            total+=1
            if len(items)<LIMIT:
                line=d["body"].count("\n",0,d["body"].index(n["quote"]))+1
                items.append(row("试读待核",n["quote"],key,line))
    part=section("archive",items,"所选范围暂无新增候选。",total)
    part["hint"]=f"范围内 {len(scope)} 章待建档。仅在本机试读，未写入档案。正式建档会再核对前后文。"
    part["canBuild"]=bool(scope and len(scope)==len(queue))
    sections.append(part)


def continuity_checks(index,rows,docs):
    """Separate cross-chapter evidence gaps from old claims that need rechecking."""
    alerts=[]
    for issue in index["issues"]:
        event=index["events"][issue["event"]]
        n=rows[event["note"]]
        if event["state"]!="ignored" and n["doc"] in docs and n["state"]=="ready":
            alerts.append(proof(n,"事件待核",issue["message"]))
    for n in rows.values():
        if n["doc"] not in docs or n["layer"]=="plan" or n["state"]!="check":
            continue
        reason="、".join(n["reasons"]) or "依赖的前文有变化"
        alerts.append(row("旧档案待核",reason+" · 旧判断「"+n["text"]+"」",n["doc"],note=n["id"]))
    part=section("consistency",alerts,"已建档记录中暂未发现这几类问题。未建档的情节仍需另行核实。")
    part["hint"]="按已登记事件检查物品交接、能力变化、伏笔回收与改稿影响。提示需要对照原文，不能直接判定为剧情错误。"
    return part


def audit(book,docs,goal,limited):
    if not docs:
        return section("review",[],"请先导入正式章节，或在自主审稿里选择工作稿。")
    key=next(reversed(docs))
    doc=docs[key]
    if len(doc["body"])>24000:
        return section("review",[],"本章超过 24000 字符，请在自主审稿中分段审读。")
    prior=[k for k,v in book.docs().items() if v["kind"]=="final" and v["pos"]<doc["pos"]]
    anchor=prior[-1] if prior and not limited else None
    report=editor.prepare(book,dict(body=doc["body"],title="本机审读",goal=goal,source=key,
               sourceDigest=doc["digest"],at=anchor))
    items=[row("审稿提示",i["title"]+" · "+i["reason"]+" "+i["fix"],key,i.get("line"),i.get("quote",""))
           for i in report["issues"]]
    result=section("review",items,"离线规则暂未发现需提示的问题，仍建议通读全文。")
    result["hint"]="审读《"+doc["title"]+"》"+("，参考此前已采纳的档案。" if anchor else "，仅核对本章。")+"审稿建议仅供核对。"
    return result


def run(book,request,*,for_writer=False):
    all_docs={k:d for k,d in book.docs().items() if d["kind"]=="final"}
    spec=parse(request,len(all_docs))
    first,end=spec["first"],spec["last"]
    keys=list(all_docs)[first-1:end]
    docs={k:all_docs[k] for k in keys}
    recent=keys[-spec["tails"]:]
    at=keys[-1] if keys else None
    steps=spec["steps"]
    rows=book.report()["notes"]
    notes={k:n for k,n in rows.items() if n["doc"] in docs and n["state"] in ("ready","pending")
           and not n["reasons"] and n["layer"]!="plan"}
    scan=bool(at and not for_writer and first==1 and "review" in steps and
              re.search(r"全书|整本|跨章|剧情漏洞",request))
    idx=entities.index(book,at=at) if at and (scan or any(k in steps for k in ("people","threads"))) else None
    board=planning.Board(book) if at and not spec["limited"] and first==1 and end==len(all_docs) and (
        "threads" in steps or spec["mode"]) else None
    plans=board.rows() if board else []
    sections=[]
    if "people" in steps:
        sections.append(people(idx,notes,request) if idx else section("people",[],"还没有正式章节。"))
    if "threads" in steps:
        part=unresolved(idx,notes,plans) if idx else section("threads",[],"还没有正式章节。")
        part["hint"]="按已确认的埋设和回收记录核对。"+("作者计划不代表已发生。" if board else "限定章序时不引入全书计划。")
        sections.append(part)
    if "search" in steps:
        sections.append(search(docs,spec["keyword"]))
    if "review" in steps and not for_writer:
        if scan:
            sections.append(continuity_checks(idx,rows,docs))
        sections.append(audit(book,docs,request,first>1 and (spec["limited"] or first!=end or end!=len(all_docs))))
    if not for_writer and any(k in steps for k in ("archive","people","threads")):
        pending_chapters(book,docs,rows,steps,sections)
    mode=spec["mode"]
    prompt=""
    if mode:
        prompt=request.strip()+"\n"+dict(discuss="根据已核实的材料提出两种可选走向，说明人物动机、冲突和代价。先不写正文。",
            outline="按场景列出目标、阻碍、转折和章末悬念，只写细纲。",draft="试写一份独立候选稿，保留已有视角和人物知情范围。")[mode]
        prompt+="\n分清原文、角色所知和作者计划。材料不足处标为待定，不把创作提议当成事实。"
    result=dict(spec=spec,at=at,sections=sections,recent=recent,goal=prompt,
                action=TITLES.get(mode),count=len(keys),total=len(all_docs))
    if not for_writer:
        return result
    return result,docs,notes,board


def context(book,options):
    """Rebuild a bounded task context. No client result rows or plan text are trusted."""
    ask=options["assignment"]
    require(options.get("view")=="author" and options.get("mode") in ("draft","discuss","outline")
            and not any(options.get(k) for k in ("excerpt","focus","memory","plans","reviewParent","style")),
            "任务材料只可用于独立的作者创作对话。")
    result,docs,notes,board=run(book,ask,for_writer=True)
    spec,at=result["spec"],result["at"]
    require(spec["mode"] and not spec["offline"] and at==options.get("at"),"任务范围已变更或仅限离线，请重新整理。")
    scope=dict(view="author",at=at,focus="",plans=False,excerpt=False,group="writing",assignment=ask)
    original=book.brief(at,"author") if at else dict(records=[],author_only=[],through=0)
    records=[r for r in original["records"] if r["id"] in notes]
    priority={r["note"] for s in result["sections"] for r in s["items"]
              if r["tag"] in ("关系","别名","尚未回收","互动","人物卡")}
    selected=[]
    left=10000
    for r in sorted(records,key=lambda r:(r["id"] in priority,r["pos"]),reverse=True):
        size=len(json.dumps(r,ensure_ascii=False))
        if size<=left and len(selected)<70:
            selected.append(r)
            left-=size
    selected.sort(key=lambda r:r["pos"])
    all_notes=book.notes() if original["author_only"] else {}
    brief=dict(view="author",through=original["through"],records=selected,
               author_only=[r for r in original["author_only"] if all_notes.get(r["target"],{}).get("doc") in docs])
    used={r["id"] for r in selected}
    focused=[dict(ref=r["note"],kind=r["tag"]) for s in result["sections"] for r in s["items"]
             if r["note"] in used and r["tag"] in ("关系","别名","尚未回收","互动")]
    if focused:
        brief["taskEvidence"]=focused
    require(len(json.dumps(brief["author_only"],ensure_ascii=False))<=12000,"作者裁定过长，请缩小范围。")
    if result["recent"] and not spec["omitText"]:
        matches=[dict(title=docs[r["doc"]]["title"],line=r["line"],text=r["quote"])
                 for s in result["sections"] if s["key"]=="search" for r in s["items"][:6]]
        if matches:
            brief["searchExcerpts"]=matches
        # Earlier excerpts must not count as the last scene in the continuity check.
        brief["excerpt"]=dict(kind="final",text=docs[at]["body"][-600:],title=docs[at]["title"])
        if len(result["recent"])>1:
            brief["earlierEndings"]=[dict(title=docs[k]["title"],text=docs[k]["body"][-600:])
                                       for k in result["recent"][:-1]]
    if board:
        brief["memory"]=board.recall(at,"")
    basis=digest(json.dumps([scope,[(k,d["digest"]) for k,d in docs.items()],brief],sort_keys=True))
    return scope,basis,brief,len(records)
