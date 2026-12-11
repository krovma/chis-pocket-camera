`timescale 1ns/1ps
module capture_tb;
reg sys=0,adc=0,phi=0,rst=1;
always #5 sys=~sys;
always #40 adc=~adc;
always #476.837158 phi=~phi;
reg [15:0] a=0; reg [7:0] din=0; reg drive=0,ncs=1,nrd=1,nwr=1;
wire [7:0] d; assign d=drive?din:8'bz;
wire [16:0] ram_a; wire [7:0] ram_d; wire ram_cs,ram_we,ram_rd;
ag32gbd_ip dut(.top_A(a),.top_D(d),.top_CLK(phi),.top_nCS(ncs),.top_nRD(nrd),.top_nWR(nwr),.sys_clock(sys),.bus_clock(adc),.resetn(rst),.top_RAM_A(ram_a),.top_RAM_DQ(ram_d),.top_RAM_nCS(ram_cs),.top_RAM_nWE(ram_we),.top_RAM_nRD(ram_rd));
task wr(input [15:0] addr,input [7:0] val);
begin @(negedge sys); a=addr; din=val; drive=1; ncs=(addr[15:13]!=3'b101); #30; nwr=0; #100; nwr=1; #40; ncs=1; drive=0; #100; end
endtask
integer n=0,i,shot=0,samples=0,blocks=0,bytes=0,writes=0,stage=-1;
integer last_sample_x=-1,last_sample_y=-1;
time read_begin,wr_begin,wr_end;
reg prevflip=0,prevbusy=0,prevreq=0;
reg [10:0] prevstate=0;
always @(posedge sys) begin
 #1;
 if(dut.gbdcam.main_state!=prevstate) begin
  if(shot==1 && (dut.gbdcam.main_state==11'b00010000000 || dut.gbdcam.main_state==11'b00100000000))
   $display("CAM_STATE t=%0t state=%b counter=%0d xy=%0d,%0d",$time,dut.gbdcam.main_state,dut.gbdcam.counter_read,dut.gbdcam.PixelX,dut.gbdcam.PixelY);
  prevstate=dut.gbdcam.main_state;
 end
 if(dut.gbdcam.SampleStart && dut.gbdcam.SampleDone) begin
  samples=samples+1; last_sample_x=dut.gbdcam.PixelX; last_sample_y=dut.gbdcam.PixelY;
 end
 if(dut.FlipBuffer!=prevflip) begin blocks=blocks+1; prevflip=dut.FlipBuffer; end
 if(dut.RequestWriteBuffer && !prevreq) bytes=bytes+1;
 prevreq=dut.RequestWriteBuffer;
 if(dut.top_isGbdWritingRam && !prevbusy) wr_begin=$time;
 if(!dut.top_isGbdWritingRam && prevbusy) begin wr_end=$time; if(blocks==1) $display("BLOCK_DURATION ns=%0d",wr_end-wr_begin); end
 prevbusy=dut.top_isGbdWritingRam;
end
always @(posedge ram_we) if(shot>0 && rst && dut.gbdram_write.State!=0) begin
 writes=writes+1;
 if(writes<=4) $display("FRAM_EDGE t=%0t addr=%h data=%h",$time,ram_a,ram_d);
end
initial begin
 #1; rst=0; #100; rst=1; #100;
 wr(16'h4000,8'h10);
 for(i=0;i<48;i=i+1) wr(16'hA006+i, (i%3==0)?8'h40:(i%3==1)?8'h80:8'hc0);
 wr(16'hA003,8'h01);
 for(n=0;n<2;n=n+1) begin
  wr(16'hA001,n?8'h80:0);
  samples=0;blocks=0;bytes=0;writes=0;prevflip=0; shot=n+1;
  wr(16'hA000,8'h03);
  wait(dut.Flag_CamCaptureFinish==0);
  wait(dut.Flag_CamCaptureFinish==1);
  #100;
  $display("CAPTURE nbit=%0d samples=%0d blocks=%0d packed_bytes=%0d writer_round=%0d last_xy=%0d,%0d counter=%0d",n,samples,blocks,bytes,dut.gbdram_write.round_cnt,last_sample_x,last_sample_y,dut.gbdcam.counter_read);
  #10000;
 end
 $finish;
end
initial begin #80000000; $fatal(1,"timeout"); end
endmodule

