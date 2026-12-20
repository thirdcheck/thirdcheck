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
| `tcpa-03-communications.csv` | 1,000 outbound communications with message text, recorded purpose, technology, campaign, and reviewed purpose label |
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

Earlier practice files are in `archive/`. Procedures that do not yet have a replacement continue to download their archived practice files until that procedure is replaced.
