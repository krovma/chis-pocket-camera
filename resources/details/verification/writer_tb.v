`timescale 1ns/1ps
module writer_tb;
reg clk=0,rst=1,block=0; always #5 clk=~clk;
wire req,ready,busy,ncs,nwe; wire [9:0] offset; wire [7:0] result,data; wire [11:0] addr;
ag32gbd_ram_write w(.sys_clock(clk),.cart_CLK(1'b0),.sys_resetn(rst),.NewRunReset(1'b0),.BlockDataReady(block),.Gbd_Writing_Ram(busy),.Ram_Writing_Addr_Low(addr),.Ram_Writing_Data(data),.Ram_Writing_nCS(ncs),.Ram_Writing_nWE(nwe),.RequestReadBuffer(req),.ReadBufferOffset(offset),.BufferReadResult(result),.BufferDataReady(ready));
ag32gbd_bram_ctrl b(.sys_clock(clk),.resetn(rst),.FlipBuffer(1'b1),.RequestWriteReg(1'b0),.RequestWriteBuffer(1'b0),.RequestReadReg(1'b0),.RequestReadBuffer(req),.BufferReadOffset(offset),.BufferReadOutput(result),.BufferReadDataReady(ready));
integer cycle=0,i,count=0,errors=0; reg oldwe=1,oldcs=1; reg [11:0] oldaddr=0;reg [7:0] olddata=0; integer t0=-1;
reg [7:0] x0,x1,expect_data; integer tile_y,tile_x,base;
always @(posedge clk) begin
 cycle=cycle+1; #1;
 if(oldcs && !ncs) t0=cycle;
 if(t0>=0 && count<3 && (oldwe!=nwe || oldaddr!=addr || olddata!=data)) $display("WRITE_TRACE cycle=%0d we=%b cs=%b addr=%h data=%h",cycle-t0,nwe,ncs,addr,data);
 if(!oldwe && nwe) begin
  tile_x=(count/16); tile_y=(count%16)/2; base=tile_y*32+tile_x*2;
  x0=(base*37+11)&255; x1=((base+1)*37+11)&255;
  expect_data=(count%2==0)?{x0[6],x0[4],x0[2],x0[0],x1[6],x1[4],x1[2],x1[0]}:{x0[7],x0[5],x0[3],x0[1],x1[7],x1[5],x1[3],x1[1]};
  if(olddata!==expect_data || oldaddr!==count) begin errors=errors+1; $display("FAIL count=%0d old_addr=%h old_data=%h expected=%h new_addr=%h new_data=%h",count,oldaddr,olddata,expect_data,addr,data);end
  count=count+1;
  if(count==256) $display("LAST_EDGE old_addr=%h new_addr=%h old_data=%h new_data=%h cs=%b",oldaddr,addr,olddata,data,ncs);
 end
 oldwe=nwe;oldcs=ncs;oldaddr=addr;olddata=data;
end
initial begin #1;rst=0;#100;rst=1;for(i=0;i<256;i=i+1) b.block_ram_inst.mem[i]=(i*37+11)&255;#100;block=1;#100;block=0;wait(busy);wait(!busy);#100;$display("WRITER_CHECK bytes=%0d errors=%0d",count,errors);$finish;end
endmodule
