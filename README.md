# lucy

Canonical facts for multi-agent teams: an append-only event log, a single-writer `fact` CLI, a deterministic renderer, and a fail-closed report verifier. Facts live in the log, reports paste a block rendered from that log, and the verifier blocks any report that disagrees with it.

Named after Lucy Whitmore from *50 First Dates*, who wakes up every morning with no memory and watches a tape to catch up on what is true. That is what this repo makes agents do: they read canonical facts every run, and they fail closed when a report does not match.

## Why this exists & expected results

When several AI agents share one owner, the costly mistakes are rarely bad reasoning. They are bad bookkeeping:

1. A message is reported as **sent** when it was only drafted, with a day count that went stale a week ago.
2. A report says **~Dec 8-9** when the exact date is on record.
3. A payment's **contractual due date** is reported as the day the draft was made.
4. A cold application that went out is **missing** from the weekly summary.
5. A status update cites the **wrong commit SHA**.

Each one comes from a model typing a fact it should have copied. lucy removes the typing, so:

- **Statuses come from the log.** `outreach_sent` can only be recorded as `sent`, and plans like "will send" are refused at write time.
- **Dates stay exact.** Day counts are computed from the recorded `event_date`, and approximate dates are blocked.
- **Due dates stay separate.** A `payment_draft` keeps its draft date and its `due_date` in different fields.
- **Nothing goes missing.** A report must paste every current entry, or the verifier fails it.
- **SHAs are checked.** A commit SHA in prose must be a prefix of the one on record.

## How agents and this repo work together

- **Agents** read facts with `fact get` before citing a date, count, or status, and record outcomes with `fact set` only after they happen, with concrete evidence.
- **lucy** holds the append-only `events.jsonl`, validates every write, enforces one writer per key, and regenerates the read-only `facts.md`.
- **Reports** paste `fact render --as-of <today>` verbatim. `fact verify` passes only when the block and the prose match the log. Exit 1 means do not send.

```mermaid
flowchart LR
  A["Agents: fact set with evidence"] --> B["lucy: validate, check ownership, append to events.jsonl"]
  B --> C["facts.md (generated, read-only)"]
  B --> D["fact render: canonical block"]
  D --> E["Draft report with the block pasted verbatim"]
  E --> F{"fact verify"}
  F -->|"exit 0 PASS"| G["Send"]
  F -->|"exit 1 FAIL"| H["Fix every FAIL line, do not send"]
```

## The report loop in four steps

| Step | Question | Who decides | Main commands |
|---|---|---|---|
| 1. Read | What is true for this key right now? | The log | `fact get <key>`, `fact list` |
| 2. Record | Did it actually happen, and what proves it? | The schema and the key's owner | `fact set <key> --actor <you> ... --evidence <proof>` |
| 3. Render | What should the report show? | The renderer, from the log | `fact render --as-of <date>` |
| 4. Verify | Does the draft match the log? | The verifier; it fails closed | `fact verify --as-of <date> --report draft.md` |

## How it works

Agents read and write. The log is the source of truth. The verifier decides what ships.

1. **Read.** Before citing any date, count, or status, the agent runs `fact get`. (agent)
2. **Validate.** A write needs concrete evidence and an exact date. Plans, vague evidence, and unknown fields are rejected. (script)
3. **Own.** The first agent to write a key owns it. Another agent's write to that key fails loudly. (script)
4. **Append.** The event is appended to `events.jsonl` under a file lock, and `facts.md` is rewritten read-only, capped at 39 current rows. (script)
5. **Render.** `fact render` prints a Markdown table with exact dates and integer day counts, inside canonical markers. (script)
6. **Verify.** `fact verify` checks the pasted block and the prose. Anything uncertain fails; fail-closed is the point. (script)

## Quickstart

Python 3.10 or newer, standard library only, no pip installs needed.

```bash
git clone https://github.com/tradersnow222/lucy.git
cd lucy
ln -s "$PWD/bin/fact" ~/.local/bin/fact          # or: pip install .
export AGENT_TEAM_STATE_DIR="$PWD/examples/synthetic_state"   # default: /workspace/team/state

fact get outreach.northwind-intro               # 1. read what is true
fact list                                       # current facts table
fact render --as-of 2026-12-11 > draft.md        # 3. render the canonical block
fact verify --as-of 2026-12-11 --report draft.md # 4. verify the draft; exit 1 means do not send

python3 -m unittest discover -s tests -v        # prove all of it
```

