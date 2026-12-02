"""Regression tests for production telemetry aggregation."""
import json
import os
import tempfile
import unittest

from scripts.production_telemetry_report import build_report, summarize_stage_timings


class ProductionTelemetryReportTests(unittest.TestCase):
    def test_stage_summary_reports_total_mean_and_percentiles(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "stages.jsonl")
            with open(path, "w", encoding="utf-8") as handle:
                for value in (1, 2, 3, 4, 100):
                    handle.write(json.dumps({"stage": "encode", "duration_seconds": value}) + "\n")
            result = summarize_stage_timings(path)
        stage = result["stages"][0]
        self.assertEqual(stage["count"], 5)
        self.assertEqual(stage["total_seconds"], 110.0)
        self.assertEqual(stage["mean_seconds"], 22.0)
        self.assertEqual(stage["p50_seconds"], 3.0)
        self.assertEqual(stage["p95_seconds"], 100.0)

    def test_stage_summary_separates_pipeline_outcomes_and_slowest_stages(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "stages.jsonl")
            rows = [
                {"stage": "encode", "duration_seconds": 5, "pipeline": "daily", "details": {"outcome": "passed"}},
                {"stage": "encode", "duration_seconds": 9, "pipeline": "story", "details": {"outcome": "failed"}},
                {"stage": "download", "duration_seconds": 2, "pipeline": "daily", "details": {"outcome": "passed"}},
            ]
            with open(path, "w", encoding="utf-8") as handle:
                for row in rows:
                    handle.write(json.dumps(row) + "\\n")
            result = summarize_stage_timings(path)
        self.assertEqual(len(result["by_pipeline"]), 3)
        encode = next(item for item in result["outcomes"] if item["stage"] == "encode")
        self.assertEqual(encode["passed"], 1)
        self.assertEqual(encode["failed"], 1)
        self.assertEqual(result["slowest_stages"][0]["stage"], "encode")

    def test_report_counts_malformed_records_and_aggregates_ai_outcomes(self):
        with tempfile.TemporaryDirectory() as directory:
            stages = os.path.join(directory, "stages.jsonl")
            ai = os.path.join(directory, "ai.jsonl")
            with open(stages, "w", encoding="utf-8") as handle:
                handle.write("not-json\n")
            with open(ai, "w", encoding="utf-8") as handle:
                handle.write(json.dumps({"provider": "copilot", "outcome": "success", "duration_seconds": 12}) + "\n")
                handle.write(json.dumps({"provider": "gemini", "outcome": "error", "duration_seconds": 3}) + "\n")
            report = build_report(stages, ai)
        self.assertEqual(report["stage_timings"]["malformed_record_count"], 1)
        providers = {row["provider"]: row for row in report["ai_provider_usage"]["providers"]}
        self.assertEqual(providers["copilot"]["successes"], 1)
        self.assertEqual(providers["gemini"]["failures"], 1)

    def test_missing_inputs_are_reported_as_unavailable_not_as_zero_performance(self):
        with tempfile.TemporaryDirectory() as directory:
            report = build_report(os.path.join(directory, "missing-stage"), os.path.join(directory, "missing-ai"))
        self.assertFalse(report["stage_timings"]["available"])
        self.assertFalse(report["ai_provider_usage"]["available"])
        self.assertEqual(report["stage_timings"]["stages"], [])


if __name__ == "__main__":
    unittest.main()
