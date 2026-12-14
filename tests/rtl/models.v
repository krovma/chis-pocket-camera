`timescale 1ns/1ps

// Simulation models for the BRAM and ADC primitives used by the cartridge.
module block_ram(
    input [9:0] address_a, address_b,
    input clock,
    input [7:0] data_a, data_b,
    input rden_a, rden_b, wren_a, wren_b,
    output reg [7:0] q_a, q_b
);
    reg [7:0] mem [0:1023];
    reg [7:0] read_a = 0, read_b = 0;
    integer i;
    initial begin
        for (i = 0; i < 1024; i = i + 1) mem[i] = 0;
        q_a = 0;
        q_b = 0;
    end
    always @(posedge clock) begin
        if (wren_a) mem[address_a] <= data_a;
        if (wren_b) mem[address_b] <= data_b;
        if (rden_a) read_a <= mem[address_a];
        if (rden_b) read_b <= mem[address_b];
        q_a <= read_a;
        q_b <= read_b;
    end
endmodule

module alta_adc(
    input enb, sclk,
    input [4:0] insel,
    input stop,
    output [11:0] db,
    output eoc
);
    assign db = 12'h800;
    assign eoc = 1'b0;
endmodule
