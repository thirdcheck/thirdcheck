# Practice evidence

Current files are fictional practice data for Northbridge Consumer Bank, October 2026. They are not engagement evidence.

## TCPA-02 — population completeness

| File | Role |
|---|---|
| `tcpa-02-communications.csv` | Communication population extract (1,000 attempts) |
| `tcpa-02-control-totals.csv` | Independent daily control totals, scaled to the larger population |
| `build_tcpa_02_population.py` | Regenerates the two TCPA-02 files |

Suggested run settings:

- Extract window: 2026-10-01 through 2026-10-31
- Partition timezone: America/Chicago
- Expected sources: `GENESYS-OUTBOUND, TWILIO-MESSAGING, NICE-COLLECTIONS, FIVE9-CALLBACK`
- Control-total evidence reference: `wp://tcpa-02/control-totals`

Designed findings when those settings are used:

- Genesys retail dialer on 2026-10-09: expected 32, observed 20
- Twilio SMS on 2026-10-06: expected 28, observed 0
- Twilio SMS on 2026-10-20: 18 records with no control total
- Duplicate Genesys attempts `NCB-G-0371` and `NCB-G-0372` on 2026-10-16
- `NCB-TZ-OUT` falls on 2026-09-30 in Chicago
- `NCB-G-0471` has no evidence reference and is still counted
- `FIVE9-CALLBACK` is absent from both files

## TCPA-03 — purpose and technology classification

| File | Role |
|---|---|
| `tcpa-03-communications.csv` | 1,000 outbound communications with message text, recorded purpose, technology, campaign, and reviewed purpose label. Purpose labels follow the SLM labeling guide: balances, payments, and collections are `ACCOUNT_SERVICING`; fraud alerts are `FRAUD_SECURITY`. |
| `tcpa-03-campaigns.csv` | Campaign register for the six campaigns used by the population |
| `build_tcpa_03_population.py` | Regenerates the two TCPA-03 files |

Designed findings:

- 944 communications agree with the campaign register
- 12 servicing messages include a promotion and have an approved mixed-purpose label
- 8 servicing messages are promotional and have an approved marketing label
- 8 payment calls are recorded as prerecorded while the campaign register says live
- 10 promotional messages are recorded as servicing while the campaign register says marketing
- 6 fraud alerts have no technology
- 7 card offers have a pending purpose label
- 5 collection calls refer to `CAMP-UNKNOWN`, which is not in the campaign register

## TCPA-05 — consent artifact linkage

| File | Role |
|---|---|
| `tcpa-05-consents.csv` | 1,200 consent records |
| `tcpa-05-form-versions.csv` | 1,200 form versions |
| `tcpa-05-signature-logs.csv` | 1,200 signature logs |
| `build_tcpa_05_population.py` | Regenerates the three TCPA-05 files |

Designed findings:

- 1,147 consents link to an effective approved form, and written consents have a signature at or before `valid_from`
- 7 written consents have a signature at the consent start time and still pass
- 12 written consents have a signature after `valid_from`
- 10 written consents have no signature log
- 8 consents cite a form whose exclusive `effective_to` is before the consent start
- 6 consents cite `FORM-NCB-UNKNOWN`, which is not in the form register
- 8 consents cite a form whose disclosure review is pending
- 5 consents have no form version
- 4 consents have an invalid `valid_from`

## TCPA-09 — suppression interval matching

| File | Role |
|---|---|
| `tcpa-09-communications.csv` | 1,200 outbound communications for October 2026 |
| `tcpa-09-suppressions.csv` | 360 suppression records, including historical opt-outs with no matching October contact |
| `build_tcpa_09_population.py` | Regenerates the two TCPA-09 files |

Designed findings:

- 1,152 contacts have no active matching suppression
- 20 contacts fall inside an open suppression that started before the attempt
- 8 contacts occur at the inclusive suppression start time
- 8 contacts occur at the exclusive suppression end time and still pass
- 8 contacts have a suppression for a different purpose
- 8 contacts have a suppression for a different caller
- 8 contacts have a suppression for a different channel
- 8 contacts occur after the suppression ended
- 8 contacts occur before the suppression started
- 6 contacts have no evidence reference
- 6 contacts have no TCPA-09 applicability decision
- 4 contacts are marked out of scope
- 4 contacts have an invalid `occurred_at`

## TCPA-07 — revocation intake and recognition

