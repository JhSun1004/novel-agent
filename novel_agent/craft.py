"""Author-directed prose suggestions. No manuscript edits, canon updates or numeric quality score."""
import re
from collections import Counter, defaultdict
from statistics import median

from . import behavior, voice
from .ledger import require
from .reading import NAME, TITLE, subject
from .signals import ROLE

RULE = ("人物口吻与动作是作者选定的表达参考。根据当下处境变化，不要照抄备注、样本或统计数字。"
        "不得用口吻推导人物身份、经历、动机或知情范围。不要为展示习惯擅自安排人物出场或强加动作。")
PLAN = ("从人物眼下想要什么出发，选择一次会改变局面的行动。想清本章开头和结尾人物的态度、"
        "关系或读者的判断有何变化。按目标保留余味，不强加反转。")
OUTLINE = ("每场只安排有用的观察、选择和后果。考虑在何处放慢、何处省略。"
           "若有本章到期的伏笔，区分埋设、推进和兑现，不提前揭底。")
DRAFT = ("在指代清楚时省略连用的全名，换人时及时点明。让不同人物通过措辞、应答方式和选择显出区别。"
         "把作者的限制落实成动作或留白，不让人物逐条声明自己没有做什么。"
         "选一处影响选择的现场细节，按场景需要调整句段长短。情绪变化要有诱因，避免连续解释感受。"
         "若有到期的线索，按约定推进。按指定终点收束，允许安静结尾，勿在末句解释悬念。")
REVIEW = ("prose 是当前稿件的局部观察。回看上下文，排除刻意反复、指定用句和视角需求。"
          "核对不同人物的对白与行动、重复句首、目标复述、场景停顿、情绪转变的诱因及结尾余味。"
          "按本章计划区分埋设和兑现。文风和规划均不能充当事实证据，纯文学建议不得标为 conflict。")
RULE += behavior.RULE
PLAN += behavior.PLAN
OUTLINE += behavior.OUTLINE
DRAFT += behavior.DRAFT
REVIEW += behavior.REVIEW
TAG = r"(?:轻声|低声|小声|笑着|冷冷地|又|反|追|接着)?(?:说道|问道|答道|回答道|回答|说|问|道|喊道|喊|嘟囔|反问|追问)"
GESTURE = re.compile(r"点了点头|摇了摇头|深吸了一口气|叹了口气|皱了皱眉|抬起头|低下头|抿了抿嘴|"
                     r"眨了眨眼|攥紧拳头|握紧拳头|咬了咬牙|耸了耸肩|揉了揉眼睛|摸了摸鼻子|顿了顿|沉默了片刻")
FEEL = re.compile(r"高兴|开心|兴奋|紧张|害怕|恐惧|愤怒|生气|难过|悲伤|失望|焦急|焦虑|心虚|不安|犹豫|安心|后悔|尴尬|沮丧|惊讶|绝望")
RESPONSE = re.compile(r"松了口气|屏住呼吸|一怔|顿住|停住|停了停|哽住|发抖|攥紧|改口|缩回|松开|迟疑|僵住|愣住|转身|咽回去|没再问|没动|没抬头|没接话|避开视线|收回目光")
SCENE_MARKS = [*voice.SENSE_RE.items(),
               ("听觉",re.compile(r"雨声|钟声|脚步|门铃响|铃响了|敲了半点")),
               ("视觉",re.compile(r"蒙着雾|白雾|雨[丝滴水]?沿|灯下|泛白|水痕")),
               ("听觉",re.compile(r"响了[一两几\d]声|敲门声|滴答|吱呀|嗡嗡|笃笃|叩门声")),
               ("视觉",re.compile(r"灯(?:光)?(?:还|仍)?亮着|熄灭|夜雾|微光|白痕")),
               ("嗅味",re.compile(r"机油味|铁锈味|烟味|汗味|花香|饭香|潮气"))]
FORM = re.compile(r"(?:[^，。]{0,7})(忽然|突然|忍不住|不由得|不禁|只见|与此同时|紧接着|然后|就在这时|似乎|仿佛|眼看着)")
META = re.compile(r"本章(?:到此|结束|完结)|欲知后事|为下文埋下|故事才刚刚开始|一切才刚刚开始|真正的[^\n。]{1,8}才刚刚开始|"
                  r"殊不知|谁也没有想到|这正是[^\n。]{1,12}的伏笔|接下来会发生什么")
