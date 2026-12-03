/* HDL implementation of Low-Latency API protocol
* 
* Copyright 2019 Jamie Dickson aka Kitrinx
* 
* Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
* documentation files (the "Software"), to deal in the Software without restriction, including without limitation
* the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software,
* and to permit persons to whom the Software is furnished to do so, subject to the following conditions:
* 
* The above copyright notice and this permission notice shall be included in all copies or substantial portions
* of the Software.
* 
* THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED
* TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL
* THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF
* CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS
* IN THE SOFTWARE.
*/

// N64 adapter for the unmodified LLAPI Enhanced 1.2 transport.
// Inspired by joshuaryoung's N64_MiSTer PR #1 (rumble).
// N64_RUMBLE is already synchronized/routed by n64_llapi_rumble.
// Refresh finite constant jolts while asserted. The driver accepts at most
// one auxiliary command per status report and retains polling priority.
module LLAPI
(
    input         CLK_50M,
    input         ENABLE,
    input         IO_LATCH_IN,
    output        IO_LATCH_OUT,
    input         IO_DATA_IN,
    output        IO_DATA_OUT,
    input         LLAPI_SYNC,
    output        LLAPI_EN,
    output [7:0]  LLAPI_TYPE,
    output [7:0]  LLAPI_MODES,
    output [31:0] LLAPI_BUTTONS,
    output [71:0] LLAPI_ANALOG,
    input         N64_RUMBLE
);

LLAPI_Enhanced #(
    .COMMAND_INTERFACE(1'b1)
) driver (
    .CLK_50M(CLK_50M),
    .ENABLE(ENABLE),
    .IO_LATCH_IN(IO_LATCH_IN),
    .IO_LATCH_OUT(IO_LATCH_OUT),
    .IO_DATA_IN(IO_DATA_IN),
    .IO_DATA_OUT(IO_DATA_OUT),
    .LLAPI_SYNC(LLAPI_SYNC),
    .LLAPI_EN(LLAPI_EN),
    .LLAPI_TYPE(LLAPI_TYPE),
    .LLAPI_MODES(LLAPI_MODES),
    .LLAPI_BUTTONS(LLAPI_BUTTONS),
    .LLAPI_ANALOG(LLAPI_ANALOG),
    .CMD_VALID(N64_RUMBLE),
    .CMD_OPCODE(8'h1A),
    .CMD_PAYLOAD(16'd0),
    .CMD_READY(),
    .CMD_DONE(),
    .CMD_ERROR(),
    .CMD_REPLY(),
    .CMD_REPLY_LENGTH(),
    .MODES_VALID(),
    .STATUS_VALID(),
    .STATUS_UPDATE(),
    .LINK_FAULT(),
    .FAULT_REASON(),
    .TYPE_CHANGED(),
    .LAST_FAULT_REASON(),
    .CMD_RAW(1'b0),
    .CMD_TX_LENGTH(5'd0),
    .CMD_RX_LENGTH(4'd0),
    .CMD_TX_DATA(192'd0)
);
endmodule
