"""Conservative Chinese evidence search and a separate optional local-model reader."""
import re

from . import provider
from .assistant import call_local, messages
from .ledger import require
from .signals import BODY_TOOL, RECEIVE, ROLE, parse

# Keep the original sentence. No pronoun resolution, alias merging or guesses about truth.
FAMILY = (
    "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜"
    "戚谢邹喻柏水窦章云苏潘葛奚范彭郎鲁韦昌马苗凤花方俞任袁柳鲍史唐费"
    "岑薛雷贺倪汤滕殷罗毕郝邬安常乐傅齐康伍余顾孟黄萧尹姚邵汪祁毛禹狄"
    "米贝明戴宋茅庞熊纪舒屈项祝董梁杜阮蓝闵季贾江童颜郭梅林钟徐邱骆"
    "高夏蔡田樊胡凌霍虞万柯卢莫白程陆荣翁段叶黎乔向易廖温封卓穆萧肖"
    "丁洛邓石崔侯曾邢关于贾龚顾沈袁唐路池裴宁楚程容江简阎任"
)
NAME = rf"(?:(?:欧阳|司马|上官|诸葛|慕容|[{FAMILY}])[\u4e00-\u9fff]{{1,2}}?|[阿小老][\u4e00-\u9fff])"
TITLE = rf"[{FAMILY}](?:老师|医生|师傅|教授|队长|主任|先生|小姐|警官|经理)"
MIND = r"(?:终于|已经|才|一直|这才|刚刚|仍然|还)?(?:得知|知道|意识到|听说|听见|听到|看见|发现|认出|以为|误以为|猜测|怀疑|相信|记得|想起|明白)"
ACTION = (
    rf"(?:把|将|从|凭|用|拿着|带着|按(?:照)?|收到|拿到|{RECEIVE}|获得|交给|取出|取走|取回|拿走|"
    r"带走|捡到|交出|找到|找到了|归还|还给|递给|送给|交还|交付|拿出|放下|藏起|"
    r"打开|关上|毁掉|丢失|失去|离开|来到|抵达|赶到|回到|返回|搬进|进入|走进|出发|"
    r"站在|端坐在|坐在|留在|待在|躺在|身处|住在|握着|攥着|握住|攥住|收下|"
    r"(?:的)?(?:左手|右手|左腿|右腿|左臂|右臂|肩膀|手臂|腿部|头部)?(?:受了?重?伤|骨折|负伤|身受重伤|中枪)|"
    r"(?:的)?(?:伤势|伤口|伤)?(?:已经|完全|已)?(?:痊愈|康复|愈合|恢复如初)|"
    r"出生|去世|牺牲|遇害|失踪|获救|醒来|救下|救了|决定|加入|退出|拒绝|同意|"
    r"答应|承认|否认|告诉|说|问|回答|写下|发出|打算|曾经|是|担任|负责|成为|叫作|名叫|"
    r"听|看|望着|检查|核对|核过|确认|查到|拿|拨通|接到|联系|让|拦住|追上|停下|推开|"
    r"带领|答道|指着|解释|提醒|叫住|调查|遇到|见到|留下|派出|送出|关掉|交出|取下|"
    r"赶往|准备|救出|出示|签下|在|向|对|被|给|要|有|没有|没能|没|并未|从未|不曾|不|"
    r"化名|的化名是|的代号是|又名|别名是|取得|使用|学会|掌握|觉醒|施展|发动|使出|"
    r"忘记|丧失|记下|解开|破解|解答|查明)"
)
SUBJECT = re.compile(
    rf"(?:^|[，、,；;：:」』”]\s*|的(?=[小老阿]))(?:{ROLE})?(?P<who>{TITLE}|{NAME})(?P<verb>{MIND}|{ACTION})")
RECIPIENT = re.compile(rf"(?:交给|送给|递给|转交给|转交|还给|交给了|告诉|名叫|叫作)({NAME})(?=[。！？；，、：“”]|$)")
SENTENCE = re.compile(r'(?:“[^”]*”|「[^」]*」|『[^』]*』|[^“「『。！？!?])+[。！？!?]*')
OBJECT = r"[\u4e00-\u9fffA-Za-z0-9]{2,12}?"
GIVE = re.compile(rf"^(?:把|将)({OBJECT})(?:交给|递给|送给|还给)(?:了)?({NAME})[。！]?$")
GET = re.compile(rf"(?:取出|取回|取走|拿到|{RECEIVE}|捡到|收到|拿走)(?:了)?({OBJECT})[。！]?$")
USE = re.compile(rf"^(?:凭借|凭着|凭|用|拿着|带着)({OBJECT})(?=取出|取回|取走|拿到|拿走|打开|换取|换回|进入|通过|解开|交给)")
CHUNK = 4200


def subject(sentence):
    m = SUBJECT.search(sentence)
    if not m or m["who"] in {"他们", "我们", "有人", "大家", "后来", "于是", "这个", "所有人",
                              "时间", "明天", "今天", "小心", "小时", "方向", "方向盘", "马路", "门口",
                              "石头", "白天", "高处", "天气", "空气", "手中", "刚才", "最后", "过去"}:
        return None
    return m


def movement(row, objects):
    """Index literal handoffs only. Multiple active matches are ambiguous."""
    if row["layer"] != "fact":
        return
    quote = row["quote"]
    m = subject(quote)
    if not m or m.start() or any(mark in quote for mark in '“”「」『』"'):
        return
    action = quote[m.end("who"):]
    transfer = GIVE.fullmatch(action)
    if transfer:
        obj, person = transfer.groups()
        objects.pop((m["who"], obj), None)
        objects.setdefault((person, obj), set()).add(row["id"])
    elif GET.match(action) or USE.match(action):
        found = GET.search(action)
        if found:
            objects.setdefault((m["who"], found[1]), set()).add(row["id"])


