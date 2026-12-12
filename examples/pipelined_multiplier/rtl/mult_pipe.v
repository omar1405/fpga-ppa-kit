// -----------------------------------------------------------------------------
// mult_pipe: pipelined multiplier written so that FPGA tools infer DSP blocks.
//
// The operands are registered, multiplied, and the product runs through
// STAGES-1 further registers. Synthesis absorbs these registers into the DSP
// block (operand, multiplier and product registers), or retimes them into the
// partial products of a multiplier that is wider than one DSP block.
//
// Parameters
//   AW      width of operand a in bits (>= 1)
//   BW      width of operand b in bits (>= 1)
//   SIGNED  1: two's-complement operands and product, 0: unsigned
//   STAGES  register stages in the multiplier (>= 1): one on the operands
//           and STAGES-1 after the product
//
// Stream ports (AXI4-Stream rules, full back-pressure)
//   s_tdata  {a, b}: a in the upper AW bits, b in the lower BW bits
//   m_tdata  a * b, AW+BW bits
//
// Latency: STAGES + 1 clocks (the last one is the output register slice).
// Throughput: one product per clock. The pipeline advances only while the
// output slice can take a word, so all outputs, s_tready included, are
// registered.
// Reset: synchronous, active high, on the valid flags only.
// -----------------------------------------------------------------------------
module mult_pipe #(
    parameter AW     = 18,
    parameter BW     = 18,
    parameter SIGNED = 1,
    parameter STAGES = 3
) (
    input  wire               clk,
    input  wire               rst,
    input  wire [AW+BW-1:0]   s_tdata,
    input  wire               s_tvalid,
    output wire               s_tready,
    output wire [AW+BW-1:0]   m_tdata,
    output wire               m_tvalid,
    input  wire               m_tready
);
    localparam PW = AW + BW;

    wire          ce;              // pipeline advance, from the output slice
    reg  [AW-1:0] a_q;
    reg  [BW-1:0] b_q;
    wire [PW-1:0] prod;
    wire [PW-1:0] p_last;
    wire          v_last;

    // Stage 1: operand registers.
    always @(posedge clk) begin
        if (ce) begin
            a_q <= s_tdata[PW-1:BW];
            b_q <= s_tdata[BW-1:0];
        end
    end

    generate
        if (SIGNED != 0) begin : g_signed
            wire signed [PW-1:0] prod_s = $signed(a_q) * $signed(b_q);
            assign prod = prod_s;
        end else begin : g_unsigned
            assign prod = a_q * b_q;
        end
    endgenerate

    // Stages 2..STAGES: product registers and the valid flags.
    generate
        if (STAGES > 1) begin : g_post
            reg [PW-1:0]     p_q [0:STAGES-2];
            reg [STAGES-1:0] v_q;
            integer          i;

            always @(posedge clk) begin
                if (ce) begin
                    p_q[0] <= prod;
                    for (i = 1; i < STAGES - 1; i = i + 1)
                        p_q[i] <= p_q[i-1];
                end
            end

            always @(posedge clk) begin
                if (rst)
                    v_q <= {STAGES{1'b0}};
                else if (ce)
                    v_q <= {v_q[STAGES-2:0], s_tvalid};
            end

            assign p_last = p_q[STAGES-2];
            assign v_last = v_q[STAGES-1];
        end else begin : g_single
            reg v_q;

            always @(posedge clk) begin
                if (rst)
                    v_q <= 1'b0;
                else if (ce)
                    v_q <= s_tvalid;
            end

            assign p_last = prod;
            assign v_last = v_q;
        end
    endgenerate

    // Output register slice: registered m_* and a registered ready that also
    // serves as the pipeline clock enable.
    skid_buffer #(.DW(PW)) u_out (
        .clk      (clk),
        .rst      (rst),
        .s_tdata  (p_last),
        .s_tvalid (v_last),
        .s_tready (ce),
        .m_tdata  (m_tdata),
        .m_tvalid (m_tvalid),
        .m_tready (m_tready)
    );

    assign s_tready = ce;
endmodule
