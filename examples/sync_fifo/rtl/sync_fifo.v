// -----------------------------------------------------------------------------
// sync_fifo: single-clock first-word-fall-through FIFO written so that FPGA
// tools infer block RAM (or LUT RAM when the memory is small).
//
// The storage is a simple dual-port RAM with a synchronous read. Two read
// stages follow it: the RAM output register and the stream output register.
// Each stage advances whenever the next one is free, so the read side keeps one
// word per clock and every output is registered. The second stage is what a
// block RAM offers as its optional output register.
//
// Parameters
//   DW     word width in bits (>= 1)
//   DEPTH  words in the RAM (>= 2, any value, not only powers of two)
//
// Stream ports (AXI4-Stream rules, full back-pressure)
//   s_tdata/m_tdata  DW-bit words; side-band bits such as tlast ride in the word
//
// Capacity: DEPTH + 2 words (the RAM plus the two read stages).
// Latency: 3 clocks from a write into an empty FIFO to m_tvalid.
// Throughput: one word per clock in and out.
// Reset: synchronous, active high, on pointers and flags only.
// -----------------------------------------------------------------------------
module sync_fifo #(
    parameter DW    = 32,
    parameter DEPTH = 512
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
    localparam AW = $clog2(DEPTH);
    localparam CW = $clog2(DEPTH + 1);

    // DEPTH as sized constants (the part-selects keep every width explicit).
    localparam [31:0]   DEPTH32 = DEPTH;
    localparam [AW-1:0] LAST    = DEPTH32[AW-1:0] - 1'b1;   // last RAM address
    localparam [CW-1:0] FULL    = DEPTH32[CW-1:0];          // count when full

    reg [DW-1:0] mem [0:DEPTH-1];

    reg [AW-1:0] wr_ptr;
    reg [AW-1:0] rd_ptr;
    reg [CW-1:0] count;            // words held in the RAM
    reg          wr_ready;         // RAM not full
    reg          nonempty;         // RAM not empty

    reg [DW-1:0] ram_q;            // RAM output register
    reg          ram_valid;
    reg [DW-1:0] out_q;            // stream output register
    reg          out_valid;

    wire out_ce = ~out_valid | m_tready;
    wire wr     = s_tvalid & wr_ready;
    wire rd     = nonempty & (~ram_valid | out_ce);

    // Pointers, fill count and flags. The flags are registered and are derived
    // from the count before the update, so no adder sits in front of them.
    always @(posedge clk) begin
        if (rst) begin
            wr_ptr   <= {AW{1'b0}};
            rd_ptr   <= {AW{1'b0}};
            count    <= {CW{1'b0}};
            wr_ready <= 1'b0;
            nonempty <= 1'b0;
        end else begin
            if (wr)
                wr_ptr <= (wr_ptr == LAST) ? {AW{1'b0}} : wr_ptr + 1'b1;
            if (rd)
                rd_ptr <= (rd_ptr == LAST) ? {AW{1'b0}} : rd_ptr + 1'b1;
            case ({wr, rd})
                2'b10: begin
                    count    <= count + 1'b1;
                    nonempty <= 1'b1;
                    wr_ready <= (count != FULL - 1'b1);
                end
                2'b01: begin
                    count    <= count - 1'b1;
                    nonempty <= (count != {{(CW-1){1'b0}}, 1'b1});
                    wr_ready <= 1'b1;
                end
                default: begin
                    wr_ready <= (count != FULL);
                end
            endcase
        end
    end

    // Simple dual-port RAM: synchronous write, synchronous read. A word is
    // read at the earliest one clock after it was written, so the two ports
    // never address the same word in the same clock.
    always @(posedge clk) begin
        if (wr)
            mem[wr_ptr] <= s_tdata;
    end

    always @(posedge clk) begin
        if (rd)
            ram_q <= mem[rd_ptr];
    end

    // Stream output register (the block RAM output register).
    always @(posedge clk) begin
        if (out_ce)
            out_q <= ram_q;
    end

    always @(posedge clk) begin
        if (rst) begin
            ram_valid <= 1'b0;
            out_valid <= 1'b0;
        end else begin
            if (rd)
                ram_valid <= 1'b1;
            else if (out_ce)
                ram_valid <= 1'b0;
            if (out_ce)
                out_valid <= ram_valid;
        end
    end

    assign s_tready = wr_ready;
    assign m_tdata  = out_q;
    assign m_tvalid = out_valid;
endmodule
