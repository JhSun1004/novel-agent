"""Per-book model choices and transparent, non-billable preview scenarios."""
from decimal import Decimal
import json

from . import budget, provider, usage
from .ledger import digest, require

GROUPS = dict(archive="智能建档", plan="构思与细纲", draft="正文与修订", review="审稿与查证")
TASKS = dict(archive=("archive",), plan=("discuss","outline","plan","roadmap"),
             draft=("draft","revise","expand","continue","polish"),
             review=("audit","recheck","reader","verify","editor","literary"))
# Scenarios, not hard limits or actual tokens. No estimate is written to the billing ledger.
OUTPUT = dict(archive=1500, plan=1200, draft=3200, review=1600)
MAX_MODELS = 32


def identity(cfg):
    return digest(json.dumps(budget.key(cfg),ensure_ascii=False))[:24] if cfg["model"] else ""


def store_default(db,cfg):
    db.execute("CREATE TABLE IF NOT EXISTS writing_api (id INTEGER PRIMARY KEY, endpoint TEXT NOT NULL)")
    db.execute("DELETE FROM writing_api WHERE id=1")
    if cfg.get("endpoint"):
        db.execute("INSERT INTO writing_api VALUES (1,?)", (cfg["endpoint"],))
    db.execute("INSERT OR REPLACE INTO writing_profile VALUES (1,?,?)",(cfg["model"],cfg["port"]))


def tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS saved_models(
        key TEXT PRIMARY KEY, model TEXT NOT NULL, port INTEGER NOT NULL, endpoint TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS task_routing(
        id INTEGER PRIMARY KEY, enabled INTEGER, assignments TEXT)""")


def remember(db,cfg):
    if cfg["model"]:
        db.execute("INSERT OR IGNORE INTO saved_models VALUES(?,?,?,?)",
                   (identity(cfg),cfg["model"],cfg["port"],cfg.get("endpoint")))


def pool(db,default):
    """Project a legacy default without writing any migration on read."""
    choices={}
    enabled=False
    assignments={}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='saved_models'").fetchone():
        for row in db.execute("SELECT * FROM saved_models ORDER BY rowid"):
            cfg=dict(model=row["model"],port=row["port"])
            if row["endpoint"]:
                cfg["endpoint"]=row["endpoint"]
            choices[row["key"]]=cfg
        r=db.execute("SELECT * FROM task_routing WHERE id=1").fetchone()
        if r:
            enabled=bool(r["enabled"])
            assignments=json.loads(r["assignments"])
    primary=identity(default)
    if primary:
        choices[primary]=default
    rates={}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='model_usage'").fetchone():
        rates={(r["service"],r["model"]):json.loads(r["prices"]) for r in
               db.execute("SELECT * FROM model_usage WHERE prices IS NOT NULL")}
    entries=[]
    for key,cfg in choices.items():
        state=budget.status(db,cfg)
        prices=rates.get(budget.key(cfg))
        entries.append(dict(id=key,config=cfg,prices=prices,budgetPrices=state["prices"],
            calls=state["calls"],cost=state["cost"]))
    data=dict(primary=primary,enabled=enabled,assignments=assignments,entries=entries)
    # Excludes accrued usage and remaining quota: the next step rechecks those at reservation.
    return dict(data,stamp=digest(json.dumps(data,sort_keys=True)),groups=GROUPS)


def entry(data,key):
    item=next((x for x in data["entries"] if x["id"]==key),None)
    require(item,"模型已移除或不存在，请重新选择")
    return item


def update(db,current,payload,cfg=None):
    route=payload["route"]
    if route!="write-config" or "stamp" in payload:
        require(current["stamp"]==payload.get("stamp"),"模型或单价已变化，请重新打开设置")
    tables(db)
    if current["primary"]:
        remember(db,entry(current,current["primary"])["config"])
    if route in ("write-config","write-pool-add"):
        key=identity(cfg)
        require(len(current["entries"])<MAX_MODELS or any(x["id"]==key for x in current["entries"]),
                "每本作品最多保存 32 个模型，请先移除不再使用的设置")
        remember(db,cfg)
        if not current["primary"] or route=="write-config":
            store_default(db,cfg)
        if "prices" in payload:
            usage.save_prices(db,*budget.key(cfg),payload["prices"])
    elif route=="write-pool-price":
        config=entry(current,payload.get("modelId"))["config"]
        usage.save_prices(db,*budget.key(config),payload.get("prices"))
    elif route=="write-pool-remove":
        key=payload.get("modelId")
        entry(current,key)
        require(key!=current["primary"] and key not in current["assignments"].values(),
                "请先更换默认模型或解除相关分工并保存")
        db.execute("DELETE FROM saved_models WHERE key=?",(key,))
    elif route=="write-pool-save":
        primary=entry(current,payload.get("primary"))["config"]
        enabled,assignments=payload.get("enabled"),payload.get("assignments")
        require(type(enabled) is bool and isinstance(assignments,dict) and assignments.keys()<=GROUPS.keys(),
                "模型分工无效")
        for value in assignments.values():
            entry(current,value)
        store_default(db,primary)
        db.execute("INSERT OR REPLACE INTO task_routing VALUES(1,?,?)",(int(enabled),json.dumps(assignments)))
    else:
        raise ValueError("未知模型设置")


def choose(data,task,override=None):
    group=next(k for k,v in TASKS.items() if task in v)
    rule=data["assignments"].get(group) if data["enabled"] else None
    key=override if override is not None else rule or data["primary"]
    cfg=entry(data,key)["config"] if key or override is not None else dict(model="",port=1234)
    return cfg,group,"本次指定" if override is not None else "任务分工" if rule else "默认模型"


def token_scenario(messages):
    # Use one non-ASCII character or four ASCII characters per input unit.
    text="".join(m["content"] for m in messages)
    narrow=sum(c.isascii() for c in text)
    return len(text)-narrow+(narrow+3)//4+4*len(messages)


def quote(db,data,task,batches,override=None,*,extra=0):
    cfg,group,reason=choose(data,task,override)
    key=identity(cfg)
    item=entry(data,key) if key else {}
    prices=item.get("budgetPrices") or item.get("prices")
    limits=budget.status(db,cfg)
    calls=len(batches)
    inp=sum(map(token_scenario,batches))+extra
    out=calls*(2400 if task=="literary" else OUTPUT[group])
    amount=None
    if prices:
        amount=format((Decimal(prices[0])*inp+Decimal(prices[1])*out)/1000000,"f")
    left=None if limits["cost"] is None else format(Decimal(limits["cost"])-Decimal(limits["spent"]),"f")
    warning=limits["blocked"]
    if cfg.get("endpoint"):
        try:
            provider.credentials(cfg["endpoint"])
        except ValueError:
            warning="该外部服务未连接，请在启动器核对地址与密钥"
    return dict(task=task,modelId=key,config=cfg,group=GROUPS[group],reason=reason,calls=calls,
                input=inp,output=out,prices=prices,viaBudget=bool(item.get("budgetPrices")),amount=amount,
                remaining=left,warning=warning,projected=bool(extra))


def sequence(db,data,stages,messages):
    """Only the first input is known. Include all possible follow-up calls in the scenario."""
    rows=[]
    extra=0
    for stage in stages:
        row=quote(db,data,stage,[messages],extra=extra)
        rows.append(row)
        extra+=row["output"]
    total=None
    if all(r["amount"] is not None for r in rows):
        total=format(sum(Decimal(r["amount"]) for r in rows),"f")
    return dict(rows=rows,total=total)
