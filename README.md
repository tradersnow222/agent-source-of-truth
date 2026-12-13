# agent-team-state

Append-only event log, single-writer fact CLI, deterministic renderer, and fail-closed report verifier for multi-agent teams.

Zero dependencies: Python 3.10+ standard library only.

## The problem

When several AI agents share one owner, the costly mistakes are rarely bad reasoning. They are bad bookkeeping:

1. A message is reported as **sent** when it was only drafted, with a day count that went stale a week ago.
2. A report says **~Dec 8-9** when the exact date is on record.
3. A payment's **contractual due date** is reported as the day the draft was made.
4. A cold application that went out is **missing** from the weekly summary.
5. A status update cites the **wrong commit SHA**.

Each one comes from a model typing a fact it should have copied. agent-team-state removes the typing: facts live in an append-only log, reports paste a block rendered from that log, and a verifier blocks any report that disagrees with it.

## Before and after

Real output from the synthetic state in [examples/synthetic_state](examples/synthetic_state).

**Before.** A draft report that makes all five mistakes:

```text
Status, as of 2026-12-11.
- outreach.northwind-intro sent 8d ago.
- application.city-grant submitted ~Dec 8-9.
- payment.print-shop-invoice drafted 2026-12-15.
- commit.v1-release merged at 9e1d4b7.
(canonical block pasted, with the contoso-cold row dropped)
```

```console
$ fact verify --as-of 2026-12-11 --report draft.md
FAIL missing canonical entry 'application.contoso-cold' (application_submitted, 2026-12-09)
FAIL line 2: day count '8d' disagrees with canonical 3d for outreach.northwind-intro
FAIL line 2: status 'sent' disagrees with canonical drafted for outreach.northwind-intro
FAIL line 3: approximate date '~Dec 8-9'; use the exact recorded date
FAIL line 4: 2026-12-15 is the due_date of 'payment.print-shop-invoice', not its event_date (2026-12-10)
FAIL line 5: commit SHA 9e1d4b7 not recorded for commit.v1-release (recorded: 3f9c2ab7d1e04c55)
fact verify: 6 mismatch(es); report blocked
$ echo $?
1
```

**After.** The same report, written against the rendered block:

```text
Status, as of 2026-12-11.
- outreach.northwind-intro is drafted, not sent (2026-12-08, 3d).
- payment.print-shop-invoice drafted 2026-12-10, due 2026-12-15.
- commit.v1-release merged at 3f9c2ab.
<!-- BEGIN CANONICAL STATE (as_of=2026-12-11) -->
| key | type | status | event_date | days | due_date | commit_sha | value | actor |
|---|---|---|---|---|---|---|---|---|
| application.city-grant | application_submitted | submitted | 2026-12-08 | 3d | - | - | City small-business grant | apps-agent |
| application.contoso-cold | application_submitted | submitted | 2026-12-09 | 2d | - | - | Contoso partner program (cold) | apps-agent |
| commit.v1-release | fact_set | merged | 2026-12-11 | 0d | - | 3f9c2ab7d1e04c55 | v1 release | code-agent |
| decision.weekly-sync | decision_set | decided | 2026-12-07 | 4d | - | - | move the weekly sync to Tuesdays | ops-agent |
| outreach.northwind-intro | fact_set | drafted | 2026-12-08 | 3d | - | - | Northwind Traders | outreach-agent |
| payment.print-shop-invoice | payment_draft | drafted | 2026-12-10 | 1d | 2026-12-15 | - | invoice 1042 to Sample Print Co | finance-agent |
<!-- END CANONICAL STATE -->
```

```console
$ fact verify --as-of 2026-12-11 --report draft.md
PASS report matches canonical state as_of=2026-12-11
```

Bad writes are stopped before they reach the log:

```console
$ fact set outreach.northwind-intro --actor code-agent --status sent --event-date 2026-12-11 --target x --evidence msg-1
fact: error: key 'outreach.northwind-intro' is owned by 'outreach-agent'; 'code-agent' cannot write it
$ fact set outreach.globex-hello --type outreach_sent --actor outreach-agent --status sent --event-date 2026-12-11 --summary "will send after lunch" --evidence msg-2
fact: error: summary reads as a plan ('will send'); outreach_sent records outcomes only
$ fact set note.x --actor a --status done --event-date 2026-12-11 --value y --evidence "done, trust me"
fact: error: evidence must be concrete: quoted user words, a message ID, a file path, a URL, or a commit SHA
```

