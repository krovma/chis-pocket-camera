`timescale 1ns/1ps
// Bus-level regression. No real NOR, FRAM or camera required.
module chis_cam_tb;
    reg clk=0, resetn=0, ncs=1, nrd=1, nwr=1;
    reg [15:0] a=16'hffff;
    reg [7:0] data=0;
    tri [7:0] d;
    assign d=nwr ? 8'bz : data;
    wire [8:0] bank;
    wire rom_cs, ram_cs, rst;
    ag32gbd_ip dut(.top_A(a), .top_D(d), .top_CLK(1'b0), .top_nCS(ncs),
        .top_nRD(nrd), .top_nWR(nwr), .top_nRST(rst), .top_RAM_nCS(ram_cs),
        .top_ROM_A(bank), .top_ROM_nCS(rom_cs), .sys_clock(clk), .bus_clock(clk),
        .resetn(resetn), .stop(1'b0));
    always #5 clk=~clk;
    task power;
        begin resetn=0; #60; resetn=1; #60; end
    endtask
    task wr(input [15:0] addr, input [7:0] value);
        begin
            a=addr; ncs=addr[15:13]!=5; #30; nwr=0; #20; data=value; #60;
            if (dut.flash_mode && !addr[15] && rom_cs !== (addr[14:13]==1))
                $fatal(1,"incorrect NOR /CS at %h",addr);
            nwr=1; a=16'hffff; ncs=1; #60; // release address immediately
        end
    endtask
    task physical(input [15:0] addr, input [22:0] target);
        begin
            a=addr; nrd=0; #20;
            if (rom_cs!==0 || {bank,a[13:0]}!==target)
                $fatal(1,"%h => %h expected %h",addr,{bank,a[13:0]},target);
            nrd=1; a=16'hffff;
        end
    endtask
    task status(input [8:0] id);
        begin
            a=16'ha000; nrd=0; #20;
            if (d!==8'bz) $fatal(1,"status drove bus without /CS");
            ncs=0; #20;
            if (ram_cs!==1 || d!==id[7:0]) $fatal(1,"low status %h",d);
            a=16'ha001; #20;
            if (d!=={7'b1100101,id[8]}) $fatal(1,"high status %h",d);
            nrd=1; ncs=1; a=16'hffff;
        end
    endtask
    integer i;
    initial begin
        power(); wr('h4000,'h10); wr('h4000,'h1a); wr('h2100,'hff);
        physical('h4000,'hfc000);
        if (dut.flash_mode || dut.gbdrom.menu_mode) $fatal(1,"late entry");
        power(); wr('h4080,'h1a); wr('h4000,'h1a);
        if (dut.flash_mode) $fatal(1,"aliased address");
        power(); wr('h4000,'h3a); wr('h4000,'h1a);
        if (dut.flash_mode) $fatal(1,"masked data");
        power(); wr('h4000,'h1f); wr('h4000,'h1a); wr('h2000,'hff);
        physical('h7fff,'h1fffff);
        if (!dut.gbdrom.menu_mode || dut.flash_mode) $fatal(1,"menu lock");
        // Execute the menu's erase and byte-program sequences without launching a slot.
        for (i=56;i<128;i=i+1) begin
            wr('h2000,i); wr('h4000,'hf0); wr('haaa,'haa); wr('h555,'h55);
            wr('haaa,'h80); wr('haaa,'haa); wr('h555,'h55); wr('h4000,'h30);
            physical('h4000,i<<14); wr('haaa,'haa); wr('h555,'h55); wr('haaa,'ha0);
            wr('h4000,'h1f); physical('h7fff,(i<<14)+'h3fff);
            wr('h4000,15); wr('ha000,7);
            if (!dut.gbdrom.menu_mode || dut.flash_mode || dut.gbdrom.slot_id!=0) $fatal(1,"false launch");
        end
        wr('h4000,'h1f); wr('ha000,7);
        if (rst!==0 || dut.gbdrom.slot_id!=7) $fatal(1,"menu launch");
        power(); wr('ha000,0); wr('h4000,'h1a);
        if (!dut.flash_mode || dut.gbdrom.menu_mode) $fatal(1,"missing unlock");
        for (i=0;i<512;i=i+1) begin
            wr('h3000,i>>8); wr('h2100,i); status(i);
            physical(0,0); physical('h3fff,'h3fff);
            physical('h4000,i<<14); physical('h7fff,(i<<14)+'h3fff);
            wr('haaa,'haa); wr('h555,'h55); wr('h4000,'h25); wr('h4000,'h1f);
            wr('h4000,'h1a); wr('h4001,'h10); wr('h4000,'h29); wr('h7fff,i);
            wr('ha000,7); physical('h4000,i<<14);
            if (dut.ram_bank_id!==5'h1a || dut.gbdrom.slot_id!=0 || !dut.flash_mode)
                $fatal(1,"payload changed mode");
        end
        wr('h3fff,2); wr('h2fff,'h80); status('h80);
        wr('h3000,1); wr('h2000,0); status('h100);
        power(); physical('h4000,'h4000); wr('h4000,'h1a);
        wr('h3000,1); wr('h2100,'h34); physical('h4000,'h4d0000);
        $display("PASS: MAC-GBD, menu before SLOT, slot launch, 512 MBC5 banks, power cycle");
        $finish;
    end
endmodule

// Only ROM, RAM and register decoding are exercised.
module alta_adc(input enb,sclk,input [4:0] insel,input stop,output [11:0] db,output eoc);
    assign db=0; assign eoc=1;
endmodule
module block_ram(input [9:0] address_a,address_b,input clock,input [7:0] data_a,data_b,
    input rden_a,rden_b,wren_a,wren_b,output [7:0] q_a,q_b);
    assign q_a=0; assign q_b=0;
endmodule