SPEECH_LIMIT = 12


def cast_lines(text, groups):
    require(isinstance(text,str) and len(text)<=2400 and "\0" not in text,"人物参考最多 2400 字符")
    result = []
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = [s.strip() for s in re.split("[|｜]",line)]
        require(len(parts)<=3 and re.fullmatch(r"[\w·]{1,20}",parts[0]) and
                all(len(s)<=120 and s.isprintable() for s in parts[1:]),"每行填称呼、说话习惯和动作习惯，以竖线分隔。称呼至多 20 字，习惯各至多 120 字")
        name,speech,action = (parts+["",""])[:3]
        require(name not in {"我","你","他","她","它","他们","她们"} and not any(r["name"]==name for r in result),
                "请使用不同的明确称呼，同名人物可加身份前缀")
        result.append(dict(name=name,speech=speech,action=action))
    require(len(result)<=SPEECH_LIMIT,"一份档案最多 12 位人物")
    require(not result or "dialogue" in groups,"填写人物参考时请同时选中对话方式")
    return result


def turns(body, names, corner=False):
    """Merge a shared, explicit speech tag. Never promote narrative guesses to measurements."""
    names_rx = "|".join(re.escape(s) for s in sorted(names,key=lambda s:(-len(s),s)))
    before = re.compile(rf"(?:^|[。！？!?，,；;”」\x22])\s*({names_rx}){TAG}[：:,，]\s*$")
    after = re.compile(rf"^\s*({names_rx}){TAG}(?=$|[。！？!?，,；;])")
    near = re.compile(rf"(?:^|[。！？!?，,；;”」\x22])\s*({names_rx})(?=把|抬|低头|摇头|看|盯|拿|笑|放|停|伸|没有|没|垂|端|指)")
    for line,part in enumerate(body.split("\n"),1):
        if not any(c in part for c in '“"「'):
            continue
        spans,mask,unpaired=voice.split_quotes(part,corner)
        if unpaired:
            continue
        if not spans:
            continue
        # A single nearby name in a narrative action is only a possible speaker.
        possible=set()
        if names:
            narrative="".join(" " if mask[i] and c not in '”」"' else c for i,c in enumerate(part))
            possible.update(near.findall(narrative))
            if len(possible)==1 and any(n in narrative for n in names if n not in possible):
                possible.clear()
        pending=None
        for left,right in spans:
            head=before.search(part,max(0,left-48),left) if names else None
            tail=after.match(part[right+1:right+49]) if names else None
            text=part[left+1:right]
            if not voice.words(text):
                continue
            who=(head or tail)[1] if bool(head)!=bool(tail) else ""
            maybe=next(iter(possible)) if len(possible)==1 and not (head or tail) else ""
            if pending:
                if who and head and who==pending["name"] and head.start(1)==pending["tag"]:
                    pending.update(text=pending["text"]+text,tag=None,parts=2)
                    continue
                yield pending
            pending=dict(name=who,maybe=maybe,line=line,text=text,excerpt=text[:160],parts=1,
                         tag=right+1+tail.start(1) if tail else None)
        if pending:
            yield pending


def attributed(body, names, corner=False):
    if names:
        for row in turns(body,names,corner):
            if row["name"]:
                yield row["name"],row["line"],row["text"]


def speech_stats(lines):
    count=len(lines)
    return dict(count=count, length=median(n for n,q in lines) if count>=3 else None,
                questions=round(100*sum(q for n,q in lines)/count) if count>=5 else None)


def learn(cast, samples, corner):
    if not cast:
        return []
    names = [s["name"] for s in cast]
    data=defaultdict(list)
    for text in samples:
        for who,_,utterance in attributed(text,names,corner):
            data[who].append((voice.words(utterance),bool(re.search("[？?]",utterance))))
    return [dict(person,**speech_stats(data[person["name"]])) for person in cast]