| File | Role |
|---|---|
| `tcpa-07-inbound-messages.csv` | 1,200 inbound messages with transcript text and reviewed revocation labels. Labels, scopes, and named channels follow the SLM labeling guide: opt-out requests are `REVOCATION_SIGNAL`, a bare `STOP` is scope `unspecified`, and channels are recorded only when the consumer names them. |
| `tcpa-07-revocations.csv` | 100 recorded revocation cases |
| `build_tcpa_07_population.py` | Regenerates the two TCPA-07 files |

Designed findings:

- 1,140 messages are recognized with no exception, including 80 matched revocation cases and 10 cases linked by the 24-hour window
- 20 approved revocation requests have no matching recorded case
- 10 recorded cases are narrower than the approved request
- 10 messages are marked ambiguous
- 10 messages have a pending review
- 10 messages have an invalid `received_at`

The Execute Test page still extracts labels before the comparison. The reviewed label columns are present so the deterministic check can be scored from the same file. Recorded case `purposes` use the same `marketing_only` value as the reviewed request scope.

## TCPA-11 — national registry snapshot freshness

| File | Role |
|---|---|
| `tcpa-11-communications.csv` | 1,200 marketing communications |
| `tcpa-11-dnc-checks.csv` | 1,190 historical DNC checks |
| `build_tcpa_11_population.py` | Regenerates the two TCPA-11 files |

Designed findings:

- 1,136 contacts have a registry snapshot no more than 31 elapsed days old, including 8 contacts at the 31-day boundary
- 20 contacts have a 35-day-old snapshot
- 8 contacts have a snapshot 31 days and 1 second old
- 10 contacts have no DNC check
- 6 contacts have a check after the contact time
- 6 contacts have no evidence reference
- 6 contacts have no TCPA-11 applicability decision
- 4 contacts are marked out of scope
- 4 contacts have an invalid `occurred_at`

## TCPA-13 — recipient-local contact hours

| File | Role |
|---|---|
| `tcpa-13-communications.csv` | 1,200 communications with recipient timezone and location evidence |
| `build_tcpa_13_population.py` | Regenerates the TCPA-13 file |

Designed findings:

- 1,130 contacts start from 8:00 a.m. through 9:00 p.m. recipient-local time, including 12 contacts at 9:00 p.m.
- 12 contacts start at 7:59 a.m. local time
- 12 contacts start at 9:00:01 p.m. local time
- 8 contacts have no timezone
- 8 contacts have an unknown timezone
- 8 contacts have no timezone evidence reference
- 6 contacts have no TCPA-13 applicability decision
- 6 contacts have an invalid `occurred_at`
- 6 contacts have no evidence reference
- 4 contacts are marked out of scope

## TCPA-15 — interactive opt-out operation

| File | Role |
|---|---|
| `tcpa-15-ivr-events.csv` | 1,200 opt-out keypresses and 40 unscored menu events |
| `tcpa-15-campaigns.csv` | Approved and pending prerecorded campaigns |
| `tcpa-15-suppressions.csv` | Suppressions linked to the opt-out keypresses |
| `build_tcpa_15_population.py` | Regenerates the three TCPA-15 files |

Designed findings:

- 1,125 opt-outs create a suppression within 60 seconds and end the call within 5 seconds
- 20 suppressions start 61 seconds after the keypress
- 20 opt-outs have no suppression
- 15 calls end 6 seconds after the keypress
- 10 opt-outs belong to a campaign whose opt-out review is pending
- 10 opt-outs have an invalid keypress time

## TCPA-17 — financial-institution exempt-message eligibility

| File | Role |
|---|---|
| `tcpa-17-communications.csv` | 1,200 messages claiming the financial-institution exemption |
| `tcpa-17-event-records.csv` | 1,185 qualifying account events |
| `build_tcpa_17_population.py` | Regenerates the two TCPA-17 files |

Designed findings:

- 1,120 messages pass the mechanical eligibility gates
- 15 messages have no linked event
- 10 messages are linked to an event after the send time
- 10 messages are linked to a non-qualifying event type
- 10 messages use a purchased-list number source
- 10 messages were charged to the recipient
- 10 messages have an approved marketing label
- 8 messages have a pending purpose label
- 7 messages have no number source

## TCPA-19 — financial-institution exempt-message opt-outs

