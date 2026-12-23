"""Auditor-facing explanations of test design, data sources and authority."""

import re

from .catalog import load_catalog

# These are potential organizational sources, not claims about a bank's systems.
SOURCES = {
    "01": "Legal entity register; product and campaign inventories; vendor register; legal applicability memo",
    "02": "Dialer and carrier exports; vendor delivery logs; warehouse extracts; independent source control totals",
    "03": "Campaign management system; dialer configuration; technical architecture; message templates and recordings",
    "04": "Consent management platform; CRM consent history; signed forms; dialer and SMS delivery logs",
    "05": "Web consent forms and version history; electronic signature platform; capture journey recordings",
    "06": "Lead vendor exports; original consent artifacts; acquisition records; vendor contracts",
    "07": "Inbound SMS gateway; call recordings; email and complaint inboxes; opt-out case management",
    "08": "Opt-out request logs; CRM case timestamps; suppression change logs; vendor acknowledgments",
    "09": "Dialer and SMS delivery logs; effective suppression history; request evidence",
    "10": "Historical national DNC screening outputs; registry versions; permission and exception workpapers",
    "11": "Registry acquisition logs; screening platform version history; communication timestamps",
    "12": "Internal DNC register; deletion and migration logs; affiliated-entity mappings",
    "13": "Dialer or SMS initiation logs; historical customer-location evidence; timezone reference data",
    "14": "Delivered call recordings; approved scripts; callback routing records; controlled callback tests",
    "15": "IVR event logs; controlled test calls; recordings; suppression updates",
    "16": "Exemption register; residential call logs; message content; opt-out records",
    "17": "Bank notification platform; qualifying event records; number provenance; charging evidence; message content",
    "18": "Notification delivery logs; account tokens; fraud or servicing event identifiers; event timestamps",
    "19": "Notification opt-out logs; delivery queue history; vendor acknowledgments; subsequent message records",
    "20": "FCC RND query history and responses; consent dates; number ownership history; wrong-party complaints",
    "21": "Predictive dialer events; campaign definitions; answer classifications; agent connection timestamps; recordings",
    "22": "Dialer ring and disconnect logs; platform configurations; multiline business number groups",
    "23": "Fax transmission logs; delivered fax images; permission records; fax opt-out requests",
    "24": "Approved policies; learning management system; personnel role lists; interviews and walkthrough evidence",
    "25": "Procurement and vendor inventories; contracts; vendor communication exports; control reports; incident logs",
    "26": "Complaint and dispute case management; communication logs; remediation tracker; prior audit findings",
    "27": "Records retention schedules; artifact repositories; access and deletion logs; historical recovery evidence",
    "28": "Official legal publications; legal change register; jurisdiction matrix; counsel-approved interpretations",
    "29": "Audit workpapers; validated exceptions; management responses; reviewer sign-offs; corrective action tracker",
}
PARAGRAPHS = {
    "01": ["a", "c", "e", "f"],
    "04": ["a(1)", "a(2)", "a(3)", "f(9)"],
    "05": ["f(9)"],
    "06": ["f(9)"],
    "07": ["a(10)", "a(11)"],
    "08": ["a(10)", "d(3)"],
    "09": ["a(10)", "d(3)"],
    "10": ["c(2)", "e"],
    "11": ["c(2)(i)(D)"],
    "12": ["d(3)", "d(5)", "d(6)"],
    "13": ["c(1)", "e"],
    "14": ["b(1)", "b(2)", "d(4)"],
    "15": ["b(3)"],
    "16": ["a(3)"],
    "17": ["a(9)(iii)"],
    "18": ["a(9)(iii)(F)"],
    "19": ["a(9)(iii)(G)", "a(9)(iii)(H)"],
    "20": ["m"],
    "21": ["a(7)"],
    "22": ["a(5)", "a(6)"],
    "23": ["a(4)"],
    "24": ["c(2)(i)", "d(1)", "d(2)"],
    "25": ["d(3)"],
    "27": ["d(6)"],
}
METHODS = {
    "deterministic": "Analytics-led",
    "hybrid": "Analytics + procedural review",
    "manual": "Procedural / judgment-led",
}


def citations(test):
    """Link paragraph references to official text; preserve orders and decisions."""
    pack = load_catalog()
    number = test["id"].split("-")[1]
    links = []
    for paragraph in PARAGRAPHS.get(number, []):
        suffix = "".join(f"({part})" for part in re.findall(r"[^()]+", paragraph))
        links.append(
            (
                f"47 CFR 64.1200{suffix}",
                f"https://www.ecfr.gov/current/title-47/section-64.1200#p-64.1200{suffix}",
            )
        )
    for key in test["source_ids"]:
        if key == "CFR" and links:
            continue
        source = pack["sources"][key]
        links.append((source["title"], source["url"]))
    return links


def potential_sources(test):
    return SOURCES[test["id"].split("-")[1]].split("; ")
