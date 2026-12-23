# Contributing

## Branching strategy

`main` is protected. It always passes CI and is only changed through reviewed pull requests; nobody pushes to it directly.

| Branch | Owner | Purpose |
| --- | --- | --- |
| `main` | shared | Released, reviewed code. Protected. |
| `santosh-dev` | Santosh | Santosh's working branch. |
| `arun-dev` | Arun | Arun's working branch. |
| `feature/<short-name>` | either | Optional short-lived branch off your dev branch for a larger change. |

### Workflow

1. Start from an up-to-date dev branch:

   ```bash
   git checkout santosh-dev
   git fetch origin
   git merge origin/main
   ```

2. Commit and push to your dev branch (or a `feature/*` branch off it).
3. Open a pull request into `main`. Keep it focused on one phase step or fix.
4. CI must pass, and the other developer approves.
5. Merge with **squash and merge**, using a descriptive PR title as the commit message.
6. After a merge, bring `main` back into both dev branches (`git merge origin/main`) before continuing.

### Rules on `main`

- Pull request required before merging, with at least one approval.
- Stale approvals are dismissed when new commits are pushed.
- The CI checks must pass and the branch must be up to date with `main`.
- Conversations must be resolved before merging.
- No force pushes or branch deletion.

### Before opening a pull request

```bash
# TCPA app and engine, after the install steps in the README
cd thirdcheck
uvx ruff@0.16.9 check .
.venv/bin/python -m unittest discover -s tests

# Evidence model, if you changed it
cd ../audit-llm
uv run ruff check . && uv run ruff format --check .
uv run pytest
```

Never commit real customer data, workpapers, API tokens, or `.streamlit/secrets.toml`.
