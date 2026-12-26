"""Tests for the dataset cleaner (dashboard/dataset.py).

Run from the dns-transport-bench folder, with Docker not needed:

    python3 -m unittest -v tests.test_dataset      (or simply `make test`)

These cover the rules the dashboard relies on: a bad row is reported and skipped
rather than failing the whole file, values are normalised, and deliberate variants
of the same domain survive while accidental duplicates do not.
"""
import os
import sys
import unittest

# The cleaner lives in dashboard/, which is not an installed package, so the repo
# root goes on the path before it is imported.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dashboard.dataset import clean_dataset

DEMO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "dashboard", "datasets", "five-minute-demo.csv")


class CleanDatasetTests(unittest.TestCase):
    def test_header_aliases_normalize_transport_and_runs(self):
        """Header aliases, punctuation, casing and a trailing dot are all accepted."""
        result = clean_dataset("Hostname;Repeats;DNS Type;Test Mode\nExample.COM.;200;DoH;warm\n")
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["rows"], [{
            "domain": "example.com", "runs": 200, "transport": "doh", "mode": "warm",
        }])

    def test_headerless_domain_list_and_duplicate_removal(self):
        """A plain one-domain-per-line file works, and repeats collapse to one row."""
        result = clean_dataset("Example.com\nexample.com.\n")
        self.assertEqual(result["rows"], [{
            "domain": "example.com", "runs": None, "transport": "", "mode": "",
        }])
        self.assertEqual(result["duplicates_removed"], 1)

    def test_headerless_rows_keep_optional_columns(self):
        """Without a header the columns are read as domain, runs, transport, mode."""
        result = clean_dataset("example.com,200,DoH,warm\n")
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["rows"], [{
            "domain": "example.com", "runs": 200, "transport": "doh", "mode": "warm",
        }])

    def test_explicit_mode_or_transport_variants_are_preserved(self):
        """The same domain may appear once per transport/mode: those are not duplicates."""
        result = clean_dataset(
            "domain,transport,mode\nexample.com,Do53,cold\nexample.com,DoH,cold\n"
            "example.com,DoH,warm\n"
        )
        self.assertEqual(result["errors"], [])
        self.assertEqual(len(result["rows"]), 3)

    def test_invalid_rows_report_errors_without_discarding_valid_rows(self):
        """One bad row is reported by line number and the good rows are still returned."""
        result = clean_dataset("domain,runs\nexample.com,2\nbad domain,3\n")
        self.assertEqual(len(result["rows"]), 1)
        self.assertEqual(result["errors"], ["row 3: invalid or empty domain"])

    def test_generic_type_column_accepts_cold_warm(self):
        """A "type" column holding cold/warm is read as the mode, not as a transport."""
        result = clean_dataset("domain,type\nexample.com,cold\n")
        self.assertEqual(result["rows"][0]["mode"], "cold")
        self.assertEqual(result["rows"][0]["transport"], "")

    def test_duplicates_with_only_one_explicit_variant_are_removed(self):
        """A blank row next to explicit variants is dropped; the variants are kept."""
        result = clean_dataset(
            "domain,transport,mode\nexample.com,,\nexample.com,Do53,cold\n"
            "example.com,DoH,cold\nexample.com,DoH,warm\nexample.com,DoH,warm\n"
        )
        self.assertEqual(len(result["rows"]), 3)
        self.assertEqual(result["duplicates_removed"], 2)

    def test_domain_order_is_preserved_when_variant_rows_are_grouped(self):
        """Rows keep the order the user wrote them in, even when grouped for de-duplication."""
        result = clean_dataset(
            "domain,transport\nexample.com,Do53\nwikipedia.org,\nexample.com,DoH\n"
        )
        self.assertEqual(
            [(row["domain"], row["transport"]) for row in result["rows"]],
            [("example.com", "classic"), ("wikipedia.org", ""), ("example.com", "doh")],
        )

    def test_row_without_a_domain_is_dropped_whatever_else_it_holds(self):
        """An empty domain drops the row even when runs and transport are filled in.

        This is the rule the dashboard's import follows: a row that does not say what
        to look up is useless, and guessing would run the wrong query.
        """
        result = clean_dataset("domain,runs,transport,mode\n,200,DoH,cold\nexample.com,,,\n")
        self.assertEqual([row["domain"] for row in result["rows"]], ["example.com"])
        self.assertEqual(result["errors"], ["row 2: invalid or empty domain"])

    def test_bad_row_in_the_middle_keeps_the_rows_after_it(self):
        """A typo in the middle must not lose the rest of the file."""
        result = clean_dataset("domain\nexample.com\nbad domain\nwikipedia.org\n")
        self.assertEqual([row["domain"] for row in result["rows"]], ["example.com", "wikipedia.org"])
        self.assertEqual(result["errors"], ["row 3: invalid or empty domain"])

    def test_repeat_count_outside_the_limit_is_reported(self):
        """The repeat count is bounded, so a mistyped 20000 does not start a huge run."""
        result = clean_dataset("domain,runs\nexample.com,5000\ngoogle.com,5\n")
        self.assertEqual([row["domain"] for row in result["rows"]], ["google.com"])
        self.assertEqual(result["errors"], ["row 2: runs must be between 1 and 1000"])

    def test_semicolon_file_without_headers(self):
        """Semicolon-separated files are detected and read positionally."""
        result = clean_dataset("example.com;10;DoT;cold\n")
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["rows"][0], {
            "domain": "example.com", "runs": 10, "transport": "dot", "mode": "cold",
        })

    def test_blank_lines_are_ignored(self):
        """Blank lines are not rows, so they are neither kept nor reported."""
        result = clean_dataset("domain\nexample.com\n\n\nwikipedia.org\n")
        self.assertEqual(len(result["rows"]), 2)
        self.assertEqual(result["errors"], [])

    def test_five_minute_demo_dataset_is_valid(self):
        """The shipped five-minute demo cleans with no errors and the shape it claims.

        A student runs this file as-is, so a typo in it would cost five minutes of
        measurement before anyone noticed. This pins the row count, the four
        transports, the five domains and the repeat count.
        """
        with open(DEMO, encoding="utf-8") as demo:
            result = clean_dataset(demo.read())
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["duplicates_removed"], 0)
        self.assertEqual(len(result["rows"]), 20)
        self.assertEqual(len({row["domain"] for row in result["rows"]}), 5)
        self.assertEqual({row["transport"] for row in result["rows"]}, {"classic", "dot", "doh", "doq"})
        self.assertEqual({row["runs"] for row in result["rows"]}, {280})


    def test_shipped_datasets_name_real_sites(self):
        """No built-in dataset may ship a placeholder domain.

        A placeholder resolves to nothing useful, so a demo run built on one measures
        the resolver's failure path instead of the transport.
        """
        folder = os.path.join(os.path.dirname(DEMO))
        for filename in sorted(os.listdir(folder)):
            if not filename.endswith(".csv"):
                continue
            with open(os.path.join(folder, filename), encoding="utf-8") as shipped:
                rows = clean_dataset(shipped.read())["rows"]
            for row in rows:
                self.assertFalse(row["domain"].startswith(("example.", "www.example.")),
                                 f"{filename} ships the placeholder {row['domain']}")


if __name__ == "__main__":
    unittest.main()
