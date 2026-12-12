# AGENTS.md

Guide for agents that read or write team state with `fact`, and for agents contributing to this repo.

## Using fact

1. Before citing any date, count, or status, run `fact get KEY`. Never answer from memory.
2. Record outcomes only after they happen, with concrete evidence:
   `fact set KEY --type outreach_sent --actor YOU --status sent --event-date YYYY-MM-DD --target ... --evidence msg-123`
   Plans ("will send", "pending", "TBD") are rejected. Keep them out of the log.
3. You may only write keys you created. Another agent's key is read-only to you; ask its owner.
4. Never edit `facts.md` or `events.jsonl` by hand. `facts.md` is regenerated and read-only.
5. For any report: paste `fact render --as-of YYYY-MM-DD` verbatim, write prose that mentions entries by key,
   then run `fact verify --as-of YYYY-MM-DD --report draft.md`. Send only on exit 0. On exit 1, fix every FAIL line.

## Contributing

- Follow `.cursor/rules/git-workflow.mdc`: branch plus PR, never push to `main`, never force-push, no co-author trailers.
- Stdlib only. Tests: `python3 -m unittest discover -s tests -v`, run once on the final commit.
- Synthetic data only in examples and tests.
