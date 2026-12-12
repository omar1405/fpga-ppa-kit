// -----------------------------------------------------------------------------
// stream_tb: clock, reset, stream source, stream sink and protocol monitor
// shared by the example testbenches. Plain Verilog-2005.
//
// The source replays the words of IN_FILE with random gaps. The sink applies
// random back-pressure, and can hold m_tready low for the first HOLD cycles to
// fill the block under test. Every transfer is logged with its cycle number:
//   XFER_FILE  one line per input transfer:   <cycle>
//   OUT_FILE   one line per output transfer:  <cycle> <data, hex>
// scripts/run_tests.py compares the logs against the Python model.
//
// Checked here: m_tvalid and s_tready are never unknown, m_tdata has no
// unknown bit while valid, a stalled output word stays valid and unchanged,
// and the block produces exactly NVEC output words.
//
// Parameters
//   SW, MW      widths of s_tdata and m_tdata
//   NVEC        number of input words (and of expected output words)
//   GAP_PCT     percentage of time the source idles
//   STALL_PCT   percentage of time the sink is not ready
//   BURST       gap and stall states last 1..BURST cycles
//   HOLD        cycles after reset with m_tready forced low
//   SEED        random seed
//   MAX_CYCLES  time-out
// -----------------------------------------------------------------------------
`timescale 1ns/1ps
module stream_tb #(
    parameter SW         = 8,
    parameter MW         = 8,
    parameter NVEC       = 16,
    parameter GAP_PCT    = 0,
    parameter STALL_PCT  = 0,
    parameter BURST      = 1,
    parameter HOLD       = 0,
    parameter SEED       = 1,
    parameter MAX_CYCLES = 100000,
    parameter IN_FILE    = "in.hex",
    parameter OUT_FILE   = "out.txt",
    parameter XFER_FILE  = "xfer.txt"
) (
    output reg           clk,
    output reg           rst,
    output reg  [SW-1:0] s_tdata,
    output reg           s_tvalid,
    input  wire          s_tready,
    input  wire [MW-1:0] m_tdata,
    input  wire          m_tvalid,
    output reg           m_tready
);
    reg [SW-1:0] vec [0:NVEC-1];

    integer seed;
    integer cycle;
    integer next_idx;          // next word to present
    integer got;               // output words seen
    integer errors;
    integer tail;              // idle cycles counted after the last output
    integer fo, fx;
    integer gap_left, stall_left;
    reg     gap_on, stall_on;

    reg          prev_valid, prev_ready;
    reg [MW-1:0] prev_data;

    function integer pct;      // 0..99
        input integer r;
        begin
            pct = (r & 32'h7fffffff) % 100;
        end
    endfunction

    function integer run_len;  // 1..BURST
        input integer r;
        begin
            run_len = 1 + ((r & 32'h7fffffff) % BURST);
        end
    endfunction

    initial begin
        $readmemh(IN_FILE, vec);
        fo = $fopen(OUT_FILE, "w");
        fx = $fopen(XFER_FILE, "w");
        seed = SEED;
        clk = 1'b0;
        rst = 1'b1;
        s_tvalid = 1'b0;
        s_tdata = {SW{1'b0}};
        m_tready = 1'b0;
        cycle = 0;
        next_idx = 0;
        got = 0;
        errors = 0;
        tail = 0;
        gap_left = 0;
        stall_left = 0;
        gap_on = 1'b0;
        stall_on = 1'b0;
        prev_valid = 1'b0;
        prev_ready = 1'b0;
        prev_data = {MW{1'b0}};
        repeat (4) @(posedge clk);
        rst <= 1'b0;
    end

    always #1 clk = ~clk;

    task fail;
        input [8*40-1:0] msg;
        begin
            errors = errors + 1;
            if (errors <= 10)
                $display("ERROR cycle %0d: %0s", cycle, msg);
        end
    endtask

    always @(posedge clk) begin
        if (!rst) begin
            cycle <= cycle + 1;

            // ---- source ------------------------------------------------
            if (gap_left == 0) begin
                gap_on   = (pct($random(seed)) < GAP_PCT);
                gap_left = run_len($random(seed));
            end
            gap_left = gap_left - 1;

            if (s_tvalid && s_tready)
                $fdisplay(fx, "%0d", cycle);
            if (!s_tvalid || s_tready) begin
                if (next_idx < NVEC && !gap_on) begin
                    s_tvalid <= 1'b1;
                    s_tdata  <= vec[next_idx];
                    next_idx = next_idx + 1;
                end else begin
                    s_tvalid <= 1'b0;
                    s_tdata  <= {SW{1'bx}};
                end
            end

            // ---- sink --------------------------------------------------
            if (stall_left == 0) begin
                stall_on   = (pct($random(seed)) < STALL_PCT);
                stall_left = run_len($random(seed));
            end
            stall_left = stall_left - 1;
            m_tready <= (cycle >= HOLD) && !stall_on;

            // ---- monitor -----------------------------------------------
            if (m_tvalid === 1'bx || s_tready === 1'bx)
                fail("m_tvalid or s_tready is unknown");
            if (m_tvalid === 1'b1 && (^m_tdata) === 1'bx)
                fail("m_tdata has unknown bits while valid");
            if (prev_valid && !prev_ready) begin
                if (m_tvalid !== 1'b1)
                    fail("m_tvalid dropped without a transfer");
                else if (m_tdata !== prev_data)
                    fail("m_tdata changed while stalled");
            end
            prev_valid <= (m_tvalid === 1'b1);
            prev_ready <= m_tready;
            prev_data  <= m_tdata;

            if (m_tvalid === 1'b1 && m_tready) begin
                $fdisplay(fo, "%0d %h", cycle, m_tdata);
                got = got + 1;
                if (got > NVEC)
                    fail("more output words than input words");
            end

            // ---- end of test -------------------------------------------
            if (got >= NVEC)
                tail = tail + 1;
            if (tail == 24 || cycle >= MAX_CYCLES) begin
                if (cycle >= MAX_CYCLES)
                    fail("time-out");
                $fclose(fo);
                $fclose(fx);
                if (errors == 0 && got == NVEC)
                    $display("PASS %0d words in %0d cycles", got, cycle);
                else
                    $display("FAIL %0d errors, %0d of %0d words", errors, got, NVEC);
                $finish;
            end
        end
    end
endmodule
