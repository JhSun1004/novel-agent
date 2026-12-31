"""Recover a literal reading, never an edit permission or a new statement of fact."""
import re

from . import attribution

PUNCT=str.maketrans("，：；！？（）“”「」『』‘’",",:;!?()"+'"'*6+"''")
CONTEXT=re.compile(r'(?:本章|本稿|当前稿|修订稿)?第\s*(\d{1,5})\s*行[的写为中是作有到说了：:，, \t]{0,8}[“「『"]([^”」』"\n]{4,160})[”」』"]')
ERROR="报告引文无法在受审稿中定位，请重新复核"


class Unlocated(ValueError):
    def __init__(self,reason=ERROR,**detail):
        super().__init__(reason)
        self.detail=detail


def folded(text):
    return re.sub(r"[ \t　]+","",text.translate(PUNCT))


def match(lines,quote,reason,line=None):
    """Map normalized characters back to one contiguous original span, within a single line."""
    target=folded(quote)
    if len(target)>1200 or len(re.findall(r"\w",target))<4 or "\n" in quote:
        return None
    variants=[target]
    if target.startswith('"') and target.endswith('"'):
        variants.append(target[1:-1])
    hits=[]
    for n,body in lines.items():
        if line is not None and n!=line:
            continue
        surface=folded(body)
        for form in variants:
            start=surface.find(form)
            if start<0:
                continue
            if surface.find(form,start+1)>=0:
                raise Unlocated("同一行有多个候选，请提供更长的引文",candidateLines=[n])
            positions=[i for i,c in enumerate(body) if c not in " \t　"]
            literal=body[positions[start]:positions[start+len(form)-1]+1]
            if re.findall("[0-9]+",literal)!=re.findall("[0-9]+",quote):
                continue
            hits.append((n,literal))
            break
    if len(hits)>1:
        selected=attribution.numbers(dict(reason=reason))
        narrowed=[pair for pair in hits if pair[0] in selected]
        if not narrowed and not selected:
            contexts=[folded(q) for q in attribution.QUOTES.findall(reason)]
            narrowed=[(n,q) for n,q in hits if any(folded(q) in cue and cue in folded(lines[n]) for cue in contexts)]
        if len(narrowed)!=1:
            raise Unlocated("引文格式归一后仍有多个候选，请补充行号或完整原句",
                            candidateLines=[n for n,_ in hits[:16]])
        hits=narrowed
    return hits[0] if hits else None


def recover(row,lines,evidence,field,limit):
    """Called for model issues only, after checking the envelope. Never move a specified line."""
    quote,reason=row["quote"],row["reason"]
    refs=row.get(field)
    if not isinstance(refs,list) or len(refs)>10 or not all(isinstance(k,str) for k in refs):
        raise Unlocated()
    prior=[r["ref"] for r in evidence if r["ref"] in refs and r["layer"]=="excerpt"
           and quote in r.get("text","") and len(re.findall(r"\w",quote))>=4]
    explicit=row.get("line")
    hit=match(lines,quote,reason,explicit)
    how="按空格、引号或标点定位"
    prior_quote=""
    if not hit and prior:
        # A prior passage alone cannot identify a sentence in the current manuscript.
        choices={(int(n),q) for n,q in CONTEXT.findall(reason)
                 if (explicit is None or explicit==int(n)) and lines.get(int(n),"").count(q)==1
                 and lines[int(n)].find(q)==lines[int(n)].rfind(q) and len(re.findall(r"\w",q))>=4}
        if len(choices)!=1 or len(prior)!=1:
            raise Unlocated("引文来自前章，缺少唯一的本章行号与原句",priorRefs=prior)
        hit=choices.pop()
        prior_quote=quote
        how="前章 "+prior[0]+" 与理由中明示的本章原句对读"
    if not hit or len(hit[1])>limit:
        raise Unlocated()
    n,literal=hit
    # Keep the warning in the ordinary reason, so historical replay remains
    # conservative even when it discards derived location metadata.
    note=f"{how}，本章第 {n} 行，仅供核对。"
    reason_limit=1200 if field=="evidence" else 1000
    result=dict(row,quote=literal,line=n,reason=(note+reason)[:reason_limit],
                citation=dict(method=how,line=n,priorRefs=prior,priorQuote=prior_quote))
    if row["kind"]=="conflict":
        result.update(kind="question",reportedKind="conflict",hold=note)
    return result
