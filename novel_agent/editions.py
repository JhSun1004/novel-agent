"""Read-only, bounded comparison shared by the editor and optional style analysis."""
import re
from array import array
from collections import Counter

from .ledger import ident, require
from .voice import measure

LIMIT = 48000
LINES = 1200
NUMBERS = re.compile(r"\d+(?:[.年月日时分点比:/-]\d+)*|[零一二三四五六七八九十百千万两半]{1,12}[岁年月日时分点天次人个里米层]")
NEGATIONS = re.compile(r"并非|没有|从未|不曾|不是|未曾|没能|无法|不能|不会|不再|没|未|不")
EXPLANATIONS = re.compile(r"显而易见|很显然|显然|由此可见|毫无疑问|这意味着|换句话说|也就是说")


def read(source, kind, ledger):
    require(isinstance(source, dict) and set(source) in ({"text"}, {"doc"}), "请选择一份稿件或粘贴文本")
    if "doc" in source:
        doc = ledger.db.execute("SELECT body FROM chapters WHERE id=? AND kind=?",
                                (ident(source["doc"]), kind)).fetchone()
        require(doc is not None, "稿件类型不符或已移除，请重新选择")
        text = doc["body"]
    else:
        text = source["text"]
    name = "试稿" if kind == "draft" else "定稿"
    require(isinstance(text, str) and "\0" not in text and text.strip(), f"请提供有效的{name}")
    require(len(text) <= LIMIT, f"{name}超过 {LIMIT} 字符，请分场景粘贴对照")
    lines = [(n, s.strip()) for n, s in enumerate(text.replace("\r\n", "\n").replace("\r", "\n").split("\n"), 1)
             if s.strip()]
    require(len(lines) <= LINES, f"{name}超过 {LINES} 个非空行，请分场景粘贴对照")
    return lines


def part(lines):
    if not lines:
        return None
    return dict(first=lines[0][0], last=lines[-1][0], text="\n".join(s for _, s in lines))


def stats(text):
    m = measure(text).summary()
    return dict(chars=m["chars"], sentences=m["sentences"], turns=m["turns"],
                missing=m["missing"], talk=m["values"]["talk"])


def observe(a, b, before, after):
    """Surface testable changes, never infer a writer's intent or silently adopt a rule."""
    flags = []
    for label, pattern in (("数字或时间", NUMBERS), ("否定用词", NEGATIONS)):
        if Counter(pattern.findall(a)) != Counter(pattern.findall(b)):
            flags.append(label)
    if not a or not b:
        return flags, []
    ideas = []
    if "".join(a.split()) == "".join(b.split()) and a.count("\n") != b.count("\n"):
        if a.count("\n") < b.count("\n"):
            ideas.append(("拆段", "在动作或话题转折处另起一段，让读者有停顿。"))
        else:
            ideas.append(("合段", "把同一动作中连续发生的细节放在一段里。"))
    removed = Counter(EXPLANATIONS.findall(a)) - Counter(EXPLANATIONS.findall(b))
    if removed:
        ideas.append(("减少解释", f"线索已足够时，少用“{next(iter(removed))}”替读者下结论。"))
    if not (before["missing"] or after["missing"]):
        if before["turns"] == 0 and after["turns"] > 0:
            ideas.append(("加入对白", "试着让人物亲口说出关键信息，保留各自的口吻。"))
        elif before["turns"] > 0 and after["turns"] == 0:
            ideas.append(("收起对白", "把不需要逐字呈现的谈话写成简短转述或动作。"))
    if before["chars"] >= 30 and 0 < after["chars"] <= before["chars"] * .7:
        ideas.append(("压缩篇幅", "同一信息只交代一次，删去重复解释，保留关键动作和因果。"))
    return flags, [dict(title=t, body=s) for t, s in ideas]


def changed_ranges(left, right):
    """Keep a longest sequence of equal lines. At most 1201² unsigned shorts.

    Many short repeated paragraphs can make recursive matching very slow.
    Trim common ends, then compute suffix lengths once and trace one alignment.
    """
    n, m = len(left), len(right)
    i = j = 0
    while i < n and j < m and left[i] == right[j]:
        i += 1
        j += 1
    while n > i and m > j and left[n-1] == right[m-1]:
        n -= 1
        m -= 1
    if n == i and m == j:
        return
    lengths = [array("H", [0]) * (m+1) for _ in range(n+1)]
    for x in range(n-1, i-1, -1):
        row, next_row = lengths[x], lengths[x+1]
        for y in range(m-1, j-1, -1):
            row[y] = next_row[y+1]+1 if left[x] == right[y] else max(next_row[y], row[y+1])
    while i < n or j < m:
        if i < n and j < m and left[i] == right[j]:
            i += 1
            j += 1
            continue
        start, target = i, j
        while i < n and j < m and left[i] != right[j]:
            if lengths[i+1][j] >= lengths[i][j+1]:
                i += 1
            else:
                j += 1
        if i == n or j == m:
            i, j = n, m
        tag = "insert" if start == i else "delete" if target == j else "replace"
        yield tag, start, i, target, j


def compare(ledger, payload):
    draft = read(payload.get("draft"), "draft", ledger)
    final = read(payload.get("final"), "final", ledger)
    return dict(compare_lines(draft, final), sample=payload["final"].get("doc"))


def compare_lines(draft, final):
    left, right = ([s for _, s in side] for side in (draft, final))
    changes = []
    counts = dict(insert=0, delete=0, replace=0)
    for tag, i, j, k, l in changed_ranges(left, right):
        a, b = "\n".join(left[i:j]), "\n".join(right[k:l])
        old, new = stats(a), stats(b)
        flags, ideas = observe(a, b, old, new)
        counts[tag] += 1
        changes.append(dict(kind=tag, before=part(draft[i:j]), after=part(final[k:l]),
                            context=left[i-1][:80] if i else "", flags=flags, ideas=ideas,
                            chars=[old["chars"], new["chars"]]))
    return dict(counts=counts, changes=changes,
                before=stats("\n".join(left)), after=stats("\n".join(right)))
