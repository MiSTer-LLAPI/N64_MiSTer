`timescale 1ns/1ps
// SPDX-License-Identifier: MIT
// Copyright 2026 Ricardo Saraiva (UltimateMiSTer.com)

// Small LLAPI adapter model. Commands are decoded from the two open-drain
// wires; no driver state is forced or used to manufacture a passing reply.
module rumble_adapter #(
    parameter integer PORT = 0,
    parameter [7:0] CONTROLLER_TYPE = 19
) (
    input wire CLK,
    input wire ENABLE,
    input wire PRESENT,
    input wire HOST_LATCH,
    input wire HOST_DATA,
    output reg LATCH_RELEASE = 1,
    output reg DATA_RELEASE = 1
);
    integer frames = 0;
    integer polls = 0;
    integer statuses = 0;
    integer valid_reports = 0;
    integer modes = 0;
    integer jolts = 0;
    integer last_jolt_report = 0;
    reg [7:0] command;
    reg [7:0] bytes [0:12];

    task ticks(input integer n);
        repeat (n) @(negedge CLK);
    endtask

    task send_reply(input integer n);
        begin : response
            LATCH_RELEASE = 0;
            DATA_RELEASE = 1;
            ticks(100);
            for (integer i = 0; i < n; i = i + 1) begin
                for (integer b = 0; b < 8; b = b + 1) begin
                    if (!ENABLE) begin
                        LATCH_RELEASE = 1; DATA_RELEASE = 1;
                        disable response;
                    end
                    DATA_RELEASE = 1; ticks(109);
                    DATA_RELEASE = ~bytes[i][b]; ticks(115);
                end
                DATA_RELEASE = 1; ticks(49);
                DATA_RELEASE = 0; ticks(50);
            end
            LATCH_RELEASE = 1;
            DATA_RELEASE = 1;
        end
    endtask

    always @(negedge ENABLE) begin
        LATCH_RELEASE = 1;
        DATA_RELEASE = 1;
    end

    initial forever begin : adapter_frame
        @(negedge HOST_LATCH);
        frames = frames + 1;
        ticks(251);
        if (!ENABLE) disable adapter_frame;
        for (integer bit_index = 0; bit_index < 8; bit_index = bit_index + 1) begin
            if (!ENABLE) disable adapter_frame;
            command[bit_index] = ~HOST_DATA;
            if (bit_index < 7) ticks(224);
        end
        if (!ENABLE) disable adapter_frame;
        @(posedge HOST_LATCH);
        ticks(180);
        if (!ENABLE) disable adapter_frame;
        case (command)
            8'h00: begin
                polls = polls + 1;
                LATCH_RELEASE = 0; DATA_RELEASE = 0;
                ticks(200);
                LATCH_RELEASE = 1; DATA_RELEASE = 1;
            end
            8'h01: begin
                statuses = statuses + 1;
                bytes[0] = PRESENT ? CONTROLLER_TYPE : 0;
                bytes[1] = 8'h21 + PORT;
                bytes[2] = 8'h42 + PORT;
                bytes[3] = 8'h80 + PORT;
                for (integer a = 4; a < 10; a = a + 1) bytes[a] = 128;
                bytes[4] = 8'h70 + PORT;
                bytes[5] = 8'h90 + PORT;
                bytes[10] = 0; bytes[11] = 0; bytes[12] = 8;
                send_reply(13);
                if (ENABLE && bytes[0] != 0) valid_reports = valid_reports + 1;
            end
            8'h21: begin
                modes = modes + 1;
                bytes[0] = 0;
                send_reply(1);
            end
            8'h1a: begin
                // Verify fairness at adapter pins, including continuously
                // asserted CMD_VALID and poll deadlines. This counter records
                // complete emitted replies, while check_inputs verifies driver
                // publication of their type/buttons/axes independently.
                if (valid_reports <= last_jolt_report)
                    $fatal(1, "port %0d: second jolt without a new complete status", PORT + 1);
                last_jolt_report = valid_reports;
                jolts = jolts + 1;
            end
            default: $fatal(1, "port %0d: unexpected command %02h", PORT + 1, command);
        endcase
    end
endmodule

module n64_rumble_tb;
    parameter integer FRAME_TICKS = 100000;
    parameter integer SCHEDULE_ONLY = 0;
    reg clk = 0;
    reg enable = 0;
    reg frame_sync = 0;
    reg [1:0] present = 2'b11;
    reg [1:0] game_rumble = 0;
    wire [1:0] host_latch, host_data, adapter_latch, adapter_data;
    wire [1:0] latch_bus = host_latch & adapter_latch;
    wire [1:0] data_bus = host_data & adapter_data;
    wire [1:0] linked;
    wire [1:0] port_active;
    wire [1:0] rumble_request;
    wire [7:0] kind1, kind2, modes1, modes2;
    wire [31:0] buttons1, buttons2;
    wire [71:0] analog1, analog2;
    integer j1, j2, s1, s2, f1, f2, m1, m2;

    always #10 clk = ~clk;
    task ticks(input integer n);
        repeat (n) @(negedge clk);
    endtask

    // Same port-selection predicate as N64.sv, driven by real transport data.
    assign port_active[0] = linked[0] && (|kind1) && !(&kind1);
    assign port_active[1] = linked[1] && (|kind2) && !(&kind2);

    n64_llapi_rumble routing (
        .CLK_50M(clk), .ENABLE(enable), .N64_RUMBLE(game_rumble),
        .PORT_ACTIVE(port_active), .LLAPI_RUMBLE(rumble_request)
    );

    LLAPI llapi1 (
        .CLK_50M(clk), .ENABLE(enable), .LLAPI_SYNC(frame_sync),
        .IO_LATCH_IN(latch_bus[0]), .IO_LATCH_OUT(host_latch[0]),
        .IO_DATA_IN(data_bus[0]), .IO_DATA_OUT(host_data[0]),
        .LLAPI_EN(linked[0]), .LLAPI_TYPE(kind1), .LLAPI_MODES(modes1),
        .LLAPI_BUTTONS(buttons1), .LLAPI_ANALOG(analog1),
        .N64_RUMBLE(rumble_request[0])
    );
    LLAPI llapi2 (
        .CLK_50M(clk), .ENABLE(enable), .LLAPI_SYNC(frame_sync),
        .IO_LATCH_IN(latch_bus[1]), .IO_LATCH_OUT(host_latch[1]),
        .IO_DATA_IN(data_bus[1]), .IO_DATA_OUT(host_data[1]),
        .LLAPI_EN(linked[1]), .LLAPI_TYPE(kind2), .LLAPI_MODES(modes2),
        .LLAPI_BUTTONS(buttons2), .LLAPI_ANALOG(analog2),
        .N64_RUMBLE(rumble_request[1])
    );
    rumble_adapter #(.PORT(0), .CONTROLLER_TYPE(19)) adapter1 (
        .CLK(clk), .ENABLE(enable), .PRESENT(present[0]),
        .HOST_LATCH(host_latch[0]), .HOST_DATA(host_data[0]),
        .LATCH_RELEASE(adapter_latch[0]), .DATA_RELEASE(adapter_data[0])
    );
    rumble_adapter #(.PORT(1), .CONTROLLER_TYPE(12)) adapter2 (
        .CLK(clk), .ENABLE(enable), .PRESENT(present[1]),
        .HOST_LATCH(host_latch[1]), .HOST_DATA(host_data[1]),
        .LATCH_RELEASE(adapter_latch[1]), .DATA_RELEASE(adapter_data[1])
    );

    initial forever begin
        if (FRAME_TICKS > 0) begin
            ticks(FRAME_TICKS - 5);
            frame_sync = 1;
            ticks(5);
            frame_sync = 0;
        end else ticks(10000);
    end

    task check_inputs;
        begin
            if (kind1 !== 19 || buttons1 !== 32'h00804221 ||
                analog1 !== 72'h080000808080809070)
                $fatal(1, "P1 input changed by rumble: type=%h buttons=%h analog=%h", kind1, buttons1, analog1);
            if (kind2 !== 12 || buttons2 !== 32'h00814322 ||
                analog2 !== 72'h080000808080809171)
                $fatal(1, "P2 input changed by rumble: type=%h buttons=%h analog=%h", kind2, buttons2, analog2);
        end
    endtask

    task wait_reports(input integer count);
        integer before1, before2;
        begin
            before1 = adapter1.statuses; before2 = adapter2.statuses;
            wait (adapter1.statuses >= before1 + count && adapter2.statuses >= before2 + count);
            ticks(27000); // Finish final 13-byte reply and snapshot publication.
        end
    endtask

    // Digital two-stage latency check; not analog metastability/placement proof.
    task set_rumble_checked(input [1:0] value);
        reg [1:0] old_request;
        begin
            old_request = rumble_request;
            @(negedge clk); #3; game_rumble = value;
            @(posedge clk); #1;
            if (rumble_request !== old_request)
                $fatal(1, "rumble bypassed the second synchronizer stage");
            @(posedge clk); #1;
            if (rumble_request !== value)
                $fatal(1, "two active ports did not receive independently synchronized rumble");
        end
    endtask

    initial begin
        ticks(6);
        if (rumble_request !== 0 || host_latch !== 2'b11 || host_data !== 2'b11)
            $fatal(1, "disabled power-up did not release pins and rumble");
        enable = 1;
        if (SCHEDULE_ONLY) begin
            game_rumble = 2'b11;
            ticks(FRAME_TICKS > 0 ? 3 * FRAME_TICKS + 50000 : 4 * 350000);
            if (adapter1.valid_reports < 3 || adapter2.valid_reports < 3 ||
                adapter1.jolts < 2 || adapter2.jolts < 2)
                $fatal(1, "poll/rumble starvation at frame_ticks=%0d reports=%0d/%0d jolts=%0d/%0d",
                    FRAME_TICKS, adapter1.valid_reports, adapter2.valid_reports, adapter1.jolts, adapter2.jolts);
            if (adapter1.modes != 1 || adapter2.modes != 1)
                $fatal(1, "initial mode discovery not completed exactly once per connection");
            check_inputs();
            $display("PASS scheduler frame_ticks=%0d: reports=%0d/%0d jolts=%0d/%0d modes=%0d/%0d; each jolt followed a fresh report",
                FRAME_TICKS, adapter1.valid_reports, adapter2.valid_reports, adapter1.jolts, adapter2.jolts,
                adapter1.modes, adapter2.modes);
            $finish;
        end

        wait (port_active == 2'b11 && adapter1.modes == 1 && adapter2.modes == 1);
        wait_reports(2);
        check_inputs();
        if (adapter1.jolts || adapter2.jolts) $fatal(1, "rumble command while game rumble is off");

        // P1 and P2 can vibrate independently.
        j1 = adapter1.jolts; j2 = adapter2.jolts;
        set_rumble_checked(2'b01);
        wait (adapter1.jolts >= j1 + 3);
        if (adapter2.jolts != j2) $fatal(1, "P1 rumble leaked to P2");
        check_inputs();
        set_rumble_checked(2'b10);
        ticks(6000); // Allow a command accepted before the falling edge to finish.
        j1 = adapter1.jolts; j2 = adapter2.jolts;
        wait (adapter2.jolts >= j2 + 3);
        if (adapter1.jolts != j1) $fatal(1, "P1 continued rumble after falling edge");
        check_inputs();

        // Both ports continuously request jolts. Wire models enforce one
        // jolt per newly completed status, so this also tests poll fairness.
        set_rumble_checked(2'b11);
        j1 = adapter1.jolts; j2 = adapter2.jolts;
        s1 = adapter1.statuses; s2 = adapter2.statuses;
        wait (adapter1.jolts >= j1 + 3 && adapter2.jolts >= j2 + 3);
        if (adapter1.statuses <= s1 || adapter2.statuses <= s2)
            $fatal(1, "continuous rumble starved controller polling");
        check_inputs();

        set_rumble_checked(2'b00);
        ticks(6000);
        j1 = adapter1.jolts; j2 = adapter2.jolts;
        wait_reports(2);
        if (adapter1.jolts != j1 || adapter2.jolts != j2)
            $fatal(1, "new rumble after both source levels fell");

        // A type-zero report models a controller removed from its adapter.
        // When P1 is absent, physical P2 becomes emulated player 1.
        present = 2'b10;
        wait (port_active == 2'b10);
        ticks(20);
        if (kind1 !== 0 || buttons1 !== 0 || analog1 !== 72'h080000808080808080)
            $fatal(1, "removed P1 did not become neutral");
        game_rumble = 2'b01;
        ticks(5);
        if (rumble_request !== 2'b10)
            $fatal(1, "P2-only connection did not receive player-1 rumble");
        j1 = adapter1.jolts; j2 = adapter2.jolts;
        wait (adapter2.jolts >= j2 + 3);
        if (adapter1.jolts != j1) $fatal(1, "absent P1 received rumble");

        // Emulated player 2 must not vibrate P2 when P2 is the only port.
        game_rumble = 2'b10;
        ticks(6000);
        if (rumble_request !== 0) $fatal(1, "P2-only connection retained player-2 mapping");
        j1 = adapter1.jolts; j2 = adapter2.jolts;
        wait_reports(2);
        if (adapter1.jolts != j1 || adapter2.jolts != j2)
            $fatal(1, "wrong-player rumble after P2-only promotion");

        // Reconnecting P1 restores separate physical-player assignments.
        game_rumble = 0;
        m1 = adapter1.modes;
        present = 2'b11;
        wait (port_active == 2'b11 && adapter1.modes > m1);
        wait_reports(1);
        check_inputs();
        j1 = adapter1.jolts; j2 = adapter2.jolts;
        set_rumble_checked(2'b10);
        wait (adapter2.jolts >= j2 + 2);
        if (adapter1.jolts != j1) $fatal(1, "P1 reconnect corrupted rumble assignment");

        // OSD disables the real drivers and holds both open-drain lines released.
        set_rumble_checked(2'b11);
        wait (adapter1.jolts > j1);
        @(negedge clk); enable = 0;
        ticks(6000);
        if (rumble_request !== 0 || host_latch !== 2'b11 || host_data !== 2'b11)
            $fatal(1, "OSD disable failed to release host pins and requests");
        f1 = adapter1.frames; f2 = adapter2.frames;
        j1 = adapter1.jolts; j2 = adapter2.jolts;
        ticks(50000);
        if (adapter1.frames != f1 || adapter2.frames != f2 ||
            adapter1.jolts != j1 || adapter2.jolts != j2)
            $fatal(1, "serial traffic while both ports disabled");

        // Clearing game feedback while disabled must not replay old commands.
        game_rumble = 0;
        m1 = adapter1.modes; m2 = adapter2.modes;
        enable = 1;
        wait (port_active == 2'b11 && adapter1.modes > m1 && adapter2.modes > m2);
        wait_reports(2);
        check_inputs();
        if (adapter1.jolts != j1 || adapter2.jolts != j2)
            $fatal(1, "stale rumble replayed after OSD restart");

        // No valid physical ports: neither source rumble bit can request a jolt.
        present = 0;
        wait (port_active == 0);
        game_rumble = 2'b11;
        ticks(6000);
        if (rumble_request !== 0 || buttons1 !== 0 || buttons2 !== 0 ||
            analog1 !== 72'h080000808080808080 || analog2 !== 72'h080000808080808080)
            $fatal(1, "absent ports are not neutral or requested rumble");
        j1 = adapter1.jolts; j2 = adapter2.jolts;
        wait_reports(2);
        if (adapter1.jolts != j1 || adapter2.jolts != j2)
            $fatal(1, "rumble transmitted with no valid controller");

        $display("PASS two-port integration: reports=%0d/%0d jolts=%0d/%0d; routing, reconnect, disable, inputs and polling fairness",
            adapter1.valid_reports, adapter2.valid_reports, adapter1.jolts, adapter2.jolts);
        $finish;
    end

    initial begin
        ticks(12000000);
        $fatal(1, "bounded test timeout active=%b reports=%0d/%0d modes=%0d/%0d jolts=%0d/%0d",
            port_active, adapter1.valid_reports, adapter2.valid_reports, adapter1.modes,
            adapter2.modes, adapter1.jolts, adapter2.jolts);
    end
endmodule
