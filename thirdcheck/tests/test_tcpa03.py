"""Tests for the TCPA-03 practice population."""

import csv
import unittest
from collections import Counter
from pathlib import Path

from thirdcheck.app.procedure_runner import (
    PROCEDURE_SPECS,
    prepare_procedure_rows,
    run_procedure_batch,
    sample_csv_downloads,
)
from thirdcheck.workspace import read_table

ROOT = Path(__file__).resolve().parents[1]


class Tcpa03PracticeTests(unittest.TestCase):
    def test_practice_population_has_1000_rows_and_designed_findings(self):
        downloads = sample_csv_downloads("TCPA-03")
        self.assertEqual([item[1] for item in downloads], [
            "tcpa-03-communications.csv",
            "tcpa-03-campaigns.csv",
        ])
        spec = PROCEDURE_SPECS["TCPA-03"]
        _, communications = read_table(downloads[0][2], downloads[0][1])
        _, campaigns = read_table(downloads[1][2], downloads[1][1])
        self.assertEqual(len(communications), 1000)
        self.assertEqual(len({row["id"] for row in communications}), 1000)
        self.assertTrue(all(row["message_text"].strip() for row in communications))
        self.assertEqual(len(campaigns), 6)

        comm_rows = prepare_procedure_rows(
            communications,
            {key: key for key, _, _ in spec["primary_fields"] if key in communications[0]},
            spec["primary_fields"],
        )
        campaign_rows = prepare_procedure_rows(
            campaigns,
            {key: key for key, _, _ in spec["supporting_fields"] if key in campaigns[0]},
            spec["supporting_fields"],
        )
        output = run_procedure_batch(
            "TCPA-03",
            comm_rows,
            supporting_rows=campaign_rows,
            supporting_complete=True,
        )
        self.assertEqual(
            output["report"]["summary"],
            {
                "POTENTIAL_EXCEPTION": 38,
                "NO_EXCEPTION": 944,
                "INSUFFICIENT_DATA": 11,
                "REVIEW_REQUIRED": 7,
            },
        )
        reasons = Counter(
            row["reason"]
            for row in output["report"]["results"]
            if row["status"] != "NO_EXCEPTION"
        )
        self.assertTrue(any("Technology is missing" in reason for reason in reasons))
        self.assertTrue(any("CAMP-UNKNOWN" in reason for reason in reasons))
        self.assertTrue(any("pending" in reason for reason in reasons))

        with (ROOT / "thirdcheck/examples" / "tcpa-03-communications.csv").open(newline="", encoding="utf-8") as handle:
            self.assertEqual(sum(1 for _ in csv.DictReader(handle)), 1000)


if __name__ == "__main__":
    unittest.main()
