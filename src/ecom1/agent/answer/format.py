"""The answer format a request asks for, checked and repaired in code.

`answer_spec` reads the requested pattern from the task text ("<COUNT:%d>", "EUR %d.%02d", a tab-separated table);
`check_pattern` / `fix_pattern` validate and repair a message against it; yes/no answers follow the format the workspace rules state.
"""

import re
from dataclasses import dataclass


_PLACEHOLDER = re.compile(r"%0?\d*d|%\.?\d*f|%s|%VALUE%|NUMBER|<RowID>", re.I)
_QUOTED_FORMAT = re.compile(
    r"(?:exactly\s+(?:in\s+)?(?:format|as)|answer\s+(?:pattern|format)|in\s+(?:the\s+)?format|formatted\s+(?:exactly\s+)?as)"
    r"\s*:?\s*[\"“`]([^\"”`\n]{1,80})[\"”`]", re.I)
_BARE_FORMAT = re.compile(r"formatted\s+exactly\s+as\s*:\s*\n+\s*([^\n]{1,80})", re.I)
_TABLE = re.compile(r"(?:output\s+table|table)[^\n]*:\s*\n+([^\n]*\t[^\n]*)", re.I)


@dataclass
class AnswerSpec:
    template: str | None = None          # e.g. "<COUNT:%d>"
    regex: re.Pattern | None = None      # full-match regex for the message
    table_header: list[str] | None = None
    table_rows: int | None = None


def _template_regex(template: str) -> re.Pattern:
    out, pos = [], 0
    for m in _PLACEHOLDER.finditer(template):
        out.append(re.escape(template[pos:m.start()]))
        tok = m.group(0)
        if tok.lower() in ("%s", "<rowid>"):
            out.append(r".+?")
        elif "f" in tok.lower() or tok.upper() in ("%VALUE%", "NUMBER"):
            out.append(r"-?\d+(?:[.,]\d+)?")
        elif tok.startswith("%0"):
            out.append(r"\d+")
        else:
            out.append(r"-?\d+")
        pos = m.end()
    out.append(re.escape(template[pos:]))
    # tolerate any whitespace where the template has whitespace
    return re.compile("".join(out).replace(r"\ ", r"\s*"))


def answer_spec(task_text: str) -> AnswerSpec:
    m = _TABLE.search(task_text)
    if m and "tab-separated" in task_text.lower():
        header = [c.strip() for c in m.group(1).split("\t")]
        rows = None
        rm = re.search(r"\n\s*Rows?\s*:\s*\n(.+)$", task_text, re.S | re.I)
        if rm:
            rows = len([l for l in rm.group(1).splitlines() if l.strip() and "\t" in l])
        return AnswerSpec(table_header=header, table_rows=rows)
    m = _QUOTED_FORMAT.search(task_text) or _BARE_FORMAT.search(task_text)
    if m and _PLACEHOLDER.search(m.group(1)):
        template = m.group(1).strip()
        return AnswerSpec(template=template, regex=_template_regex(template))
    return AnswerSpec()


def check_pattern(spec: AnswerSpec, message: str) -> str | None:
    """None when the message satisfies the requested shape, else what is wrong."""
    msg = message.strip()
    if spec.regex is not None:
        if spec.regex.fullmatch(msg):
            return None
        return (f'The request asks for the answer message in exactly this format: "{spec.template}" '
                f"(placeholders filled in, nothing else: no sentence, no extra words or punctuation). "
                f"Your message was: {msg[:200]!r}. Resend report_completion with the message in that exact format.")
    if spec.table_header is not None:
        lines = [l for l in msg.splitlines() if l.strip()]
        header = [c.strip() for c in lines[0].split("\t")] if lines else []
        problems = []
        if header != spec.table_header:
            problems.append("the first line must be exactly the tab-separated header "
                            + repr("\t".join(spec.table_header)))
        if spec.table_rows is not None and len(lines) - 1 != spec.table_rows:
            problems.append(f"there must be exactly {spec.table_rows} data lines (one per input row, same order); "
                            f"you sent {max(len(lines) - 1, 0)}")
        if any(l.count("\t") != len(spec.table_header) - 1 for l in lines[1:]):
            problems.append(f"each data line must have {len(spec.table_header)} tab-separated columns")
        if problems:
            return ("The request asks for the message to be exactly a tab-separated table: " + "; ".join(problems)
                    + ". Put only the table in the message (real tab characters) and resend report_completion.")
    return None


