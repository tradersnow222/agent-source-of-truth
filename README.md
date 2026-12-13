# Agent Source of Truth

One shared source of truth for AI agent teams, plus a check that blocks reports with wrong facts.

## In 30 seconds

**What it is.** A shared notebook for a team of AI agents, plus a proofreader. Every agent writes down what actually happened, and every agent reads the same current facts back before it speaks.

**The problem.** Agents on a team drift apart. One remembers an invoice as due on the 10th, another says it was sent when it was only drafted, and a third repeats a number that went stale last week. Each agent sounds sure, and nobody notices until a customer does.

**The result.**

- Every agent reads the same current facts, not its own memory.
- Reports with wrong dates, counts, statuses or version IDs are blocked before anyone sees them.
- When a report is blocked, it says exactly which line is wrong and what the record says instead.

Nothing to install beyond Python, and no services to run.

## Quick start

Python 3.10 or newer, standard library only. The sample team in [examples/synthetic_state](examples/synthetic_state) is made-up data.

```bash
git clone https://github.com/tradersnow222/agent-source-of-truth.git
cd agent-source-of-truth
ln -s "$PWD/bin/fact" ~/.local/bin/fact     # or: pip install .

fact list --state-dir examples/synthetic_state                      # what is true right now
fact get invoice.office-supplies --state-dir examples/synthetic_state
fact render --as-of 2026-12-11 --state-dir examples/synthetic_state > report.md
fact verify --as-of 2026-12-11 --state-dir examples/synthetic_state --report report.md
# PASS report matches canonical state as_of=2026-12-11   (exit 0 means safe to send)
```

Start your own team's record:

```bash
fact init --state-dir ./team-state
fact set invoice.office-supplies --type payment_draft --actor billing-agent --status drafted \
  --event-date 2026-12-10 --due-date 2026-12-15 --value "invoice 1042 to Sample Supply Co" \
  --evidence draft-7f3a91 --state-dir ./team-state
```

Run the tests:

```bash
python3 -m unittest discover -s tests -v
```

## How it works

Agents write facts. The log is the source of truth. The checker decides what ships.

1. **Read.** Before citing any date, count or status, an agent runs `fact get <key>`.
2. **Record.** After something happens, the agent runs `fact set` with proof: a message ID, a file path, a URL, a commit ID, or quoted words. Plans like "will send" are refused.
3. **Own.** The first agent to write a key owns it. Another agent cannot overwrite it.
4. **Render.** `fact render` prints a table of the current facts, with exact dates and day counts worked out by the tool, not typed by a model.
5. **Verify.** The agent pastes that table into its draft report. `fact verify` compares the whole draft with the record. Exit 0 means send. Exit 1 means fix every FAIL line first.

```mermaid
flowchart LR
  A["Agents: fact set with evidence"] --> B["Source of truth: validate, check ownership, append to events.jsonl"]
  B --> C["facts.md (generated, read-only)"]
  B --> D["fact render: canonical block"]
  D --> E["Draft report with the block pasted verbatim"]
  E --> F{"fact verify"}
  F -->|"exit 0 PASS"| G["Send"]
  F -->|"exit 1 FAIL"| H["Fix every FAIL line, do not send"]
```

| Step | Question | Who decides | Command |
|---|---|---|---|
| 1. Read | What is true for this item right now? | The record | `fact get <key>`, `fact list` |
| 2. Record | Did it happen, and what proves it? | The schema and the item's owner | `fact set <key> ...` |
| 3. Render | What should the report show? | The renderer, from the record | `fact render --as-of <date>` |
| 4. Verify | Does the draft match the record? | The checker, which fails closed | `fact verify --as-of <date> --report draft.md` |

## Deep dives

<details><summary>Before and after: a report the checker blocks, then one it passes</summary>

Real output from the sample team in [examples/synthetic_state](examples/synthetic_state).

**Before.** A draft report with five mistakes. The pasted table also dropped the `form.vendor-signup` row.

