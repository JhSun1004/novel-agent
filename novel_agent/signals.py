"""Explicit, anchored language patterns shared by the offline reader and entity index."""
import re
from functools import lru_cache

# Descriptors are clues, not proofs. Names and descriptors have separate spans.
ROLE = r"(?:记者|编辑|医生|警官|护士|学生|老师|教授|船长|司机|店主|画家|琴师|律师|歌手|演员|队长|馆长|修复师|摄影师|管理员|领航员|研究员|调查员|工程师|实习生|档案员)"
KINDS = {"person": "人物", "ability": "能力", "item": "物件", "thread": "伏笔"}
BODY_TOOL = re.compile(r"(?:(?:自己|他|她)的)?(?:左手|右手|双手|手|手指|指尖|手掌|手背|左臂|右臂|胳膊|手肘|肩膀|左脚|右脚|脚|脚尖|膝盖|牙齿)")
RECEIVE = r"(?:伸手|抬手|双手)?(?:接住|接过)"
VERBS = {"alias": "化名", "transfer": "交接", "obtain": "取得", "use": "使用物件",
         "learn": "习得", "cast": "施展", "lose": "失去能力", "relation": "人物关系",
         "plant": "埋下线索", "payoff": "解开线索", "exchange": "凭物领取"}


@lru_cache(maxsize=1)
def patterns():
    from .reading import NAME, TITLE, OBJECT
    def person(key):
        return rf"(?P<{key}_role>{ROLE})?(?P<{key}>{TITLE}|{NAME})"

    p, q = person("actor"), person("other")
    obj = rf"(?P<item>{OBJECT})"
    # Capture titles inside Chinese quote marks. Match the complete sentence.
    def quoted(key):
        return rf"[「“《](?P<{key}>[^「」“”《》\n]{{1,30}})[」”》]"

    def rule(verb, expression):
        return verb, re.compile(p + expression + r"[。！]?$")

    return [
        rule("alias", r"(?:的化名是|的代号是|化名为|化名|又名|别名是)" +
             rf"(?:{quoted('alias')}|{q})"),
        rule("relation", "是" + q + r"的(?P<relation>老师|学生|师父|师傅|徒弟|父亲|母亲|女儿|儿子|姐姐|妹妹|兄长|哥哥|弟弟|同事|搭档|队友|朋友|对手)"),
        rule("transfer", "(?:把|将)" + obj + "(?:交给|送给|还给|递给)(?:了)?" + q),
        rule("obtain", rf"(?:收到|取得|拿到|捡到|{RECEIVE}|取出|取回|取走|拿走)(?:了)?" + obj),
        rule("exchange", "(?:使用|用|凭|凭着|凭借)" + obj +
             "(?:取出|取走|拿到|取回|换取|换回)(?:了)?" + rf"(?P<received>{OBJECT})"),
        rule("use", r"(?:使用|用|凭|凭着|凭借)" + obj +
             r"(?:打开|取出|拿到|取回|进入|通过|换取|解开)[^，。！？；]{1,24}"),
        rule("learn", r"(?:学会|掌握|获得|觉醒)(?:了)?(?:技能|能力|法术)?" + quoted("ability")),
        rule("cast", r"(?:施展|发动|使用|使出)(?:了)?(?:技能|能力|法术)?" + quoted("ability")),
        rule("lose", r"(?:失去|忘记|丧失)(?:了)?(?:技能|能力|法术)?" + quoted("ability")),
        rule("plant", r"(?:发现|留下|找到|记下)(?:了)?(?:一条)?(?:线索|谜题|疑点)" + quoted("thread")),
        rule("payoff", r"(?:解开|破解|解答|查明)(?:了)?(?:线索|谜题|疑点)" + quoted("thread")),
    ]


def parse(quote):
    """Return literal evidence including offsets, never merge by display name."""
    for verb, pattern in patterns():
        match = pattern.fullmatch(quote)
        if match:
            if verb in ("use","exchange") and BODY_TOOL.fullmatch(match["item"]):
                return None
            parts = {}
            for role in ("actor", "other", "alias", "item", "received", "ability", "thread"):
                if not match.groupdict().get(role):
                    continue
                kind = "item" if role == "received" else role if role in KINDS else "person"
                desc = match.groupdict().get(role + "_role") or ""
                parts[role] = dict(kind=kind, name=match[role], offset=match.start(role), role=desc)
            return dict(verb=verb, relation=match.groupdict().get("relation") or "", parts=parts)
    return None
