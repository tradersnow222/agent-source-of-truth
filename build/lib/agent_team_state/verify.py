"""Fail-closed verification of a draft report against the canonical state."""
import re

from .render import BEGIN, current, days_since, render, row_cells, table
from .schema import OUTCOME_STATUS, PLAN_STATUSES

MON = (r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
       r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?")
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
ISO = r"\d{4}-\d{2}-\d{2}"
BLOCK_RE = re.compile(r"<!-- BEGIN CANONICAL STATE \(as_of=([^)]*)\) -->\n(.*?)\n?<!-- END CANONICAL STATE -->", re.S)
APPROX_RES = [
    re.compile(rf"~\s*(?:{MON}\s*\d{{1,2}}(?:\s*[-\u2013]\s*\d{{1,2}})?|{ISO}|\d+)", re.I),
    re.compile(rf"\b(?:around|approx(?:\.|imately)?|circa|about|roughly)\s+(?:{MON}\s*\d{{1,2}}|{ISO})", re.I),
    re.compile(rf"{MON}\s+\d{{1,2}}\s*(?:-|\u2013|to|/)\s*\d{{1,2}}\b", re.I),
    re.compile(rf"\b{ISO}\s*(?:\.\.|\u2013|/|to)\s*\d{{1,2}}\b"),
]
SHA_RE = re.compile(r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b")
DATE_RE = re.compile(rf"\b({ISO})\b|({MON})\s+(\d{{1,2}})\b", re.I)
DAYS_RE = re.compile(r"\b(\d+)(?:\s*|-)(?:d|days?)\b", re.I)
STATUS_WORDS = set(OUTCOME_STATUS.values()) | PLAN_STATUSES | {
    "merged", "paid", "approved", "declined", "rejected", "failed", "delivered", "cancelled", "unsent",
}
NEGATION = re.compile(r"\b(?:not|never)\s+$", re.I)
DUE_BEFORE = re.compile(r"\bdue\b[\w\s:,]{0,12}$", re.I)


def _blank(text, start, end):
    return text[:start] + " " * (end - start) + text[end:]


def _date_key(match):
    if match.group(1):
        y, m, d = match.group(1).split("-")
        return match.group(1), (int(m), int(d))
    month = MONTHS.index(match.group(2).lower()[:3]) + 1
    return match.group(0), (month, int(match.group(3)))


def _md(iso):
    return int(iso[5:7]), int(iso[8:10])


def _check_block(report, cur, as_of):
    errors = []
    blocks = BLOCK_RE.findall(report)
    if not blocks:
        return ["canonical block missing: paste the output of fact render --as-of %s verbatim" % as_of], report
    if len(blocks) > 1:
        errors.append("report contains %d canonical blocks; paste exactly one" % len(blocks))
    stamp, body = blocks[0]
    if stamp != as_of.isoformat():
        errors.append(f"canonical block as_of={stamp} does not match --as-of {as_of}")
    expected = table(cur, as_of).splitlines()
    got = [line.rstrip() for line in body.splitlines() if line.strip()]
    if got[:2] != expected[:2]:
        errors.append("canonical block header modified")
    got_rows = {line.split("|")[1].strip(): line for line in got[2:] if line.count("|") > 2}
    for key in sorted(cur):
        want = "| " + " | ".join(row_cells(cur[key], as_of)) + " |"
        if key not in got_rows:
            errors.append(f"missing canonical entry {key!r} ({cur[key]['type']}, {cur[key]['event_date']})")
        elif got_rows[key] != want:
            errors.append(f"canonical row {key!r} modified:\n  expected: {want}\n  got:      {got_rows[key]}")
    for key in sorted(set(got_rows) - set(cur)):
        errors.append(f"canonical block lists unknown entry {key!r}")
    return errors, BLOCK_RE.sub("", report)


def _check_line(n, line, cur, as_of):
    errors = []
    text = line
    scoped = []
    for key in sorted(cur, key=len, reverse=True):
        for m in re.finditer(rf"(?<![\w.-]){re.escape(key)}(?![\w-])", text):
            scoped.append(cur[key])
            text = _blank(text, m.start(), m.end())
    entries = list({e["key"]: e for e in scoped}.values()) or list(cur.values())
    label = ", ".join(e["key"] for e in scoped) or "any entry"

    for rx in APPROX_RES:
        for m in rx.finditer(text):
            errors.append(f"line {n}: approximate date {m.group(0).strip()!r}; use the exact recorded date")
            text = _blank(text, m.start(), m.end())

    shas = [e["commit_sha"] for e in entries if e.get("commit_sha")]
    for m in SHA_RE.finditer(text):
        if not any(s.startswith(m.group(0)) for s in shas):
            errors.append(f"line {n}: commit SHA {m.group(0)} not recorded for {label} (recorded: {', '.join(shas) or 'none'})")
        text = _blank(text, m.start(), m.end())

    for m in DATE_RE.finditer(text):
        shown, md = _date_key(m)
        if md == _md(as_of.isoformat()):
            continue
        hit = [e for e in entries if _md(e["event_date"]) == md]
        due = [e for e in entries if e.get("due_date") and _md(e["due_date"]) == md]
        if due and not hit and not DUE_BEFORE.search(text[: m.start()]):
            e = due[0]
            errors.append(f"line {n}: {shown} is the due_date of {e['key']!r}, not its event_date ({e['event_date']})")
        elif not hit and not due:
            recorded = ", ".join(sorted({e["event_date"] for e in entries}))
            errors.append(f"line {n}: date {shown} not recorded for {label} (recorded: {recorded})")
    text = DATE_RE.sub(lambda m: " " * len(m.group(0)), text)

    allowed_days = {days_since(e["event_date"], as_of) for e in entries}
    for m in DAYS_RE.finditer(text):
        if int(m.group(1)) not in allowed_days:
            want = ", ".join(f"{d}d" for d in sorted(allowed_days))
            errors.append(f"line {n}: day count {m.group(0)!r} disagrees with canonical {want} for {label}")

    if scoped:
        statuses = {e["status"] for e in scoped}
        for m in re.finditer(r"\b[a-z_]+\b", text.lower()):
            word = m.group(0)
            if word in STATUS_WORDS and word not in statuses and not NEGATION.search(text[: m.start()]):
                errors.append(f"line {n}: status {word!r} disagrees with canonical {', '.join(sorted(statuses))} for {label}")
    return errors


def verify(report, events, as_of):
    """Return a list of mismatch diagnostics; empty means the report may ship."""
    cur = current(events)
    errors, prose = _check_block(report, cur, as_of)
    for n, line in enumerate(prose.splitlines(), 1):
        errors.extend(_check_line(n, line, cur, as_of))
    return errors