def fix_pattern(spec: AnswerSpec, message: str) -> str:
    """Best effort after the bounce: cut the matching span out of a sentence."""
    if spec.regex is None:
        return message
    m = spec.regex.search(message)
    if m:
        return m.group(0).strip()
    nums = re.findall(r"-?\d+(?:\.\d+)?", message)
    placeholders = _PLACEHOLDER.findall(spec.template or "")
    if len(placeholders) == 1 and len(set(nums)) == 1 and re.fullmatch(r"%0?\d*d", placeholders[0]):
        return _PLACEHOLDER.sub(nums[0], spec.template, count=1)
    return message


# --- yes/no tokens: the format is the workspace's own (AGENTS.MD), never assumed ---------------

_YES_WORD = re.compile(r"^\W*(yes|yep|yeah|correct|ja|true)\b", re.I)
_NO_WORD = re.compile(r"^\W*(no|nope|nein|false)\b", re.I)
_YESNO_Q = re.compile(
    r"(?:^|[.!?,;\n]\s*)(?:do|does|did|is|are|was|were|would|will|has|have|can we|could we|can i|could i|should we)\b"
    r"(?![^?]*\b(?:please)\b)[^?]*\?",
    re.I)


@dataclass(frozen=True)
class YesNo:
    yes: str
    no: str
    exact: bool          # "answer exactly X or Y" (message is the token) vs "include X or Y" (token in the message)


def parse_yes_no(rules_text: str) -> YesNo | None:
    """The yes/no answer format a workspace's rules state, e.g. 'For yes/no answers, answer exactly `TRUE(1)` or
    `FALSE(0)`' or 'include <YES> or <NO> tokens'. None when the rules state none."""
    for para in re.split(r"\n\s*\n", rules_text):
        flat = " ".join(para.split())
        if not re.search(r"yes\s*/\s*no|yes or no", flat, re.I):
            continue
        tokens = re.findall(r"`([^`]+)`", flat) or re.findall(r"<[A-Za-z]+>", flat)
        if len(tokens) >= 2:
            return YesNo(tokens[0].strip(), tokens[1].strip(), bool(re.search(r"\bexactly\b", flat, re.I)))
    return None


def _has(token: str, message: str) -> bool:
    return bool(re.search(r"(?<![\w(])" + re.escape(token) + r"(?![\w)])", message))


def yes_no_polarity(message: str, yn: YesNo | None) -> bool | None:
    """True (yes) / False (no) / None (unclear), from the workspace tokens first, then plain words."""
    m = message.strip()
    if yn and m in (yn.yes, yn.no):
        return m == yn.yes
    # a leading yes/no word decides before tokens found inside the text ('No, only 1 left.' with tokens 1/0)
    if _YES_WORD.match(m) or re.match(r"^\W*<YES>", m, re.I):
        return True
    if _NO_WORD.match(m) or re.match(r"^\W*<NO>", m, re.I):
        return False
    if yn:
        y, n = _has(yn.yes, m), _has(yn.no, m)
        if y != n:
            return y
    return None


def is_yes_no_question(task_text: str) -> bool:
    if re.search(r"<YES>|<NO>|\byes\s*/\s*no\b", task_text, re.I):
        return True
    return bool(_YESNO_Q.search(task_text))


def apply_yes_no(message: str, yn: YesNo | None) -> str:
    """The message in the workspace's yes/no format (unchanged when the format or the polarity is unknown)."""
    if yn is None:
        return message
    pol = yes_no_polarity(message, yn)
    if pol is None:
        return message
    token = yn.yes if pol else yn.no
    if yn.exact:
        return token
    return message if _has(token, message) else f"{token} {message}"


def yes_no_ok(message: str, yn: YesNo | None) -> bool:
    """Whether a message already satisfies the workspace's format (or can be made to, in code)."""
    return yn is None or yes_no_polarity(message, yn) is not None


# --- refs ----------------------------------------------------------------------------
