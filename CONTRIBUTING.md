# Contributing

## Branches

| Branch | Purpose |
| --- | --- |
| `main` | Released code. Changes arrive only from `dev`. |
| `dev` | The next release. All work is combined and tested here. |
| `feature/<short-name>` | One focused change, such as `feature/databricks`. Delete it after merging. |

## Make a change

1. Start from the latest `dev`:

   ```bash
   git switch dev
   git pull
   git switch -c feature/short-name
   ```

2. Commit your change with tests, then push your branch.
3. Open a pull request into `dev`. The `ci-ok` check must pass and another contributor must approve.
4. Merge with a merge commit, so everyone keeps credit for their work.

To release, open a pull request from `dev` into `main` and merge it the same way.

## Before you open a pull request

```bash
# App and engine, after the install steps in the README
cd thirdcheck
uvx ruff@0.16.9 check .
.venv/bin/python -m unittest discover -s tests

# Evidence model, if you changed it
cd ../audit-llm
uv run ruff check . && uv run ruff format --check .
uv run pytest
```

Never commit real customer data, workpapers, passwords, tokens or `.streamlit/secrets.toml`. Contributions are licensed under [Apache 2.0](LICENSE).
