# Contributing

Thanks for helping. Contributions of any size are welcome: bug reports, clearer docs, new tests, or fixes.

## Set up

You need Python 3.10 or newer. The project uses only the Python standard library, so there is nothing else to install.

```bash
git clone https://github.com/tradersnow222/agent-source-of-truth.git
cd agent-source-of-truth
python3 --version
```

Try it on the made-up sample team:

```bash
bin/fact list --state-dir examples/synthetic_state
```

## Run the tests

```bash
python3 -m unittest discover -s tests -v
```

Run the full suite once, on the final commit you plan to hand off. The same suite runs in CI on every pull request.

## Open a pull request

1. Create a new branch from `main`: `git checkout -b your-branch-name`.
2. Make your change and add or update tests for it.
3. Run the tests, then commit and push your branch.
4. Open a pull request against `main` that says what changed, why, and how you checked it.

Never commit or push to `main`, never force-push, and never merge your own pull request. A maintainer reviews and merges.

## Style

- Keep it standard library only. Do not add dependencies.
- Prefer the simplest change that works, and keep pull requests focused.
- Add a test for any change in behavior.
- Use only synthetic example data: made-up names and companies, with no personal, financial, or employer data and no credentials.
- Write plain English in docs and messages. Avoid em dashes and en dashes.
- Do not add bylines or author credits to docs or pages.
- Keep commits free of co-author trailers.

The Python package keeps its original name, `agent_team_state`, for compatibility. Please do not rename it in a contribution.

See [AGENTS.md](AGENTS.md) for the rules agents follow when they read and write state with `fact`.
