"""Conservative, line-addressed checks. No inference of guilt, knowledge or payoff from silence."""
import re
from collections import Counter

from . import creator, voice

AREAS = {"motive":"人物动机", "knowledge":"知情范围", "logic":"情节逻辑",
         "pace":"行文节奏", "thread":"伏笔推进"}
NUMBER = r"(?:\d{1,3}|[零一二两三四五六七八九]?十[一二三四五六七八九]?|[一二两三四五六七八九])"
CLOCK = re.compile(r"(?<![\d一二三四五六七八九十])(?:([01]?\d|2[0-3])[:：]([0-5]\d)(?!\d)|("
                   + NUMBER + r")[点时](" + NUMBER + r")分(?!钟))")
GAP = re.compile(r"(?<![\d一二三四五六七八九十])(" + NUMBER + r")\s*分钟[以之]?后")
KNOWS = re.compile(r"([\u3400-\u9fff·]{2,12}?)(?:早就|已经|也|竟然|明明)?(?:知道|得知|听说|以为|明白|认出|确信)([^。！？!?；;，,\n]{3,80})")
SHIFT = re.compile(r"(?:突然|忽然|无缘无故|毫无征兆地?|莫名其妙地?)(?:就|又|却|改变主意，?)?"
                   r"(?:决定|答应|同意|拒绝|改变主意|改口|反悔|承诺|原谅|放弃|转而|相信|背叛)")
CHANGE = re.compile(r"(?:绝不|不肯|不愿|拒绝|发誓不).{0,55}?(?:却|竟然|转眼|转身).{0,5}?(?:答应|同意|愿意|决定|接受|主动)")
NEGATE = re.compile(r"从来没有|从未|并没有|根本没有|没有|不曾")
SENTENCE = re.compile(r"[^。！？!?\n]+[。！？!?]*")
QUOTE = re.compile('“[^”\\n]+”|"[^"\\n]+"')
SKIP = {"他们","我们","他的","她的","那个","一个","自己","这次","没有","此时","已经","知道","发现","到了","这个","有人","什么","仍然","然后","之前"}


def norm(s):
    return "".join(voice.WORD.findall(s)).casefold()


def number(s):
    if s.isdecimal():
        return int(s)
    a,tens,b=s.replace("两","二").partition("十")
    digits="零一二三四五六七八九"
    return (digits.index(a or "一")*10+digits.index(b)) if tens else digits.index(a)


def numbered(body):
    return [(i,s.strip()) for i,s in enumerate(body.split("\n"),1) if s.strip()]


def excerpt(s, start, end):
    left=max(0,start-38)
    return s[left:min(end+45,left+320)].strip()


def thread_checks(lines, evidence):
    """A prompt to inspect each due beat, independent of whether any words overlap."""
    if not any(r["layer"]=="memory" and r["item"]["kind"]=="伏笔" for r in evidence):
        return
    keys=[(i,creator.terms(line)-SKIP) for i,line in lines]
    for r in evidence:
        if r["layer"]!="memory" or r["item"]["kind"]!="伏笔":
            continue
        for beat in r["item"].get("pending",[]):
            terms=(creator.terms(r["item"]["title"]+ " "+beat["text"])-SKIP)
            candidates=[(i,terms & found) for i,found in keys]
            line,overlap=max(candidates,key=lambda x:len(x[1]),default=(0,set()))
            yield dict(ref=r["ref"],title=r["item"]["title"],**beat,
                       line=line if overlap else None,words=sorted(overlap)[:4])


