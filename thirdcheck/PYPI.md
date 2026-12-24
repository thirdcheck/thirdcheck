# ThirdCheck

**Augmenting the third line, from regulation to workpaper.**

ThirdCheck is an open-source tool that guides internal auditors from a regulatory requirement, through testing and evidence, to a draft workpaper. It currently covers the US **Telephone Consumer Protection Act (TCPA)** for banks. More regulations are planned.

> **Early version: use fictional data only.** ThirdCheck has no login and stores saved work unencrypted on your computer. Do not use it with customer data.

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

Your browser opens the workspace. Follow [your first audit](https://individual-328190db.mintlify.site/first-audit), or start an engagement, choose a test such as TCPA-13, and download the fictional practice file offered in Fieldwork.

## What it does

- Proposes 29 TCPA audit tests, each with its objective, citations, steps, required data and limits
- Runs rule-based checks for 25 of them on CSV or Excel files you upload. Many still need your judgment
- Lets you review each result, record your decision and download draft workpapers

Fixed rules decide the checks, and the same data gives the same results. **You decide what applies and what to conclude.**

## Optional AI suggestions

For two tests, a model on your own computer can suggest how to read each message. You accept or correct every suggestion. It needs about 16 GB of memory and 5 GB of disk space.

```sh
python -m pip install --pre "thirdcheck[app,ai]"
thirdcheck setup
```

To use Snowflake or Databricks as well, add it to the list, such as `"thirdcheck[app,snowflake,ai]"`.

`thirdcheck setup` picks the right version of [llama.cpp](https://github.com/ggml-org/llama.cpp) for your computer, downloads the model and tries it. It has not been tested on Windows yet.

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
