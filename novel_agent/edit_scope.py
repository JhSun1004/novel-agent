"""Line-bound secondary edits and a single, local, atomic retry of a mislabeled patch."""
import json
import re

GUIDE=(
    "同一个 C 编号若有多处明确违例，主项的 fix 只写主引文的改法。另给顶层 sites 数组，最多四项，"
    "每项仅含 rule（对应 issue 的 C 编号）、line、quote、fix。须在该 C 项 reason 中写出"
    "第几行和加引号的原字，例如第8行“已经听见了”。只列同一问题的必要修改，不能把推测、"
    "风格、上下文或单纯举证的原句当作修改位置。不确定时省略。"
)
LINE=re.compile(r"(?:第\s*(\d{1,5})\s*行|行\s*(\d{1,5}))")
DELETE=re.compile(r'^\s*[，,:：]?\s*(?:删去|删除|去掉)\s*[“「"]([^”」"\n]{2,80})[”」"]')
QUOTED=re.compile(r'[“「"]([^”」"\n]{2,160})[”」"]')
UNCERTAIN=re.compile(r"可能需要|建议核实|假如|若有|如果|疑似|也许|待核|视情况|不应删|不要删|无需删")


def references(text):
    """Separate explicit line references. A number elsewhere is not a line address."""
    parts=list(LINE.finditer(text))
    for i,m in enumerate(parts):
        stop=parts[i+1].start() if i+1<len(parts) else len(text)
        yield int(m[1] or m[2]),text[m.end():stop].split("。",1)[0]


def reason_cites(row,n,quote):
    return any(i==n and any(quote in raw for raw in QUOTED.findall(chunk))
               for i,chunk in references(row["reason"]))


def secondary(raw,checks,lines):
    """Only verified character issues may have secondary sites. Never trust stored targets."""
    from . import continuity
    parents={r["id"]:r for r in checks if r["id"].startswith("C") and r["state"]=="issue"}
    valid=[]
    if raw is None:
        # Historical reviews sometimes put a second explicit deletion in the primary fix.
        # Require *both* a located reason and a literal, unambiguous deletion instruction.
        raw=[]
        for key,r in parents.items():
            for n,chunk in references(r["fix"]):
                match=DELETE.match(chunk)
                if match and n!=r["line"] and not UNCERTAIN.search(r["fix"]):
                    raw.append(dict(rule=key,line=n,quote=match[1],fix="删除此处缺少依据的原词，保留其余原文。"))
    if not isinstance(raw,list) or len(raw)>4:
        return [],1
    for site in raw:
        if not isinstance(site,dict) or set(site)!={"rule","line","quote","fix"}:
            continue
        key,n,q,fix=(site[k] for k in ("rule","line","quote","fix"))
        row=parents.get(key) if isinstance(key,str) else None
        if (not row or type(n) is not int or n not in lines or
                not isinstance(q,str) or not 2<=len(q)<=160 or not re.search(r"\w",q)
                or lines[n].count(q)!=1 or lines[n].find(q)!=lines[n].rfind(q)
                or not isinstance(fix,str) or not 1<=len(fix.strip())<=300 or not fix.isprintable()
                or any(i!=n for i,_ in references(fix)) or UNCERTAIN.search(fix)
                or continuity.QUALIFIED.search(q) or not reason_cites(row,n,q)):
            continue
        anchors=[r for r in [*parents.values(),*valid] if r["line"]==n]
        if any(overlap(lines[n],q,r["quote"]) for r in anchors):
            continue
        valid.append(dict(site))
    return valid,len(raw)-len(valid)


def overlap(line,a,b):
    i,j=line.find(a),line.find(b)
    return i>=0 and j>=0 and i<j+len(b) and j<i+len(a)


def local_target(target):
    """Keep the full explanation in the review. The patch prompt only carries local directions."""
    if target["kind"]!="constraint":
        return target
    result=dict(target)
    for field in ("reason","fix"):
        text=result[field]
        if any(n!=target["line"] for n,_ in references(text)):
            sentences=re.split(r"[；。]\s*",text)
            result[field]="。".join(s for s in sentences if s and
                                     not any(n!=target["line"] for n,_ in references(s)))
        if not result[field]:
            result[field]="按本项人物约束核对引文，只在引文内作必要修改。"
    return result


