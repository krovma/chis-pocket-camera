`default_nettype none
`timescale 1ps/1ps

module ag32gbd_reset (
    input  sys_clock,
    input  sys_resetn,
    input  Reset_Request,
    output cart_resetn,
    output Cart_nRST
);

// gbd.ve: 100 MHz SYSCLK. Hold /RESET for 10 ms, independent of PHI.
localparam [19:0] RESET_CYCLES = 20'd1000000;
reg [19:0] cycles_left = 20'd0;
reg reset_active = 1'b0;

// Drive the pin from a flip-flop, never from a counter decode.
always @(negedge sys_resetn or posedge sys_clock) begin
    if (!sys_resetn) begin
        reset_active <= 1'b0;
        cycles_left <= 20'd0;
    end else if (reset_active) begin
        if (cycles_left == 20'd0)
            reset_active <= 1'b0;
        else
            cycles_left <= cycles_left - 20'd1;
    end else if (Reset_Request) begin
        reset_active <= 1'b1;
        cycles_left <= RESET_CYCLES - 20'd1;
    end
end

assign Cart_nRST = reset_active ? 1'b0 : 1'bz;
assign cart_resetn = sys_resetn && !reset_active;

endmodule
`default_nettype wire
