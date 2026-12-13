"""Append-only events.jsonl with flock locking and single-writer-per-key ownership."""
import contextlib
import fcntl
import json
import os
import tempfile
from datetime import datetime, timezone

from .render import current, render_facts_md
from .schema import ValidationError, validate

MAX_ROWS = 39  # facts.md stays under 40 current rows
DEFAULT_STATE_DIR = "/workspace/team/state"


class OwnershipError(ValueError):
    """A second actor tried to write a key it does not own."""


class CapacityError(ValueError):
    """Adding a key would push facts.md to 40 rows."""


class Store:
    def __init__(self, state_dir):
        self.dir = os.path.abspath(state_dir)
        self.events_path = os.path.join(self.dir, "events.jsonl")
        self.facts_path = os.path.join(self.dir, "facts.md")
        self.lock_path = os.path.join(self.dir, ".state.lock")

    @contextlib.contextmanager
    def lock(self, exclusive=True):
        os.makedirs(self.dir, exist_ok=True)
        with open(self.lock_path, "a") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
            try:
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)

    def _load(self):
        if not os.path.exists(self.events_path):
            return []
        events = []
        with open(self.events_path, encoding="utf-8") as fh:
            for n, line in enumerate(fh, 1):
                if not line.strip():
                    continue
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    raise ValidationError(f"events.jsonl line {n}: invalid JSON") from None
                try:
                    events.append(validate(ev))
                except ValidationError as err:
                    raise ValidationError(f"events.jsonl line {n}: {err}") from None
        return events

    def events(self):
        with self.lock(exclusive=False):
            return self._load()

    def current(self):
        return current(self.events())

    def init(self):
        with self.lock():
            open(self.events_path, "a").close()
            self._write_facts(self._load())

    def append(self, **fields):
        """Validate and append one event; regenerate facts.md. Returns the stored event."""
        with self.lock():
            events = self._load()
            cur = current(events)
            ev = {k: v for k, v in fields.items() if v not in (None, "")}
            ev["id"] = f"evt-{len(events) + 1:06d}"
            ev["ts"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            validate(ev)
            owner = next((e["actor"] for e in events if e["key"] == ev["key"]), None)
            if owner and owner != ev["actor"]:
                raise OwnershipError(f"key {ev['key']!r} is owned by {owner!r}; {ev['actor']!r} cannot write it")
            if ev["key"] not in cur and len(cur) >= MAX_ROWS:
                raise CapacityError(f"facts.md is capped below 40 rows ({MAX_ROWS} keys); retire a key first")
            with open(self.events_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(ev, sort_keys=True) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            events.append(ev)
            self._write_facts(events)
            return ev

    def _write_facts(self, events):
        """Atomically replace facts.md with a fresh read-only copy."""
        fd, tmp = tempfile.mkstemp(dir=self.dir, prefix=".facts.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(render_facts_md(current(events), MAX_ROWS))
            os.chmod(tmp, 0o444)
            os.replace(tmp, self.facts_path)
        except BaseException:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(tmp)
            raise
