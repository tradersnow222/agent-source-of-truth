"""fact: get | set | list | render | verify | init."""
import argparse
import json
import os
import sys
from datetime import date

from .render import render, table
from .schema import EVENT_TYPES, ValidationError, parse_date
from .store import DEFAULT_STATE_DIR, CapacityError, OwnershipError, Store
from .verify import verify


def _as_of(value):
    return parse_date(value, "--as-of") if value else date.today()


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--state-dir", default=os.environ.get("AGENT_TEAM_STATE_DIR", DEFAULT_STATE_DIR),
                        help="state directory (env AGENT_TEAM_STATE_DIR, default %(default)s)")
    parser = argparse.ArgumentParser(prog="fact", description="Single-writer team state with fail-closed reports.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", parents=[common], help="create an empty events.jsonl and facts.md")
    p = sub.add_parser("get", parents=[common], help="print the current event for a key")
    p.add_argument("key")
    p.add_argument("--json", action="store_true")
    sub.add_parser("list", parents=[common], help="print the current facts table")

    p = sub.add_parser("set", parents=[common], help="append an event for a key")
    p.add_argument("key")
    p.add_argument("--type", default="fact_set", choices=EVENT_TYPES)
    p.add_argument("--actor", default=os.environ.get("AGENT_TEAM_ACTOR"), help="writer (env AGENT_TEAM_ACTOR)")
    p.add_argument("--status", required=True)
    p.add_argument("--event-date", required=True, help="date it actually happened, YYYY-MM-DD")
    p.add_argument("--evidence", required=True, help="quoted words, message ID, path, URL, or commit SHA")
    for field in ("value", "summary", "target", "due-date", "commit-sha"):
        p.add_argument(f"--{field}")

    for name, text in (("render", "print the canonical block"), ("verify", "check a draft report")):
        p = sub.add_parser(name, parents=[common], help=text)
        p.add_argument("--as-of", help="YYYY-MM-DD (default today)")
        if name == "verify":
            p.add_argument("--report", default="-", help="draft report path, or - for stdin")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    store = Store(args.state_dir)
    try:
        if args.cmd == "init":
            store.init()
            print(f"initialized {store.dir}")
        elif args.cmd == "get":
            ev = store.current().get(args.key)
            if ev is None:
                print(f"fact: no such key: {args.key}", file=sys.stderr)
                return 1
            if args.json:
                print(json.dumps(ev, indent=2, sort_keys=True))
            else:
                for field in ("key", "type", "status", "event_date", "due_date", "commit_sha", "value",
                              "summary", "target", "actor", "evidence"):
                    if ev.get(field):
                        print(f"{field}: {ev[field]}")
        elif args.cmd == "list":
            print(table(store.current()))
        elif args.cmd == "set":
            ev = store.append(key=args.key, type=args.type, actor=args.actor or "", status=args.status,
                              event_date=args.event_date, evidence=args.evidence, value=args.value,
                              summary=args.summary, target=args.target, due_date=args.due_date,
                              commit_sha=args.commit_sha)
            print(f"recorded {ev['id']} {ev['key']} {ev['status']} {ev['event_date']}")
        elif args.cmd == "render":
            sys.stdout.write(render(store.current(), _as_of(args.as_of)))
        elif args.cmd == "verify":
            as_of = _as_of(args.as_of)
            if args.report == "-":
                report = sys.stdin.read()
            else:
                with open(args.report, encoding="utf-8") as fh:
                    report = fh.read()
            errors = verify(report, store.events(), as_of)
            for err in errors:
                print(f"FAIL {err}")
            if errors:
                print(f"fact verify: {len(errors)} mismatch(es); report blocked", file=sys.stderr)
                return 1
            print(f"PASS report matches canonical state as_of={as_of}")
    except (ValidationError, OwnershipError, CapacityError, OSError) as err:
        print(f"fact: error: {err}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