## Architecture

```text
 agents ──fact set──▶ schema.validate ──▶ store.append ──▶ events.jsonl  (append-only, flock)
                       evidence, plans,     ownership,          │
                       exact dates          <40-row cap         ├──▶ facts.md  (generated, 0444)
                                                                 │
 agents ◀─fact render── render.render(as_of) ◀───────────────────┘
          (paste verbatim)
 draft ──fact verify──▶ verify.verify ──▶ exit 0 PASS | exit 1 FAIL + diagnostics
```

| Module | Job |
|---|---|
| `agent_team_state/schema.py` | Event types, required fields, concrete-evidence rules, plan-vs-outcome rejection, strict dates. |
| `agent_team_state/store.py` | Append-only `events.jsonl`, `fcntl.flock` on `.state.lock`, first writer owns a key, atomic read-only `facts.md` capped at 39 rows. |
| `agent_team_state/render.py` | Deterministic Markdown table with exact dates and integer day counts inside canonical markers. |
| `agent_team_state/verify.py` | Fails closed on a missing or edited block, missing entries, approximate dates, and prose that disagrees on a date, day count, status, or SHA. |
| `agent_team_state/cli.py` | `fact init | get | set | list | render | verify`. |

**Event types:** `outreach_sent` (status `sent`), `application_submitted` (`submitted`), `decision_set` (`decided`), `payment_draft` (`drafted`, with `event_date` as the actual draft date and an optional, separate `due_date`), and `fact_set` (any non-plan status).

**Every event has** `id`, `ts` (ISO-8601 UTC), `event_date` (YYYY-MM-DD), `type`, `key`, `actor`, `status`, `evidence`, plus at least one of `value`, `summary`, `target`, `commit_sha`, `due_date`.

**Verifier rules for prose:** mention entries by key. On a line that names a key, every date must be that key's `event_date` (or its `due_date` right after the word "due"), every day count must match, every status word must match (`not sent` is fine), and every SHA must be a prefix of the recorded one. The `as_of` date is always allowed. Anything uncertain fails; fail-closed is the point.

## Quickstart

```bash
git clone https://github.com/tradersnow222/agent-team-state.git
ln -s "$PWD/agent-team-state/bin/fact" ~/.local/bin/fact     # or: pip install ./agent-team-state
export AGENT_TEAM_STATE_DIR=/workspace/team/state            # the default
fact init
fact set outreach.northwind-intro --type outreach_sent --actor outreach-agent --status sent \
  --event-date 2026-12-11 --target "Northwind Traders" --evidence msg-5001
fact get outreach.northwind-intro
fact render --as-of 2026-12-11 > draft.md
fact verify --as-of 2026-12-11 --report draft.md
```

### Grok Bot quickstart

Install `fact` on the box the team shares, then add these lines to each agent's instructions:

```text
Facts & dates: before citing any date, number, or status, run `fact get <key>` this turn.
Never answer from memory or narrative logs alone.
Log outcomes only after they happen: `fact set <key> --actor <your-name> ... --evidence <message ID, path, URL, SHA, or quoted words>`.
Reports: paste `fact render --as-of <today>` verbatim, mention entries by key, and run
`fact verify --as-of <today> --report <draft>` before sending. Exit 1 means do not send.
```

Give each agent its own `--actor` name; the first agent to write a key owns it, so two bots cannot overwrite each other.

## Design choices

- **Zero dependencies.** Stdlib only, so it runs on any box with Python 3.10+ and nothing to install or audit.
- **Append-only.** History is never rewritten; the current value is the latest event per key.
- **Single writer per key.** Ownership conflicts fail loudly instead of racing.
- **Small surface.** `facts.md` stays under 40 rows so it fits in an agent's context.
- **Fail closed.** The verifier would rather block a correct report than pass a wrong one.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

The suite proves `fact verify` fails on anonymized versions of all five failure patterns above and passes on exact rendered reports. It also covers evidence rules, plan rejection, `flock`, ownership, the read-only `facts.md` cap, and the CLI end to end. All example data is synthetic.

## License

MIT