To start an empty state instead, point `AGENT_TEAM_STATE_DIR` at a new folder and run `fact init`, then record outcomes:

```bash
fact set outreach.northwind-intro --type outreach_sent --actor outreach-agent --status sent \
  --event-date 2026-12-11 --target "Northwind Traders" --evidence msg-5001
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

## Before and after

Real output from the synthetic state in [examples/synthetic_state](examples/synthetic_state).

**Before.** A draft report that makes all five mistakes, with the canonical block pasted but the `application.contoso-cold` row dropped:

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

## Design choices

- **Zero dependencies.** Stdlib only, so it runs on any box with Python 3.10+ and nothing to install or audit.
- **Append-only.** History is never rewritten; the current value is the latest event per key.
- **Single writer per key.** Ownership conflicts fail loudly instead of racing.
- **Small surface.** `facts.md` stays under 40 rows so it fits in an agent's context.
- **Fail closed.** The verifier would rather block a correct report than pass a wrong one.

## Reference

<details><summary>Architecture and modules</summary>

```text
 agents ──fact set──▶ schema.validate ──▶ store.append ──▶ events.jsonl  (append-only, flock)
                       evidence, plans,     ownership,          │
                       exact dates          <40-row cap         ├──▶ facts.md  (generated; fact init and fact set chmod it 0444)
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
| `agent_team_state/cli.py` | `fact init \| get \| set \| list \| render \| verify`. |

The Python package keeps its original name, `agent_team_state`, so existing installs and the `fact` command keep working after the repo rename.

</details>

<details><summary>Event types and fields</summary>

**Event types:** `outreach_sent` (status `sent`), `application_submitted` (`submitted`), `decision_set` (`decided`), `payment_draft` (`drafted`, with `event_date` as the actual draft date and an optional, separate `due_date`), and `fact_set` (any non-plan status).

**Every event has** `id`, `ts` (ISO-8601 UTC), `event_date` (YYYY-MM-DD), `type`, `key`, `actor`, `status`, `evidence`, plus at least one of `value`, `summary`, `target`, `commit_sha`, `due_date`.

**Evidence** must be concrete: quoted user words, a message ID, a file path, a URL, or a commit SHA. A `payment_draft` needs a draft or message ID, a path, or a URL.

</details>

<details><summary>Verifier rules for prose</summary>

Mention entries by key. On a line that names a key, every date must be that key's `event_date` (or its `due_date` right after the word "due"), every day count must match, every status word must match (`not sent` is fine), and every SHA must be a prefix of the recorded one. The `as_of` date is always allowed. A missing block, more than one block, a block with a different `as_of`, or an edited or unknown row fails.

</details>

<details><summary>Commands and settings</summary>

| Command | What it does |
|---|---|
| `fact init` | Create an empty `events.jsonl` and `facts.md`. |
| `fact get <key> [--json]` | Print the current event for a key. Exit 1 if the key does not exist. |
| `fact set <key> ...` | Append an event for a key. Exit 2 on a rejected write. |
| `fact list` | Print the current facts table. |
| `fact render [--as-of YYYY-MM-DD]` | Print the canonical block a report must paste verbatim. |
| `fact verify [--as-of YYYY-MM-DD] [--report PATH]` | Check a draft report (a file, or stdin). Exit 0 on PASS, exit 1 on FAIL. |

| Setting | Meaning |
|---|---|
| `--state-dir` | State directory for any command. |
| `AGENT_TEAM_STATE_DIR` | State directory when `--state-dir` is not given. Default `/workspace/team/state`. |
| `AGENT_TEAM_ACTOR` | Default `--actor` for `fact set`. |

The environment variable names keep their original prefix so existing setups keep working.

</details>

<details><summary>Tests</summary>

```bash
python3 -m unittest discover -s tests -v
```

The suite proves `fact verify` fails on anonymized versions of all five failure patterns above and passes on exact rendered reports. It also covers evidence rules, plan rejection, `flock`, ownership, the read-only `facts.md` cap, and the CLI end to end. All example data is synthetic.

</details>

## License

MIT

Built by Matt Snow on Grok Bot.
