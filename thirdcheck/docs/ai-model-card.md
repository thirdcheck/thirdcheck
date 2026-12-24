# Model card: ThirdCheck evidence model

A small language model that suggests how to read one message. It runs on your own computer. **An auditor accepts or rejects every suggestion.**

| | |
| --- | --- |
| Version | v0.5, Q8_0 |
| Base model | [Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507), Apache 2.0 |
| Model file | `workpaper-slm-v0.5-nf4merge-q8_0.gguf`, 4.3 GB |
| Source | `sv314/workpaper-slm-v0.5-nf4merge-GGUF` at revision `be89ee0f9e74ad9c9897d93d9ee1015f7b75be8f` |
| SHA-256 | `c4008f3f8491800d32aba507bcbc0ad02d5e184a8907295aeb0360e3eb78e096` |
| License | Apache 2.0 |
| Training data | 482 made-up examples, [published on Hugging Face](https://huggingface.co/datasets/sv314/workpaper-evidence-sf-tcpa-v05) |

## What it does

- **TCPA-07:** suggests whether an inbound message asks the bank to stop contact, and how much contact the person wants stopped.
- **TCPA-03:** suggests the purpose of an outbound message, such as marketing or account servicing.

Each suggestion includes the words it relies on, copied exactly from the message, and says whether it needs review. An answer that quotes words not in the message is rejected and sent to review.

## What it does not do

It does not decide whether an opt-out is legally effective, whether an exemption applies, or whether there is a finding. Fixed rules and the auditor do that.

## Test results

All test messages were written for testing or generated. None came from real customers.

| Measure | Final test, 100 messages | Validation, 242 messages |
| --- | --- | --- |
| Opt-out requests caught | 50 of 50 | 69 of 73 |
| Opt-out flags that were right | 50 of 50 | 69 of 77 |
| Promotions caught | 12 of 12 | 43 of 46 |
| Message purpose correct | 32 of 33 | 102 of 112 |
| Critical misses | 0 | 1 |

## Known weak spots

- **It can miss indirect or hostile opt-outs.** The critical miss was a threat about continued messages that it read as not asking to stop.
- **The final test is small,** so true accuracy could be noticeably lower. For opt-outs caught, the 95% range is 93% to 100%.
- **The final test is not fully independent.** Some training examples were written to target the kinds of messages that earlier versions missed on it, nine very short test messages, such as "STOP" and "cancel", also appear in the training data, and one test phrase appears in the model's instructions.
- **Real messages may be harder.** It has not been measured on real bank messages.
- It was tested mainly on English text messages.

**Always check a sample of the messages it does not flag.**

## Speed

On one Mac laptop it read about 1,000 different messages an hour. ThirdCheck analyzes identical messages once and reuses the answer.
