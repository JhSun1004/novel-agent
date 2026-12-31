"""Persist a generation allowance per book, service and model. No inference under DB locks."""
from decimal import Decimal, InvalidOperation
import json
import secrets
import sqlite3
import sys
import time

from . import provider, usage
from .ledger import Ledger, require

TABLE="""CREATE TABLE IF NOT EXISTS generation_limits (
 service TEXT NOT NULL, model TEXT NOT NULL, call_cap INTEGER, cost_cap TEXT, prices TEXT,
 attempts INTEGER NOT NULL DEFAULT 0, spent TEXT NOT NULL DEFAULT '0',
 unknown INTEGER NOT NULL DEFAULT 0, pending TEXT, started INTEGER, PRIMARY KEY(service,model))"""


def key(cfg):
    return cfg.get("endpoint") or f"127.0.0.1:{cfg['port']}",cfg["model"]


def fetch(db,pair):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='generation_limits' AND type='table'").fetchone():
        return None
    return db.execute("SELECT * FROM generation_limits WHERE service=? AND model=?",pair).fetchone()


def status(db,cfg):
    pair=key(cfg)
    row=fetch(db,pair)
    info=dict(service=pair[0],model=pair[1],enabled=bool(row),attempts=0,spent="0",unknown=0,
              calls=None,cost=None,prices=None,pending=False,blocked="")
    if row:
        info.update(calls=row["call_cap"],cost=row["cost_cap"],prices=json.loads(row["prices"]),
                    attempts=row["attempts"],spent=row["spent"],unknown=row["unknown"],
                    pending=bool(row["pending"]))
        if row["pending"]:
            info["blocked"]="已有请求尚未结算，若异常中断，核对账单后可在 5 分钟后重置"
        elif row["call_cap"] is not None and row["attempts"]>=row["call_cap"]:
            info["blocked"]="已达到请求次数上限"
        elif row["cost_cap"] is not None:
            if row["unknown"]:
                info["blocked"]="存在用量不明的请求，费用估算不完整，请核对账单"
            elif Decimal(row["spent"])>=Decimal(row["cost_cap"]):
                info["blocked"]="已达到估算费用上限"
    return info


def configure(db,cfg,payload):
    """Changing a ceiling never erases an earlier charge. Explicit resets start a new period."""
    pair=key(cfg)
    require(pair[1] and (payload.get("service"),payload.get("model"))==pair,"请保存并核对当前模型后再设置预算")
    old=fetch(db,pair)
    action=payload.get("action")
    require(action in ("save","reset","disable"),"请选择预算操作")
    if old and old["pending"]:
        require(action=="reset" and time.time()-old["started"]>=300,"上次请求尚在结算，暂时不能调整预算")
    db.execute(TABLE)
    if action=="disable":
        db.execute("DELETE FROM generation_limits WHERE service=? AND model=?",pair)
    elif action=="reset":
        require(old,"请先设置预算")
        db.execute("""UPDATE generation_limits SET attempts=0,spent='0',unknown=0,pending=NULL,started=NULL
                      WHERE service=? AND model=?""",pair)
    else:
        calls,cost=payload.get("calls"),payload.get("cost")
        require(calls is None or type(calls) is int and 0<=calls<=1000000,"请求上限须为 0 至 1000000 的整数")
        require(calls is not None or cost is not None,"至少填写一项上限")
        prices=usage.rates(payload.get("prices"))
        if cost is not None:
            try:
                number=Decimal(str(cost))
            except InvalidOperation:
                raise ValueError("费用上限格式无效") from None
            require(number.is_finite() and 0<=number<=10**9 and number.as_tuple().exponent>=-10,
                    "费用上限须为非负数，最多 10 位小数")
            cost=format(number,"f")
            require(prices and any(Decimal(v)>0 for v in prices[:2]),"估算费用需要输入与输出单价")
        db.execute("""INSERT INTO generation_limits(service,model,call_cap,cost_cap,prices) VALUES (?,?,?,?,?)
                      ON CONFLICT(service,model) DO UPDATE SET call_cap=excluded.call_cap,
                      cost_cap=excluded.cost_cap,prices=excluded.prices""",(*pair,calls,cost,json.dumps(prices)))
    return status(db,cfg)


def reserve(path,cfg):
    with Ledger(path) as book,book.transaction():
        info=status(book.db,cfg)
        if not info["enabled"]:
            return None
        require(not info["blocked"],info["blocked"]+"。本步未发送，请查看「生成预算」。")
        token=secrets.token_hex(12)
        book.db.execute("""UPDATE generation_limits SET attempts=attempts+1,pending=?,started=?
                          WHERE service=? AND model=?""",(token,int(time.time()),*key(cfg)))
        return token,info["prices"]


def settle(path,cfg,reservation,events):
    token,prices=reservation
    pair=key(cfg)
    valid=[e for e in events if e[:2]==pair]
    amount=usage.summary(valid,prices)["estimate"] if len(valid)==1 else None
    with Ledger(path) as book,book.transaction():
        row=fetch(book.db,pair)
        if row and row["pending"]==token:
            updated=format(Decimal(row["spent"])+Decimal(amount or "0"),"f")
            book.db.execute("""UPDATE generation_limits SET spent=?,unknown=unknown+?,pending=NULL,started=NULL
                              WHERE service=? AND model=? AND pending=?""",
                            (updated,int(amount is None),*pair,token))


def generate(path,call,messages,cfg):
    if cfg.get("endpoint"):
        provider.credentials(cfg["endpoint"])
    reservation=reserve(path,cfg)
    if not reservation:
        return call(messages,**cfg)
    with usage.capture() as events:
        try:
            return call(messages,**cfg)
        finally:
            try:
                settle(path,cfg,reservation,events)
            except (sqlite3.Error,ValueError,OSError):
                # Never resubmit a generation on a metering failure. The pending
                # reservation stays durable and stops the next call.
                if sys.stderr:
                    print("预算未结算，请在工作台核对用量。",file=sys.stderr)
