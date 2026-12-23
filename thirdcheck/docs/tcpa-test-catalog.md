# TCPA audit test catalog

Proposed procedures for bank internal audit. Sources researched November 2, 2026. This is a scoped starter catalog, not every possible legal requirement.

| ID | Audit test | Method | Full-population potential | Software |
|---|---|---|---|---|
| TCPA-01 | Scope and legal applicability | Manual | Human judgment | procedure_only |
| TCPA-02 | Population completeness and accuracy | Analytics | Full population candidate | implemented |
| TCPA-03 | Purpose and technology classification | AI-assisted analytics | Population screening plus review | implemented |
| TCPA-04 | Prior consent evidence and timing | Analytics | Full population candidate | implemented |
| TCPA-05 | Consent disclosure and signature review | Analytics | Population screening plus review | implemented |
| TCPA-06 | Lead and consent provenance | Analytics | Full population candidate | implemented |
| TCPA-07 | Revocation intake and recognition | AI-assisted analytics | Population screening plus review | implemented |
| TCPA-08 | Revocation processing timeliness | Analytics | Full population candidate | implemented |
| TCPA-09 | Contacts after effective suppression | Analytics | Full population candidate | implemented |
| TCPA-10 | National do-not-call screening | Analytics | Full population candidate | implemented |
| TCPA-11 | National registry snapshot freshness | Analytics | Full population candidate | implemented |
| TCPA-12 | Internal do-not-call history and scope | Analytics | Full population candidate | implemented |
| TCPA-13 | Recipient-local contact hours | Analytics | Full population candidate | implemented |
| TCPA-14 | Caller identification and callback | Analytics | Population screening plus review | implemented |
| TCPA-15 | Interactive opt-out operation | Analytics | Population screening plus review | implemented |
| TCPA-16 | Residential exempt-message conditions | Analytics | Full population candidate | implemented |
| TCPA-17 | Financial-institution exempt-message eligibility | Analytics | Population screening plus review | implemented |
| TCPA-18 | Financial-institution exempt-message frequency | Analytics | Full population candidate | implemented |
| TCPA-19 | Financial-institution exempt-message opt-outs | Analytics | Full population candidate | implemented |
| TCPA-20 | Reassigned-number risk and evidence | Analytics | Full population candidate | implemented |
| TCPA-21 | Abandonment and connection latency | Analytics | Full population candidate | implemented |
| TCPA-22 | Unanswered calls and multiline dialing | Analytics | Full population candidate | implemented |
| TCPA-23 | Fax advertising | Analytics | Population screening plus review | implemented |
| TCPA-24 | Policy and staff readiness | Manual | Human judgment | procedure_only |
| TCPA-25 | Third-party operating controls | Analytics | Population screening plus review | implemented |
| TCPA-26 | Complaint and remediation feedback | Analytics | Population screening plus review | implemented |
| TCPA-27 | Evidence retention and integrity | Analytics | Population screening plus review | implemented |
| TCPA-28 | Legal change and state overlays | Manual | Human judgment | procedure_only |
| TCPA-29 | Finding validation and audit reporting | Manual | Human judgment | procedure_only |

## TCPA-01 — Scope and legal applicability

Confirm what is in scope for this engagement, and flag anything still undecided, before test results are relied on.

**Applies to:** All procedures, callers, affiliates, vendors, products, and campaigns in the engagement.

**Data:** legal_entity_inventory, product_inventory, campaign_inventory, legal_interpretation_memo

1. Identify the legal entities, affiliates, vendors, products, and campaigns under review. Link each outbound caller to a legal entity. Leave unmapped callers as open items.
2. For each procedure, record whether communications are in scope, out of scope, or undetermined.
3. Do not treat a procedure as covered when no in-scope or out-of-scope decisions have been documented. Undetermined is not out of scope.
4. Document why fax, a business line, or a vendor is included or excluded. Dialer settings and an existing customer relationship are not enough to decide scope.

**Automation boundary:** The auditor confirms the engagement scope during Audit Planning. Supporting documentation, including legal opinions and compliance guidance, is optional. Unresolved applicability decisions remain flagged for review.

**Mapping:** 47 USC 227; 47 CFR 64.1200(a), (c), (e), (f)

