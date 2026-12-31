"""Proof of single-span cuts and explicit, text-free recovery from rejected batches."""
import hashlib
import json
from .edit_scope import Rejected

GUIDE=(
    '超长时，篇幅目标的 before 只填要删的连续原字，after 必须是空字符串 ""，不能填空格。'
    'compression.example 仅示范一条经校验的纯删除写法，请核对语境后再决定是否采用。'
    '若有 reusableEdits，可在顶层另附 "reuse":["P1"] 选择仍适用的候选，edits 数组只写其余新改动。'
    '候选尚未生效，未选即舍弃。全部位置均相对原稿。合并后仍限12处，仍须满足原目标和总预算。'
)


def deletion(source,old,new,target,n):
    """Return the unique removed text. Both the envelope and cut need unique positions."""
    if not new.strip() or len(new)>=len(old):
        raise Rejected("not_shorter","篇幅删减不能填空白或等长、增字的替换",target,n)
    size=len(old)-len(new)
    points=[i for i in range(len(new)+1) if old[:i]+old[i+size:]==new]
    if not points:
        raise Rejected("rewrite","篇幅替换含改写或多段删减，无法还原为单段删除",target,n)
    if len(points)!=1:
        raise Rejected("ambiguous_cut","可删除的位置不唯一",target,n)
    at=source.find(old)+points[0]
    cut=old[points[0]:points[0]+size]
    if not cut.strip() or source.find(cut)!=at or source.rfind(cut)!=at:
        raise Rejected("ambiguous_cut","删去的原字为空白或在该行不唯一",target,n)
    if source[:at]+source[at+size:]!=source.replace(old,new,1):
        raise Rejected("rewrite","删减前后无法逐字对齐",target,n)
    return cut


def seal(body,targets,slots):
    # Staleness check only. The receiver must independently revalidate all permissions.
    data=json.dumps([body,targets,slots],sort_keys=True,ensure_ascii=True,separators=(",",":"))
    return hashlib.sha256(data.encode("ascii")).hexdigest()


def reserve(body,targets,rows,validate):
    """Collect only source-derived edits, never rejected text or a partial candidate draft."""
    lines=body.split("\n")
    allowed={t["id"]:t for t in targets}
    kept,slots=[],[]
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get("id"),str):
            continue
        t=allowed.get(row["id"])
        if not t or (row.get("after") and t["kind"] not in ("name","length")):
            continue
        try:
            edit=validate([row])["edits"][0]
            # Also check interactions, seams and total budget of all proposed candidates.
            if kept:
                validate(kept+[edit])
        except ValueError:
            continue
        if edit["after"] and t["kind"]!="name":
            continue
        n=edit["line"]
        slots.append([edit["id"],n,lines[n-1].index(edit["before"]),len(edit["before"])])
        kept.append(edit)
    if slots:
        return dict(slots=slots,stamp=seal(body,targets,slots))


def restore(body,targets,saved,validate):
    """Never read a proposed replacement or instruction from a checkpoint."""
    if not isinstance(saved,dict):
        return []
    slots=saved.get("slots")
    if not isinstance(slots,list) or not 1<=len(slots)<=12:
        return []
    allowed={t["id"]:t for t in targets}
    lines=body.split("\n")
    pending=[]
    for point in slots:
        if not isinstance(point,list) or len(point)!=4:
            return []
        key,n,start,width=point
        if (not isinstance(key,str) or key not in allowed or any(type(i) is not int for i in (n,start,width))
                or not 1<=n<=len(lines) or not 1<=width<=320 or not 0<=start<=len(lines[n-1])-width):
            return []
        t=allowed[key]
        pending.append(dict(id=key,line=n,before=lines[n-1][start:start+width],
                            after=t["replacement"] if t["kind"]=="name" else ""))
    if saved.get("stamp")!=seal(body,targets,slots):
        return []
    try:
        for edit in pending:
            validate([edit])
        validate(pending)
    except ValueError:
        return []
    return pending


def options(rows):
    return [dict(key=f"P{i}",**row) for i,row in enumerate(rows,1)]


def select(keys,available):
    """There is no implicit auto-commit, even if an earlier proposal was valid."""
    by_id={x["key"]:x for x in options(available)}
    if (not isinstance(keys,list) or len(keys)>12 or
            any(not isinstance(k,str) or k not in by_id for k in keys) or len(set(keys))!=len(keys)):
        raise Rejected("reuse","复用编号无效、过期或重复，请重新核对本次候选")
    return [{k:v for k,v in by_id[key].items() if k!="key"} for key in keys]


def summary(edit):
    info=dict(target=edit["id"],line=edit["line"])
    if not edit["after"]:
        info["removed"]=len(edit["before"])
    return info


def annotations(step):
    """Keep display metadata tied to actual edits. It cannot authorize an action."""
    edits=step.get("edits",[])
    info={}
    for field in ("normalizedCuts","reusedEdits"):
        saved=step.get(field)
        if not isinstance(saved,list) or not 1<=len(saved)<=len(edits):
            continue
        verified=[]
        for item in saved:
            if not isinstance(item,dict) or type(item.get("line")) is not int:
                break
            index=item.get("index")
            if type(index) is not int or not 0<=index<len(edits):
                break
            e=edits[index]
            row=dict(index=index,**summary(e))
            if field=="normalizedCuts":
                if e["after"]:
                    break
            else:
                key=item.get("key")
                if key not in tuple(f"P{i}" for i in range(1,13)) or any(x["key"]==key for x in verified):
                    break
                row["key"]=key
            if row!=item or any(x["index"]==index for x in verified):
                break
            verified.append(row)
        if len(saved)==len(verified):
            info[field]=verified
    return info