```text
Status, as of 2026-12-11.
- message.customer-update sent 8d ago.
- form.permit-renewal submitted ~Dec 8-9.
- invoice.office-supplies drafted 2026-12-15.
- release.v1 merged at 9e1d4b7.
(canonical block pasted, with the form.vendor-signup row dropped)
```

```console
$ fact verify --as-of 2026-12-11 --report draft.md
FAIL missing canonical entry 'form.vendor-signup' (application_submitted, 2026-12-09)
FAIL line 2: day count '8d' disagrees with canonical 3d for message.customer-update
FAIL line 2: status 'sent' disagrees with canonical drafted for message.customer-update
FAIL line 3: approximate date '~Dec 8-9'; use the exact recorded date
FAIL line 4: 2026-12-15 is the due_date of 'invoice.office-supplies', not its event_date (2026-12-10)
FAIL line 5: commit SHA 9e1d4b7 not recorded for release.v1 (recorded: 3f9c2ab7d1e04c55)
fact verify: 6 mismatch(es); report blocked
$ echo $?
1
```

**After.** The same report, written against the rendered table:

```text
Status, as of 2026-12-11.
- message.customer-update is drafted, not sent (2026-12-08, 3d).
- invoice.office-supplies drafted 2026-12-10, due 2026-12-15.
- release.v1 merged at 3f9c2ab.
<!-- BEGIN CANONICAL STATE (as_of=2026-12-11) -->
| key | type | status | event_date | days | due_date | commit_sha | value | actor |
|---|---|---|---|---|---|---|---|---|
| decision.weekly-sync | decision_set | decided | 2026-12-07 | 4d | - | - | move the weekly sync to Tuesdays | ops-agent |
| form.permit-renewal | application_submitted | submitted | 2026-12-08 | 3d | - | - | city permit renewal | forms-agent |
| form.vendor-signup | application_submitted | submitted | 2026-12-09 | 2d | - | - | vendor signup form | forms-agent |
| invoice.office-supplies | payment_draft | drafted | 2026-12-10 | 1d | 2026-12-15 | - | invoice 1042 to Sample Supply Co | billing-agent |
| message.customer-update | fact_set | drafted | 2026-12-08 | 3d | - | - | customer update email | comms-agent |
| release.v1 | fact_set | merged | 2026-12-11 | 0d | - | 3f9c2ab7d1e04c55 | v1 release | release-agent |
<!-- END CANONICAL STATE -->
```

```console
$ fact verify --as-of 2026-12-11 --report draft.md
PASS report matches canonical state as_of=2026-12-11
```

</details>

<details><summary>Bad writes are stopped before they reach the record</summary>

```console
$ fact set message.customer-update --actor release-agent --status sent --event-date 2026-12-11 --value x --evidence msg-1
fact: error: key 'message.customer-update' is owned by 'comms-agent'; 'release-agent' cannot write it
$ fact set message.team-notice --type outreach_sent --actor comms-agent --status sent --event-date 2026-12-11 --summary "will send after lunch" --evidence msg-2
fact: error: summary reads as a plan ('will send'); outreach_sent records outcomes only
$ fact set note.x --actor a --status done --event-date 2026-12-11 --value y --evidence "done, trust me"
fact: error: evidence must be concrete: quoted user words, a message ID, a file path, a URL, or a commit SHA
```

</details>

<details><summary>Give your agents the rules</summary>

Install `fact` on the machine the team shares, point every agent at the same state folder, then add these lines to each agent's instructions:

```text
Facts & dates: before citing any date, number, or status, run `fact get <key>` this turn.
Never answer from memory or narrative logs alone.
Log outcomes only after they happen: `fact set <key> --actor <your-name> ... --evidence <message ID, path, URL, commit ID, or quoted words>`.
Reports: paste `fact render --as-of <today>` verbatim, mention entries by key, and run
`fact verify --as-of <today> --report <draft>` before sending. Exit 1 means do not send.
```

