// -----------------------------------------------------------------------------
// adder_tree: pipelined binary adder tree that sums N operands. It maps to
// LUTs and carry chains only.
//
// Level 0 is the N input operands. Each further level adds neighbouring pairs
// of the level below and registers the sums; an odd operand at the end of a
// level is registered and passed up unchanged. Every level grows the word by
// one bit, so no sum can overflow.
//
// Parameters
//   N       number of operands (>= 2, any value, not only powers of two)
//   W       operand width in bits (>= 1)
//   SIGNED  1: two's-complement operands and sum, 0: unsigned
//
// Stream ports (AXI4-Stream rules, full back-pressure)
//   s_tdata  operand i in bits [i*W +: W]
//   m_tdata  the sum, W + ceil(log2(N)) bits
//
// Latency: ceil(log2(N)) + 1 clocks (one per tree level plus the output
// register slice). Throughput: one sum per clock. The tree advances only while
// the output slice can take a word, so all outputs, s_tready included, are
// registered.
// Reset: synchronous, active high, on the valid flags only.
// -----------------------------------------------------------------------------
module adder_tree #(
    parameter N      = 8,
    parameter W      = 16,
    parameter SIGNED = 0
) (
    input  wire                     clk,
    input  wire                     rst,
    input  wire [N*W-1:0]           s_tdata,
    input  wire                     s_tvalid,
    output wire                     s_tready,
    output wire [W+$clog2(N)-1:0]   m_tdata,
    output wire                     m_tvalid,
    input  wire                     m_tready
);
    localparam L  = $clog2(N);     // tree levels
    localparam WO = W + L;         // sum width

    wire ce;                       // tree advance, from the output slice

    genvar l, i;
    generate
        for (l = 0; l <= L; l = l + 1) begin : g_level
            localparam NN = (N + (1 << l) - 1) >> l;   // nodes: ceil(N / 2^l)
            localparam WN = W + l;                     // node width
            wire [NN*WN-1:0] bus;

            if (l == 0) begin : g_in
                assign bus = s_tdata;
            end else begin : g_sum
                localparam NP = (N + (1 << (l-1)) - 1) >> (l-1);   // nodes below
                localparam WP = WN - 1;                            // width below
                for (i = 0; i < NN; i = i + 1) begin : g_node
                    wire [WP-1:0] x = g_level[l-1].bus[(2*i)*WP +: WP];
                    wire          xs = (SIGNED != 0) & x[WP-1];
                    reg  [WN-1:0] q;                   // data path: no reset
                    if (2*i + 1 < NP) begin : g_add
                        wire [WP-1:0] y = g_level[l-1].bus[(2*i+1)*WP +: WP];
                        wire          ys = (SIGNED != 0) & y[WP-1];
                        always @(posedge clk) begin
                            if (ce)
                                q <= {xs, x} + {ys, y};
                        end
                    end else begin : g_pass
                        always @(posedge clk) begin
                            if (ce)
                                q <= {xs, x};
                        end
                    end
                    assign bus[i*WN +: WN] = q;
                end
            end
        end
    endgenerate

    // One valid flag per tree level.
    reg [L-1:0] v_q;
    generate
        if (L > 1) begin : g_vpipe
            always @(posedge clk) begin
                if (rst)
                    v_q <= {L{1'b0}};
                else if (ce)
                    v_q <= {v_q[L-2:0], s_tvalid};
            end
        end else begin : g_vsingle
            always @(posedge clk) begin
                if (rst)
                    v_q <= 1'b0;
                else if (ce)
                    v_q <= s_tvalid;
            end
        end
    endgenerate

    // Output register slice: registered m_* and a registered ready that also
    // serves as the tree clock enable.
    skid_buffer #(.DW(WO)) u_out (
        .clk      (clk),
        .rst      (rst),
        .s_tdata  (g_level[L].bus),
        .s_tvalid (v_q[L-1]),
        .s_tready (ce),
        .m_tdata  (m_tdata),
        .m_tvalid (m_tvalid),
        .m_tready (m_tready)
    );

    assign s_tready = ce;
endmodule
