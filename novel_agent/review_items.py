"""Keep well-formed editorial findings and isolate failures from any revision prompt."""
from . import citations
from .ledger import require


def references(refs, layers, kind, eligible):
    require(isinstance(refs, list) and len(refs) <= 10 and
            all(isinstance(k, str) and k in layers for k in refs) and
            len(set(refs)) == len(refs), "引用编号缺失、重复或超出本轮材料")
    if kind == "conflict":
        require(any(layers[k] in eligible for k in refs), "冲突缺少可用的事实依据")


def retry_rows(review,evidence):
    """Rebuild diagnostics from bounded indexes and previously supplied refs only."""
    rows=review.get("excluded")
    issues=review.get("issues")
    require(isinstance(rows,list) and rows and isinstance(issues,list) and len(rows)+len(issues)<=10,
            "无法核实复核条数")
    known={r["ref"] for r in evidence}
    result=[]
    for row in rows:
        require(isinstance(row,dict) and type(row.get("index")) is int
                and 1<=row["index"]<=len(rows)+len(issues) and row["index"] not in [r["index"] for r in result]
                and row.get("located") is False and isinstance(row.get("refs"),list)
                and len(row["refs"])<=10 and row.get("quote")=="" and isinstance(row.get("error"),str)
                and "引文" in row["error"],"仅支持重试未定位的复核引文")
        refs=[r for r in row["refs"] if isinstance(r,str) and r in known]
        result.append(dict(index=row["index"],refs=refs,error=citations.ERROR,located=False,quote="",line=None))
    return result


def split(items, check, layers, eligible, field, *, model=False):
    """Only keep bounded diagnostics for invalid rows. Envelope errors remain fatal."""
    valid, rejected = [], []
    for n, item in enumerate(items, 1):
        located = False
        try:
            result = check(item)
            located = True
            references(result[field], layers, result.get("reportedKind",result["kind"]), eligible)
            valid.append(result)
        except ValueError as exc:
            row = item if isinstance(item, dict) else {}
            refs = row.get(field)
            rejected.append(dict(
                index=n, error=str(exc), located=located,
                line=row.get("line") if type(row.get("line")) is int else None,
                refs=[k[:24] for k in refs[:10] if isinstance(k, str)] if isinstance(refs, list) else [],
                quote=result["quote"][:120] if located else ""))
            if isinstance(exc,citations.Unlocated):
                rejected[-1].update(exc.detail)
    if rejected:
        # A model with only unsupported citations can still return useful observations.
        # Keep a fully malformed response retryable, as well as an invalid manual submission.
        require(valid or (model and any(r["located"] for r in rejected)), rejected[0]["error"])
        legal = [k for k, layer in layers.items() if layer in eligible]
        for row in rejected:
            row["eligible"] = legal
    return valid, rejected