def describe(person):
    traits=[person["name"]]
    if person["speech"]:
        traits.append("说话习惯 "+person["speech"])
    if person["action"]:
        traits.append("动作习惯 "+person["action"])
    if person["length"] is not None:
        traits.append(f"引语长度中位数 {person['length']} 字")
    if person["questions"] is not None:
        traits.append(f"问句占比 {person['questions']}%")
    return " · ".join(traits)


def units(body):
    """Retain exact line spans. Dialogue is masked for narration-only rules."""
    _,mask,_=voice.split_quotes(body,True)
    offset=0
    for n,line in enumerate(body.split("\n"),1):
        for match in re.finditer(r"[^。！？!?…]+(?:[。！？!?…]+[”」\x22]?)?",line):
            original=match[0]
            left=offset+match.start()
            plain="".join(" " if mask[left+i] else ch for i,ch in enumerate(original)).strip()
            if not voice.words(original):
                continue
            yield dict(line=n,quote=original.strip(),plain=plain,size=voice.words(original))
        offset+=len(line)+1


def first_name(plain,names):
    for name in names:
        if plain.startswith(name):
            return name
    who=subject(plain)
    if who and not who.start():
        return plain[:who.end("who")]
    match=re.match(rf"((?:{ROLE})?(?:{TITLE}|{NAME}))(?=(?:忽然|突然|又|轻轻)?(?:伸手|抬起|压低|攥紧|皱了|停下|转身|沉默|低下|抿了|笑了|摇了|点了))",plain)
    return match[1] if match else ""


def echo_targets(goal):
    if re.search(r"逐字|原样|原句|照抄|一字不改|必须出现|保留原话",goal):
        return []
    targets=[]
    for clause in re.split(r"[，。；！？,\n]",goal):
        if any(mark in clause for mark in '“”「」"'):
            continue
        if re.fullmatch(r"(?:暂不|先不|不要|不得|别|禁止|暂时不)(?:转交|交出|交接)",clause.strip()):
            targets.append(("转交",r"(?:转交|交给|交出|递给|交接)"))
            continue
        m=re.search(r"(?:不要|别|禁止|不得|不能|不许|避免|暂不|先不)(?:让)?(?:再|去)?(碰|提起|提到|打开|说出|拿走|触摸|触碰|触及|接触|看见|透露|告诉|靠近|惊动|暴露|使用|交出)([\u4e00-\u9fff]{2,12})$",clause.strip())
        if m:
            targets.append((m[1]+m[2],re.escape(m[1])+r"[^，。！？；]{0,9}?"+re.escape(m[2])))
    return [(topic,re.compile(r"(?:没(?:有)?|并未|不曾|绝不|始终没(?:有)?)"+pattern)) for topic,pattern in targets[:12]]


