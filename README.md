# ThirdCheck

**Augmenting the third line, from regulation to workpaper.**

ThirdCheck is an open-source tool that guides internal auditors from a regulatory requirement, through testing and evidence, to a draft workpaper. It currently covers the US **Telephone Consumer Protection Act (TCPA)** for banks. More regulations are planned.

> **Early version: use fictional data only.** ThirdCheck has no login and stores saved work unencrypted on your computer. Do not use it with customer data.

![Results of a contact-hours test, grouped by outcome, using fictional data](website/images/results.png)

## Try it

You need **Python 3.11 or later**. Check with `python3 --version` first, or `py --version` on Windows. With an older version, the install fails with "No matching distribution found".

**Choose one install, based on where your data is:**

| Where is your data? | Extra package | Install command |
| --- | --- | --- |
| **1. CSV or Excel files** | None | `python -m pip install --pre "thirdcheck[app]"` |
| **2. Snowflake** | Snowflake connector | `python -m pip install --pre "thirdcheck[app,snowflake]"` |
| **3. Databricks** | Databricks connector | `python -m pip install --pre "thirdcheck[app,databricks]"` |

Not sure? Choose option 1. You can add a connection later, and you can upload files with any option. Then start it:

```sh
thirdcheck app
```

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
