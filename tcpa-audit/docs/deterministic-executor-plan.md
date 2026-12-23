# Plan: deterministic executors for the remaining TCPA procedures

**Status:** Draft plan, 2026-11-24
**Scope:** The 24 catalog procedures in `regaudit/packs/tcpa.json` that have no executor. Five are implemented today: TCPA-04 `consent`, TCPA-09 `suppression`, TCPA-10 `national_dnc`, TCPA-11 `dnc_freshness`, TCPA-13 `calling_hours`.

Each procedure below gets only its **mechanical** portion automated: timestamps, joins, set membership, counts, windows and required-field checks. Legal applicability, artifact authenticity, content meaning and the audit opinion stay with the reviewer. Automation class in the pack keeps describing the whole assertion, so most of these remain `hybrid` after their executor ships.

Ground rules carried from the existing engine:

- `regaudit` stays standard-library only. ML or SLM output enters as a reviewed bundle column, never as an import.
- Missing or malformed facts produce `INSUFFICIENT_DATA` or `REVIEW_REQUIRED`, never `NO_EXCEPTION`.
- Every threshold is a versioned pack parameter with a `source_id`, not a constant in code. Changing one is a new pack version.
- The current pack supports events through 2026-11-24. Revocation (TCPA-07, 08) and financial-institution number-source (TCPA-17) rules change on 2026-11-25, so those executors need effective-dated variants and a new pack before they run on later events.
- The status vocabulary stays as it is: `NO_EXCEPTION`, `POTENTIAL_EXCEPTION`, `INSUFFICIENT_DATA`, `REVIEW_REQUIRED`, `NOT_APPLICABLE`.

## Delivery order

| Wave | Procedures | Why this order |
|---|---|---|
| 0 — Foundation | Engine and contract changes | Every new executor depends on them |
| 1 — Population and revocation lifecycle | TCPA-02, 07, 08, 12, 19 | Builds on the existing communications and suppression tables; highest audit value |
| 2 — Exemptions and number risk | TCPA-16, 17, 18, 20 | Needs account/event linkage and an exemption register |
| 3 — Dialer telemetry | TCPA-14, 15, 21, 22 | Needs raw dialer and IVR event logs |
| 4 — Provenance, vendors and integrity | TCPA-03, 05, 06, 23, 25, 26, 27 | Linkage checks over artifacts, vendors and complaints |
| 5 — Support checks for manual procedures | TCPA-01, 24, 28, 29 | Readiness and gating rows only; no dispositions |

---

## Wave 0 — Foundation

**Objective:** Let the engine test units other than a single communication, carry new evidence tables and parameters, and keep reports reproducible.

**Steps:**

1. **Unit of analysis.** Add `unit` to each pack test: `communication` (default, current behavior), `revocation_request`, `inbound_message`, `event_account`, `campaign_period`, `dial_attempt`, `partition`, `vendor`, `complaint`, `artifact`. Results gain `subject_type` and `subject_id`. Keep `contact_id` on communication results for backward compatibility. Coverage denominators count subjects of the test's unit. Bump `report_schema_version` to `1.1`.
2. **Table registry.** Move the hard-coded table tuple in `engine.prepare()` and `workspace.TABLE_FIELDS` into a new `regaudit/tables.py`. It should declare fields, the primary key, foreign keys and index keys for each table. `prepare()` validates duplicates and orphan foreign keys for every registered table, which reject the run, and builds indexes from the registry. Accept bundle `schema_version` `1.0` and `1.1`.
3. **Pack parameters.** Add `parameters` to a test: `{name: {value, unit, source_id, provision}}`. Executors read thresholds only from here. `pack_sha256` already covers them.
4. **Effective-dated variants.** Allow `executor_variants` keyed by event-date ranges. When an event falls outside every variant's range, the result is `INSUFFICIENT_DATA`. Prepare pack `2026.11.25` for the revocation and financial-institution changes.
5. **Shared helpers** in `regaudit/temporal.py`:
   - Business-day counting from a supplied `calendar` table. If the calendar doesn't cover the range, the result is `INSUFFICIENT_DATA`.
   - Rolling-window counts.
   - Bisect-based interval lookup, so suppression and consent matching scales past nested loops.
