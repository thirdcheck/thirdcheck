# ThirdCheck

**Augmenting the third line, from regulation to workpaper.**

ThirdCheck is an open-source tool that guides internal auditors from a regulatory requirement, through testing and evidence, to a draft workpaper. It currently covers the US **Telephone Consumer Protection Act (TCPA)** for banks. More regulations are planned.

> **Early version: use fictional data only.** ThirdCheck has no login and stores saved work unencrypted on your computer. Do not use it with customer data.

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

Your browser opens the workspace. Follow [your first audit](https://individual-328190db.mintlify.site/first-audit), or start an engagement, choose a test such as TCPA-13, and download the fictional practice file offered in Fieldwork.

## What it does

- Proposes 29 TCPA audit tests, each with its objective, citations, steps, required data and limits
- Runs rule-based checks for 25 of them on CSV or Excel files you upload. Many still need your judgment
- Lets you review each result, record your decision and download draft workpapers

Fixed rules decide the checks, and the same data gives the same results. **You decide what applies and what to conclude.**

## AI suggestions

For two tests, a model on your own computer can suggest how to read each message. You accept or correct every suggestion. It needs about 16 GB of memory and 5 GB of disk space, and `thirdcheck setup` skips it on smaller computers. The rest of ThirdCheck works without it.

The model can miss opt-out requests, so always check a sample of what it does not flag. [Read about its accuracy and limits](https://individual-328190db.mintlify.site/ai-suggestions).

## Command line

```sh
thirdcheck catalog --implemented
thirdcheck show TCPA-13
thirdcheck sample --output sample.json
thirdcheck run --input sample.json --output audit-output
```

## Limits

- The tests are proposals, not a complete list of TCPA requirements. They have not had a formal legal review.
- A check that finds no exception does not show compliance with the law.
- ThirdCheck does not give legal advice, certify compliance or have any regulator's endorsement.
- State rules and other federal rules need their own assessment.

## Where your work is saved

`thirdcheck app` prints the folder when it starts. To choose another, set `THIRDCHECK_DATA_DIR`. Removing the package does not delete saved work.

## Source and help

Read the [documentation](https://individual-328190db.mintlify.site). The code is on [GitHub](https://github.com/thirdcheck/thirdcheck). Report problems or suggest improvements in [Issues](https://github.com/thirdcheck/thirdcheck/issues). Never include customer data.

## Contributors

- [Santosh Vasudevan](https://www.linkedin.com/in/santosh-srivatsa/)
- [Arunprakash Nagarajan](https://www.linkedin.com/in/arunprakashfbg/)
- [Velu Natarajan](https://www.linkedin.com/in/velunatarajan/)

Licensed under Apache 2.0.
