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

## Set up

Use Python 3.11 or later. With an older version, the install fails with a message about `setup.py`.

```bash
cd thirdcheck
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[app,ai,snowflake,databricks]' ruff
.venv/bin/thirdcheck app
```

## Before you open a pull request

```bash
.venv/bin/python -m ruff check .
.venv/bin/python -m unittest discover -s tests
.venv/bin/python docs/build_site_reference.py
```

The last command updates the website pages that come from the test catalog.

For new audit tests and rules, read [the rule guidelines](thirdcheck/CONTRIBUTING.md).

Never commit customer data, real workpapers, passwords or tokens. Use fictional data in tests and examples. Contributions are licensed under [Apache 2.0](LICENSE).
