// -----------------------------------------------------------------------------
// skid_buffer: two-entry AXI4-Stream register slice with registered outputs.
//
// Every output, including s_tready, comes straight from a flip-flop, so the
// ready path is cut between the two sides. One word per clock passes through
// when the sink is ready. When the sink stalls, the word already accepted from
// the source is parked in the skid register.
//
// Parameters
//   DW   data width in bits (>= 1)
//
// Latency: 1 clock. Reset: synchronous, active high, control flip-flops only.
// -----------------------------------------------------------------------------
module skid_buffer #(
    parameter DW = 8
) (
    input  wire          clk,
    input  wire          rst,
    input  wire [DW-1:0] s_tdata,
    input  wire          s_tvalid,
    output wire          s_tready,
    output wire [DW-1:0] m_tdata,
    output wire          m_tvalid,
    input  wire          m_tready
);
    reg [DW-1:0] out_data;
    reg [DW-1:0] skid_data;
    reg          out_valid;
    reg          skid_valid;
    reg          ready_q;          // equals !skid_valid once out of reset

    wire in_xfer  = s_tvalid & ready_q;
    wire out_free = ~out_valid | m_tready;

    always @(posedge clk) begin
        if (rst) begin
            out_valid  <= 1'b0;
            skid_valid <= 1'b0;
            ready_q    <= 1'b0;
        end else if (out_free) begin
            // The output register takes the parked word first, else the input.
            out_valid  <= skid_valid | in_xfer;
            skid_valid <= 1'b0;
            ready_q    <= 1'b1;
        end else if (in_xfer) begin
            // Sink stalled with the output register full: park the word.
            skid_valid <= 1'b1;
            ready_q    <= 1'b0;
        end
    end

    // Data path: no reset.
    always @(posedge clk) begin
        if (out_free)
            out_data <= skid_valid ? skid_data : s_tdata;
        if (in_xfer)
            skid_data <= s_tdata;
    end

    assign s_tready = ready_q;
    assign m_tdata  = out_data;
    assign m_tvalid = out_valid;
endmodule