Give each agent its own `--actor` name. The first agent to write a key owns it, so two agents cannot overwrite each other.

</details>

<details><summary>The mistakes it catches</summary>

1. A message is reported as **sent** when it was only drafted, with a day count that went stale a week ago.
2. A report says **~Dec 8-9** when the exact date is on record.
3. A payment's **due date** is reported as the day the draft was made.
4. An item that was done is **missing** from the weekly summary.
5. A status update cites the **wrong commit ID**.

Each one comes from a model typing a fact it should have copied. This tool removes the typing.

</details>

<details><summary>Event types, fields and verifier rules</summary>

**Event types:** `outreach_sent` (status `sent`), `application_submitted` (`submitted`), `decision_set` (`decided`), `payment_draft` (`drafted`, with `event_date` as the actual draft date and an optional, separate `due_date`), and `fact_set` (any non-plan status).

**Every event has** `id`, `ts` (ISO-8601 UTC), `event_date` (YYYY-MM-DD), `type`, `key`, `actor`, `status`, `evidence`, plus at least one of `value`, `summary`, `target`, `commit_sha`, `due_date`.

**Evidence** must be concrete: quoted user words, a message ID, a file path, a URL, or a commit ID. A `payment_draft` needs a draft or message ID, a path, or a URL.

**Verifier rules for prose:** mention entries by key. On a line that names a key, every date must be that key's `event_date` (or its `due_date` right after the word "due"), every day count must match, every status word must match (`not sent` is fine), and every commit ID must be a prefix of the recorded one. The `as_of` date is always allowed. A missing block, more than one block, a block with a different `as_of`, or an edited or unknown row fails. Anything uncertain fails; fail closed is the point.

</details>

<details><summary>Commands</summary>

| Command | What it does |
|---|---|
| `fact init` | Create an empty `events.jsonl` and `facts.md`. |
| `fact get <key> [--json]` | Print the current event for a key. Exit 1 if the key does not exist. |
| `fact set <key> ...` | Append an event for a key. Exit 2 on a rejected write. |
| `fact list` | Print the current facts table. |
| `fact render [--as-of YYYY-MM-DD]` | Print the canonical block a report must paste verbatim. |
| `fact verify [--as-of YYYY-MM-DD] [--report PATH]` | Check a draft report (a file, or stdin). Exit 0 on PASS, exit 1 on FAIL. |

Every command takes `--state-dir` to choose the state folder.

</details>

<details><summary>Under the hood: architecture, modules and compatibility names</summary>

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
| `agent_team_state/verify.py` | Fails closed on a missing or edited block, missing entries, approximate dates, and prose that disagrees on a date, day count, status, or commit ID. |
| `agent_team_state/cli.py` | `fact init \| get \| set \| list \| render \| verify`. |

**Compatibility names.** The Python package keeps its original name, `agent_team_state`, the command stays `fact`, and two environment variables keep their original names so existing setups keep working:

| Setting | Meaning |
|---|---|
| `AGENT_TEAM_STATE_DIR` | State directory when `--state-dir` is not given. Default `/workspace/team/state`. |
| `AGENT_TEAM_ACTOR` | Default `--actor` for `fact set`. |

</details>

<details><summary>Design choices and tests</summary>

- **Zero dependencies.** Standard library only, so it runs anywhere with Python 3.10+ and nothing to install or audit.
- **Append-only.** History is never rewritten; the current value is the latest event per key.
- **Single writer per key.** Ownership conflicts fail loudly instead of racing.
- **Small surface.** `facts.md` stays under 40 rows so it fits in an agent's context.
- **Fail closed.** The verifier would rather block a correct report than pass a wrong one.

The test suite proves `fact verify` fails on anonymized versions of all five mistakes above and passes on exact rendered reports. It also covers evidence rules, plan rejection, `flock`, ownership, the read-only `facts.md` cap, and the CLI end to end. All example data is synthetic.

</details>

## License

MIT

Built by Matt Snow.
