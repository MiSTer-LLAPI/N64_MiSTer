# LLAPI rumble verification

Run these commands from the repository root:

```sh
python3 llapi/run_checks.py
python3 -m unittest discover -s llapi/tests -p test_build_gates.py -v
```

The serial tests require Icarus Verilog and `vvp` on `PATH`. They cover the
two-port integration, 50 Hz, 60 Hz and no-sync cases. The Python unit tests
exercise acceptance and rejection of timing evidence.

These digital checks do not replace compilation, timing analysis or physical
controller testing. See [the build guide](../BUILDING.md) and
[the integration notes](../README.md).
