#!/usr/bin/env python3
"""Compile N64 without changing fit settings and retain multicorner evidence."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_TIMING = ("setup", "hold", "recovery", "removal", "minimum pulse width")
BRANCHES = {
    "normal": "feature/n64-llapi12-rumble",
    "turbo": "feature/n64-turbo-llapi12-rumble",
}
REPORT_SUFFIXES = {".rpt", ".summary", ".smsg", ".done", ".pin"}
DRIVER_SHA256 = "b03acafd0f92f50ce86f5c838a8c5bf5f6a4474bab43e2cb3181b28a9aadaf02"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")


def finite_number(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"Non-finite timing value: {value}")
    return number


def parse_timing(raw: str) -> dict:
    """Reject absent, incomplete, non-finite, or negative multicorner evidence.

    Read all clock rows in every operating-corner summary. Quartus 20.1 uses
    Clock / Slack / End Point TNS column order, so locate Slack by its header.
    Independently require the five global worst-case summaries.
    """
    result = {"accepted": False, "required_categories": list(REQUIRED_TIMING),
              "corners": {}, "all_global_summary_rows": [], "errors": []}
    try:
        globals_ = [(kind.lower().strip(), finite_number(number))
                    for kind, number in re.findall(
                        r"Worst-case ([A-Za-z ]+?) slack is\s+(\S+)", raw,
                        re.IGNORECASE)]
        result["all_global_summary_rows"] = globals_
        result["global_worst_slack_ns"] = {
            kind: min(value for name, value in globals_ if name == kind)
            for kind in REQUIRED_TIMING if any(name == kind for name, _ in globals_)}
        for kind, number in globals_:
            if number < 0:
                result["errors"].append(f"Global {kind} slack {number:.3f} ns")
        missing = set(REQUIRED_TIMING) - {kind for kind, _ in globals_}
        if missing:
            raise ValueError(f"Missing global timing categories: {sorted(missing)}")
        if not re.search(r"^\s*;\s*Multicorner Timing Analysis Summary\s*;\s*$",
                         raw, re.MULTILINE | re.IGNORECASE):
            raise ValueError("Missing multicorner timing analysis summary")
        current = None
        slack_column = None
        for line in raw.splitlines():
            if not line.lstrip().startswith(";"):
                continue
            cells = [part.strip() for part in line.strip().strip(";").split(";")]
            if len(cells) == 1:
                current = None
                slack_column = None
                match = re.fullmatch(
                    r"((?:Slow|Fast)\s+.+?\s+Model)\s+(.+)", cells[0], re.IGNORECASE)
                if match:
                    corner, panel = match.groups()
                    categories = result["corners"].setdefault(corner, {})
                    for kind in REQUIRED_TIMING:
                        if panel.lower() == kind + " summary":
                            if kind in categories:
                                raise ValueError(f"Duplicate {kind} table for {corner}")
                            categories[kind] = []
                            current = categories[kind]
                continue
            if current is None or not cells:
                continue
            headers = [cell.lower() for cell in cells]
            if "slack" in headers:
                if headers.count("slack") != 1:
                    raise ValueError("Ambiguous slack column in timing table")
                slack_column = headers.index("slack")
                continue
            if slack_column is None or slack_column >= len(cells):
                raise ValueError("Missing slack header or truncated timing table row")
            # A clock may have no paths, but a category still requires a
            # measured path to qualify for acceptance.
            if cells[slack_column].upper() == "N/A":
                continue
            current.append(finite_number(cells[slack_column]))
        corners = result["corners"]
        if len(corners) < 3 or not any(name.lower().startswith("fast ") for name in corners) \
                or not any(name.lower().startswith("slow ") for name in corners):
            raise ValueError("Expected at least three Cyclone V slow/fast operating corners")
        for corner, categories in corners.items():
            missing = set(REQUIRED_TIMING) - categories.keys()
            if missing:
                raise ValueError(f"Missing {sorted(missing)} tables for {corner}")
            for kind, values in categories.items():
                if not values:
                    raise ValueError(f"No finite path slacks for {corner}: {kind}")
                if min(values) < 0:
                    result["errors"].append(f"{corner}: {kind} slack {min(values):.3f} ns")
        result["worst_slack_ns"] = {
            kind: min([value for name, value in globals_ if name == kind]
                      + [value for categories in corners.values() for value in categories[kind]])
            for kind in REQUIRED_TIMING}
        result["accepted"] = not result["errors"]
    except (ValueError, TypeError) as exc:
        result["errors"].append(str(exc))
    return result


def timing_gate(report: Path, output: Path) -> bool:
    try:
        result = parse_timing(report.read_text(errors="replace"))
        result.update(report=report.name, report_sha256=sha256(report))
    except OSError as exc:
        result = {"accepted": False, "required_categories": list(REQUIRED_TIMING),
                  "report": report.name, "report_sha256": None, "errors": [str(exc)]}
    write_json(output, result)
    return result["accepted"]


def logged(command: list[str], destination: Path) -> int:
    print("Running: " + " ".join(command), flush=True)
    with destination.open("wb") as stream, subprocess.Popen(
            command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            bufsize=0) as process:
        # Preserve the exact merged output bytes while making progress visible
        # immediately in Actions, without waiting for Quartus to finish.
        for chunk in iter(lambda: process.stdout.read(65536), b""):
            stream.write(chunk)
            stream.flush()
            sys.stdout.buffer.write(chunk)
            sys.stdout.buffer.flush()
        returncode = process.wait()
    print(f"Exit {returncode}; log: {destination}", flush=True)
    return returncode


def tracked_files() -> list[Path]:
    names = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).split(b"\0")
    return [ROOT / os.fsdecode(name) for name in names if name]


def snapshot_settings(destination: Path) -> dict:
    paths = [p for p in tracked_files() if p.suffix in {".qsf", ".qpf", ".qip", ".sdc", ".tcl"}]
    paths += list(ROOT.glob("*_assignment_defaults.qdf"))
    if (ROOT / "build_id.v").is_file():
        paths.append(ROOT / "build_id.v")
    hashes = {}
    for source in paths:
        relative = source.relative_to(ROOT)
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        hashes[str(relative)] = sha256(target)
    return hashes


def archive_reports(output_dir: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    for source in output_dir.glob("N64.*"):
        if source.is_file() and source.suffix in REPORT_SUFFIXES:
            shutil.copyfile(source, destination / source.name)


def multicorner_timing(output_dir: Path, report_dir: Path) -> tuple[int, bool]:
    # The original compile reports have already been archived. Remove its STA
    # outputs so even a successful command cannot reuse stale timing evidence.
    for suffix in (".rpt", ".summary"):
        previous = output_dir / ("N64.sta" + suffix)
        if previous.is_file():
            previous.unlink()
    log = report_dir / "multicorner-sta.original.log"
    returncode = logged(
        ["quartus_sta", "N64", "--multicorner=on", "--do_report_timing"], log)
    if returncode:
        write_json(report_dir / "TIMING.json", {
            "accepted": False, "required_categories": list(REQUIRED_TIMING),
            "report": None, "report_sha256": None,
            "command_log": log.name, "command_log_sha256": sha256(log),
            "errors": [f"Multicorner STA exited with code {returncode}; see {log.name}. "
                       "No timing report from this failed analysis is accepted."],
        })
        return returncode, False
    archive_reports(output_dir, report_dir / "multicorner-reports")
    return returncode, timing_gate(
        report_dir / "multicorner-reports/N64.sta.rpt", report_dir / "TIMING.json")


def retain_binary(report_dir: Path, rbf: Path, info: dict) -> Path | None:
    if not info["compile_success"] or not rbf.is_file() or rbf.stat().st_size == 0:
        return None
    accepted = info["candidate_accepted"]
    destination = report_dir / ("candidate" if accepted else "experimental")
    destination.mkdir()
    prefix = "N64" if info["variant"] == "normal" else "N64_80MHz"
    suffix = "candidate" if accepted else "EXPERIMENTAL"
    name = f"{prefix}_LLAPI12_RUMBLE_{info['source_commit'][:8]}_{suffix}.rbf"
    shutil.copyfile(rbf, destination / name)
    info["compiled_rbf"] = {"name": name, "bytes": rbf.stat().st_size, "sha256": sha256(rbf)}
    if sha256(destination / name) != info["compiled_rbf"]["sha256"]:
        raise RuntimeError("Retained RBF differs from compiler output")
    status = ("Compilation and all five multicorner timing categories passed."
              if accepted else "This compiled binary failed acceptance or has incomplete timing evidence.")
    (destination / "README.md").write_text(
        f"# N64 {info['variant']} LLAPI 1.2 rumble — {suffix}\n\n"
        + status + "\n\nPhysical controller, adapter and game testing remains pending. "
        "Review BUILD.json, TIMING.json and the original reports for exact provenance and failures. "
        "The existing clock rates, fitter seed and source timing constraints are preserved. "
        "An additional post-fit analysis explicitly enables all operating corners. "
        "This workflow produces artifacts; it does not publish to the distribution repository.\n")
    for relative in ("LICENSE", "llapi/DRIVER_LICENSE.txt"):
        source = ROOT / relative
        if source.is_file():
            shutil.copyfile(source, destination / source.name)
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=BRANCHES, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report_dir = args.output.resolve() / args.variant
    if report_dir.exists():
        raise RuntimeError(f"A fresh report directory is required: {report_dir}")
    report_dir.mkdir(parents=True)
    output_dir = ROOT / "output_files"
    info = {"schema_version": 1, "variant": args.variant, "revision": "N64", "driver_version": "1.2",
            "started_at": datetime.now(timezone.utc).isoformat(),
            "source_commit": None, "run_id": os.environ.get("GITHUB_RUN_ID"),
            "run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
            "build_image": os.environ.get("BUILD_IMAGE"),
            "compile_success": False, "multicorner_sta_success": False,
            "five_category_timing_passed": False, "candidate_accepted": False,
            "hardware_validation": "pending", "publication": "not_performed",
            "analysis_note": "Original fit settings retained; post-fit STA explicitly enables multicorner analysis."}
    binary_dir = None
    try:
        info["source_commit"] = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        expected = os.environ.get("GITHUB_SHA")
        if expected and expected != info["source_commit"]:
            raise RuntimeError("Checked-out commit differs from the Actions source SHA")
        branch = os.environ.get("GITHUB_REF_NAME")
        if branch and branch != BRANCHES[args.variant]:
            raise RuntimeError("Variant does not match the branch being compiled")
        if subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT).strip():
            raise RuntimeError("Tracked source is dirty before compilation")
        if output_dir.exists() and list(output_dir.glob("N64.*")):
            raise RuntimeError("Stale N64 project outputs exist; use a clean checkout")
        if sha256(ROOT / "rtl/llapi_enhanced.sv") != DRIVER_SHA256:
            raise RuntimeError("LLAPI Enhanced 1.2 driver differs from the pinned source")
        info["driver_sha256"] = DRIVER_SHA256
        qsf = (ROOT / "N64.qsf").read_text()
        seeds = re.findall(r"(?im)^\s*set_global_assignment\s+-name\s+SEED\s+(\d+)\s*$", qsf)
        if len(seeds) != 1:
            raise RuntimeError(f"Cannot identify the inherited fitter seed: {seeds}")
        info["seed"] = int(seeds[0])
        info["inherited_multicorner_assignment"] = re.findall(
            r"(?im)^\s*set_global_assignment\s+-name\s+TIMEQUEST_MULTICORNER_ANALYSIS\s+(\S+)", qsf)
        info["source_files_sha256"] = {
            str(path.relative_to(ROOT)): sha256(path)
            for path in tracked_files() if path.is_file() and path.suffix != ".rbf"}
        info["precompile_settings_sha256"] = snapshot_settings(report_dir / "original-settings")
        version = subprocess.run(["quartus_sh", "--version"], cwd=ROOT, capture_output=True, text=True)
        version_text = version.stdout + version.stderr
        (report_dir / "quartus-version.original.log").write_text(version_text)
        if version.returncode or not re.search(r"20\.1\.1.*Build 720.*Lite Edition", version_text):
            raise RuntimeError("Expected Quartus 20.1.1 Build 720 Lite Edition")
        info["compile_returncode"] = logged(
            ["quartus_sh", "--flow", "compile", "N64"], report_dir / "compile.original.log")
        info["compile_success"] = info["compile_returncode"] == 0
        archive_reports(output_dir, report_dir / "compile-reports")
        if info["compile_success"]:
            # Analyze additional corners without refitting. Settings snapshots
            # retain any changes made by the tool, including version metadata.
            info["multicorner_sta_returncode"], info["five_category_timing_passed"] = multicorner_timing(
                output_dir, report_dir)
            info["multicorner_sta_success"] = info["multicorner_sta_returncode"] == 0
        info["postcompile_settings_sha256"] = snapshot_settings(report_dir / "compiled-settings")
        rbf = output_dir / "N64.rbf"
        if info["compile_success"] and (not rbf.is_file() or rbf.stat().st_size == 0):
            raise RuntimeError("Compiler completed but no nonempty N64 RBF was produced")
        info["candidate_accepted"] = bool(
            info["compile_success"] and info["multicorner_sta_success"]
            and info["five_category_timing_passed"] and rbf.is_file() and rbf.stat().st_size > 0)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        info["error"] = str(exc)
        info["candidate_accepted"] = False
    finally:
        try:
            binary_dir = retain_binary(report_dir, output_dir / "N64.rbf", info)
        except (OSError, RuntimeError, ValueError) as exc:
            info["binary_retention_error"] = str(exc)
            info["candidate_accepted"] = False
        info["finished_at"] = datetime.now(timezone.utc).isoformat()
        info["report_files_sha256"] = {str(path.relative_to(report_dir)): sha256(path)
                                       for path in report_dir.rglob("*") if path.is_file()}
        write_json(report_dir / "BUILD.json", info)
        if binary_dir:
            shutil.copyfile(report_dir / "BUILD.json", binary_dir / "BUILD.json")
            if (report_dir / "TIMING.json").is_file():
                shutil.copyfile(report_dir / "TIMING.json", binary_dir / "TIMING.json")
    print(json.dumps({key: value for key, value in info.items()
                      if not key.endswith("_sha256")}, indent=2, allow_nan=False), flush=True)
    return 0 if info["candidate_accepted"] else 1


if __name__ == "__main__":
    sys.exit(main())
