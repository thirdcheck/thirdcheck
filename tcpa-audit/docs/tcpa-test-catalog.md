# TCPA audit test catalog

Proposed procedures for bank internal audit. Sources researched November 2, 2026. This is a scoped starter catalog, not every possible legal requirement.

| ID | Audit test | Automation approach | Full-population potential | Software |
|---|---|---|---|---|
| TCPA-01 | Scope and legal applicability | manual | Human judgment | procedure_only |
| TCPA-02 | Population completeness and accuracy | hybrid | Full population candidate | implemented |
| TCPA-03 | Purpose and technology classification | hybrid | Population screening plus review | implemented |
| TCPA-04 | Prior consent evidence and timing | hybrid | Full population candidate | implemented |
| TCPA-05 | Consent disclosure and signature review | hybrid | Population screening plus review | implemented |
| TCPA-06 | Lead and consent provenance | hybrid | Full population candidate | implemented |
| TCPA-07 | Revocation intake and recognition | hybrid | Population screening plus review | implemented |
| TCPA-08 | Revocation processing timeliness | hybrid | Full population candidate | implemented |
| TCPA-09 | Contacts after effective suppression | deterministic | Full population candidate | implemented |
| TCPA-10 | National do-not-call screening | hybrid | Full population candidate | implemented |
| TCPA-11 | National registry snapshot freshness | deterministic | Full population candidate | implemented |
| TCPA-12 | Internal do-not-call history and scope | hybrid | Full population candidate | implemented |
| TCPA-13 | Recipient-local contact hours | deterministic | Full population candidate | implemented |
| TCPA-14 | Caller identification and callback | hybrid | Population screening plus review | implemented |
| TCPA-15 | Interactive opt-out operation | hybrid | Population screening plus review | implemented |
| TCPA-16 | Residential exempt-message conditions | hybrid | Full population candidate | implemented |
| TCPA-17 | Financial-institution exempt-message eligibility | hybrid | Population screening plus review | implemented |
| TCPA-18 | Financial-institution exempt-message frequency | hybrid | Full population candidate | implemented |
| TCPA-19 | Financial-institution exempt-message opt-outs | hybrid | Full population candidate | implemented |
| TCPA-20 | Reassigned-number risk and evidence | hybrid | Full population candidate | implemented |
| TCPA-21 | Abandonment and connection latency | hybrid | Full population candidate | implemented |
| TCPA-22 | Unanswered calls and multiline dialing | hybrid | Full population candidate | implemented |
| TCPA-23 | Fax advertising | hybrid | Population screening plus review | implemented |
| TCPA-24 | Policy and staff readiness | manual | Human judgment | procedure_only |
| TCPA-25 | Third-party operating controls | hybrid | Population screening plus review | implemented |
| TCPA-26 | Complaint and remediation feedback | hybrid | Population screening plus review | implemented |
| TCPA-27 | Evidence retention and integrity | hybrid | Population screening plus review | implemented |
| TCPA-28 | Legal change and state overlays | manual | Human judgment | procedure_only |
| TCPA-29 | Finding validation and audit reporting | manual | Human judgment | procedure_only |

## TCPA-01 — Scope and legal applicability

Define which entities, products, communications and legal provisions belong in the engagement.

**Applies to:** All bank business units and outbound communication providers.

**Data:** legal_entity_inventory, product_inventory, campaign_inventory, legal_interpretation_memo

1. Inventory bank, affiliates and vendors; map legal caller and seller identities.
2. Segment voice, SMS, fax, purpose, line type and technology; document unknowns.
3. Approve event-date applicability and exemption decisions with evidence for each test.

**Automation boundary:** Applicability cannot be inferred from an automated-dialer label or a customer relationship alone.

**Mapping:** 47 USC 227; 47 CFR 64.1200(a), (c), (e), (f)

