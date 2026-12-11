`timescale 1ns/1ps
module block_ram(input [9:0] address_a,address_b,input clock,input [7:0] data_a,data_b,input rden_a,rden_b,wren_a,wren_b,output reg [7:0] q_a,q_b);
reg [7:0] mem[0:1023]; reg [7:0] ra,rb; integer i;
initial begin for(i=0;i<1024;i=i+1) mem[i]=0; q_a=0; q_b=0; ra=0; rb=0; end
always @(posedge clock) begin
 if(wren_a) mem[address_a]<=data_a;
 if(wren_b) mem[address_b]<=data_b;
 if(rden_a) ra<=mem[address_a];
 if(rden_b) rb<=mem[address_b];
 q_a<=ra; q_b<=rb;
end
endmodule
module alta_adc(input enb,sclk,input [4:0] insel,input stop,output reg [11:0] db,output reg eoc);
integer count=0;
initial begin db=12'h800; eoc=0; end
always @(posedge sclk) begin
 if(enb || stop) begin count<=0; eoc<=0; end
 else if(count==8) begin count<=0; db<=12'h800; eoc<=0; end
 else begin count<=count+1; if(count==7) eoc<=1; end
end
endmodule