Sources: [47 USC 227 — Restrictions on use of telephone equipment](https://www.govinfo.gov/content/pkg/USCODE-2024-title47/html/USCODE-2024-title47-chap5-subchapII-partI-sec227.htm), [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200), [Facebook, Inc. v. Duguid (2021)](https://www.supremecourt.gov/opinions/20pdf/19-511_p86b.pdf).

## TCPA-02 — Population completeness and accuracy

Confirm the population used for testing is complete and free of obvious cutoff or duplicate problems before other results are relied on.

**Applies to:** All in-scope communication attempts, including failed attempts and vendor-originated attempts.

**Data:** communications, control_totals, completeness.control_totals

1. Confirm the control totals are marked complete and that the extract period and timezone are documented. If not, stop and request the missing evidence.
2. Flag any communication that falls outside the approved extract period.
3. Flag duplicate records that share the same caller, recipient, channel, and time.
4. Compare extract counts with the control totals by source system, caller, day, and channel. Match, mismatch, and missing groups are reported for review.

**Automation boundary:** Matching counts show only that the extract agrees with the supplied control totals. Trace samples back to the source system before concluding the population is complete.

**Mapping:** Audit methodology supporting the engagement; no standalone TCPA mandate claimed

Sources: [47 USC 227 — Restrictions on use of telephone equipment](https://www.govinfo.gov/content/pkg/USCODE-2024-title47/html/USCODE-2024-title47-chap5-subchapII-partI-sec227.htm).

## TCPA-03 — Purpose and technology classification

Obtain purpose and technology labels for each communication, then flag labels that disagree with the bank's campaign register.

**Applies to:** Campaigns, dialer configurations, artificial voices and message variants.

**Data:** message or transcript, technology evidence, campaign register

1. Extract a purpose label and a technology label for each record from the message or transcript and the technology evidence.
2. Compare those labels with the bank's campaign register (or other source of truth) and flag disagreements as exceptions.

**Automation boundary:** The check extracts purpose and technology labels, then compares them with the campaign register. It does not decide ATDS status or consent validity.

**Mapping:** Facebook v. Duguid; FCC 24-17

Sources: [Facebook, Inc. v. Duguid (2021)](https://www.supremecourt.gov/opinions/20pdf/19-511_p86b.pdf), [FCC 24-17 — Artificial voice ruling](https://docs.fcc.gov/public/attachments/FCC-24-17A1.pdf).


## TCPA-04 — Prior consent evidence and timing

Find contacts without a matching, reviewed consent record valid at contact time.

**Applies to:** Contacts that the approved applicability assessment marks as requiring consent.

**Data:** communications, consents, completeness.consents

1. Confirm the consent population is marked complete and has supporting evidence. If not, stop and request the missing evidence.
2. For each contact, look for a matching consent for the same caller, recipient, channel, and purpose.
3. Confirm the consent started before the contact, was still in force, was approved by a reviewer, and meets the required consent level.
4. Flag contacts with no qualifying consent. Send pending consents, and consents that start at the same instant as the contact, for review.

**Automation boundary:** Executable check uses reviewed consent metadata; it cannot authenticate signatures or establish legal validity.

**Mapping:** 47 CFR 64.1200(a)(1)-(3), (f)(9)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200), [DA 25-621 — Restore consent definition following vacatur](https://docs.fcc.gov/public/attachments/DA-25-621A1.pdf).

## TCPA-05 — Consent disclosure and signature review

Assess whether the consent artifact supports the recorded permission.

**Applies to:** Consent form versions and electronic capture journeys used in the period.

**Data:** consent_artifacts, form_versions, signature_logs, capture_journeys

1. Link each consent to the form version cited on the record.
2. Flag written consent with no signature log, a signature after the consent start, or a form that was not in force when the consent started.
3. Treat a signature at the consent start time as timely.
4. When the linkage itself is intact, send forms whose disclosure review is not approved for further review.

**Automation boundary:** The check links each consent to a form version effective at valid_from and, for written consent, a signature at or before valid_from. It does not judge meaning, conspicuousness, or authenticity.

**Mapping:** 47 CFR 64.1200(f)(9)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200), [DA 25-621 — Restore consent definition following vacatur](https://docs.fcc.gov/public/attachments/DA-25-621A1.pdf).

## TCPA-06 — Lead and consent provenance

Trace purchased leads to evidence supporting the permission relied on by the bank.

**Applies to:** Lead vendors, aggregators and transferred customer lists.

**Data:** lead_batches, consent_chain, source_artifacts, vendor_contracts

1. Trace each lead-sourced consent to a capture artifact and seller.
2. Flag a lead consent with no artifact, a capture after the batch was received, or a vendor count that does not match the bank file.
3. Treat a capture at the same time as batch receipt as timely.
4. Send sellers who are not the caller and not on the affiliate map for review.

**Automation boundary:** The check traces lead-sourced consents to a capture artifact and reconciles batch counts. It does not apply the vacated one-to-one consent amendment.

**Mapping:** 47 CFR 64.1200(f)(9)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200), [DA 25-621 — Restore consent definition following vacatur](https://docs.fcc.gov/public/attachments/DA-25-621A1.pdf).

## TCPA-07 — Revocation intake and recognition

Extract a revocation label for each inbound message, then match approved revocation signals to recorded cases and flag exceptions.

**Applies to:** Inbound requests across bank and vendor channels.

**Data:** inbound message text or transcript, revocation case register

1. Extract a revocation label for each inbound message from the message text or transcript.
2. Compare approved revocation signals with the bank's case register and flag missing or narrower cases as exceptions.

**Automation boundary:** The check extracts revocation labels, then matches approved signals to recorded cases. It does not decide whether unstructured language is a valid revocation. Events after 2026-11-24 need a new pack.

**Mapping:** 47 CFR 64.1200(a)(10)-(11); applicable orders

Sources: [FCC 24-24 — Consent revocation](https://docs.fcc.gov/public/attachments/FCC-24-24A1.pdf), [DA 26-12 — Limited revocation waiver](https://docs.fcc.gov/public/attachments/DA-26-12A1.pdf), [2026-21821 — Rule effective November 25, 2026](https://www.govinfo.gov/content/pkg/FR-2026-10-26/html/2026-21821.htm).


## TCPA-08 — Revocation processing timeliness

Compare request receipt, required action and actual propagation across systems.

**Applies to:** Revocation and internal do-not-call requests governed by the applicable rule.

**Data:** revocations, suppression_updates, approved_calendar, scope_decisions

1. Set financial-institution exempt opt-outs aside; those are tested under TCPA-19.
2. Count business days from receipt to update in each required destination system.
3. Flag a required system updated after the approved outer bound, or still missing after the period ends past that bound.
4. Send missing updates still inside the bound for review. Request a complete business calendar when days cannot be counted.

**Automation boundary:** The runner counts business days against the 10-day outer bound. That bound is not permission to keep calling. Financial-institution exempt requests are scored by TCPA-19.

**Mapping:** 47 CFR 64.1200(a)(10), (d)(3); FCC 24-24

Sources: [FCC 24-24 — Consent revocation](https://docs.fcc.gov/public/attachments/FCC-24-24A1.pdf), [DA 26-12 — Limited revocation waiver](https://docs.fcc.gov/public/attachments/DA-26-12A1.pdf).

## TCPA-09 — Contacts after effective suppression

Detect contacts conflicting with an approved suppression interval.

**Applies to:** Contacts within reviewed caller, recipient, channel and purpose suppression scope.

**Data:** communications, suppressions, completeness.suppressions

1. Confirm the suppression population is marked complete and has supporting evidence. If not, stop and request the missing evidence.
2. Match each contact to suppressions for the same caller, recipient, channel, and purpose.
3. Flag contacts that fall inside an approved suppression interval.
4. Clear contacts with no matching active suppression.

**Automation boundary:** The engine does not calculate legal deadlines or decide cross-category revocation scope.

**Mapping:** Control test supporting 47 CFR 64.1200(a)(10), (d)

Sources: [FCC 24-24 — Consent revocation](https://docs.fcc.gov/public/attachments/FCC-24-24A1.pdf), [DA 26-12 — Limited revocation waiver](https://docs.fcc.gov/public/attachments/DA-26-12A1.pdf).

## TCPA-10 — National do-not-call screening

Identify registry matches without an evidenced exception review.

**Applies to:** Contacts subject to national do-not-call screening under approved scope.

**Data:** communications, dnc_checks, completeness.dnc_checks

1. Confirm screening evidence is complete, one screening result exists per contact, and the snapshot, check, and contact times are in order. If not, request the missing evidence.
2. Confirm the registry snapshot was no older than 31 days at contact. Stale snapshots are tested under TCPA-11.
3. Clear numbers not listed on the registry. Clear listed numbers that have an approved, evidenced exception.
4. Flag listed numbers with no exception. Send other exception statuses for review.

**Automation boundary:** The engine consumes historical screening evidence; it neither obtains registry data nor adjudicates exceptions.

**Mapping:** 47 CFR 64.1200(c)(2), (e)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-11 — National registry snapshot freshness

Identify screening evidence using a registry version older than the stated freshness criterion.

**Applies to:** Contacts assessed against the registry freshness control.

**Data:** communications, dnc_checks, completeness.dnc_checks

1. Confirm screening evidence is complete and the snapshot, check, and contact times are in order. If not, request the missing evidence.
2. Measure how many days old the registry snapshot was at contact.
3. Clear contacts using a snapshot 31 days old or newer. Flag contacts using a snapshot older than 31 days.

**Automation boundary:** Freshness alone does not establish safe harbor; this implementation compares elapsed 24-hour days conservatively.

**Mapping:** 47 CFR 64.1200(c)(2)(i)(D)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-12 — Internal do-not-call history and scope

Validate completeness, durability and entity scope of internal suppression history.

**Applies to:** Internal do-not-call requests, migrations and affiliated calling programs.

**Data:** internal_dnc_history, migration_logs, affiliate_mapping

1. Review ended internal do-not-call entries. Send endings that cite an existing-customer reason for review.
2. Flag endings with a missing or unapproved reason.
3. Request affiliate mapping when an open or properly ended entry has none.
4. Flag entries with no suppression for the caller or a covered affiliate. Flag migrations that received fewer records than they sent.

**Automation boundary:** The runner flags unapproved endings, missing affiliate coverage, and lossy migrations. Existing-customer status is never an approved end reason.

**Mapping:** 47 CFR 64.1200(d)(3), (5), (6)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-13 — Recipient-local contact hours

Find in-scope contacts initiated outside the federal recipient-local time window.

**Applies to:** Contacts marked subject to the telephone-solicitation timing restriction.

**Data:** communications, recipient_timezones

1. Confirm each contact has location evidence and a valid recipient timezone. If not, request the missing evidence.
2. Convert the contact time into the recipient's local time.
3. Clear contacts between 8:00 a.m. and 9:00 p.m. local time, inclusive.
4. Flag contacts before 8:00 a.m. or after 9:00 p.m. local time.

**Automation boundary:** A phone area code alone is insufficient location evidence. Exact 21:00 is allowed by this literal federal screen.

**Mapping:** 47 CFR 64.1200(c)(1), (e)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-14 — Caller identification and callback

Verify identity and callback details in delivered communications.

**Applies to:** Applicable recorded messages and live-agent scripts.

**Data:** recordings, scripts, callback_numbers, delivery_logs

1. Confirm the displayed number, callback number, message variant, and contact time are present. If not, request the missing evidence.
2. Flag a number that was not registered to the caller at the contact time.
3. When both numbers match, send variants whose disclosure review is not approved for further review.

**Automation boundary:** The engine checks that each supplied number token is registered to the caller at the contact time and that the variant disclosure review is approved. It does not establish what the recipient heard or whether a callback is answered.

**Mapping:** 47 CFR 64.1200(b)(1)-(2), (d)(4)

Sources: [FCC 24-17 — Artificial voice ruling](https://docs.fcc.gov/public/attachments/FCC-24-17A1.pdf), [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-15 — Interactive opt-out operation

Validate that the opt-out path operates through to suppression.

**Applies to:** Applicable prerecorded and artificial-voice campaigns.

**Data:** recordings, ivr_events, suppression_logs, test_call_evidence

1. Flag an opt-out keypress with no matching suppression started within the approved delay.
2. Flag a call that did not end within the approved termination window.
3. When timing otherwise passes, send prerecorded campaigns whose opt-out review is not approved for further review.

**Automation boundary:** The engine traces an opt-out keypress to a suppression that starts within the configured delay and a call end within the configured window. It does not place test calls. The 5-second and 60-second values are engagement parameters, not a statutory grace period.

**Mapping:** 47 CFR 64.1200(b)(3)

Sources: [FCC 24-17 — Artificial voice ruling](https://docs.fcc.gov/public/attachments/FCC-24-17A1.pdf), [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-16 — Residential exempt-message conditions

Assess the conditions for each relied-upon residential exemption.

**Applies to:** Residential prerecorded campaigns with an exemption claim.

**Data:** exemption_register, campaigns, communications, opt_outs

1. Flag a claimed residential exemption that is missing from the approved register or has no approval reference.
2. Flag a rolling count above the register limit. A count equal to the limit is not an exception.
3. When the count is within the limit, send required opt-out mechanisms whose campaign review is not approved for further review.

**Automation boundary:** The engine counts messages against each approved register row. It does not decide which exemptions are valid, and later opt-out contacts stay with TCPA-09.

**Mapping:** 47 CFR 64.1200(a)(3)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-17 — Financial-institution exempt-message eligibility

Test the bank’s claimed exemption for particular wireless notifications.

**Applies to:** Messages relying on the financial-institution exemption rather than consent.

**Data:** exemption_register, event_records, number_provenance, charging_evidence, message_content

1. Flag a claimed financial-institution exemption that fails a mechanical eligibility gate, such as no qualifying event, a late event, an unlisted event type or number source, a charge to the recipient, or an approved marketing or mixed purpose.
2. When the other gates pass, send pending purpose labels for review.
3. Request missing gate evidence. Clear messages that pass every mechanical gate; judgment on whether the exemption applies remains with the reviewer.

**Automation boundary:** The engine checks the supplied event, number source, charging flag, and approved purpose label. It does not decide the exemption. Number-source provisions change on November 25, 2026, which is outside this pack.

**Mapping:** 47 CFR 64.1200(a)(9)(iii)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200), [2026-21821 — Rule effective November 25, 2026](https://www.govinfo.gov/content/pkg/FR-2026-10-26/html/2026-21821.htm).

## TCPA-18 — Financial-institution exempt-message frequency

Test event/account message aggregation for the relied-upon exemption.

**Applies to:** Bank messages explicitly relying on the financial-institution exemption.

**Data:** communications, account_tokens, event_ids, event_start_times

1. Flag more than three exempt messages for the same account and event inside the three-day window. Exactly three is not an exception.
2. Measure the window from the event start. A message exactly three days after the start is outside the window.
3. Send reused or split events, and windows that cross the extract without complete lookback or lookahead, for review.

**Automation boundary:** The engine counts exempt messages in the configured window. Exactly three is not an exception. A window that crosses the extract period without lookback or lookahead completeness is review required. This is not a cap on all bank calls.

**Mapping:** 47 CFR 64.1200(a)(9)(iii)(F)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-19 — Financial-institution exempt-message opt-outs

Validate immediate opt-out handling for the relied-upon exemption.

**Applies to:** Opt-outs from financial-institution exempt notifications.

**Data:** opt_out_events, notification_queue, vendor_acknowledgments, communications

1. Confirm coverage of later communications is complete. If not, request the missing evidence.
2. Flag an exempt message to the same caller and recipient after the opt-out was received.
3. Flag a queued message scheduled after the opt-out and not cancelled in time.
4. Request acknowledgement evidence for each listed vendor that has none.

**Automation boundary:** The runner flags later exempt messages and uncancelled queue items. Do not substitute the general 10-business-day limit for this condition.

**Mapping:** 47 CFR 64.1200(a)(9)(iii)(G)-(H)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-20 — Reassigned-number risk and evidence

Review reliance on a number that may no longer reach the consenting recipient.

**Applies to:** Consent-dependent contacts and any claimed reassigned-number safe harbor.

**Data:** rnd_queries, consent_dates, recipient_history, communications

1. Read the latest reassigned-number query before each consent-dependent contact.
2. Flag a query that answered yes.
3. Send no-data responses, missing queries, missing consent dates, or input dates after the consent date for review.
4. Clear a no response for that safe-harbor element, unless a linked wrong-party complaint requires review.

**Automation boundary:** A yes response is a potential exception. no_data, a missing query, or an input date after the consent date is review required. A no response is only one safe-harbor element. A query is not a universal pre-call mandate.

**Mapping:** 47 CFR 64.1200(m); DA 20-423

Sources: [DA 20-423 — Reassigned Numbers Database responses](https://docs.fcc.gov/public/attachments/DA-20-423A1_Rcd.pdf), [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-21 — Abandonment and connection latency

Review campaign-level abandoned-call calculations and supporting classifications.

**Applies to:** Applicable telemarketing campaigns using predictive dialing.

**Data:** campaigns, answer_events, greeting_end, agent_connect, recordings

1. Treat a live answer with no agent connection within two seconds of the greeting as abandoned.
2. Compute the abandonment rate from live answers only. Flag a rate above three percent. Exactly three percent is not an exception.
3. Flag an abandoned call with no fallback message, even when the rate is within three percent.
4. Request missing greeting or classification times. Note rates within half a point of three percent for the reviewer.

**Automation boundary:** The engine recomputes the live-answer abandonment rate by campaign period and flags abandoned calls with no fallback message. It does not validate live-answer classification. A rate within 0.5 points of 3% is called out and is not itself an exception.

**Mapping:** 47 CFR 64.1200(a)(7)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-22 — Unanswered calls and multiline dialing

Inspect dialer event timing and restricted simultaneous dialing.

**Applies to:** Applicable unanswered telemarketing calls and multiline business contacts.

**Data:** dial_events, ring_events, disconnect_events, business_line_groups

1. Flag an unanswered call that disconnected before fifteen seconds. Exactly fifteen seconds is not an exception.
2. Flag overlapping dial attempts to lines in the same business group. Adjacent intervals that only touch at an endpoint do not overlap.
3. Request missing ring start, disconnect, or answered evidence.

**Automation boundary:** The engine flags unanswered calls disconnected before 15 seconds and overlapping attempts in one business line group. It does not count rings. Reperformance stays with the reviewer.

**Mapping:** 47 CFR 64.1200(a)(5)-(6)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-23 — Fax advertising

Assess fax advertising permissions, notices and opt-out workflows.

**Applies to:** Bank and vendor fax campaigns, if present.

**Data:** fax_logs, fax_images, permissions, fax_opt_outs

1. Flag a fax advertisement sent without approved permission, or sent during a fax opt-out.
2. When no harder exception is present, send pending permission or unapproved notice review for further review.
3. Treat non-advertising fax, or fax marked out of scope, as not applicable. Request evidence when the advertisement flag is blank.

**Automation boundary:** The check looks for an approved fax permission and a later fax opt-out. It does not read the notice image or decide whether fax belongs in the engagement.

**Mapping:** 47 USC 227(b)(1)(C); 47 CFR 64.1200(a)(4)

Sources: [47 USC 227 — Restrictions on use of telephone equipment](https://www.govinfo.gov/content/pkg/USCODE-2024-title47/html/USCODE-2024-title47-chap5-subchapII-partI-sec227.htm), [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-24 — Policy and staff readiness

Evaluate whether operating staff can perform the controls relied upon.

**Applies to:** Bank and vendor personnel supporting in-scope campaigns.

**Data:** policies, training_rosters, role_inventory, walkthrough_evidence

1. Compare the role inventory with the training roster. A role with no matching completion is a gap for the reviewer.
2. Flag training completed after the role start. Attendance after the period under review does not cover that period.
3. Walk through the policy against the approved requirements and interview the process owner.
4. Treat a completion log as attendance. It does not show understanding or operating effectiveness.

**Automation boundary:** Completion logs demonstrate attendance, not understanding or control effectiveness.

**Mapping:** 47 CFR 64.1200(c)(2)(i), (d)(1)-(2)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-25 — Third-party operating controls

Verify that outsourced communications remain covered by the bank’s audit evidence.

**Applies to:** Dialers, servicers, lead providers and subservice organizations.

**Data:** vendor_inventory, contracts, exports, control_reports, incident_logs

1. Flag a vendor on a communication who is missing from the inventory.
2. Send in-scope vendors with no communications in the export for review.
3. Flag a suppression acknowledgement received after the suppression became effective. An acknowledgement at the effective time is timely.

**Automation boundary:** The check compares vendor IDs with the inventory and flags suppression acknowledgements after valid_from. It does not test vendor report exclusions.

**Mapping:** Control design supporting 47 CFR 64.1200(d)(3)

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-26 — Complaint and remediation feedback

Use complaints and prior findings to challenge analytical false negatives.

**Applies to:** TCPA-related complaints, disputes and corrective actions.

**Data:** complaints, case_outcomes, communications, remediation_actions

1. Request a communication link for any complaint that has none.
2. If a mapped test already flagged the communication, treat the complaint as corroborated.
3. If every mapped test cleared the communication, send the complaint for review as a possible miss. Keep unrun mapped tests in review.

**Automation boundary:** The check asks whether a linked complaint's mapped tests all returned no exception. It does not estimate a violation rate or close remediation.

**Mapping:** Audit methodology; no standalone TCPA complaint workflow mandate claimed

Sources: [47 USC 227 — Restrictions on use of telephone equipment](https://www.govinfo.gov/content/pkg/USCODE-2024-title47/html/USCODE-2024-title47-chap5-subchapII-partI-sec227.htm).

## TCPA-27 — Evidence retention and integrity

Ensure reviewers can reproduce conclusions and recover supporting records.

**Applies to:** Consent, suppression, communications and audit workpapers.

**Data:** retention_schedule, access_logs, deletion_logs, artifact_hashes

1. Flag a hash mismatch, or deletion before the minimum retention period ended. Deletion on the deadline date is not an exception.
2. Request index evidence for any cited artifact that is missing from the index.
3. Send record types with no retention schedule for review. Request missing hashes.

**Automation boundary:** The check compares recorded and observed hashes and deletion dates with the retention schedule. It does not test access control, and it does not read file paths.

**Mapping:** 47 CFR 64.1200(d)(6); other retention controls are audit methodology

Sources: [47 CFR 64.1200 — Delivery restrictions](https://www.ecfr.gov/current/title-47/section-64.1200).

## TCPA-28 — Legal change and state overlays

Maintain an engagement-specific obligation map as law and facts change.

**Applies to:** Audit periods, jurisdictions and relied-upon exemptions.

**Data:** legal_change_register, state_matrix, approved_pack_versions

1. Compare the engagement period with the pack window, 6 January through 24 November 2026. A period that includes 25 November 2026 or later needs a new pack before execution.
2. List each segment's jurisdiction. State law, the FTC TSR, FDCPA, Regulation F, and international rules have no overlay in this pack.
3. Record counsel's decision for each gap. Do not apply a federal screen as if it were the state rule.
4. Approve the replacement pack and its boundary tests before running changed requirements.

**Automation boundary:** State laws, FTC TSR, FDCPA/Regulation F, and international rules need separate packs; they are not implemented here.

**Mapping:** 47 USC 227; applicable federal orders and separate state law assessment

Sources: [47 USC 227 — Restrictions on use of telephone equipment](https://www.govinfo.gov/content/pkg/USCODE-2024-title47/html/USCODE-2024-title47-chap5-subchapII-partI-sec227.htm), [2026-21821 — Rule effective November 25, 2026](https://www.govinfo.gov/content/pkg/FR-2026-10-26/html/2026-21821.htm), [DA 26-12 — Limited revocation waiver](https://docs.fcc.gov/public/attachments/DA-26-12A1.pdf), [DA 25-621 — Restore consent definition following vacatur](https://docs.fcc.gov/public/attachments/DA-25-621A1.pdf).

## TCPA-29 — Finding validation and audit reporting

Turn analytical exceptions into supported audit findings and actions.

**Applies to:** All exception, missing-evidence and manual-review workpapers.

**Data:** analytical_results, management_responses, review_signoffs, action_plans

1. Tie every potential exception and review-required result to a reviewer decision. A missing decision keeps the export in draft.
2. Reconcile finding counts to the result population. Exception counts are not damages and are not a legal-violation rate.
3. Record impact, root cause, owner, and target date only after the facts and applicability are validated.
4. Obtain independent review and a management response, then schedule remediation testing.

**Automation boundary:** Automated results are evidence leads; the audit opinion remains a reviewed professional conclusion.

**Mapping:** Audit methodology; no standalone TCPA report format mandate claimed

Sources: [47 USC 227 — Restrictions on use of telephone equipment](https://www.govinfo.gov/content/pkg/USCODE-2024-title47/html/USCODE-2024-title47-chap5-subchapII-partI-sec227.htm).
