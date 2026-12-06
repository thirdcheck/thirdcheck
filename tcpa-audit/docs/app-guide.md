# Using the auditor workspace

Launch the app with `.venv/bin/python -m streamlit run streamlit_app.py` from the repository, then visit http://127.0.0.1:8501. Install the app extra first as described in the README. The app requires Python 3.11+; the core CLI still supports Python 3.9+.

## Walk through the sample

1. On **Overview**, click **Try sample bank data**. The app loads eight fictional communications and supporting histories, runs all five analytical checks, and opens **Results & review**.
2. Read **Results by analytical test**. Expect these results:

| Check | No exception | Potential exception | Missing evidence | Review needed |
|---|---:|---:|---:|---:|
| Prior consent evidence and timing | 6 | 1 | 0 | 1 |
| Contacts after effective suppression | 7 | 1 | 0 | 0 |
| National do-not-call screening | 6 | 1 | 1 | 0 |
| Registry snapshot freshness | 7 | 1 | 0 | 0 |
| Recipient-local contact hours | 6 | 1 | 1 | 0 |

There are five distinct contacts with potential exceptions, 40 test-contact results, and three results needing evidence or review. These counts are deliberately different: one contact is assessed by multiple tests.

3. In **Inspect & review**, use the filters and **Open a result** to read a reason, see its evidence references and inspect the contact with related records. Add **No exception detected** to the disposition filter to inspect clean results.
4. Enter a reviewer name, disposition and rationale, then **Save review note**. This leaves the analytical result unchanged. Changing a note appends another entry to the session's review history.
5. Open **Input evidence** to inspect the communication, consent, suppression and DNC tables.
6. Open **Workpapers & coverage** and download the ZIP. It contains the report, input, engagement details, results CSV, current review notes and the session's review history. The same screen lists unexecuted procedures.

## Explore the checklist

Choose **Audit checklist** in the sidebar. Search by a term, filter an audit area or show only checks ready to run. Each procedure shows its Method (Manual, Analytics, or AI-assisted analytics), steps, required evidence, applicability, source mapping and automation boundary. Download the full checklist for offline planning. This is a proposed 29-procedure program, not a verified exhaustive legal inventory.

## Supply your own evidence

1. In **Data workspace**, enter the organization and audit period and save the engagement. The period uses UTC contact dates. Contacts outside the period block execution; they are not silently removed.
2. Open **Upload / replace evidence**. Download blank templates or the fictional sample CSV tables to understand the structure.
3. Upload a CSV or Excel file for communication attempts and the available supporting tables. Excel reads the first worksheet and rejects formula cells; supply values and keep timestamp offsets and identifiers as text.
4. Open **Column mapping** for each file. Template column names match automatically. For different source headers, select the matching field. Unmapped facts remain missing; the app does not invent values or legal applicability.
5. Enter supported completeness declarations and an independent expected contact count with workpaper references. An absent supporting table does not become complete automatically.
6. Click **Load mapped evidence**. Inspect the normalized tables in **Current evidence**. A prepared JSON bundle can also be loaded through the other upload mode.
7. Choose **Run analytics**, review readiness and select checks. Missing supporting evidence produces unresolved results in the dependent checks. The engine continues to process all supplied contacts.
8. Click **Run selected checks**, then **View results**.

The legal pack currently supports January 6 through November 24, 2026. Unsupported event dates remain unresolved. See the legal notes before using the prototype for an engagement.

## Saving work and resetting

Data and notes are held in the current server-side session. A reload that establishes a new session, stopping the server or closing the session can lose work. Download the ZIP before leaving. There is no saved-engagement database or import of prior review history yet.

Loading other evidence, resetting the sample, changing engagement details or running again clears the previous results and notes. Navigate between screens freely without losing the current run. The download captures the exact input and engagement used for that run.

Reviewer names are typed labels in this prototype, not authenticated identities. The exported history is useful for a demonstration, but it is not a signed, tamper-evident audit trail.
