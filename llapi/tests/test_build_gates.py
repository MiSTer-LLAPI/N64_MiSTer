"""A compiler exit code or one favorable corner cannot accept a build."""
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

SPEC = importlib.util.spec_from_file_location("n64_build_candidate", Path(__file__).parents[1] / "build_candidate.py")
BUILD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILD)

CORNERS = ("Slow 1100mV 100C Model", "Slow 1100mV -40C Model", "Fast 1100mV -40C Model")


def report():
    result = []
    for corner in CORNERS:
        for kind in BUILD.REQUIRED_TIMING:
            result += [f"; {corner} {kind.title()} Summary ;",
                       "+--------------------+", "; Clock ; Slack ; End Point TNS ;",
                       "+--------------------+", "; clock_a ; 0.125 ; 0.000 ;",
                       "; clock_b ; 0.250 ; 0.000 ;", "+--------------------+", ""]
    result += ["; Multicorner Timing Analysis Summary ;",
               "; Clock ; Setup ; Hold ; Recovery ; Removal ; Minimum Pulse Width ;",
               "; Worst-case Slack ; 0.125 ; 0.125 ; 0.125 ; 0.125 ; 0.125 ;"]
    result += [f"Info (332146): Worst-case {kind} slack is 0.125" for kind in BUILD.REQUIRED_TIMING]
    return "\n".join(result)


