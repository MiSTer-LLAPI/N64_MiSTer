# N64 rumble with LLAPI Enhanced 1.2

This experimental integration adds rumble to the normal N64 and 80 MHz Turbo
cores. It ports the constant-jolt behavior from
[N64_MiSTer PR #1](https://github.com/MiSTer-LLAPI/N64_MiSTer/pull/1)
to the typed command interface of the unmodified Enhanced 1.2 transport.
The original PR's SignalTap configuration and historical RBF are not included.

## Source identity

- Normal base: `4123c3e4cb077effb039e246d6f7c31ee96c608c` (`main`).
- Turbo base: `571d85b3f635449eab5592a903251bda08dd3035` (`turbo`).
- Rumble reference: `7c36d1fbc2742741e54c7f9df9118b7465267579` (PR #1).
- Enhanced 1.2 source:
  [BlisSTer-LLAPI-Enhanced at 7f676a2](https://github.com/MiSTer-LLAPI/BlisSTer-LLAPI-Enhanced/tree/7f676a2b417509ed8cf44e21150960bd9e73a9b6).
- `rtl/llapi_enhanced.sv` SHA-256:
  `b03acafd0f92f50ce86f5c838a8c5bf5f6a4474bab43e2cb3181b28a9aadaf02`.

The transport and its license are retained verbatim. The adapter enables only
the typed command interface; raw commands and mode writes remain disabled.
The driver's automatic mode query, status polling and reconnect behavior use
their default settings.

## Rumble behavior

`rtl/n64_llapi_rumble.sv` synchronizes the two emulated rumble signals into the
50 MHz LLAPI domain and routes them using the existing controller allocation:

| Connected LLAPI controllers | Physical P1 receives | Physical P2 receives |
|---|---|---|
| P1 and P2 | Player 1 rumble | Player 2 rumble |
| P1 only | Player 1 rumble | Disabled |
| P2 only | Disabled | Player 1 rumble |
| Neither | Disabled | Disabled |

`rtl/llapi.sv` requests opcode `0x1A` (constant jolt) while the routed rumble
signal remains asserted. The Enhanced driver accepts at most one auxiliary
command per fresh status report and retains polling priority. No new jolt is
requested after the signal falls through the synchronizer; an already accepted
transaction may finish. There is no separate stop command. The finite jolt's
physical duration depends on adapter firmware and requires hardware testing.

Opening the OSD disables both drivers and clears the rumble synchronizers.
Closed or absent ports receive no requests. Both drivers now receive the core's
actual `VBlank` signal instead of the legacy undeclared lowercase `vblank`.

Existing button and analog mappings are preserved. Each variant keeps its own
PLL, clock constraints, SDRAM settings and fitter seed (normal 0, Turbo 10).
The Quartus 20 PLL selector forwards the existing Quartus 17 PLL bundle.

## Validation and use

Run `python3 llapi/run_checks.py` with Icarus Verilog and `vvp` on `PATH`.
The two-port serial model checks independent motors, P2-only promotion, P1
reconnection, two synchronization stages, OSD disable/restart, no stale command
replay, neutral absent controllers, continued status polling, and unchanged
button/analog reports. Separate cases exercise continuous rumble at 60 Hz,
50 Hz and without a sync signal. Commands are decoded on the simulated wires;
the tests do not force the driver's internal state.

See [BUILDING.md](BUILDING.md) for the pinned Quartus build, complete timing
gate, original reports and artifact identities. A passed digital simulation
does not establish FPGA timing or physical controller behavior. Distribution
builds belong in `_SNAC+LLAPI Enhanced/_Experimental` until hardware validation.

For physical testing, select the emulated Rumble Pak in the N64 menu and use a
rumble-capable controller/adapter. Check both players, P2 alone, release of
rumble, OSD entry/exit, core reset and disconnection/reconnection in a game that
uses the Rumble Pak. Test both normal and Turbo independently.

The inherited mixed USB/LLAPI rumble allocation is not corrected by this
change. The baseline's physical SNAC pin-routing block is commented out;
this integration does not establish SNAC operation. Physical N64 Rumble Pak,
PS2 motor behavior and mixed USB/LLAPI use remain unverified.
