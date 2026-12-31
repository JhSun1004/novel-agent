"""Count usage supplied by the service, never infer tokens from character counts."""
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal, InvalidOperation
import json
import sqlite3
import sys

from .ledger import require

_scopes = ContextVar("usage_scopes",default=())
FIELDS = ("responses","missing","input","output","cached","unknownCache","total","unknownTotal")


@contextmanager
def capture():
    events=[]
    token=_scopes.set((*_scopes.get(),events))
    try:
        yield events
    finally:
        _scopes.reset(token)


def observe(reply,model,service):
    if not _scopes.get():
        return
    raw=reply.get("usage") if isinstance(reply,dict) else None
    raw=raw if isinstance(raw,dict) else {}

    def count(value):
        return value if type(value) is int and 0<=value<=10**12 else None

    inp=count(raw.get("prompt_tokens",raw.get("input_tokens")))
    out=count(raw.get("completion_tokens",raw.get("output_tokens")))
    total=count(raw.get("total_tokens"))
    details=raw.get("prompt_tokens_details") or raw.get("input_tokens_details")
    cache=count(raw.get("prompt_cache_hit_tokens"))
    if cache is None and isinstance(details,dict):
        cache=count(details.get("cached_tokens"))
    split=inp is not None and out is not None
    if total is None and split:
        total=inp+out
    if cache is not None and (not split or cache>inp):
        cache=None
    data=dict(responses=1,missing=int(not split),input=inp if split else 0,output=out if split else 0,
              cached=cache or 0,unknownCache=int(split and inp>0 and cache is None),
              total=total or 0,unknownTotal=int(total is None))
    for events in _scopes.get():
        events.append((service,model,data))


def rates(values=None):
    if values is None or values==[] or values==():
        return None
    require(isinstance(values,(list,tuple)) and len(values) in (2,3),
            "请填写每百万 Token 的输入、输出单价，缓存命中价可选")
    result=[]
    for v in values:
        try:
            d=Decimal(str(v))
        except (InvalidOperation,ValueError):
            raise ValueError("单价须为非负数") from None
        require(d.is_finite() and 0<=d<=10**9 and d.as_tuple().exponent>=-10,"单价无效或精度过高")
        result.append(format(d,"f"))
    return result


def summary(events,prices=None):
    totals={k:sum(row[k] for _,_,row in events) for k in FIELDS}
    return priced(totals,prices)


def priced(totals,prices):
    prices=rates(prices)
    cost=None
    if prices and totals["responses"] and not totals["missing"] and not (
            len(prices)==3 and totals["unknownCache"]):
        pin,pout=map(Decimal,prices[:2])
        hit=Decimal(prices[2]) if len(prices)==3 else pin
        amount=(totals["input"]-totals["cached"])*pin+totals["cached"]*hit+totals["output"]*pout
        cost=format(amount/Decimal(1000000),"f")
    return dict(totals,rates=prices,estimate=cost)


def describe(data):
    msg=f"响应 {data['responses']} 次"
    if data["responses"]>data["missing"]:
        msg+=f" · 已知输入 {data['input']} / 输出 {data['output']} Token"
    if data["missing"]:
        msg+=f" · {data['missing']} 次缺少分项"
    if data["estimate"] is not None:
        msg+=" · 估算费用 "+data["estimate"]
    elif data["rates"]:
        msg+=" · 用量明细不足，无法估价"
    return msg


def persist(path,events):
    if not events:
        return
    # A completed response can still be rejected by a later format/evidence check.
    try:
        db=sqlite3.connect(path,timeout=5)
        try:
            with db:
                db.execute("""CREATE TABLE IF NOT EXISTS model_usage (
                    service TEXT, model TEXT, totals TEXT NOT NULL, prices TEXT,
                    PRIMARY KEY(service,model))""")
                for service,model,row in events:
                    db.execute("INSERT OR IGNORE INTO model_usage(service,model,totals) VALUES (?,?,?)",
                               (service,model,"{}"))
                    prev=json.loads(db.execute("SELECT totals FROM model_usage WHERE service=? AND model=?",
                                               (service,model)).fetchone()[0])
                    total={k:prev.get(k,0)+row[k] for k in FIELDS}
                    db.execute("UPDATE model_usage SET totals=? WHERE service=? AND model=?",
                               (json.dumps(total),service,model))
        finally:
            db.close()
    except (sqlite3.Error,ValueError,TypeError,AttributeError):
        # Inference or an already committed turn must never be resubmitted for a metering error.
        if sys.stderr:
            print("本次用量未能保存，请以服务商账单为准。",file=sys.stderr)


def save_prices(db,service,model,prices):
    """Also allow pricing before a first response, without reporting a fake usage row."""
    values=rates(prices)
    db.execute("""CREATE TABLE IF NOT EXISTS model_usage (
        service TEXT, model TEXT, totals TEXT NOT NULL, prices TEXT,
        PRIMARY KEY(service,model))""")
    db.execute("""INSERT INTO model_usage(service,model,totals,prices) VALUES (?,?,?,?)
                  ON CONFLICT(service,model) DO UPDATE SET prices=excluded.prices""",
               (service,model,"{}",json.dumps(values)))


def history(db,payload):
    edit=payload["route"]=="write-prices"
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='model_usage'").fetchone():
        require(not edit,"暂无可设置价格的用量")
        return dict(rows=[])
    if edit:
        price=rates(payload.get("prices"))
        cur=db.execute("UPDATE model_usage SET prices=? WHERE service=? AND model=?",
                       (json.dumps(price),payload.get("service"),payload.get("model")))
        require(cur.rowcount==1,"该服务或模型尚无用量")
    rows=[]
    for service,model,raw,price in db.execute("SELECT service,model,totals,prices FROM model_usage WHERE totals!='{}' ORDER BY rowid DESC"):
        rows.append(dict(service=service,model=model,**priced(json.loads(raw),json.loads(price) if price else None)))
    return dict(rows=rows)
