"""Author-selected behavioral preferences, strictly separated from story facts."""
import re

from .ledger import require

RULE = ("人物行为参考只描述写作偏好。先看人物此刻知道什么、在意什么，再判断触发条件是否成立。"
        "同一个人会因关系、风险和新消息改变选择。条件不满足可以完全不用习惯动作。"
        "频率是上限，不是配额。不要用同义动作变相重复，也不要给人物凭空补经历或信息。")
PLAN = ("以本场最难的选择为中心，明确人物想守住什么，哪条新信息会改变选择。"
        "让决定承担代价，允许人物因处境不同而偏离习惯。")
OUTLINE = ("有交锋时，把上句透露的信息、对方如何接招、由此改变的下一步串起来。"
           "安排关键反应即可，不给每一轮对白配同一种小动作。")
DRAFT = ("让后一句回应刚才的细节、回避或沉默。若交换两轮台词也不影响阅读，考虑让人物抓住对方刚露出的破绽。"
         "习惯只在有诱因且有作用时出现，同一场内再次出现应有新的含义。"
         "作者要求保持某物原状时，让读者从现场看出结果，避免直白的否认。不要在正文里解释写作策略。")
REVIEW = ("检查先前一句是否改变下一句或下一步行动，习惯有没有触发条件、是否多次表演同一功能，"
          "选择能否由当时的知识和处境解释。未归属和推测归属只供回看，不能当作人物证据。")


def parse(text):
    require(isinstance(text,str) and len(text)<=3000 and "\0" not in text,"人物行为参考最多 3000 字符")
    rows=[]
    for line in text.splitlines():
        if not line.strip():
            continue
        parts=[s.strip() for s in re.split("[|｜]",line)]
        require(len(parts) in (4,6),"每行填写「称呼｜在意的事｜触发情境｜应对选择」，可再加「｜动作短语｜上限」")
        name,aim,when,choice=parts[:4]
        require(re.fullmatch(r"[\w·]{1,20}",name) and name not in {"我","你","他","她","它","他们","她们"}
                and all(0<len(x)<=120 and x.isprintable() for x in (aim,when,choice)),
                "使用明确称呼，最多 20 字。动机、情境、应对各填 1 至 120 字")
        action,limit="",None
        if len(parts)==6:
            action,value=parts[4:]
            require(re.fullmatch(r"[\w·]{2,30}",action) and re.fullmatch("[0-9]",value),
                    "动作短语请用 2 至 30 个连续文字，每稿上限填 0 至 9")
            limit=int(value)
        require(not any(r["name"]==name for r in rows),"每人填写一行，相关条件可写在同一格")
        rows.append(dict(name=name,aim=aim,when=when,choice=choice,action=action,limit=limit))
    require(len(rows)<=12,"行为参考每份最多 12 人")
    return rows


def describe(row):
    line=f'{row["name"]} · 在意 {row["aim"]} · 遇到 {row["when"]} · 倾向 {row["choice"]}'
    if row["action"]:
        line+=f' · 「{row["action"]}」每稿至多 {row["limit"]} 次'
    return line


def habits(rows,seq,flag):
    """Flag only nearby literal subject/action pairs, never assign a pronoun to a name."""
    counts=[]
    for r in rows:
        if not r["action"]:
            continue
        name,action,limit=r["name"],r["action"],r["limit"]
        pattern=re.compile(r"(?:^|[，,；;：:])\s*"+re.escape(name)+
                           r"(?:又|再|也|只|便|却|还|才|顺手|下意识地|悄悄|轻轻|低头|慢慢|一直){0,3}"+
                           re.escape(action))
        matches=[u for u in seq for _ in pattern.finditer(u["plain"])]
        counts.append(dict(name=name,action=action,limit=limit,count=len(matches),lines=[u["line"] for u in matches[:10]]))
        if len(matches)>limit:
            unit=matches[limit]
            flag("habit-"+name,name+"的惯用动作超过参考次数",unit,
                 f"「{action}」在明确称呼后命中 {len(matches)} 次，作者参考上限为 {limit} 次。请核对动作归属和实际语境。",
                 "回看哪一次真正改变了选择，删减作用相同的动作。若重复承担新的含义，可以保留。",
                 "motive",matches[0]["line"] if limit else None,anchor=action)
    return counts
