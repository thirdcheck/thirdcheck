# ThirdCheck

**Augmenting the third line, from regulation to workpaper.**

ThirdCheck is an open-source tool that guides internal auditors from a regulatory requirement, through testing and evidence, to a draft workpaper. It currently covers the US **Telephone Consumer Protection Act (TCPA)** for banks. More regulations are planned.

> **Early version: use fictional data only.** ThirdCheck has no login and stores saved work unencrypted on your computer. Do not use it with customer data.

![Results of a contact-hours test, grouped by outcome, using fictional data](website/images/results.png)

## Try it

**On a Mac or Linux,** run these one at a time in Terminal:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh
source $HOME/.local/bin/env
uv tool install --python 3.12 thirdcheck
thirdcheck setup
thirdcheck app
```

The first line installs [uv](https://docs.astral.sh/uv/), a free tool that gets the right Python for ThirdCheck. Many Macs come with a version that is too old. For Windows, see the [install guide](https://individual-328190db.mintlify.site/install).

**Already have Python 3.11 or later?** Use `python -m pip install thirdcheck` in place of the first three lines.

`thirdcheck setup` asks two questions and installs only what you choose:

| Question | Choices |
| --- | --- |
| **Where is your data?** | 1. CSV or Excel (nothing extra)<br>2. Snowflake<br>3. Databricks<br>4. Snowflake and Databricks |
| **Set up AI suggestions?** | Yes (a 4.3 GB download that runs on your computer) or no |

Not sure? Press Enter for the defaults: CSV or Excel, with AI. You can run setup again at any time.

Your browser opens the workspace. Follow [your first audit](https://individual-328190db.mintlify.site/first-audit) with the fictional practice files, or read the [full documentation](https://individual-328190db.mintlify.site).

## How it works

1. **Plan.** Describe what the bank does and get a recommended set of tests.
2. **Test.** Upload CSV or Excel files. Fixed rules check each record you supply.
3. **Review.** See why each item was flagged and record your decision.
4. **Report.** Download draft workpapers that show the work done and what is still open.

Of the 29 proposed tests, 25 have automated checks and many still need judgment. The same data gives the same results. An [optional AI model](https://individual-328190db.mintlify.site/ai-suggestions) on your own computer can suggest how to read messages for two of the tests. **The auditor decides what applies and what to conclude.**

## Limits

The tests are proposals, not a complete list of TCPA requirements, and have not had a formal legal review. A check that finds no exception does not show compliance. ThirdCheck does not give legal advice, certify compliance or have any regulator's endorsement. [Read all the limits](https://individual-328190db.mintlify.site/limits).

## In this repository

| Folder | Contents |
| --- | --- |
| [`thirdcheck/`](thirdcheck/) | The package: rules engine, app, practice files and tests |
| [`website/`](website/) | The documentation site |

To work on the code, see [CONTRIBUTING.md](CONTRIBUTING.md). To report a security problem, see [SECURITY.md](SECURITY.md).

## Contributors

- [Santosh Vasudevan](https://www.linkedin.com/in/santosh-srivatsa/)
- [Arunprakash Nagarajan](https://www.linkedin.com/in/arunprakashfbg/)
- [Velu Natarajan](https://www.linkedin.com/in/velunatarajan/)

Built with help from Claude Code.

Licensed under [Apache 2.0](LICENSE).
