#!/usr/bin/env python3
"""Run source-provenance checks and the actual two-port serial rumble model."""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DRIVER_SHA256 = "b03acafd0f92f50ce86f5c838a8c5bf5f6a4474bab43e2cb3181b28a9aadaf02"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def source_checks() -> None:
    driver = ROOT / "rtl/llapi_enhanced.sv"
    require(hashlib.sha256(driver.read_bytes()).hexdigest() == DRIVER_SHA256,
            "LLAPI Enhanced 1.2 transport differs from the pinned upstream source")
    source = (ROOT / "N64.sv").read_text()
    require(source.count(".LLAPI_SYNC(VBlank)") == 2,
            "Both LLAPI ports must use the actual VBlank signal")
    require(not re.search(r"\.LLAPI_SYNC\(\s*vblank\s*\)", source),
            "Undeclared legacy vblank signal remains connected")
    require(source.count(".N64_RUMBLE(rumble[1:0])") == 1 and
            source.count(".PORT_ACTIVE({use_llapi2, use_llapi})") == 1 and
            source.count(".LLAPI_RUMBLE(llapi_rumble_request)") == 1,
            "N64 rumble router is not connected to the existing player allocation")
    for port in (0, 1):
        require(source.count(f".N64_RUMBLE(llapi_rumble_request[{port}])") == 1,
                f"Physical LLAPI port {port + 1} has no unique rumble request")
    qip = (ROOT / "files.qip").read_text()
    for name in ("rtl/llapi.sv", "rtl/llapi_enhanced.sv", "rtl/n64_llapi_rumble.sv"):
        require(qip.count(f"SYSTEMVERILOG_FILE {name}") == 1,
                f"Quartus source list must contain {name} exactly once")
    qsf = (ROOT / "N64.qsf").read_text()
    require(not re.search(r"ENABLE_SIGNALTAP\s+ON|USE_SIGNALTAP_FILE|SLD_NODE", qsf),
            "PR debug instrumentation must not enter the rumble build")
    print("PASS source integration and exact LLAPI Enhanced 1.2 SHA-256", flush=True)


def main() -> int:
    source_checks()
    compiler = shutil.which("iverilog")
    runtime = shutil.which("vvp")
    require(compiler is not None and runtime is not None,
            "Icarus Verilog and vvp are required; add their bin directory to PATH")
    cases = (
        ("two-port-integration", 100000, 0),
        ("60Hz-continuous-rumble", 833333, 1),
        ("50Hz-continuous-rumble", 1000000, 1),
        ("no-sync-fallback", 0, 1),
    )
    sources = [ROOT / path for path in (
        "rtl/llapi_enhanced.sv", "rtl/llapi.sv", "rtl/n64_llapi_rumble.sv",
        "llapi/tests/n64_rumble_tb.sv",
    )]
    with tempfile.TemporaryDirectory(prefix="n64-rumble-checks-") as temporary:
        for name, ticks, schedule_only in cases:
            output = Path(temporary) / f"{name}.vvp"
            command = [compiler, "-g2012", "-s", "n64_rumble_tb",
                       f"-Pn64_rumble_tb.FRAME_TICKS={ticks}",
                       f"-Pn64_rumble_tb.SCHEDULE_ONLY={schedule_only}",
                       "-o", str(output), *map(str, sources)]
            print(f"RUN {name}", flush=True)
            subprocess.run(command, cwd=ROOT, check=True, timeout=60)
            subprocess.run([runtime, "-N", str(output)], cwd=ROOT, check=True, timeout=180)
    print("PASS all four N64 LLAPI rumble simulations; hardware behavior remains untested", flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        raise SystemExit(1)
