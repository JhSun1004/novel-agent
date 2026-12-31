"""Optional, grounded literary readings inside one editorial response."""
from .creator import text
from . import citations
from .edit_checks import norm
from .ledger import require

TOPICS={
    "choice":("人物选择","motive"),
    "exchange":("对白回应","pace"),
    "habit":("习惯与处境","motive"),
    "scene":("现场与情绪","pace"),
    "subtext":("留白与收尾","thread"),
}

RULE=(
    "本次同时进行文学语义审稿。在同一个 JSON 顶层除 assessment、issues 外增加 readings，"
    "不要在 issues 重复这些文学建议。readings 必须有 choice、exchange、habit、scene、subtext 五个键。"
    "每项选最值得读的一处，分析具体效果，允许肯定成功的写法。没有足够原文依据的项填 null，禁止凑数。"
    "choice 分析人物在意什么，哪条消息改变了选择，代价是否成立。"
    "exchange 对照前一句与后一句或沉默，说明谁抓住或回避了什么，交换这两句会不会影响场景。"
    "habit 看触发情境是否成立，多种动作是否反复表达同一意思，考虑刻意呼应。"
    "scene 看哪处感官细节影响判断、情绪怎样过渡到行动。"
    "subtext 看作者的限制是否被改写成多余的否认，结尾给读者留下什么。"
    "把动机和说话人推测明确写成推测。prose 的统计可能未命中，须以 lines 为准。"
    '非空项格式为 {"line":3,"quote":"本行原字","beforeLine":1,"before":"前文原字",'
    '"reason":"两处文字如何影响读者理解","fix":"一个最小改动，值得保留时填空字符串"}。'
    "两处引文均须为各自单行内的连续原字，各限 160 字，行号用 lines 中的整数。"
    "exchange 必须引用前后两处。其余项只有一处依据时 beforeLine 填 null，before 填空字符串。"
    "即使同一行，前引文也须出现在后引文之前且不重叠。reason 限 500 字，fix 限 300 字。"
    "每项仅含这六个字段，不要把文学判断升级为事实冲突。"
    '提交前确认顶层有 "readings":{"choice":null,"exchange":null,"habit":null,"scene":null,"subtext":null}，'
    "用实际观察替换有依据的项。即使复核没有发现问题也要保留五个键。"
)


def _anchor(lines,line,quote,model):
    quote=text(quote,160,"语义引文")
    if model and type(line) is int and line in lines and quote not in lines[line]:
        hit=citations.match(lines,quote,"",line)
        if hit and len(hit[1])<=160:
            quote=hit[1]
    require(type(line) is int and norm(quote) and quote in lines.get(line,""),"语义引文与指定行不符")
    return quote


def _read(key,row,lines,model=False):
    require(isinstance(row,dict) and set(row)=={"line","quote","beforeLine","before","reason","fix"},
            "语义观察字段不完整或含额外字段")
    line,other=row["line"],row["beforeLine"]
    quote=_anchor(lines,line,row["quote"],model)
    if other is None:
        require(key!="exchange" and row["before"]=="","缺少可定位的前文依据")
        before=""
    else:
        before=_anchor(lines,other,row["before"],model)
        require(other<line or (other==line and lines[line].find(before)+len(before)<=lines[line].rfind(quote)),
                "前后引文倒置或重叠")
    return dict(line=line,quote=quote,beforeLine=other,before=before,reason=text(row["reason"],500,"语义分析"),
                fix=text(row["fix"],300,"语义建议") if row["fix"]!="" else "")


def unpack(obj,model):
    """Accept only explicit names, never infer a topic from array position or retain unknown fields."""
    present="readings" in obj
    raw=obj.pop("readings",None)
    kind=("absent" if not present else "null" if raw is None else "object" if isinstance(raw,dict)
          else "array" if isinstance(raw,list) else "other")
    if not model:
        return raw,dict(shape=kind)
    aliases={v[0]:k for k,v in TOPICS.items()}
    cleaned={}
    repeated=set()
    ignored=0
    if isinstance(raw,dict):
        pairs=raw.items()
    elif isinstance(raw,list):
        pairs=[]
        for item in raw:
            if not isinstance(item,dict) or not isinstance(item.get("key"),str):
                ignored+=1
                continue
            data={k:v for k,v in item.items() if k!="key"}
            pairs.append((item["key"],data["value"] if set(data)=={"value"} else data))
    else:
        pairs=[]
    for key,value in pairs:
        key=aliases.get(key,key)
        if key not in TOPICS:
            ignored+=1
        elif key in cleaned:
            repeated.add(key)
            cleaned[key]={}
        else:
            cleaned[key]=value
    return cleaned,dict(shape=kind,recognized=list(cleaned),duplicates=sorted(repeated),ignored=ignored,
                        missing=[k for k in TOPICS if k not in cleaned])


def validate(raw,lines,*,model=False):
    """Only verified passages can enter the report. A reading can never be a conflict."""
    observations=[]
    advice=[]
    if not isinstance(raw,dict):
        require(model,"未提交 readings 语义观察")
        raw={}
    require(model or set(raw)==set(TOPICS),"请核对 readings 的五项字段")
    for key,(title,area) in TOPICS.items():
        row=dict(key=key,title=title)
        observations.append(row)
        if key not in raw:
            row.update(state="missing")
        elif raw[key] is None:
            row.update(state="insufficient")
        else:
            try:
                verified=_read(key,raw[key],lines,model)
            except ValueError as exc:
                if not model:
                    raise
                row.update(state="excluded",error=str(exc))
                continue
            row.update(state="located",**verified)
            if row["fix"]:
                advice.append(dict(area=area,kind="suggestion",origin="semantic",title=title,
                    line=row["line"],quote=row["quote"],reason=row["reason"],fix=row["fix"],
                    other=row["beforeLine"],before=row["before"],refs=[]))
    return observations,advice