def analyze(body,evidence,continuity_issues=()):
    lines=numbered(body)
    stats=voice.measure(body).summary()
    issues=[]
    counts=Counter()
    seen=set()

    def flag(area, title, line, quote, reason, fix, refs=(), other=None):
        key=(area,title,line,quote)
        if key in seen:
            return
        seen.add(key)
        counts[area]+=1
        if counts[area]<=10:
            issues.append(dict(area=area,title=title,line=line,quote=quote,reason=reason,fix=fix,
                               refs=list(refs),other=other,kind="question",origin="local"))

    for hint in continuity_issues:
        flag("logic", **hint)

    minds=[]
    facts={}
    for r in evidence:
        if r["layer"]=="character":
            for m in KNOWS.finditer(r["text"]):
                minds.append((m[1],norm(m[2]),r["ref"]))
        if r["layer"]=="fact":
            facts[norm(r["text"])]=r["ref"]

    sentences={}
    dialogue={}
    clock=None
    for i,s in lines:
        shift=SHIFT.search(s) or CHANGE.search(s)
        if shift:
            flag("motive","决定发生转折",i,excerpt(s,*shift.span()),
                 "人物在这里改变了选择。前后的新信息或压力能否解释这个转折？",
                 "回看上一个动作。若动机需要暂时保密，可以留下一个使人起疑的反应。")
        for m in KNOWS.finditer(s):
            subject,claim=m[1],norm(m[2])
            refs=[ref for who,fact,ref in minds if claim==fact]
            if refs and not any(subject.endswith(who) and claim==fact for who,fact,_ in minds):
                flag("knowledge","核对消息来源",i,m[0],
                     "档案里有其他称呼的人物接触过同一信息。说话人可能另有渠道、使用化名，或只是在猜测。",
                     "先核对人物身份和信息传递过程，再决定是否补一处听说或目击的细节。",refs[:5])
        for match in SENTENCE.finditer(s):
            part=match[0].strip()
            positive=norm(NEGATE.sub("",part,count=1))
            if NEGATE.search(part) and len(positive)>=5 and positive in facts:
                flag("logic","否定了已有记录",i,part[:320],
                     "去掉否定词后，句中内容与已采纳的正文事实相同。也可能是谎言、误会或另一时间的事件。",
                     "核对时间与说话人。若有意说谎，可保留这句并检查上下文。",[facts[positive]])
            key=norm(part)
            if len(key)>=12:
                if key in sentences:
                    previous=sentences[key]
                    flag("pace","句子重复",i,part[:320],f"第 {previous} 行也有这句话，忽略了标点和空白。",
                         "若不承担呼应或强调作用，可删去一次，或只保留新的信息。",other=previous)
                else:
                    sentences[key]=i
        for match in QUOTE.finditer(s):
            key=norm(match[0])
            if not 2<=len(key)<12:
                continue
            times=dialogue.setdefault(key,[])
            times.append(i)
            if len(times)>=3 and i-times[-3]<=10:
                flag("pace","相同短对白密集出现",i,match[0][:320],
                     f"从第 {times[-3]} 行起，相同短对白已出现三次。每次是否改变了谈话的局面？",
                     "检查重复是否刻意。可以让一次回答变成动作或沉默。",other=times[-3])
        if voice.words(s)>=220 and not QUOTE.search(s) and len(voice.END.findall(s))<=3:
            flag("pace","长段集中说明",i,s[:90],"一个自然段超过两百字，句末停顿很少。",
                 "看看能否按动作或信息转折分段。需要一气呵成时可以保留。")
        cursor=0
        for m in CLOCK.finditer(s):
            hour,minute=number(m[1] or m[3]),number(m[2] or m[4])
            if hour>23 or minute>59:
                continue
            now=hour*60+minute
            if clock:
                prev,old,token,tail=clock
                middle=tail+s[cursor:m.start()]
                delta=GAP.findall(middle)
                if (len(delta)==1 and i-prev<=3 and
                        not re.search("次日|第二天|回忆|昨天|倒退|之前|大约|约莫",middle)
                        and (now-old)%1440!=number(delta[0])):
                    flag("logic","时间间隔需核对",i,excerpt(s,*m.span()),
                         f"第 {prev} 行的 {token} 到这里的 {m[0]} 相隔 {(now-old)%1440} 分钟，文中写了 {delta[0]} 分钟后。",
                         "确认两处钟点属于同一段连续时间，再统一钟点或过渡语。",other=prev)
            clock=(i,now,m[0],"")
            cursor=m.end()
        if clock:
            clock=(*clock[:3],clock[3]+s[cursor:]) if i-clock[0]<=3 else None
    lookup=dict(lines)
    due=list(thread_checks(lines,evidence))
    for beat in due:
        if not beat["line"]:
            continue
        line=beat["line"]
        content=lookup[line]
        hit=next((p for p in beat["words"] if p in content),None)
        if hit:
            loc=content.index(hit)
            flag("thread","伏笔"+beat["move"]+" · "+beat["title"],line,excerpt(content,loc,loc+len(hit)),
                 f"第 {beat['chapter']} 章计划涉及《{beat['title']}》。稿中有相同字词，仍需确认实际发生了什么。",
                 beat["text"],[beat["ref"]])
    return dict(stats=stats,issues=issues,due=due,omitted=sum(counts.values())-len(issues))
