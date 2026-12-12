// Testbench for sync_fifo: the block under test between the shared stream source,
// sink and monitor (stream_tb.v). Parameters are set by scripts/run_tests.py.
`timescale 1ns/1ps
module tb_sync_fifo;
    parameter DW         = 32;
    parameter DEPTH      = 512;
    parameter NVEC       = 16;
    parameter GAP_PCT    = 0;
    parameter STALL_PCT  = 0;
    parameter BURST      = 1;
    parameter HOLD       = 0;
    parameter SEED       = 1;
    parameter MAX_CYCLES = 100000;
    parameter IN_FILE    = "in.hex";
    parameter OUT_FILE   = "out.txt";
    parameter XFER_FILE  = "xfer.txt";

    localparam SW = DW;
    localparam MW = DW;

    wire          clk, rst;
    wire [SW-1:0] s_tdata;
    wire          s_tvalid, s_tready;
    wire [MW-1:0] m_tdata;
    wire          m_tvalid, m_tready;

    stream_tb #(
        .SW(SW), .MW(MW), .NVEC(NVEC), .GAP_PCT(GAP_PCT), .STALL_PCT(STALL_PCT),
        .BURST(BURST), .HOLD(HOLD), .SEED(SEED), .MAX_CYCLES(MAX_CYCLES),
        .IN_FILE(IN_FILE), .OUT_FILE(OUT_FILE), .XFER_FILE(XFER_FILE)
    ) u_tb (
        .clk(clk), .rst(rst),
        .s_tdata(s_tdata), .s_tvalid(s_tvalid), .s_tready(s_tready),
        .m_tdata(m_tdata), .m_tvalid(m_tvalid), .m_tready(m_tready)
    );

    sync_fifo #(.DW(DW), .DEPTH(DEPTH)) dut (
        .clk(clk), .rst(rst),
        .s_tdata(s_tdata), .s_tvalid(s_tvalid), .s_tready(s_tready),
        .m_tdata(m_tdata), .m_tvalid(m_tvalid), .m_tready(m_tready)
    );
endmodule
