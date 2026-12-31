"""Conservative heading detection for a single manuscript. No source writes."""
from collections import Counter
import re
import unicodedata

from .ledger import require

NUM = r"[0-9零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟]{1,12}"
VOLUME = re.compile(rf"^(第\s*{NUM}\s*[卷部]|卷\s*{NUM})(.*)$")
CHAPTER = re.compile(rf"^(第\s*{NUM}\s*[章回节話话集]|[Cc][Hh][Aa][Pp][Tt][Ee][Rr]\s+\d+)(.*)$")
SPECIAL = re.compile(rf"^(楔子|序章|序言|序幕|引子|终章|尾声|后记|番外(?:篇)?(?:\s*{NUM})?)(?=$|[\s:·.（(—\-【])(.*)$")
MARK = re.compile(r"^(#{1,4})\s+(.+?)\s*#*\s*$")


def decode(raw):
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16"), "UTF-16"
    try:
        return raw.decode("utf-8-sig"), "UTF-8"
    except UnicodeError:
        try:
            return raw.decode("gb18030"), "GB18030"
        except UnicodeError:
            raise ValueError("无法识别文件编码，请另存为 UTF-8 文字文件") from None


def heading(line):
    """Return the category, stable ordinal, display title and optional Markdown level."""
    s = line.strip()
    if not s or len(s) > 100:
        return None
    mark = MARK.match(s)
    s = mark[2] if mark else s
    if not s:
        return None
    normalized = unicodedata.normalize("NFKC", s)
    for kind, rule in (("volume", VOLUME), ("chapter", CHAPTER), ("extra", SPECIAL)):
        m = rule.match(normalized)
        if m and not (m[2] and not mark and re.search(r"[。；;，,]", m[2])):
            return kind, "".join(m[1].lower().split()), s, 0
    if mark:
        return "markdown", s, s, len(mark[1])
    return None


def split(text, title, markdown=False):
    """Keep preambles and empty headings visible. Never split inside a fenced block."""
    lines = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    markers, fence = [], ""
    for i, line in enumerate(lines):
        clean = line.lstrip()
        if clean.startswith(("~~~", "\x60\x60\x60")):
            if not fence:
                fence = clean[:3]
            elif clean.startswith(fence):
                fence = ""
            continue
        if not fence:
            token = heading(line)
            if token:
                markers.append((i, *token))
    numbered = any(row[1] in ("chapter", "extra") for row in markers)
    ranks = Counter(row[4] for row in markers if row[1] == "markdown")
    level = min((k for k, v in ranks.items() if v >= 2), default=0) if markdown and not numbered else 0
    if not numbered and not level:
        return [("whole", title, "\n".join(lines))], "未识别连续章标题，按一篇显示。请核对后再同步。"
    result, seen = [], Counter()
    volume, section = "", ""
    start, key, name = 0, "front", "卷首文字"
    def add(end, required=False):
        body = "\n".join(lines[start:end]).strip("\n")
        if not required and (not body.strip() or (start == 0 and body.strip() in (title, "# " + title))):
            return
        seen[key] += 1
        visible = (volume + " · " if volume else "") + name
        result.append((key + "/" + str(seen[key]), visible, body))
        require(len(result) <= 2000, "单本超过 2000 章，请按卷拆分")
    is_chapter = False
    for i, kind, ordinal, display, depth in markers:
        if kind == "markdown" and (not level or depth != level):
            continue
        add(i, is_chapter)
        if kind == "volume":
            volume, section = display, ordinal
            key, name = section + "/intro", "卷首文字"
            is_chapter = False
        else:
            name = display
            key = section + "/" + ordinal
            is_chapter = True
        start = i + 1
    add(len(lines), is_chapter)
    method = "章节标题" if numbered else f"Markdown {level} 级标题"
    return result, f"按{method}分为 {len(result)} 篇。请核对卷首文字、空章和顺序。"
