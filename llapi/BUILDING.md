# Reproducible N64 LLAPI 1.2 rumble builds

The normal source branch is `feature/n64-llapi12-rumble`. The independent
Turbo source branch is `feature/n64-turbo-llapi12-rumble`. Each branch compiles
its own `N64` Quartus project. The inherited PLL, memory, SDC constraints and
fitter seeds are retained: normal seed 0, Turbo seed 10.

The build image is pinned to
`jotego/jtcore20@sha256:a0397645aeac483f90718c89e5fd491c4889db6e4202bcba7f7f7770e14beb6b`.
The script requires Quartus 20.1.1 Build 720 Lite Edition, a clean tracked
checkout, an exact source SHA and a fresh output directory.

1. `python3 llapi/run_checks.py` exercises the integration before compilation.
2. `python3 -m unittest discover -s llapi/tests -p test_build_gates.py -v`
   checks that missing, corrupt and failing timing evidence is rejected.
3. `python3 llapi/build_candidate.py --variant normal --output llapi-reports`
   compiles normal; use `--variant turbo` in the Turbo checkout.

`quartus_sh --flow compile N64` uses the project's inherited settings. Its
original reports are copied before a separate post-fit analysis runs:

```sh
quartus_sta N64 --multicorner=on --do_report_timing
```

The project historically sets `TIMEQUEST_MULTICORNER_ANALYSIS OFF`. The
additional command explicitly analyzes slow and fast operating corners,
without a new fit. Pre/post settings snapshots retain any tool changes,
including Quartus version metadata. The command-line options are
documented in the [Quartus Standard Timing Analyzer executable reference](https://docs.altera.com/r/docs/683068/18.1/intel-quartus-prime-standard-edition-user-guide/the-quartus_sta-executable).
Quartus STA 20.1.1 does not support `--write_settings_files`; that option must
not be passed to this executable.

Compiler and analyzer output streams live to the workflow log while its
exact merged output bytes are retained in the original log files. The
original compile reports are archived before their STA outputs are removed.
A failed additional STA command produces an explicit rejection receipt
with the command-log hash; it does not copy an old report into the
multicorner report directory. A successful command must create a new report.

Acceptance requires successful compilation and multicorner analysis, at
least three slow/fast Cyclone V corners, and complete finite nonnegative
setup, hold, recovery, removal and minimum-pulse-width values in every
reported corner. Every clock row is examined. Slack is located by its
column header rather than its position. The global worst-case messages
must also cover all five categories and contain no negative or nonfinite
values. Missing or unmeasured categories are not treated as passing.

`BUILD.json` identifies the source commit, run/attempt, image, fitter seed,
source hashes, pre/post settings and report hashes. `TIMING.json` contains
the measured slacks and exact acceptance errors. Raw reports from both
analyses are retained. The candidate artifact contains the RBF only when
every gate passes. A compiled RBF that fails acceptance is retained under
`experimental/`, with `EXPERIMENTAL` in its filename and a clear rejection
notice; the workflow still fails. Neither path implies hardware validation.

The workflow only produces artifacts. Any separately authorized publication
to the Enhanced Experimental distribution must preserve the exact source
and binary identities, measured timings and pending hardware status.

This gate assesses paths and clocks covered by the inherited timing
constraints. It does not certify external adapter electrical behavior or
replace physical controller and game testing.
