"""Event schema: types, required fields, and validation rules."""
import re
from datetime import date

EVENT_TYPES = ("outreach_sent", "payment_draft", "application_submitted", "decision_set", "fact_set")
# Typed outcome events may only carry the status that proves the outcome happened.
OUTCOME_STATUS = {
    "outreach_sent": "sent",
    "payment_draft": "drafted",
    "application_submitted": "submitted",
    "decision_set": "decided",
}
PLAN_STATUSES = {"planned", "pending", "scheduled", "todo", "tbd", "intended", "queued", "will_send"}
PLAN_PHRASES = re.compile(
    r"\b(will (?:send|submit|apply|decide|pay|draft|email|reach out|follow up)|planning to|plans? to"
    r"|going to|scheduled to|intends? to|intended to|pending|planned|tbd|todo|drafted to send"
    r"|to be sent|about to)\b",
    re.I,
)
REQUIRED = ("id", "ts", "event_date", "type", "key", "actor", "status", "evidence")
PAYLOAD = ("value", "summary", "target", "commit_sha", "due_date")

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")
KEY_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
STATUS_RE = re.compile(r"^[a-z][a-z_]*$")
SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")

EVIDENCE_KINDS = {
    "url": re.compile(r"https?://\S+"),
    "message_id": re.compile(r"\b(?:msg|draft)[-_:][\w-]+|<[^<>\s]+@[^<>\s]+>|\bmessage[- ]id[:=]\s*\S+", re.I),
    "path": re.compile(r"(?:^|\s)(?:~|\.{1,2})?/?[\w.-]+(?:/[\w.-]+)+\.\w+|(?:^|\s)/[\w.-]+(?:/[\w.-]+)+"),
    "commit": re.compile(r"\b(?=[0-9a-f]*\d)[0-9a-f]{7,40}\b"),
    "quote": re.compile(r"[\"\u201c][^\"\u201d]*\w+\s+\w+[^\"\u201d]*[\"\u201d]"),
}
ARTIFACT_KINDS = {"url", "message_id", "path"}


class ValidationError(ValueError):
    """An event that must not enter the log."""


def evidence_kinds(evidence):
    return {kind for kind, rx in EVIDENCE_KINDS.items() if rx.search(evidence)}


def parse_date(value, field):
    if not isinstance(value, str) or not DATE_RE.match(value):
        raise ValidationError(f"{field} must be an exact YYYY-MM-DD date, got {value!r}")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValidationError(f"{field} is not a real calendar date: {value!r}") from None


def validate(ev):
    """Return ev unchanged if it may enter the log, else raise ValidationError."""
    unknown = set(ev) - set(REQUIRED) - set(PAYLOAD)
    if unknown:
        raise ValidationError("unknown field(s): " + ", ".join(sorted(unknown)))
    bad = [f for f, v in ev.items() if not isinstance(v, str)]
    if bad:
        raise ValidationError("fields must be strings: " + ", ".join(sorted(bad)))
    missing = [f for f in REQUIRED if not ev.get(f, "").strip()]
    if missing:
        raise ValidationError("missing required field(s): " + ", ".join(missing))
    if not any(ev.get(f) for f in PAYLOAD):
        raise ValidationError("event needs at least one of: " + ", ".join(PAYLOAD))

    kind, status = ev["type"], ev["status"]
    if kind not in EVENT_TYPES:
        raise ValidationError(f"type must be one of {', '.join(EVENT_TYPES)}, got {kind!r}")
    if not KEY_RE.match(ev["key"]):
        raise ValidationError(f"key must match {KEY_RE.pattern}, got {ev['key']!r}")
    if not STATUS_RE.match(status):
        raise ValidationError(f"status must be one lowercase word, got {status!r}")
    if not TS_RE.match(ev["ts"]):
        raise ValidationError(f"ts must be ISO-8601 UTC (YYYY-MM-DDTHH:MM:SSZ), got {ev['ts']!r}")
    parse_date(ev["event_date"], "event_date")
    if ev.get("due_date"):
        parse_date(ev["due_date"], "due_date")
    if ev.get("commit_sha") and not SHA_RE.match(ev["commit_sha"]):
        raise ValidationError(f"commit_sha must be 7-40 lowercase hex chars, got {ev['commit_sha']!r}")

    # Plans are not outcomes: log them when they happen, not before.
    if status in PLAN_STATUSES:
        raise ValidationError(f"status {status!r} is a plan, not an outcome; log the event when it happens")
    expected = OUTCOME_STATUS.get(kind)
    if expected and status != expected:
        raise ValidationError(f"{kind} events must have status {expected!r}, got {status!r}")
    if expected:
        for field in ("value", "summary", "target", "evidence"):
            hit = PLAN_PHRASES.search(ev.get(field, ""))
            if hit:
                raise ValidationError(f"{field} reads as a plan ({hit.group(0)!r}); {kind} records outcomes only")

    kinds = evidence_kinds(ev["evidence"])
    if not kinds:
        raise ValidationError(
            "evidence must be concrete: quoted user words, a message ID, a file path, a URL, or a commit SHA"
        )
    if kind == "payment_draft" and not kinds & ARTIFACT_KINDS:
        raise ValidationError("payment_draft evidence must point at the created draft (draft/message ID, path, or URL)")
    return ev