def analyze(body, goal="", guide=None, memory=None):
    """Return small line-addressed observations, never truth claims."""
    seq=list(units(body))
    guide=guide or {}
    cast=guide.get("cast",[])
    choices=guide.get("behavior",[])
    names=sorted((p["name"] for p in cast),key=len,reverse=True)
    findings=[]
    seen=set()
    def flag(code,title,unit,reason,fix,area="pace",other=None,anchor=""):
        if code in seen or len(findings)>=10:
            return
        seen.add(code)
        start=max(0,unit["quote"].find(anchor)-60)
        findings.append(dict(code=code,area=area,title=title,line=unit["line"],quote=unit["quote"][start:start+160],
                             reason=reason,fix=fix,other=other))
    # Names and patterns use adjacent narration only. Avoid reminders for explicit full-name tests.
    repeat_ok=bool(re.search(r"刻意反复|刻意重复|反复强调|排比|重复句式",goal))
    full_names=repeat_ok or bool(re.search(r"(?:用|写|保留|使用|写出)(?:人物|角色)?全名|每句.{0,5}(?:名字|姓名)",goal))
    leads=defaultdict(list)
    targets=echo_targets(goal)
    kept=[t[2:] for t,_ in targets if t.startswith("打开")]
    cues,scenes=[],[]
    habits=behavior.habits(choices,seq,flag)
    for i,unit in enumerate(seq):
        plain=unit["plain"]
        if not plain:
            continue
        name=first_name(plain,names)
        form=FORM.match(plain)
        checks=[]
        if name and not full_names:
            checks.append(("names",name,"同一称呼连续起句","保留换人或易混淆处的姓名，连续动作可以共用一次主语。"))
        if form and not repeat_ok:
            checks.append(("syntax",form[1],"相近句式连续起头","试删一处连接语，让动作的先后或因果关系带出转折。"))
        if not repeat_ok:
            for action in sorted(set(GESTURE.findall(plain))):
                checks.append(("gesture",action,"相同动作反复出现","保留最能改变对话走向的一次，其余可让人物直接回应或继续手头的事。"))
        for code,key,title,fix in checks:
            hits=leads[code,key]
            hits.append(i)
            if len(hits)>=3 and i-hits[-3] <= (7 if code=="gesture" else 3):
                old=seq[hits[-3]]
                flag(code,title,unit,f"从第 {old['line']} 行起，{i-hits[-3]+1} 句内出现三次「{key}」。",fix,other=old["line"],anchor=key)
        for topic,pattern in targets:
            hit=pattern.search(plain)
            if hit:
                flag("echo","可能在复述写作限制",unit,f"目标里限制了「{topic}」，叙述又直接交代「{hit[0]}」。",
                     "检查读者能否从人物的去向、手势或选择看出限制已满足。若否认本身是线索，可保留。",anchor=hit[0])
        for obj in kept:
            hit=re.search(r"(?:(?:谁也|谁都|两人都|两个人都)(?:没有|没|不)|没人|无人)(?:去)?碰(?:过|了)?(?:"+re.escape(obj)+r")?(?=[，。！？；]|$)",plain)
            if hit and (obj in plain or (i and obj in seq[i-1]["plain"] and unit["line"]-seq[i-1]["line"]<=1)):
                flag("echo","可能特意强调物件未动",unit,f"目标要求不打开「{obj}」，附近又出现「{hit[0]}」。"
                     "没碰和没打开含义不同，需结合语境判断。",
                     "若读者已能看出物件保持原状，可试删否认句。若回避本身是线索，保留。",anchor=hit[0])
        label=FEEL.search(plain)
        response=RESPONSE.search(plain)
        if label or response:
            cues.append(dict(line=unit["line"],word=(label or response)[0],type="情绪词" if label else "反应",quote=unit["quote"][:96]))
        if label and not repeat_ok:
            reported=leads["feeling",""]
            reported.append(i)
            if len(reported)>=3 and i-reported[-3]<=3:
                flag("feeling","连续解释人物感受",unit,"相邻几句多次直接点明感受。读者能看出是什么改变了人物的态度吗？",
                     "挑一次最重要的变化，把诱因放在前面，让接下来的一次选择体现变化。","motive",seq[reported[-3]]["line"])
        if not scenes:
            for sense,pattern in SCENE_MARKS:
                match=pattern.search(plain)
                if match:
                    start=max(0,unit["quote"].find(match[0])-28)
                    scenes.append(dict(line=unit["line"],type=sense,quote=unit["quote"][start:start+96]))
                    break
    if not repeat_ok:
        for i in range(4,len(seq)):
            span=seq[i-4:i+1]
            sizes=[s["size"] for s in span]
            if min(sizes)>=8 and max(sizes)-min(sizes)<=2 and all(voice.words(s["plain"])>=6 for s in span):
                flag("rhythm","连续五句长度相近",span[-1],f"这段的句长在 {min(sizes)} 至 {max(sizes)} 字之间。若非刻意铺排，试读时留意停顿。",
                     "把同一动作合并，在人物改变主意或获得新信息时换成短句。",other=span[0]["line"])
                break
    speakers=[]
    spoken=defaultdict(list)
    dialogue=dict(parts=0,explicit=0,possible=0,unknown=0,examples=[])
    legacy=bool(cast and "metrics" in guide and guide.get("castUnit")!="turn")
    for row in turns(body,names,guide.get("corner",False)):
        dialogue["parts"]+=row["parts"]
        if row["name"]:
            spoken[row["name"]].append((row["line"],row["text"],row["excerpt"]))
            dialogue["explicit"]+=1
        else:
            dialogue["possible" if row["maybe"] else "unknown"]+=1
            if names and len(dialogue["examples"])<6:
                dialogue["examples"].append(dict(line=row["line"],name=row["maybe"],quote=row["text"][:56]))
    for person in cast:
        who=person["name"]
        lines=spoken[who]
        now=speech_stats([(voice.words(t),bool(re.search("[？?]",t))) for _,t,_ in lines])
        state="旧口径，请重析样本" if legacy else "未识别到明确发言" if not lines else "样本不足"
        speaker=dict(name=who,baseline=None if legacy else person["length"],
                     baselineQuestions=None if legacy else person["questions"],state=state,**now)
        speakers.append(speaker)
        if legacy or now["length"] is None or person["length"] is None:
            continue
        drift=[]
        if now["length"] is not None and person["length"] is not None and abs(now["length"]-person["length"])>=max(7,person["length"]*.6):
            drift.append(f"引语中位长度从 {person['length']} 字变为 {now['length']} 字")
        if now["questions"] is not None and person["questions"] is not None and abs(now["questions"]-person["questions"])>=50:
            drift.append(f"问句占比从 {person['questions']}% 变为 {now['questions']}%")
        speaker["state"]="建议回看" if drift else ("长度和问号比例未见明显偏移" if
            now["questions"] is not None and person["questions"] is not None else "长度未见明显偏移，问号比例样本不足")
        if drift:
            line,_,t=max(lines,key=lambda pair:abs(voice.words(pair[1])-(person["length"] or 0)))
            flag("speaker-"+who,who+"的说话节奏有变化",dict(line=line,quote=t),"，".join(drift)+"。可能有意表现情境变化。",
                 "先看处境是否足以改变语气。若无意改变，按这位人物平时的应答方式调整这段话。")
    closing=None
    if seq:
        last=seq[-1]
        closing=dict(line=last["line"],quote=last["quote"][-120:],
                     type="问句" if re.search(r"[？?]",last["quote"]) else "收尾句")
        if len(seq)>1 and last["size"]<=3 and last["quote"]==seq[-2]["quote"]:
            # Keep a pair of short beats together, preserving spacing and original line numbers.
            previous=seq[-2]["line"]
            tail="\n".join(body.split("\n")[previous-1:last["line"]])
            end=tail.rfind(last["quote"])
            begin=tail.rfind(last["quote"],0,end)
            if begin>=0 and end-begin<=100:
                closing.update(line=previous,quote=tail[begin:end+len(last["quote"])])
        if META.search(last["plain"]) and not re.search("章回体|说书|原样|逐字",goal):
            flag("ending","结尾直接预告后文",last,"最后一句在解释或预告悬念。上一处动作能否独立收束？",
                 "试读停在前一句的版本。如果读者已经能提出问题，可以省掉预告。","thread")
    beats=[]
    for item in (memory or {}).get("items",[]):
        if item["kind"] not in ("伏笔","章节节奏","人物成长"):
            continue
        for beat in item.get("pending",[]):
            beats.append(dict(title=item["title"],kind=item["kind"],move=beat["move"],chapter=beat["chapter"]))
    zones=[]
    if len(seq)>=6:
        for i in range(3):
            part=seq[len(seq)*i//3:len(seq)*(i+1)//3]
            zones.append(dict(start=part[0]["line"],end=part[-1]["line"],length=median(s["size"] for s in part)))
    return dict(findings=findings,speakers=speakers,dialogue=dialogue,habits=habits,zones=zones,scene=scenes[0] if scenes else None,
                cues=cues if len(cues)<=4 else [*cues[:2],*cues[-2:]],closing=closing,beats=beats[:6])


def hints(report):
    """Give independent reviewers only localized evidence and bounded counts."""
    return dict(signals=[{k:r[k] for k in ("title","line","quote")} for r in report["findings"][:6]],
                speakers=report["speakers"],zones=report["zones"],habits=report.get("habits",[]),
                attribution=report.get("dialogue",{}),
                reactions=[(r["line"],r["word"]) for r in report["cues"]])