Sources: [47 USC 227 — Restrictions on use of telephone equipment](https://www.govinfo.gov/content/pkg/USCODE-2024-title47/html/USCODE-2024-title47-chap5-subchapII-partI-sec227.htm), [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200), [Facebook, Inc. v. Duguid (2021)](https://www.supremecourt.gov/opinions/20pdf/19-511_p86b.pdf).

## TCPA-02 — Population completeness and accuracy

Establish a defensible denominator before interpreting analytical results.

**Applies to:** All in-scope communication attempts, including failed and vendor-originated attempts.

**Data:** communications, control_totals, completeness.control_totals

1. Reconcile counts by source, entity, day and channel to independent control totals.
2. Trace selected source events forward and analytical records backward; test duplicates and cutoff.
3. Resolve missing partitions and verify joins before claiming population coverage.

**Automation boundary:** The runner compares supplied partition control totals, duplicate natural keys, and extract cutoff; matching counts do not prove source completeness or accuracy.

**Mapping:** Audit methodology supporting the engagement; no standalone TCPA mandate claimed

Sources: [47 USC 227 — Restrictions on use of telephone equipment](https://www.govinfo.gov/content/pkg/USCODE-2024-title47/html/USCODE-2024-title47-chap5-subchapII-partI-sec227.htm).

## TCPA-03 — Purpose and technology classification

Validate classifications used to determine each communication’s obligations.

**Applies to:** Campaigns, dialer configurations, artificial voices and message variants.

**Data:** campaigns, system_design, recordings, message_templates

1. Inspect dialer capabilities and operating configurations with technical specialists.
2. Review message content for mixed marketing and servicing purposes.
3. Challenge AI-suggested classifications against source recordings and approved legal criteria.

**Automation boundary:** The check compares recorded purpose and technology with the campaign register and an approved purpose label. It does not decide ATDS status or replace a recording review.

**Mapping:** Facebook v. Duguid; FCC 24-17

Sources: [Facebook, Inc. v. Duguid (2021)](https://www.supremecourt.gov/opinions/20pdf/19-511_p86b.pdf), [FCC 24-17 — Artificial voice ruling](https://docs.fcc.gov/public/attachments/FCC-24-17A1.pdf).

## TCPA-04 — Prior consent evidence and timing

Find contacts without a matching, reviewed consent record valid at contact time.

**Applies to:** Contacts that the approved applicability assessment marks as requiring consent.

**Data:** communications, consents, completeness.consents

1. Assign required consent level using approved applicability decisions.
2. Join consent history by recipient, caller, channel and purpose at the event timestamp.
3. Inspect underlying artifacts and resolve absent, late, disputed or insufficient consent.

**Automation boundary:** Executable check uses reviewed consent metadata; it cannot authenticate signatures or establish legal validity.

**Mapping:** 47 CFR 64.1200(a)(1)-(3), (f)(9)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200), [DA 25-621 — Restore consent definition following vacatur](https://docs.fcc.gov/public/attachments/DA-25-621A1.pdf).

## TCPA-05 — Consent disclosure and signature review

Assess whether the consent artifact supports the recorded permission.

**Applies to:** Consent form versions and electronic capture journeys used in the period.

**Data:** consent_artifacts, form_versions, signature_logs, capture_journeys

1. Select every form version and risk-based capture journeys.
2. Inspect the disclosure, authorization, number and signature evidence against approved criteria.
3. Reperform the journey and evaluate presentation, optionality and version linkage.

**Automation boundary:** The check links each consent to a form version effective at valid_from and, for written consent, a signature at or before valid_from. It does not judge meaning, conspicuousness, or authenticity.

**Mapping:** 47 CFR 64.1200(f)(9)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200), [DA 25-621 — Restore consent definition following vacatur](https://docs.fcc.gov/public/attachments/DA-25-621A1.pdf).

## TCPA-06 — Lead and consent provenance

Trace purchased leads to evidence supporting the permission relied on by the bank.

**Applies to:** Lead vendors, aggregators and transferred customer lists.

**Data:** lead_batches, consent_chain, source_artifacts, vendor_contracts

1. Trace leads to the capture artifact and responsible seller.
2. Reconcile vendor claims to bank records and investigate missing chains.
3. Review permissions using the operative rule; do not impose the vacated one-to-one amendment.

**Automation boundary:** The check traces lead-sourced consents to a capture artifact and reconciles batch counts. It does not apply the vacated one-to-one consent amendment.

**Mapping:** 47 CFR 64.1200(f)(9)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200), [DA 25-621 — Restore consent definition following vacatur](https://docs.fcc.gov/public/attachments/DA-25-621A1.pdf).

## TCPA-07 — Revocation intake and recognition

Assess whether consumer requests enter the correct suppression workflow.

**Applies to:** Inbound requests across bank and vendor communication channels.

**Data:** inbound_texts, call_recordings, emails, revocations, workflow_logs

1. Inventory request channels and execute controlled test requests.
2. Join inbound requests to recorded cases, including unstructured language.
3. Review recognition failures against the event-date regime and preserve disputed requests.

**Automation boundary:** The runner joins an approved revocation label to a recorded case. It does not decide whether unstructured language is a valid revocation. Events after 2026-11-24 need a new pack.

**Mapping:** 47 CFR 64.1200(a)(10)-(11); applicable orders

Sources: [FCC 24-24 — Consent revocation](https://docs.fcc.gov/public/attachments/FCC-24-24A1.pdf), [DA 26-12 — Limited revocation waiver](https://docs.fcc.gov/public/attachments/DA-26-12A1.pdf), [2026-21821 — Rule effective November 25, 2026](https://www.govinfo.gov/content/pkg/FR-2026-10-26/html/2026-21821.htm).

## TCPA-08 — Revocation processing timeliness

Compare request receipt, required action and actual propagation across systems.

**Applies to:** Revocation and internal do-not-call requests governed by the applicable rule.

**Data:** revocations, suppression_updates, approved_calendar, scope_decisions

1. Approve request scope, timing basis, calendar and any exemption-specific deadline.
2. Calculate elapsed processing time and compare all destination systems.
3. Review delays even within an outer limit; investigate pending requests and subsequent contacts.

**Automation boundary:** The runner counts business days against the 10-day outer bound. That bound is not permission to keep calling. Financial-institution exempt requests are scored by TCPA-19.

**Mapping:** 47 CFR 64.1200(a)(10), (d)(3); FCC 24-24

Sources: [FCC 24-24 — Consent revocation](https://docs.fcc.gov/public/attachments/FCC-24-24A1.pdf), [DA 26-12 — Limited revocation waiver](https://docs.fcc.gov/public/attachments/DA-26-12A1.pdf).

## TCPA-09 — Contacts after effective suppression

Detect contacts conflicting with an approved suppression interval.

**Applies to:** Contacts within reviewed caller, recipient, channel and purpose suppression scope.

**Data:** communications, suppressions, completeness.suppressions

1. Approve suppression effective times and scope; preserve the originating request.
2. Join communication timestamps to active suppression intervals.
3. Investigate collisions and validate re-consent or other proposed overrides independently.

**Automation boundary:** The engine does not calculate legal deadlines or decide cross-category revocation scope.

**Mapping:** Control test supporting 47 CFR 64.1200(a)(10), (d)

Sources: [FCC 24-24 — Consent revocation](https://docs.fcc.gov/public/attachments/FCC-24-24A1.pdf), [DA 26-12 — Limited revocation waiver](https://docs.fcc.gov/public/attachments/DA-26-12A1.pdf).

## TCPA-10 — National do-not-call screening

Identify registry matches without an evidenced exception review.

**Applies to:** Contacts subject to national do-not-call screening under approved scope.

**Data:** communications, dnc_checks, completeness.dnc_checks

1. Reperform number matching against the applicable historical registry version.
2. Link the contact to its screening result and exception disposition.
3. Investigate listed numbers; validate permission and other claimed exceptions independently.

**Automation boundary:** The engine consumes historical screening evidence; it neither obtains registry data nor adjudicates exceptions.

**Mapping:** 47 CFR 64.1200(c)(2), (e)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-11 — National registry snapshot freshness

Identify screening evidence using a registry version older than the stated freshness criterion.

**Applies to:** Contacts assessed against the registry freshness control.

**Data:** communications, dnc_checks, completeness.dnc_checks

1. Trace the registry acquisition timestamp to the version actually used.
2. Compare its age at each contact with 31 days.
3. Review stale or future-dated versions and the remaining safe-harbor conditions.

**Automation boundary:** Freshness alone does not establish safe harbor; this implementation compares elapsed 24-hour days conservatively.

**Mapping:** 47 CFR 64.1200(c)(2)(i)(D)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-12 — Internal do-not-call history and scope

Validate completeness, durability and entity scope of internal suppression history.

**Applies to:** Internal do-not-call requests, migrations and affiliated calling programs.

**Data:** internal_dnc_history, migration_logs, affiliate_mapping

1. Trace requests through storage, exports and platform migrations.
2. Check deletions, overrides and entity mappings against approved requirements.
3. Review retained history and link active intervals to the suppression contact test.

**Automation boundary:** The runner flags unapproved endings, missing affiliate coverage, and lossy migrations. Existing-customer status is never an approved end reason.

**Mapping:** 47 CFR 64.1200(d)(3), (5), (6)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-13 — Recipient-local contact hours

Find in-scope contacts initiated outside the federal recipient-local time window.

**Applies to:** Contacts marked subject to the telephone-solicitation timing restriction.

**Data:** communications, recipient_timezones

1. Validate the recipient location and historical IANA timezone evidence.
2. Convert aware contact timestamps to local time, including daylight saving changes.
3. Flag contacts before 08:00 or after 21:00; review state overlays separately.

**Automation boundary:** A phone area code alone is insufficient location evidence. Exact 21:00 is allowed by this literal federal screen.

**Mapping:** 47 CFR 64.1200(c)(1), (e)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-14 — Caller identification and callback

Verify identity and callback details in delivered communications.

**Applies to:** Applicable recorded messages and live-agent scripts.

**Data:** recordings, scripts, callback_numbers, delivery_logs

1. Inspect delivered variants and identify disclosures in recordings.
2. Call back test numbers and validate routing to the responsible entity.
3. Review timing, clarity and variation across vendors.

**Automation boundary:** The engine checks that each supplied number token is registered to the caller at the contact time and that the variant disclosure review is approved. It does not establish what the recipient heard or whether a callback is answered.

**Mapping:** 47 CFR 64.1200(b)(1)-(2), (d)(4)

Sources: [FCC 24-17 — Artificial voice ruling](https://docs.fcc.gov/public/attachments/FCC-24-17A1.pdf), [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-15 — Interactive opt-out operation

Validate that the opt-out path operates through to suppression.

**Applies to:** Applicable prerecorded and artificial-voice campaigns.

**Data:** recordings, ivr_events, suppression_logs, test_call_evidence

1. Place controlled calls covering live answer and voicemail paths.
2. Trigger the opt-out and trace the event through all downstream systems.
3. Inspect timing, termination and callback paths against the approved script requirements.

**Automation boundary:** The engine traces an opt-out keypress to a suppression that starts within the configured delay and a call end within the configured window. It does not place test calls. The 5-second and 60-second values are engagement parameters, not a statutory grace period.

**Mapping:** 47 CFR 64.1200(b)(3)

Sources: [FCC 24-17 — Artificial voice ruling](https://docs.fcc.gov/public/attachments/FCC-24-17A1.pdf), [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-16 — Residential exempt-message conditions

Assess the conditions for each relied-upon residential exemption.

**Applies to:** Residential prerecorded campaigns with an exemption claim.

**Data:** exemption_register, campaigns, communications, opt_outs

1. Approve each exemption and map its distinct conditions.
2. Aggregate contacts using its required unit and period.
3. Inspect content and opt-out evidence; investigate exceeded conditions.

**Automation boundary:** The engine counts messages against each approved register row. It does not decide which exemptions are valid, and later opt-out contacts stay with TCPA-09.

**Mapping:** 47 CFR 64.1200(a)(3)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-17 — Financial-institution exempt-message eligibility

Test the bank’s claimed exemption for particular wireless notifications.

**Applies to:** Messages relying on the financial-institution exemption rather than consent.

**Data:** exemption_register, event_records, number_provenance, charging_evidence, message_content

1. Map each claimed message to its qualifying event and approved exemption checklist.
2. Trace the recipient number source and verify delivery and charging conditions.
3. Inspect content for incompatible purposes and resolve unsupported exemption claims.

**Automation boundary:** The engine checks the supplied event, number source, charging flag, and approved purpose label. It does not decide the exemption. Number-source provisions change on November 25, 2026, which is outside this pack.

**Mapping:** 47 CFR 64.1200(a)(9)(iii)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200), [2026-21821 — Rule effective November 25, 2026](https://www.govinfo.gov/content/pkg/FR-2026-10-26/html/2026-21821.htm).

## TCPA-18 — Financial-institution exempt-message frequency

Test event/account message aggregation for the relied-upon exemption.

**Applies to:** Bank messages explicitly relying on the financial-institution exemption.

**Data:** communications, account_tokens, event_ids, event_start_times

1. Validate account and event linkage across vendors and channels.
2. Assess the three-message, three-day event/account limit under approved window semantics.
3. Inspect split or reused event identifiers and contacts near period boundaries.

**Automation boundary:** The engine counts exempt messages in the configured window. Exactly three is not an exception. A window that crosses the extract period without lookback or lookahead completeness is review required. This is not a cap on all bank calls.

**Mapping:** 47 CFR 64.1200(a)(9)(iii)(F)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-19 — Financial-institution exempt-message opt-outs

Validate immediate opt-out handling for the relied-upon exemption.

**Applies to:** Opt-outs from financial-institution exempt notifications.

**Data:** opt_out_events, notification_queue, vendor_acknowledgments, communications

1. Exercise each supported channel and inspect the request timestamp.
2. Trace immediate suppression and cancel pending deliveries where required.
3. Investigate subsequent messages across all covered systems.

**Automation boundary:** The runner flags later exempt messages and uncancelled queue items. Do not substitute the general 10-business-day limit for this condition.

**Mapping:** 47 CFR 64.1200(a)(9)(iii)(G)-(H)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-20 — Reassigned-number risk and evidence

Review reliance on a number that may no longer reach the consenting recipient.

**Applies to:** Consent-dependent contacts and any claimed reassigned-number safe harbor.

**Data:** rnd_queries, consent_dates, recipient_history, communications

1. Inspect query timing, input dates and the exact returned response.
2. Investigate yes and no-data results and corroborating wrong-party complaints.
3. Assess the full safe-harbor evidence; a no response alone is not a compliance opinion.

**Automation boundary:** A yes response is a potential exception. no_data, a missing query, or an input date after the consent date is review required. A no response is only one safe-harbor element. A query is not a universal pre-call mandate.

**Mapping:** 47 CFR 64.1200(m); DA 20-423

Sources: [DA 20-423 — Reassigned Numbers Database responses](https://docs.fcc.gov/public/attachments/DA-20-423A1_Rcd.pdf), [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-21 — Abandonment and connection latency

Review campaign-level abandoned-call calculations and supporting classifications.

**Applies to:** Applicable telemarketing campaigns using predictive dialing.

**Data:** campaigns, answer_events, greeting_end, agent_connect, recordings

1. Validate live-answer classification and the governing campaign periods.
2. Recompute abandoned-call measures and trace exclusions.
3. Inspect fallback messages and near-threshold campaigns under current criteria.

**Automation boundary:** The engine recomputes the live-answer abandonment rate by campaign period and flags abandoned calls with no fallback message. It does not validate live-answer classification. A rate within 0.5 points of 3% is called out and is not itself an exception.

**Mapping:** 47 CFR 64.1200(a)(7)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-22 — Unanswered calls and multiline dialing

Inspect dialer event timing and restricted simultaneous dialing.

**Applies to:** Applicable unanswered telemarketing calls and multiline business contacts.

**Data:** dial_events, ring_events, disconnect_events, business_line_groups

1. Reconstruct call timelines and line grouping from raw logs.
2. Compare observed settings and events with approved criteria.
3. Reperform identified failures in a controlled environment.

**Automation boundary:** The engine flags unanswered calls disconnected before 15 seconds and overlapping attempts in one business line group. It does not count rings. Reperformance stays with the reviewer.

**Mapping:** 47 CFR 64.1200(a)(5)-(6)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-23 — Fax advertising

Assess fax advertising permissions, notices and opt-out workflows.

**Applies to:** Bank and vendor fax campaigns, if present.

**Data:** fax_logs, fax_images, permissions, fax_opt_outs

1. Determine whether fax advertising is in scope and document the rationale.
2. Inspect permission or exemption evidence and delivered notice images.
3. Trace opt-outs to suppression and investigate later transmissions.

**Automation boundary:** The check looks for an approved fax permission and a later fax opt-out. It does not read the notice image or decide whether fax belongs in the engagement.

**Mapping:** 47 USC 227(b)(1)(C); 47 CFR 64.1200(a)(4)

Sources: [47 USC 227 — Restrictions on use of telephone equipment](https://www.govinfo.gov/content/pkg/USCODE-2024-title47/html/USCODE-2024-title47-chap5-subchapII-partI-sec227.htm), [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-24 — Policy and staff readiness

Evaluate whether operating staff can perform the controls relied upon.

**Applies to:** Bank and vendor personnel supporting in-scope campaigns.

**Data:** policies, training_rosters, role_inventory, walkthrough_evidence

1. Inspect policies against the approved requirements map.
2. Reconcile relevant roles to training and interview process owners.
3. Walk through exceptions and assess design and operating effectiveness separately.

**Automation boundary:** Completion logs demonstrate attendance, not understanding or control effectiveness.

**Mapping:** 47 CFR 64.1200(c)(2)(i), (d)(1)-(2)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-25 — Third-party operating controls

Verify that outsourced communications remain covered by the bank’s audit evidence.

**Applies to:** Dialers, servicers, lead providers and subservice organizations.

**Data:** vendor_inventory, contracts, exports, control_reports, incident_logs

1. Reconcile vendors to procurement, finance and communication inventories.
2. Trace permissions and suppression changes across system boundaries.
3. Challenge exclusions in vendor reports and independently reperform critical controls.

**Automation boundary:** The check compares vendor IDs with the inventory and flags suppression acknowledgements after valid_from. It does not test vendor report exclusions.

**Mapping:** Control design supporting 47 CFR 64.1200(d)(3)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-26 — Complaint and remediation feedback

Use complaints and prior findings to challenge analytical false negatives.

**Applies to:** TCPA-related complaints, disputes and corrective actions.

**Data:** complaints, case_outcomes, communications, remediation_actions

1. Link complaints to underlying events and analytical dispositions.
2. Investigate cases not detected by automated checks and update mappings.
3. Validate corrective actions and retest affected populations.

**Automation boundary:** The check asks whether a linked complaint's mapped tests all returned no exception. It does not estimate a violation rate or close remediation.

**Mapping:** Audit methodology; no standalone TCPA complaint workflow mandate claimed

Sources: [47 USC 227 — Restrictions on use of telephone equipment](https://www.govinfo.gov/content/pkg/USCODE-2024-title47/html/USCODE-2024-title47-chap5-subchapII-partI-sec227.htm).

## TCPA-27 — Evidence retention and integrity

Ensure reviewers can reproduce conclusions and recover supporting records.

**Applies to:** Consent, suppression, communications and audit workpapers.

**Data:** retention_schedule, access_logs, deletion_logs, artifact_hashes

1. Map record types to their approved retention obligations and bank schedule.
2. Recover historical artifacts and test permissions and deletion controls.
3. Reproduce selected findings using original extracts and pinned software.

**Automation boundary:** The check compares recorded and observed hashes and deletion dates with the retention schedule. It does not test access control, and it does not read file paths.

**Mapping:** 47 CFR 64.1200(d)(6); other retention controls are audit methodology

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-28 — Legal change and state overlays

Maintain an engagement-specific obligation map as law and facts change.

**Applies to:** Audit periods, jurisdictions and relied-upon exemptions.

**Data:** legal_change_register, state_matrix, approved_pack_versions

1. Identify federal, state and other applicable regimes with counsel.
2. Compare effective dates to each population segment and document coverage gaps.
3. Approve a new pack and boundary tests before applying changed requirements.

**Automation boundary:** State laws, FTC TSR, FDCPA/Regulation F, and international rules need separate packs; they are not implemented here.

**Mapping:** 47 USC 227; applicable federal orders and separate state law assessment

Sources: [47 USC 227 — Restrictions on use of telephone equipment](https://www.govinfo.gov/content/pkg/USCODE-2024-title47/html/USCODE-2024-title47-chap5-subchapII-partI-sec227.htm), [2026-21821 — Rule effective November 25, 2026](https://www.govinfo.gov/content/pkg/FR-2026-10-26/html/2026-21821.htm), [DA 26-12 — Limited revocation waiver](https://docs.fcc.gov/public/attachments/DA-26-12A1.pdf), [DA 25-621 — Restore consent definition following vacatur](https://docs.fcc.gov/public/attachments/DA-25-621A1.pdf).

## TCPA-29 — Finding validation and audit reporting

Turn analytical exceptions into supported audit findings and actions.

**Applies to:** All exception, missing-evidence and manual-review workpapers.

**Data:** analytical_results, management_responses, review_signoffs, action_plans

1. Validate facts and legal applicability before assigning a finding.
2. Document impact, root cause, owner and target date without treating exception counts as damages.
3. Obtain independent review, record management response and schedule remediation validation.

**Automation boundary:** Automated results are evidence leads; the audit opinion remains a reviewed professional conclusion.

**Mapping:** Audit methodology; no standalone TCPA report format mandate claimed

Sources: [47 USC 227 — Restrictions on use of telephone equipment](https://www.govinfo.gov/content/pkg/USCODE-2024-title47/html/USCODE-2024-title47-chap5-subchapII-partI-sec227.htm).
