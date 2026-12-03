// SPDX-License-Identifier: MIT
// Copyright 2026 Ricardo Saraiva (UltimateMiSTer.com)
// Rumble routing follows the existing LLAPI input-player allocation.
module n64_llapi_rumble (
    input        CLK_50M,
    input        ENABLE,
    input  [1:0] N64_RUMBLE,
    input  [1:0] PORT_ACTIVE,
    output [1:0] LLAPI_RUMBLE
);
    // Synchronize the emulated player bits before selecting the physical port.
    // PORT_ACTIVE is derived from the driver's CLK_50M-domain status outputs.
    (* async_reg = "true", altera_attribute = "-name SYNCHRONIZER_IDENTIFICATION FORCED_IF_ASYNCHRONOUS" *)
    reg [1:0] rumble_meta = 2'b00;
    (* async_reg = "true", altera_attribute = "-name SYNCHRONIZER_IDENTIFICATION FORCED_IF_ASYNCHRONOUS" *)
    reg [1:0] rumble_sync = 2'b00;

    always @(posedge CLK_50M) begin
        if (!ENABLE) begin
            rumble_meta <= 2'b00;
            rumble_sync <= 2'b00;
        end else begin
            rumble_meta <= N64_RUMBLE;
            rumble_sync <= rumble_meta;
        end
    end

    assign LLAPI_RUMBLE[0] = ENABLE && PORT_ACTIVE[0] && rumble_sync[0];
    // A controller connected only to LLAPI P2 is the core's first player.
    assign LLAPI_RUMBLE[1] = ENABLE && PORT_ACTIVE[1] &&
                            (PORT_ACTIVE[0] ? rumble_sync[1] : rumble_sync[0]);
endmodule