class TimingAcceptance(unittest.TestCase):
    def test_complete_zero_or_positive_report(self):
        self.assertTrue(BUILD.parse_timing(report())["accepted"])
        parsed = BUILD.parse_timing(report().replace("0.125", "0.000"))
        self.assertTrue(parsed["accepted"])
        self.assertEqual(len(parsed["corners"]), 3)
        self.assertEqual(parsed["worst_slack_ns"]["hold"], 0)

    def test_negative_value_in_last_corner_is_rejected(self):
        raw = report()
        marker = "; Fast 1100mV -40C Model Removal Summary ;"
        before, after = raw.split(marker)
        raw = before + marker + after.replace("; 0.250", "; -0.001", 1)
        parsed = BUILD.parse_timing(raw)
        self.assertFalse(parsed["accepted"])
        self.assertIn("removal slack -0.001", " ".join(parsed["errors"]))

    def test_incomplete_or_corrupt_evidence_is_rejected(self):
        base = report()
        cases = {
            "empty": "",
            "single_corner": base.replace("Fast 1100mV -40C Model", "Slow 1100mV 100C Model"),
            "missing_table": base.replace("Fast 1100mV -40C Model Hold Summary", "Fast 1100mV -40C Model Omitted Table"),
            "missing_global": base.replace("Worst-case removal slack", "Omitted removal slack"),
            "missing_multicorner": base.replace("Multicorner Timing Analysis Summary", "Unrelated Summary"),
            "negative_global": base.replace("Worst-case hold slack is 0.125", "Worst-case hold slack is -0.050"),
            "nan_table": base.replace("; 0.125", "; nan", 1),
            "infinite_table": base.replace("; 0.125", "; inf", 1),
            "invalid_table": base.replace("; 0.125", "; unknown", 1),
            "nan_global": base.replace("Worst-case hold slack is 0.125", "Worst-case hold slack is nan"),
            "no_measured_paths": base.replace("; 0.125", "; N/A").replace("; 0.250", "; N/A"),
            "missing_slack_header": base.replace("; Clock ; Slack ; End Point TNS ;", "; Clock ; Unknown ; End Point TNS ;", 1),
        }
        for label, raw in cases.items():
            with self.subTest(case=label):
                parsed = BUILD.parse_timing(raw)
                self.assertFalse(parsed["accepted"])
                self.assertTrue(parsed["errors"])
                json.dumps(parsed, allow_nan=False)

    def test_header_controls_slack_column(self):
        raw = report().replace("; Clock ; Slack ; End Point TNS ;", "; Slack ; End Point TNS ; Clock ;")
        raw = raw.replace("; clock_a ; 0.125 ; 0.000 ;", "; 0.125 ; 0.000 ; clock_a ;")
        raw = raw.replace("; clock_b ; 0.250 ; 0.000 ;", "; 0.250 ; 0.000 ; clock_b ;")
        self.assertTrue(BUILD.parse_timing(raw)["accepted"])

    def test_measured_failure_retained_with_missing_multicorner_evidence(self):
        raw = "\n".join(f"Worst-case {kind} slack is {value}" for kind, value in
                        zip(BUILD.REQUIRED_TIMING, (-11.734, .239, 1.266, .833, .427)))
        result = BUILD.parse_timing(raw)
        self.assertFalse(result["accepted"])
        self.assertIn("Global setup slack -11.734 ns", result["errors"])
        self.assertIn("Missing multicorner timing analysis summary", result["errors"])

    def test_absent_report_produces_rejection_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "TIMING.json"
            self.assertFalse(BUILD.timing_gate(root / "missing.sta.rpt", output))
            self.assertFalse(json.loads(output.read_text())["accepted"])

    def test_failed_sta_does_not_relabel_compile_report(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            outputs = root / "output_files"
            reports = root / "reports"
            outputs.mkdir()
            reports.mkdir()
            (outputs / "N64.sta.rpt").write_text(report())
            (outputs / "N64.sta.summary").write_text("previous compile")
            def failed(command, log):
                log.write_text("Error: analysis command failed\n")
                return 3
            with mock.patch.object(BUILD, "logged", side_effect=failed):
                self.assertEqual(BUILD.multicorner_timing(outputs, reports), (3, False))
            receipt = json.loads((reports / "TIMING.json").read_text())
            self.assertFalse(receipt["accepted"])
            self.assertIsNone(receipt["report"])
            self.assertIsNone(receipt["report_sha256"])
            self.assertTrue(receipt["errors"])
            self.assertEqual(receipt["command_log_sha256"], BUILD.sha256(reports / receipt["command_log"]))
            self.assertFalse((reports / "multicorner-reports").exists())

    def test_successful_sta_exit_cannot_reuse_old_report(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            outputs = root / "output_files"
            reports = root / "reports"
            outputs.mkdir()
            reports.mkdir()
            (outputs / "N64.sta.rpt").write_text(report())
            with mock.patch.object(BUILD, "logged", return_value=0):
                self.assertEqual(BUILD.multicorner_timing(outputs, reports), (0, False))
            self.assertFalse((reports / "multicorner-reports/N64.sta.rpt").exists())
            self.assertFalse(json.loads((reports / "TIMING.json").read_text())["accepted"])

    def test_raw_log_is_streamed_before_process_exit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            acknowledgement = root / "streamed"
            class LiveBuffer(io.BytesIO):
                def write(self, data):
                    if b"first\r\n" in data:
                        acknowledgement.touch()
                    return super().write(data)
            buffer = LiveBuffer()
            console = io.TextIOWrapper(buffer, encoding="utf-8", newline="")
            script = ("import os,pathlib,sys,time; "
                      "os.write(1,b'first\\r\\n'); "
                      "deadline=time.monotonic()+3\n"
                      "while not pathlib.Path(sys.argv[1]).exists():\n"
                      " if time.monotonic()>deadline: sys.exit(7)\n"
                      " time.sleep(.01)\n"
                      "os.write(2,b'second\\x00\\xff\\n'); sys.exit(3)\n")
            with mock.patch.object(sys, "stdout", console):
                code = BUILD.logged([sys.executable, "-c", script, str(acknowledgement)], root / "raw.log")
            observed = buffer.getvalue()
            console.detach()
            self.assertEqual(code, 3)
            expected = b"first\r\nsecond\x00\xff\n"
            self.assertEqual((root / "raw.log").read_bytes(), expected)
            self.assertIn(expected, observed)


if __name__ == "__main__":
    unittest.main()