def rules(doc, carried):
    objects = {k: v.copy() for k, v in carried.items()}
    notes, warnings = [], []
    for line, source in enumerate(doc["body"].split("\n"), 1):
        if any(source.count(a) != source.count(b) for a, b in (("“", "”"), ("「", "」"), ("『", "』"))):
            warnings.append(f"第 {line} 行含未配对的引语，留待人工核读")
            continue
        for match in SENTENCE.finditer(source):
            quote = match[0].strip()
            m = subject(quote)
            if not m:
                continue
            if len(quote) > 240 or not quote.replace("\u3000", " ").isprintable():
                warnings.append(f"第 {line} 行有过长或含控制字符的句子，留待人工核读")
                continue
            if doc["body"].find(quote) != doc["body"].rfind(quote):
                warnings.append(f"第 {line} 行有重复引文，未自动定位")
                continue
            # Skip fragments of direct speech and keep reported events attributed.
            if any(quote[:m.start()].count(a) != quote[:m.start()].count(b)
                   for a, b in (("“", "”"), ("「", "」"), ("『", "』"))):
                warnings.append(f"第 {line} 行的人物只在引语中出现，请核读")
                continue
            signal = parse(quote)
            people = list(dict.fromkeys(
                [p["name"] for p in signal["parts"].values() if p["kind"] == "person"] if signal else
                [p["who"] for p in SUBJECT.finditer(quote)] + RECIPIENT.findall(quote)))
            if len(people) > 12:
                warnings.append(f"第 {line} 行涉及过多人物，留待人工核读")
                continue
            row = {"id": f"n{len(notes)+1}", "text": quote, "quote": quote, "people": people,
                   "layer": "fact", "needs": []}
            if not signal and re.fullmatch(MIND, m["verb"]):
                if m.start() or any(c in quote for c in '，；“”「」『』"'):
                    warnings.append(f"第 {line} 行的知情范围需要人工判断")
                    continue
                row.update(layer="character", who=m["who"])
            use = USE.match(quote[m.end("who"):]) if not m.start() else None
            if use and not BODY_TOOL.fullmatch(use[1]):
                matches = objects.get((m["who"], use[1]), set())
                if len(matches) == 1:
                    row["needs"] = list(matches)
                else:
                    warnings.append(f"第 {line} 行无法唯一确认「{use[1]}」的来源")
            notes.append(row)
            movement(row, objects)
    return notes, list(dict.fromkeys(warnings))


PROMPT = (
    '按叙述顺序提取对后文有用的事件、人物变化和知情范围。只返回 {"notes": [...]}，'
    '最多 18 条。每项必须包含 id（本段 n1、n2 等局部编号）、layer、text（简明中文判断）、'
    'quote（source 中逐字连续且章内唯一的单行引文）、people（引文里出现的人物原称数组）、'
    'needs（使该判断成立所必需的前提编号数组）。没有就给空数组。不能输出章节、文件或审批字段。'
    '动作和客观事件用 fact，转述只记录发言行为。reader 用于读者此时获知的信息。'
    '句子主旨是某人知道、听说、猜测、相信或误信的内容时用 character，who 写认知主体原名并列入 people。'
    '保留原文的确信程度，不把认知内容升级为 fact。同姓或别名不得擅自合并。'
    '只能引用 prior 或本段更早的编号，先前 pending 只供寻找关联，依赖它必须列入 needs。'
    '相邻出现、人物相同并不构成依赖。rulings 是作者校注，不能当作公开事实。'
    '以下仅演示输出格式。请处理全部 source，只返回一个含 notes 数组的 JSON 对象，不要照抄示例内容。'
    '{"notes":[{"id":"n1","layer":"fact","text":"马宁关掉收音机","quote":"马宁关掉了收音机。",'
    '"people":["马宁"],"needs":[]},{"id":"n2","layer":"character","who":"马宁",'
    '"text":"马宁以为约会取消了","quote":"马宁以为约会取消了。","people":["马宁"],"needs":[]}]}'
)


def pieces(body):
    """Cover the entire chapter in order, preferring newlines and sentence boundaries."""
    start = 0
    while start < len(body):
        end = min(len(body), start + CHUNK)
        if end < len(body):
            for boundary in ("\n", "。", "！", "？"):
                pos = body.rfind(boundary, start + CHUNK // 2, end)
                if pos >= 0:
                    end = pos + 1
                    break
        if body[start:end].strip():
            yield start, body[start:end]
        start = end


def context_for(prior, current, source):
    """Save up to sixteen places for distant mentions. Never search future chapters."""
    recent = (prior[-40:] + list(current))[-40:]
    if len(prior) + len(current) <= 40:
        return recent
    hits = []
    for row in reversed(prior[:max(0, len(prior) - len(recent) + len(current))]):
        if any(name and name in source for name in row.get("people", [row["who"]])):
            hits.append(row)
            if len(hits) == 16:
                break
    return list(reversed(hits)) + recent[len(hits):]


def model_notes(source, prior, rulings, model, port, endpoint=None):
    selected = [{k: n[k] for k in ("id", "layer", "who", "text", "status")} for n in prior[-40:]]
    materials = dict(source=source, prior=selected, rulings=rulings[-12:])
    chat = messages(PROMPT, materials)
    raw = call_local(chat, model, port) if endpoint is None else provider.chat(chat, model, endpoint)
    obj = provider.structured(raw)
    require(isinstance(obj, dict) and set(obj) == {"notes"} and
            isinstance(obj["notes"], list) and len(obj["notes"]) <= 18,
            "模型需要返回仅含 notes 数组的 JSON 对象，每段最多 18 条")
    return obj["notes"]