| File | Role |
|---|---|
| `tcpa-19-opt-out-events.csv` | 1,200 exempt-message opt-outs |
| `tcpa-19-vendor-acknowledgments.csv` | 1,175 vendor acknowledgements |
| `tcpa-19-communications.csv` | Same-time and later exempt messages |
| `tcpa-19-notification-queue.csv` | Cancelled and still-open queue items |
| `build_tcpa_19_population.py` | Regenerates the four TCPA-19 files |

Designed findings:

- 1,140 opt-outs have no later exempt message, no open queue item, and a vendor acknowledgement
- 20 opt-outs are followed by a later exempt message
- 15 opt-outs leave a queue item uncancelled
- 15 opt-outs have no vendor acknowledgement
- 10 opt-outs have an invalid `received_at`

## TCPA-21 — abandonment and connection latency

| File | Role |
|---|---|
| `tcpa-21-answer-events.csv` | 1,200 live and machine answer events |
| `tcpa-21-campaigns.csv` | Seven campaigns covering the rate, fallback, missing-data, and applicability cases |
| `build_tcpa_21_population.py` | Regenerates the two TCPA-21 files |

Designed findings:

- `CAMP-NCB-21-OK` abandons 2.00% of live answers and passes
- `CAMP-NCB-21-AT` abandons 3.00% of live answers and passes
- `CAMP-NCB-21-HI` abandons 4.00% of live answers
- `CAMP-NCB-21-FALL` stays under 3% but has abandoned calls with no fallback message
- `CAMP-NCB-21-MISS` has live answers with no greeting time
- `CAMP-NCB-21-NA` is not predictive telemarketing
- `CAMP-NCB-21-MACH` has only machine answers

## TCPA-23 — fax advertising

| File | Role |
|---|---|
| `tcpa-23-communications.csv` | 1,200 fax transmissions |
| `tcpa-23-consents.csv` | 1,170 fax permissions |
| `tcpa-23-suppressions.csv` | 20 fax opt-outs |
| `build_tcpa_23_population.py` | Regenerates the three TCPA-23 files |

Designed findings:

- 1,110 fax advertisements have an approved permission, an approved notice review, and no opt-out
- 20 fax advertisements were sent during an opt-out
- 20 fax advertisements have no permission
- 10 fax permissions are pending
- 10 fax advertisements have a pending notice review
- 10 faxes are marked not advertisements
- 8 faxes have no advertisement flag
- 6 faxes are marked out of fax scope
- 6 faxes have an invalid `occurred_at`

## TCPA-25 — third-party operating controls

| File | Role |
|---|---|
| `tcpa-25-communications.csv` | 1,200 vendor communications |
| `tcpa-25-vendor-inventory.csv` | Vendor inventory, including duplicate, missing, quiet, and out-of-scope vendors |
| `tcpa-25-suppressions.csv` | One suppression used for propagation timing |
| `tcpa-25-suppression-propagation.csv` | On-time and late vendor acknowledgements |
| `build_tcpa_25_population.py` | Regenerates the four TCPA-25 files |

Designed findings:

- 4 in-scope vendors have communications and on-time propagation
- `VEND-NCB-LATE` acknowledged the suppression after `valid_from`
- `VEND-NCB-NEW` appears on communications and is absent from the inventory
- `VEND-NCB-QUIET` is in scope and has no communications
- `VEND-NCB-DUP` has two inventory rows
- `VEND-NCB-MISS` has no `in_scope` flag
- `VEND-NCB-OUT` is out of scope and has no communications

## TCPA-27 — evidence retention and integrity

| File | Role |
|---|---|
| `tcpa-27-artifact-index.csv` | 1,200 artifact records |
| `tcpa-27-retention-schedule.csv` | Retention periods for consent, recording, suppression, and complaint records |
| `build_tcpa_27_population.py` | Regenerates the two TCPA-27 files |

Designed findings:

- 1,140 artifacts have matching hashes and were not deleted early
- 20 artifacts have a recorded hash that does not match the observed hash
- 20 artifacts were deleted before the retention period ended
- 10 artifacts use a record type with no retention schedule
- 10 artifacts have no observed hash

## Other files

Tests not described above use smaller practice files named the same way, such as `tcpa-04-communications.csv`. `tcpa-bank.json` is the sample audit used by the command line and the engine tests. `generate_large_analytics.py` recreates the 1,000-row files for TCPA-09, TCPA-11 and TCPA-13.
