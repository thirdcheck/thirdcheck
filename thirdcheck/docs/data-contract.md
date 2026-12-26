# Evidence bundle contract — version 1.0

The runtime accepts one JSON object. `thirdcheck/examples/tcpa-bank.json` is the synthetic example. A bank adapter must preserve historical facts, source lineage and event-time scope; a current CRM snapshot is usually inadequate.

## Tables and declarations

| Key | Type | Requirement |
|---|---|---|
| `schema_version` | string | `1.0` or `1.1` |
| `communications` | array of objects | Required; every attempt in the agreed population |
| `consents` | array of objects | Required for a complete consent check |
| `suppressions` | array of objects | Required for a complete suppression check |
| `dnc_checks` | array of objects | Required for DNC checks |
| `completeness` | object | Separate declarations for each supporting table |
| `reconciliation` | object | Independent expected contact count and reference |

Every table row has a nonempty string `id`, unique within its table. Duplicate IDs, duplicate JSON keys in CLI input, malformed table structures and orphan DNC references reject the run. Missing record facts generate unresolved results. The Python API expects an already parsed dictionary; duplicate JSON keys cannot be recovered after a caller's parser has discarded them.

For each supporting table, declare `{"complete": true, "evidence_ref": "workpaper://reconciliation/consents"}` only after reconciling it for the relevant historical scope. Missing or false declarations block dependent checks. An empty array plus a supported completeness declaration means the team has evidenced that there are no records, not that evidence collection was skipped. These declarations are trusted assertions, not independently verified by the engine.

`reconciliation` accepts `expected_contacts` (nonnegative integer) and `evidence_ref`. The runtime reports `COUNT_MATCH_ONLY`, `COUNT_MISMATCH`, `UNRECONCILED` or `EMPTY_POPULATION`. Preserve richer source/day/entity reconciliation workpapers outside the bundle. Equal counts can conceal substitutions, duplicates in the source or omitted sources.

## Communications

| Field | Meaning |
|---|---|
| `id` | Stable communication-attempt token |
| `caller_id` | Reviewed legal caller/seller mapping, consistent with supporting records |
| `recipient_id` | Stable token for the intended number/recipient relationship; preserve ownership changes |
| `channel` | `voice` or `sms` for the communication-level checks. `fax` is scored only by TCPA-23 |
| `purpose` | Reviewed purpose/category string, matched exactly to scope lists |
| `occurred_at` | Initiation timestamp, ISO 8601 with explicit UTC offset or `Z` |
| `evidence_ref` | Reference to the raw communication record |
| `applicability` | Object keyed by executable test ID |
| `required_consent` | `express` or `written` for TCPA-04 |
| `recipient_timezone` | Historical IANA timezone, e.g. `America/New_York`, for TCPA-13 |
| `timezone_evidence_ref` | Evidence supporting recipient location at contact time |

An applicability value is `{"decision": "yes", "evidence_ref": "workpaper://scope/001"}`, or `no` with evidence, or `unknown`. Missing decisions and unknown decisions yield `REVIEW_REQUIRED`. A malformed or unsupported event timestamp blocks all checks, including exclusions.

The team determines applicability from destination jurisdiction, recipient/line type, purpose, technology, caller identity, applicable exemptions and legal effective dates. A normalized `yes` is not itself evidence that the legal analysis was correct. Review the scope memo independently.

`reconciliation.audit_period` uses the local date of each event: the date in `recipient_timezone` when present, otherwise the date at the UTC offset in the timestamp. Rule versions use the UTC date. Do not infer timezone from area code alone. UTC instants resolve daylight-saving ambiguity, while an unzoned local timestamp does not. The implemented federal boundary is inclusive at exactly 08:00 and exactly 21:00; a contact at 21:00:00.000001 is flagged. More restrictive bank policies and state requirements need separate tests.

## Consent history

`id`, `caller_id`, `recipient_id`, `channels` (nonempty list), `purposes` (nonempty list), `valid_from`, optional `valid_to`, `level`, `review_status`, `evidence_ref`.

`level` is `express` or `written`. `review_status` is `approved`, `pending` or `rejected`. All scope matches are exact; there is no wildcard. Separate records may express distinct permissions. Use the legal caller identity, not a vendor's platform account name.