6. **Execution order.** Some executors read other results (TCPA-26 reads earlier dispositions, and TCPA-03 can feed TCPA-04's `required_consent`). Declare `depends_on` in the pack and run tests in topological order.
7. **Code hash.** Hash every `regaudit/*.py` module instead of the fixed four filenames, so new executor modules are covered.
8. **Reviewed feature inputs.** Model-derived fields arrive as a triple: `<feature>_label`, `<feature>_review_status` (`approved`, `pending` or `rejected`) and `<feature>_evidence_ref`. Examples are revocation intent and message purpose from `analyze_evidence`. Executors treat only `approved` labels as facts. A `pending` label produces `REVIEW_REQUIRED`. The SLM Evidence review page exports this triple directly.
9. **Workspace and UI.**
   - `TABLE_FIELDS`, `templates_zip` and `readiness()` are generated from the registry.
   - The readiness table lists each new table's completeness declaration.
   - Results group by `subject_type`.
   - The checklist marks newly implemented tests as executable.
10. **Tests.**
    - Regression: the five existing executors produce identical results under bundle 1.0.
    - Registry validation: duplicate IDs and orphan keys are rejected for every new table.
    - Variant selection at the 2026-11-25 boundary.

**Done when:** All existing tests pass unchanged, and a bundle with an empty new table plus a completeness declaration runs cleanly.

---

## Wave 1 — Population and revocation lifecycle

### TCPA-02 Population completeness and accuracy

**Objective:** Reconcile the communication population to independent control totals by partition, not just one overall count.

- **Executor / unit:** `partition_reconciliation` / `partition` (source system × caller × day × channel).
- **New data:**
  - `communications.source_system`.
  - `control_totals` (`id`, `source_system`, `caller_id`, `day`, `channel`, `expected_count`, `evidence_ref`).
  - Parameters: `partition_timezone` and `extract_window` (from and through).
- **Rule:**
  - Equal counts produce `NO_EXCEPTION` with the reason "count match only".
  - Unequal counts produce `POTENTIAL_EXCEPTION` with the signed difference.
  - A control total with no communications produces `POTENTIAL_EXCEPTION` (missing partition).
  - Communications with no control total produce `INSUFFICIENT_DATA`.
  - Each duplicate natural key (caller, recipient, channel, `occurred_at`) produces `REVIEW_REQUIRED`.
  - Records outside the extract window produce `POTENTIAL_EXCEPTION` (cutoff).
- **Stays with reviewer:** Forward and backward tracing of samples, and the completeness conclusion. `full_population_assurance` stays `NOT_ESTABLISHED` until the reviewer signs off.
- **Steps:**
  1. Register `control_totals` and add `source_system` to communications.
  2. Implement day bucketing in `partition_timezone`. Test the DST change dates and events at midnight.
  3. Report partition results alongside the existing `population` block. Keep `count_reconciliation` for 1.0 bundles.
  4. Add synthetic control totals to `examples/tcpa-bank.json` covering a match, a mismatch, a missing partition and a duplicate.
  5. Add a readiness row: "Partition reconciliation: N of M partitions matched".

### TCPA-07 Revocation intake and recognition

**Objective:** Find inbound revocation requests that never became a revocation case, and cases whose recorded scope is narrower than the request.

- **Executor / unit:** `revocation_intake` / `inbound_message`.
- **New data:**
  - `inbound_messages` (`id`, `caller_id`, `recipient_id`, `channel`, `received_at`, `evidence_ref`, plus the reviewed triple `revocation_label` / `revocation_review_status` / `revocation_evidence_ref`, and `revocation_scope`).
  - `revocations` (`id`, `caller_id`, `recipient_id`, `received_at`, `inbound_message_id` optional, `channels`, `purposes`, `evidence_ref`).
  - Parameter: `case_match_window`.
- **Rule:**
  - An approved `REVOCATION` label:
    - linked to a case by `inbound_message_id`, or by the same caller and recipient within the window, produces `NO_EXCEPTION`;
    - with no case, produces `POTENTIAL_EXCEPTION` ("request not recognized");
    - whose case channels or purposes are narrower than the approved scope, produces `REVIEW_REQUIRED`.
  - An approved `NO_REVOCATION` label produces `NO_EXCEPTION`.
  - An `AMBIGUOUS` label, a pending label, or a missing label produces `REVIEW_REQUIRED`.
- **Stays with reviewer:**
  - Approving each label. The SLM proposes and the reviewer approves.
  - Controlled test requests across channels.
  - Event-date regime questions.
- **Steps:**
  1. Register both tables. Add a `revocation_requests` completeness declaration.
  2. Add an export button to the Streamlit Evidence review page. It writes the reviewed triple as `inbound_messages` CSV columns, closing the loop from `analyze_evidence` to the engine without importing `audit-llm` into `regaudit`.
  3. Implement pre- and post-2026-11-25 variants. The later regime changes what counts as a valid revocation method.
  4. Add synthetic fixtures covering a recognized request, an unrecognized one, a narrowed scope, an ambiguous label, a pending label, and a request that falls at the window edge.
  5. Feed recognized cases into TCPA-08. Feed unrecognized ones into a reviewer queue that can add suppression intervals for TCPA-09.

### TCPA-08 Revocation processing timeliness

**Objective:** Measure elapsed processing time from receipt to effective suppression in every required destination system, against the approved deadline.

- **Executor / unit:** `revocation_timeliness` / `revocation_request`.
- **New data:**
  - `suppression_updates` (`id`, `revocation_id`, `system`, `applied_at`, `evidence_ref`).
  - `destination_systems` (`id`, `caller_id`, `system`, `required`, `evidence_ref`).
  - `calendar` (`date`, `is_business_day`, `evidence_ref`).
  - Parameters:
    - `deadline_business_days`, which by default should come from the approved source for the event date (the pack's `REVOCATION`/`CFR` sources; confirm with counsel);
    - `receipt_timezone`;
    - `period_end`.
- **Rule:**
  - For each required system, compute business days from `received_at` to `applied_at`.
    - Over the deadline produces `POTENTIAL_EXCEPTION`, naming the slowest system.
    - A missing update after the deadline has passed by `period_end` also produces `POTENTIAL_EXCEPTION`.
    - A missing update still within the deadline produces `REVIEW_REQUIRED` (pending).
  - A calendar gap produces `INSUFFICIENT_DATA`.
  - Within the deadline produces `NO_EXCEPTION`. Elapsed days are recorded for every request.
  - Requests marked as financial-institution-exempt are excluded here and tested in TCPA-19.
- **Stays with reviewer:**
  - Scope decisions and the timing basis.
  - Delays that are within the limit but unreasonable. The limit is an outer bound, not permission to call.
- **Steps:**
  1. Implement business-day counting in `temporal.py`. Test weekends, holidays, receipt after business hours, and a receipt and update on the same day.
  2. Add a latency summary (median, p95, maximum) per system to the report, because the procedure asks for review of delays even within the limit.
  3. Cross-check that a `suppressions.valid_from` row exists for each request. If it's later than the deadline, produce `REVIEW_REQUIRED`, since the TCPA-09 interval would understate exposure.
  4. List contacts between receipt and the last `applied_at` as linked leads for TCPA-09.
  5. Add both effective-dated variants and fixtures.

### TCPA-12 Internal do-not-call history and scope

**Objective:** Show that internal do-not-call requests persist across systems and migrations and cover every affiliated caller.

- **Executor / unit:** `internal_dnc_history` / `revocation_request` (internal DNC requests). Migrations also get a result per migration.
- **New data:**
  - `internal_dnc_history` (`id`, `caller_id`, `recipient_id`, `requested_at`, `valid_from`, `valid_to`, `end_reason`, `end_approval_ref`, `evidence_ref`).
  - `migration_logs` (`id`, `system_from`, `system_to`, `migrated_at`, `count_out`, `count_in`, `evidence_ref`).
  - `affiliate_mapping` (`id`, `caller_id`, `covered_caller_ids`, `evidence_ref`).
  - Parameter: `approved_end_reasons`.
- **Rule:**
  - An interval ended without an approved reason and reference produces `POTENTIAL_EXCEPTION`.
  - An `end_reason` of `existing_customer` produces `REVIEW_REQUIRED`, because customer status isn't a blanket override.
  - A request with no matching suppression interval for any covered caller produces `POTENTIAL_EXCEPTION`.
  - A migration where `count_in` is less than `count_out` produces `POTENTIAL_EXCEPTION`.
  - A caller with no affiliate mapping produces `INSUFFICIENT_DATA`.
- **Stays with reviewer:** Approving end reasons and affiliate scope, and tracing samples through storage.
- **Steps:**
  1. Register the three tables.
  2. Reuse the bisect interval lookup to match requests to `suppressions`.
  3. Add a per-migration result type (`subject_type: migration`).
  4. Add fixtures: an unapproved deletion, an existing-customer override, an affiliate gap, and a lossy migration.

### TCPA-19 Financial-institution exempt-message opt-outs

**Objective:** Confirm opt-outs from exempt notifications stop all later exempt messages immediately, including queued ones.

- **Executor / unit:** `fi_opt_out` / `revocation_request` (financial-institution opt-outs).
- **New data:**
  - `communications.exemption_basis`.
  - `opt_out_events` (`id`, `caller_id`, `recipient_id`, `channel`, `received_at`, `exemption`, `evidence_ref`).
  - `notification_queue` (`id`, `caller_id`, `recipient_id`, `scheduled_at`, `cancelled_at`, `evidence_ref`).
  - `vendor_acknowledgments` (`id`, `opt_out_id`, `vendor_id`, `acknowledged_at`, `evidence_ref`).
  - Parameter: `tolerance_seconds`, default 0, approved per engagement.
- **Rule:**
  - Any exempt communication to the same caller and recipient after `received_at` plus the tolerance produces `POTENTIAL_EXCEPTION`, listing those communications.
  - A queued item scheduled after receipt and not cancelled before its scheduled time produces `POTENTIAL_EXCEPTION`.
  - A missing vendor acknowledgment for an in-scope vendor produces `INSUFFICIENT_DATA`.
  - Lookahead completeness not declared through `period_end` produces `INSUFFICIENT_DATA`.
- **Stays with reviewer:** Exercising each channel. The general 10-business-day limit must not substitute for this condition.
- **Steps:**
  1. Register the tables and require lookahead completeness declarations.
  2. Add fixtures: a message sent after the opt-out, an uncancelled queue item, a missing acknowledgment, and a message at exactly `received_at`.

---

## Wave 2 — Exemptions and number risk

### TCPA-18 Financial-institution exempt-message frequency

**Objective:** Count exempt messages per event and account against the approved limit and window.

- **Executor / unit:** `fi_frequency` / `event_account`.
- **New data:**
  - Communications gain `account_token`, `event_id` and `event_started_at`.
  - Parameters:
    - `max_messages` (3 under the current rule; confirm for the event date);
    - `window_days` (3);
    - `window_basis` (`first_message` or `event_start`, an engagement-approved policy variant).
- **Rule:**
  - Group exempt communications by account and event, and count them in the window.
    - Over `max_messages` produces `POTENTIAL_EXCEPTION`, listing the excess messages.
    - Within the limit produces `NO_EXCEPTION`.
  - A missing account or event produces `INSUFFICIENT_DATA`.
  - Any of the following produces `REVIEW_REQUIRED`:
    - the same `event_id` with different start times (reused ID);
    - the same account with same-type events starting inside one window under different IDs (possible split);
    - a window that crosses the period boundary without lookback or lookahead completeness.
- **Stays with reviewer:** Validating linkage across vendors and choosing the window semantics.
- **Steps:**
  1. Add the fields and rolling-window helper.
  2. Implement both `window_basis` variants as separate parameter values, and test that the pack hash changes with them.
  3. Add fixtures: exactly 3, 4 in the window, 4 straddling the window, a reused ID, a split event, and a boundary case.

### TCPA-16 Residential exempt-message conditions

**Objective:** Test each relied-upon residential exemption against its own approved conditions, rather than one universal frequency rule.

- **Executor / unit:** `residential_exemption` / `event_account`, generalized as exemption × counting unit × period.
- **New data:**
  - `exemption_register` (`id`, `exemption_code`, `caller_id`, `count_unit`, `max_count`, `period_days`, `requires_opt_out_mechanism`, `source_id`, `approval_ref`).
  - `communications.exemption_basis` references a register row.
- **Rule:**
  - A communication claiming an unregistered or unapproved exemption produces `POTENTIAL_EXCEPTION`.
  - A count over `max_count` per unit per rolling period produces `POTENTIAL_EXCEPTION`.
  - `requires_opt_out_mechanism` without the campaign's reviewed opt-out flag produces `REVIEW_REQUIRED`.
  - Opt-out-after contacts are deferred to TCPA-09.
- **Stays with reviewer:** Approving each register row and its conditions, and reviewing content.
- **Steps:**
  1. Register the table. Each row's conditions act as per-row parameters, hashed with the input.
  2. Reuse the TCPA-18 window helper.
  3. Add fixtures for two exemptions with different units and periods.

### TCPA-17 Financial-institution exempt-message eligibility

**Objective:** Check the mechanical eligibility gates for each message that claims the financial-institution exemption.

- **Executor / unit:** `fi_eligibility` / `communication`.
- **New data:**
  - `event_records` (`id`, `account_token`, `event_type`, `occurred_at`, `evidence_ref`).
  - Communications gain:
    - `number_source`;
    - `charged_to_recipient` (boolean);
    - the reviewed purpose triple from TCPA-03 or the SLM.
  - Parameters: `qualifying_event_types` and `approved_number_sources`. Both are effective-dated, because number-source rules change on 2026-11-25.
- **Rule:**
  - Any of these failing produces `POTENTIAL_EXCEPTION`:
    - no linked qualifying event;
    - an event after the message;
    - an event type not on the approved list;
    - a number source not approved;
    - `charged_to_recipient` true;
    - an approved purpose of `MARKETING` or `MIXED`.
  - A missing field produces `INSUFFICIENT_DATA`. A pending purpose label produces `REVIEW_REQUIRED`.
  - All gates passing produces `NO_EXCEPTION` with the reason "mechanical gates only".
- **Stays with reviewer:** Content compatibility beyond the label, and the exemption checklist itself.
- **Steps:**
  1. Register `event_records`.
  2. Add the purpose triple to communications, shared with TCPA-03.
  3. Implement both effective-dated variants.
  4. Add one fixture per failing gate.

### TCPA-20 Reassigned-number risk and evidence

**Objective:** Check that consent-dependent contacts have a timely Reassigned Numbers Database (RND) query using the right input date, and surface `yes` and `no_data` responses.

- **Executor / unit:** `rnd_evidence` / `communication`, consent-dependent only (`depends_on` TCPA-04).
- **New data:** `rnd_queries` (`id`, `recipient_id`, `queried_at`, `input_date`, `response` of `yes`, `no` or `no_data`, `evidence_ref`).
- **Rule:**
  - Select the latest query before the contact. Then:
    - A `yes` response produces `POTENTIAL_EXCEPTION`.
    - A `no_data` response produces `REVIEW_REQUIRED`.
    - An `input_date` later than the relied-upon consent's `valid_from` produces `REVIEW_REQUIRED` (the wrong period was tested).
    - A `no` response produces `NO_EXCEPTION`, with the reason "one safe-harbor element only".
  - No prior query produces `REVIEW_REQUIRED`, not an exception, because a query is not a universal mandate.
  - A wrong-party complaint linked through TCPA-26 data upgrades the result to `REVIEW_REQUIRED`.
- **Stays with reviewer:** The full safe-harbor assessment.
- **Steps:**
  1. Register the table.
  2. Pass the matched consent record from the TCPA-04 executor as context.
  3. Add fixtures for each response, a stale input date, and a query after the contact (ignored).

---

## Wave 3 — Dialer telemetry

### TCPA-21 Abandonment and connection latency

**Objective:** Recompute abandonment rates per campaign and period from answer events, with the correct denominator.

- **Executor / unit:** `abandonment` / `campaign_period`.
- **New data:**
  - `campaigns` (`id`, `caller_id`, `is_telemarketing`, `predictive_dialer`, `evidence_ref`).
  - `answer_events` (`id`, `communication_id`, `campaign_id`, `answer_type` of `live` or `machine`, `greeting_end_at`, `agent_connect_at`, `fallback_message_played`, `evidence_ref`).
  - Parameters: `max_rate` (3%), `max_connect_seconds` (2), `period_days` (30), `max_missing_share`. Confirm all against `CFR` for the audit date.
- **Rule:**
  - A call is abandoned when it's a live answer with no agent connect within `max_connect_seconds` of the greeting end.
  - The denominator is live-answered calls only, never all dials.
  - A rate over `max_rate` produces `POTENTIAL_EXCEPTION`. An abandoned call without a fallback message also produces `POTENTIAL_EXCEPTION`.
  - A share of missing timestamps above `max_missing_share` produces `INSUFFICIENT_DATA`.
  - A rate within 0.5 points of the threshold is reported in the reason.
- **Stays with reviewer:** Validating live-answer classification and campaign boundaries.
- **Steps:**
  1. Register the tables.
  2. Implement 30-day period bucketing per campaign.
  3. Add fixtures: 2.9%, 3.0% and 3.1% rates, a connect at exactly 2.000 seconds, and missing greeting timestamps.

### TCPA-22 Unanswered calls and multiline dialing

**Objective:** Rebuild call timelines to find early disconnects and simultaneous dialing of one business's lines.

- **Executor / unit:** `dial_timing` / `dial_attempt`.
- **New data:**
  - `dial_events` (`id`, `communication_id`, `line_token`, `ring_started_at`, `disconnected_at`, `answered`, `evidence_ref`).
  - `business_line_groups` (`id`, `group_id`, `line_token`, `evidence_ref`).
  - Parameters: `min_ring_seconds` (15) and `min_rings` (4), as the regulation states.
- **Rule:**
  - An unanswered call disconnected before `min_ring_seconds` produces `POTENTIAL_EXCEPTION`.
  - Two or more overlapping attempts to lines in one business group produce `POTENTIAL_EXCEPTION` on each overlapping attempt.
  - Missing ring or disconnect timestamps produce `INSUFFICIENT_DATA`.
- **Stays with reviewer:** Reperforming identified failures in a controlled environment.
- **Steps:**
  1. Register the tables.
  2. Implement an interval-overlap sweep.
  3. Add fixtures for 14.999 and 15.000 seconds, overlapping and adjacent calls, and a missing disconnect.

### TCPA-15 Interactive opt-out operation

**Objective:** Trace each IVR opt-out keypress through to an active suppression and a terminated call.

- **Executor / unit:** `ivr_opt_out` / `revocation_request` (IVR events).
- **New data:**
  - `ivr_events` (`id`, `communication_id`, `campaign_id`, `event_type`, `at`, `call_ended_at`, `evidence_ref`).
  - Parameters: `max_termination_seconds` and `max_suppression_delay`.
- **Rule:**
  - An `opt_out` keypress with no matching suppression interval starting within `max_suppression_delay` produces `POTENTIAL_EXCEPTION`.
  - A call not ended within `max_termination_seconds` produces `POTENTIAL_EXCEPTION`.
  - A prerecorded campaign with no reviewed opt-out flag produces `REVIEW_REQUIRED`.
- **Stays with reviewer:** Functional test calls covering live and voicemail paths.
- **Steps:**
  1. Register `ivr_events`.
  2. Reuse the interval lookup against `suppressions`.
  3. Add fixtures for a suppression created on time, one created late, a missing suppression, and a slow termination.

### TCPA-14 Caller identification and callback

**Objective:** Check that delivered caller ID and callback numbers belong to the responsible entity at the time of contact.

- **Executor / unit:** `caller_identity` / `communication`.
- **New data:**
  - Communications gain `displayed_number_token`, `callback_number_token` and `message_variant_id`.
  - `callback_numbers` (`id`, `number_token`, `caller_id`, `valid_from`, `valid_to`, `evidence_ref`).
  - `message_variants` (`id`, `disclosure_review_status`, `evidence_ref`).
- **Rule:**
  - A number not registered to the caller at the event time produces `POTENTIAL_EXCEPTION`.
  - A variant whose disclosure review isn't approved produces `REVIEW_REQUIRED`.
  - A missing token produces `INSUFFICIENT_DATA`.
- **Stays with reviewer:** What recipients actually heard, and callback reperformance.
- **Steps:**
  1. Register the tables.
  2. Add effective-dated number matching.
  3. Add fixtures for a reassigned callback number and an unreviewed variant.

---

## Wave 4 — Provenance, vendors and integrity

### TCPA-03 Purpose and technology classification

**Objective:** Find communications whose recorded purpose or technology disagrees with the campaign registry or the reviewed content label, because classification drives the consent level and exemption tests.

- **Executor / unit:** `classification_consistency` / `communication`.
- **New data:**
  - Communications gain `campaign_id`, `technology` (`live`, `prerecorded` or `artificial_voice`) and the reviewed purpose triple from the SLM.
  - Campaigns gain `registered_purpose` and `registered_technology`.
- **Rule:**
  - A mismatch between a communication and its campaign produces `POTENTIAL_EXCEPTION`.
  - A recorded informational purpose with an approved `MARKETING` or `MIXED` label produces `POTENTIAL_EXCEPTION`.
  - A pending label produces `REVIEW_REQUIRED`.
  - A missing technology produces `INSUFFICIENT_DATA`.
  - Optionally, derive TCPA-04's `required_consent` from the approved classification through `depends_on`.
- **Stays with reviewer:** Dialer capability and automated telephone dialing system (ATDS) questions, and challenging labels against recordings.
- **Steps:**
  1. Add the fields.
  2. Export reviewed purpose labels from the Evidence review page, using the same mechanism as TCPA-07.
  3. Add fixtures covering each mismatch.

### TCPA-05 Consent disclosure and signature review

**Objective:** Link each consent record to an effective, reviewed form version and, for written consent, a signature log.

- **Executor / unit:** `consent_artifact_linkage` / `artifact` (consent records).
- **New data:**
  - Consents gain `form_version_id` and `signature_log_id`.
  - `form_versions` (`id`, `effective_from`, `effective_to`, `disclosure_review_status`, `evidence_ref`).
  - `signature_logs` (`id`, `consent_id`, `signed_at`, `evidence_ref`).
- **Rule:**
  - Any of these produces `POTENTIAL_EXCEPTION`:
    - written consent with no signature log;
    - a signature after `valid_from`;
    - a form version not effective at `valid_from`.
  - A form version whose disclosure review isn't approved produces `REVIEW_REQUIRED`.
- **Stays with reviewer:** Meaning, conspicuousness and authenticity. This is the planned SLM V1.1 target, for clause location only.
- **Steps:**
  1. Register the tables.
  2. Add fixtures for each linkage failure.

### TCPA-06 Lead and consent provenance

**Objective:** Trace lead-sourced consents to a capture artifact and responsible seller, and reconcile vendor claims to bank records.

- **Executor / unit:** `lead_provenance` / `artifact` (lead-sourced consents). Lead batches also get a result per batch.
- **New data:**
  - Consents gain `source_type` and `lead_batch_id`.
  - `lead_batches` (`id`, `vendor_id`, `received_at`, `claimed_count`, `evidence_ref`).
  - `consent_chain` (`id`, `consent_id`, `seller_id`, `captured_at`, `artifact_ref`).
- **Rule:**
  - Any of these produces `POTENTIAL_EXCEPTION`:
    - a lead-sourced consent with no chain or artifact;
    - capture after batch receipt;
    - `claimed_count` not equal to the bank records per batch.
  - A seller not mapped to the caller through affiliates produces `REVIEW_REQUIRED`.
- **Stays with reviewer:** Permission review under the operative rule. Don't apply the vacated one-to-one amendment.
- **Steps:**
  1. Register the tables.
  2. Add fixtures for a missing chain, a capture after receipt, and a count mismatch.

### TCPA-25 Third-party operating controls

**Objective:** Keep vendor-originated communications inside the audited population and confirm suppression changes reach vendors.

- **Executor / unit:** `vendor_coverage` / `vendor`.
- **New data:**
  - `vendor_inventory` (`id`, `vendor_id`, `in_scope`, `contract_ref`, `evidence_ref`).
  - `communications.vendor_id`.
  - `suppression_propagation` (`id`, `suppression_id`, `vendor_id`, `acknowledged_at`, `evidence_ref`).
- **Rule:**
  - A vendor in communications but not in the inventory produces `POTENTIAL_EXCEPTION`.
  - An in-scope vendor with no communications export produces `REVIEW_REQUIRED`.
  - Propagation acknowledged after the suppression's `valid_from` produces `POTENTIAL_EXCEPTION`, listing affected suppressions.
- **Stays with reviewer:** Challenging vendor report exclusions, and independent reperformance.
- **Steps:**
  1. Register the tables.
  2. Add fixtures for an unknown vendor, a silent vendor, and late propagation.

### TCPA-26 Complaint and remediation feedback

**Objective:** Use complaints to find possible false negatives in the automated dispositions.

- **Executor / unit:** `complaint_feedback` / `complaint` (`depends_on` all communication-level executors).
- **New data:**
  - `complaints` (`id`, `caller_id`, `recipient_id`, `received_at`, `category`, `communication_id`, `evidence_ref`).
  - Parameter: `category_to_tests`, which maps complaint categories to the relevant test IDs.
- **Rule:**
  - An unlinked complaint produces `INSUFFICIENT_DATA`.
  - A linked communication whose mapped tests all resolved to `NO_EXCEPTION` produces `REVIEW_REQUIRED` ("possible false negative").
  - If any mapped test flagged the communication, the result is `NO_EXCEPTION` with the reason "corroborated by an existing result".
- **Stays with reviewer:** Root cause, mapping updates and remediation retesting.
- **Steps:**
  1. Register the table.
  2. Run after the other executors using the Wave 0 ordering.
  3. Add fixtures for each outcome.

### TCPA-27 Evidence retention and integrity

**Objective:** Confirm cited evidence still exists, matches its recorded hash, and wasn't deleted before its retention period ended.

- **Executor / unit:** `evidence_integrity` / `artifact`.
- **New data:**
  - `artifact_index` (`id`, `evidence_ref`, `record_type`, `recorded_sha256`, `observed_sha256`, `created_at`, `deleted_at`).
  - `retention_schedule` (`record_type`, `min_retention_days`, `source_ref`).
  - The workspace adapter computes `observed_sha256`. The engine never reads file paths.
- **Rule:**
  - A hash mismatch produces `POTENTIAL_EXCEPTION`.
  - Deletion before the retention period ends produces `POTENTIAL_EXCEPTION`.
  - Any `evidence_ref` cited in results but absent from the index produces `INSUFFICIENT_DATA`.
  - A record type with no schedule produces `REVIEW_REQUIRED`.
- **Stays with reviewer:** Access-control testing and retention obligations.
- **Steps:**
  1. Register the tables.
  2. Add a `regaudit reproduce` CLI command. It re-runs a saved bundle and pack, then compares result digests while ignoring `generated_at`.
  3. Add fixtures for a mismatch, an early deletion and an orphan reference.

### TCPA-23 Fax advertising

**Objective:** Test fax advertisements for permission and later opt-outs when fax is in scope.

- **Executor / unit:** `fax_permissions` / `communication`.
- **New data:**
  - Allow `channel: fax` in `assess()` for this executor only.
  - Communications gain `is_advertisement` (reviewed) and `notice_review_status`.
  - Permissions reuse the `consents` table with `channels` including `fax`.
- **Rule:**
  - An advertisement with no approved permission at the send time produces `POTENTIAL_EXCEPTION`.
  - A send after a fax opt-out suppression produces `POTENTIAL_EXCEPTION`.
  - A notice not reviewed produces `REVIEW_REQUIRED`.
- **Stays with reviewer:** The scope rationale and the content of notice images.
- **Steps:**
  1. Scope the channel allowlist per executor.
  2. Add fixtures, including a fax that's out of scope through applicability `no`.

---

## Wave 5 — Support checks for manual procedures

These procedures stay `manual`. The checks add readiness rows and report sections that feed the reviewer. They issue no dispositions.

| Procedure | Objective | Deterministic support check | Steps |
|---|---|---|---|
| TCPA-01 Scope and applicability | Show where scope is undecided | For each test: the share of communications with `yes` or `no` decisions, counts of `unknown`, and callers with no legal-entity mapping | Add a coverage matrix to `readiness()`; block the run when any test has zero decisions |
| TCPA-24 Policy and staff readiness | Show training gaps | Set difference between the role inventory and the training roster, plus training completed after role start | Register `role_inventory` and `training_roster`; add a report section |
| TCPA-28 Legal change and state overlays | Prevent applying the wrong pack | Extend `period_issues()` to flag periods that cross 2026-11-25 and segments in jurisdictions with no overlay pack | Add a jurisdiction column, and a run block when the period crosses a known change |
| TCPA-29 Finding validation and reporting | Gate the workpaper | Every `POTENTIAL_EXCEPTION` and `REVIEW_REQUIRED` has a reviewer decision, and finding counts reconcile to results | Add an export gate in `export_workpapers()` that marks the export "draft" until complete |

---

## Definition of done for each executor

1. **Pack:**
   - Set `implementation` to `implemented` and add `executor`, `unit`, `parameters` with `source_id`, `depends_on` and effective-dated variants where needed.
   - Bump the pack version and `reviewed_on`.
   - Regenerate `docs/tcpa-test-catalog.md`.
2. **Engine:** The executor function is added to `EXECUTORS`. Executors for one wave can live in their own module, covered by the code hash.
3. **Contract:** New tables are in `tables.py`, and `docs/data-contract.md` has a section on field meaning, interval semantics and completeness expectations.
4. **Workspace:**
   - `TABLE_FIELDS` and templates are derived from the registry.
   - `readiness()` shows a row per new table.
   - Applicability columns appear automatically for the new test ID.
5. **Fixtures:** `examples/tcpa-bank.json` has synthetic rows that produce every status the executor can return.
6. **Tests** in `tests/test_engine.py` and `tests/test_workspace.py`:
   - every status;
   - exact boundaries (deadline instant, DST change, equal timestamps, threshold equality);
   - missing data never producing `NO_EXCEPTION`;
   - orphan and duplicate rejection;
   - identical results across two runs.
7. **UI and CLI:**
   - The checklist marks the test executable.
   - Results and coverage show the new unit.
   - `render_report` handles `subject_type`.
   - `tests/test_app.py` covers the page.
8. **Limitations:** Update the report's `limitations` list and the procedure's `limitation` text with what the executor doesn't prove.
9. **Sign-off:** Have an audit or legal reviewer approve the rule semantics and parameters, and record that approval in the pack.

## Relationship to `plan.md` Track A

`plan.md` and `audit_core/` are archived under the Git tag `archive/original-app`.

`plan.md` Phase 2 calls for allowlisted rule operators in `audit_core/rules.py`. The executors here are the reference behavior for those rules. Each one maps to a small set of operators: interval match, window count, business-day delta, set difference, and partition reconcile. Track A can port them with equivalence tests against these fixtures, rather than redefining the semantics.