class Rejected(ValueError):
    """Diagnostics contain only bounded numeric locations, valid target ids and fixed categories."""
    def __init__(self,code,message,target=None,line=None):
        target=target or {}
        attempted=line if type(line) is int and 1<=line<=24000 else None
        self.detail=dict(code=code,target=target.get("id"),line=attempted,expected=target.get("line"))
        label=target.get("id","")
        if attempted:
            label+=f" 第 {attempted} 行"
        if target.get("line"):
            label+=f" · 仅准第 {target['line']} 行的指定原字"
        super().__init__(message+("（"+label.strip()+"）" if label else ""))


HINTS={
    "scope":"只改该目标获准的行和原句。其他位置须用各自的编号。",
    "anchor":"从本次原稿逐字重取 before，保留标点并确保在该行只出现一次。",
    "overlap":"各处删改必须互不交叠，篇幅目标不得覆盖已分配给其他目标的引文。",
    "budget":"合并所有新改和复用项计算总改动量，缩小替换范围，不能超过 editBudget。",
    "format":"只返回规定的 JSON 对象。edits 必填，合计最多 12 处。",
    "validation":"使用合法的单行原字和替换，不能换行、替换全稿或借其他目标修改禁用称呼。",
    "length":"根据当前篇幅和上下限重新核算增减量。",
    "rewrite":"替换含改写或多段删除。逐段提交纯删除，不要重写整句。",
    "not_shorter":"替换不能为空白、等长或更长的文字。",
    "ambiguous_cut":"删去的部分必须在该行唯一，不能靠猜测消除歧义。必要时另选一处。",
    "sizing":"本批未改善篇幅或扩大了偏差。合并其他改动后重新核算字符数。",
    "expand":"补写须完整保留原字，只能在其前或后增加文字。",
    "protected":"上次删减触及保留原句或破坏衔接。保留该处，优先核对 compression.candidates。",
    "reuse":"只选本次 reusableEdits 中出现的编号，每项最多一次。也可放弃复用并重新提交。",
}


def retry_hint(detail,targets,length_state=None):
    """Checkpoint diagnostics are untrusted. Regenerate all wording and permissions."""
    if not isinstance(detail,dict):
        return None
    key=detail.get("target")
    target=next((t for t in targets if t["id"]==key),None)
    code=detail.get("code")
    if not isinstance(code,str) or code not in HINTS:
        return None
    if code in ("length","rewrite","ambiguous_cut","not_shorter","expand","protected"):
        choices=[t for t in targets if t["kind"]=="length"]
        target=choices[0] if len(choices)==1 else None
    n=detail.get("line")
    tried=n if type(n) is int and 1<=n<=24000 else None
    text=HINTS[code]
    if target and target["kind"]=="length":
        if length_state=="long":
            text+=target["id"]+' 只删冗余片段，before 只填要删的原字，after 必须为 ""，不能填空格或删后的整句。'
        elif length_state=="short" and code!="expand":
            text+=target["id"]+" 只在原句前后补写，保留原句。"
    return dict(code=code,target=target["id"] if target else None,
                line=(target["line"] or tried) if target else None,attempted=tried,
                instruction="上一次整批未采用。"+text)


def retry_ids(obj,targets):
    """Reassign only *whole* verified sibling quotes. All other failures remain failures."""
    allowed={t["id"]:t for t in targets}
    edits=[]
    remapped=[]
    for row in obj["edits"]:
        if not isinstance(row,dict) or not isinstance(row.get("id"),str):
            return None
        t=allowed.get(row["id"])
        if not t:
            return None
        if t["kind"]=="constraint" and (row.get("line")!=t["line"] or
                not isinstance(row.get("before"),str) or row["before"] not in t["quote"]):
            matches=[v for v in targets if v.get("secondary") and v.get("rule")==t.get("rule")
                     and v["line"]==row.get("line") and v["quote"]==row.get("before")]
            if len(matches)!=1:
                return None
            found=matches[0]
            remapped.append(dict(source=t["id"],target=found["id"],line=found["line"]))
            row=dict(row,id=found["id"])
        edits.append(row)
    if remapped:
        return json.dumps(dict(edits=edits),ensure_ascii=False),remapped