Consent must start **before** contact initiation. Equal timestamps need review because the engine cannot determine ordering at that precision. Intervals end exclusively at `valid_to`. A matching approved written record can satisfy an express-level metadata check; an express record cannot satisfy a written-level check. `pending` evidence produces review where there is no other qualifying approved record.

`valid_from` records when the underlying permission took effect, not when someone loaded it into the warehouse. Review may occur later during the audit, but it must assess the historical artifact. The software does not verify signatures, parse contracts, detect fabricated artifacts or infer re-consent. An apparent consent match can coexist with a suppression exception; both tests must be evaluated.

## Suppression history

`id`, `caller_id`, `recipient_id`, `channels`, `purposes`, `valid_from`, optional `valid_to`, `evidence_ref`.

Intervals are inclusive at the start and exclusive at the end. The team supplies the **approved time by which contact should have ceased**, not merely the delayed time a system finally updated. Preserve original request receipt and actual propagation timestamps in the separate timeliness workpaper. Different revocation, DNC and exemption regimes require different scope and timing assessments. Affiliated entities must be mapped explicitly.

The engine cannot identify a request missing from the suppression source or calculate business-day deadlines. Test intake and timeliness separately. A later consent row does not silently override an active suppression; the reviewer must validate any end or change to that interval.

## Historical national DNC checks

`id`, `contact_id`, `snapshot_at`, `checked_at`, `is_listed` (JSON boolean), `exception_status`, `evidence_ref`; `exception_evidence_ref` when approved.

Supply exactly one contact-specific historical result. Match the contact's number to the actual registry version externally and retain the number-to-token mapping securely. `snapshot_at` is the registry version acquisition instant; `checked_at` is the check execution instant. Require snapshot ≤ check ≤ contact. The runner rejects future evidence and ambiguity; it does not select among duplicate checks.

For listed numbers, `exception_status: "none"` flags a potential exception; `approved` requires a contact-specific evidence reference; other values require review. Review supporting exception scope and dates independently. A stale snapshot yields `INSUFFICIENT_DATA` for TCPA-10 and a potential freshness exception for TCPA-11. A fresh snapshot alone does not establish all elements of a safe harbor.

Freshness uses elapsed 24-hour days with a strict `> 31` threshold. If an approved engagement interpretation uses date-based semantics instead, implement and test a separate policy version; this prototype does not resolve that legal timing interpretation.

## Output and execution semantics

One result per supplied contact per executable test. Report summaries count **test-contact results**; `unique_contacts_with_potential_exceptions` counts distinct contacts. These are not counts of legal violations or affected natural persons.

Hashes cover canonical input JSON, canonical rule-pack JSON and package source modules. Retain original bytes, normalization code, Python/timezone-database versions and reviewer approvals for reproduction. The run timestamp changes between executions; dispositions and content hashes are stable for the same inputs and code. Cryptographic hashes are identifiers, not proof that a source is true or that a reviewer signed it.

Later procedures add tables rather than changing the communication-level checks. TCPA-03 reads `technology`, `purpose_label`, and campaign `registered_purpose` / `registered_technology`. TCPA-05 reads `form_versions` and `signature_logs`. TCPA-06 reads `lead_batches` and `consent_chain`. TCPA-23 scores `channel: fax` only. TCPA-25 reads `vendor_inventory` and `suppression_propagation`. TCPA-26 reads `complaints`. TCPA-27 reads `artifact_index` and `retention_schedule`; `observed_sha256` is supplied by the adapter and the engine does not open a file path. A procedure whose new table or triggering field is absent stays `NOT_EXECUTED`.

`thirdcheck reproduce --input bundle.json --report audit.json` re-runs the bundle and compares dispositions, coverage, and content hashes. It ignores `generated_at`. Exit code `2` means the saved workpaper does not match.

CLI exit code `0` means execution completed, even if exceptions or gaps exist; `2` means invalid input or another handled execution error. Downstream automation should explicitly inspect report dispositions and coverage. Reports may contain sensitive internal identifiers and evidence paths; protect them under the bank's workpaper access and retention controls.
