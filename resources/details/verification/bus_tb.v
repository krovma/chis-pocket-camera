`timescale 1ns/1ps
module bus_tb;
reg sys=0,rst=1;always #5 sys=~sys;
reg [15:0] a=0;reg [7:0] din=0;reg drive=0,ncs=1,nrd=1,nwr=1;wire [7:0] d;assign d=drive?din:8'bz;
ag32gbd_ip dut(.top_A(a),.top_D(d),.top_CLK(1'b0),.top_nCS(ncs),.top_nRD(nrd),.top_nWR(nwr),.sys_clock(sys),.bus_clock(sys),.resetn(rst));
task wr(input [15:0] addr,input [7:0] value);begin @(negedge sys);a=addr;din=value;drive=1;ncs=(addr[15:13]!=3'b101);#30;nwr=0;#100;nwr=1;a=16'h2000;din=8'h3f;ncs=1;#50;drive=0;#50;end endtask
initial begin
 #1;rst=0;#100;rst=1;#100;
 wr(16'h2000,8'h23);$display("BUS_WRITE bank=%h expected=23",dut.gbdrom.bank_id);
 wr(16'h4000,8'h10);wr(16'hA000,8'hfe);$display("REG_WRITE a000=%h expected=fe",dut.Reg_A000);
 @(negedge sys);a=16'hA000;ncs=1;nrd=0;#40;ncs=0;#80;$display("REG_READ valid=%b data=%h",dut.Reg_OutputValid,d);
 nrd=1;#20;ncs=1;#80;$display("REG_RELEASE nrd=%b ncs=%b valid=%b data=%h",nrd,ncs,dut.Reg_OutputValid,d);
 $finish;
end
endmodule
