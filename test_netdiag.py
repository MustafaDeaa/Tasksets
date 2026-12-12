import unittest

from netdiag import diagnose, stats
from report import find_events
from chart import build
from dashboard import parse_admin_page, router_model_from_version


class NetdiagTests(unittest.TestCase):
    def test_stats_counts_loss_and_slow_samples(self):
        result = stats([10, None, 50], 30)
        self.assertAlmostEqual(result["loss"], 100 / 3)
        self.assertAlmostEqual(result["bad"], 200 / 3)

    def test_diagnose_local_problem(self):
        self.assertTrue(diagnose([50] * 30, {"8.8.8.8": [10] * 30}, []).startswith("LOCAL"))

    def test_stats_handles_empty_window(self):
        self.assertEqual(stats([], 30), {"avg": 0, "jitter": 0, "loss": 0, "bad": 0})

    def test_events_tolerate_missing_values(self):
        rows = [{"time": f"2026-01-01T00:00:0{i}", "router": "1"} for i in range(3)]
        self.assertEqual(find_events(rows), [])

    def test_events_skip_rows_with_bad_time(self):
        rows = [
            {"time": "not-a-date", "router": "50", "8.8.8.8": "10", "1.1.1.1": "10", "dns_ok": ""}
            for _ in range(3)
        ]
        self.assertEqual(find_events(rows), [])

    def test_router_model_from_firmware_string(self):
        self.assertEqual(router_model_from_version("AX12v1_1.10.2_2026-04-29T01:55:34.470Z"), "AX12 (v1)")

    def test_parse_admin_page_reads_model_meta(self):
        html = '<meta name="version" content="AX12v1_1.10.2" /><title>Opening...</title>'
        info = parse_admin_page(html)
        self.assertIsNotNone(info)
        self.assertEqual(info["model"], "AX12 (v1)")
        self.assertIsNone(info["name"])

    def test_parse_admin_page_supports_model_meta(self):
        html = '<meta name="model" content="ZXHN H298A" /><title>ZTE Login</title>'
        self.assertEqual(parse_admin_page(html)["model"], "ZXHN H298A")

    def test_firmware_only_version_is_not_a_model(self):
        self.assertIsNone(router_model_from_version("1.0.4"))
        self.assertEqual(router_model_from_version("Archer C6v3_1.0"), "Archer C6 (v3)")

    def test_events_do_not_merge_different_kinds(self):
        rows = [
            {"time": f"2026-01-01T00:00:0{i}", "router": "50", "8.8.8.8": "10", "1.1.1.1": "10", "dns_ok": ""}
            for i in range(3)
        ] + [
            {"time": f"2026-01-01T00:00:0{i}", "router": "1", "8.8.8.8": "150", "1.1.1.1": "150", "dns_ok": ""}
            for i in range(3, 6)
        ]
        self.assertEqual(len(find_events(rows)), 2)

    def test_report_page_is_complete_html(self):
        rows = [
            {"time": f"2026-01-01T00:00:0{i}", "router": "1", "8.8.8.8": "10",
             "1.1.1.1": "10", "dns_ok": "True"}
            for i in range(3)
        ]
        html = build(rows).lower()
        for tag in ("<!doctype html>", "<html", "<head>", "</head>",
                    "<body>", "</body>", "</html>"):
            self.assertIn(tag, html)


if __name__ == "__main__":
    unittest.main()
