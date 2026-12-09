`default_nettype none
`timescale 1ps/1ps

module ag32gbd_rom (
    input       [15:0]    Cart_a,
    input                 Cart_Write,
    input       [2:0]     Cart_WriteRegion,
    input       [5:0]     Cart_WriteData,

    input                 sys_resetn,
    input                 sys_clock,

    output [22:14]        Rom_a,
    output                Rom_nCS
);

reg [5:0] bank_id = 6'h01; // default select bank 01

wire is_rom_addr = (Cart_a[15] == 1'b0); // 0000-7FFF
wire is_rom_bank0_addr = (Cart_a[15:14] == 2'b0); // 0000-3FFF
wire is_rom_bank_id = (Cart_WriteRegion == 3'b001); // 2000-3FFF

always @(negedge sys_resetn or posedge sys_clock) begin
    if (!sys_resetn) begin
        bank_id <= 6'h01;
    end else if (Cart_Write && is_rom_bank_id) begin
        bank_id <= Cart_WriteData;
    end
end

wire [22:14] rom_addr_high = {3'b000, bank_id[5:0]};
assign Rom_nCS = Cart_a[15]; //!is_rom_addr;
assign Rom_a[22:14] = is_rom_bank0_addr ? 9'b0 : rom_addr_high[22:14];

endmodule
`default_nettype wire
