`timescale 1ns/1ps
// Bus-level regression. No real NOR, FRAM or camera required.
module chis_cam_tb;
    reg clk=0, resetn=0, ncs=1, nrd=1, nwr=1;
    reg [15:0] a=16'hffff;
    reg [7:0] data=0;
    tri [7:0] d;
    assign d=nwr ? 8'bz : data;
    wire [8:0] bank;
    wire rom_cs, ram_cs, ram_we, ram_rd, rst;
    tri [7:0] ram_dq;
    ag32gbd_ip dut(.top_A(a), .top_D(d), .top_CLK(1'b0), .top_nCS(ncs),
        .top_nRD(nrd), .top_nWR(nwr), .top_nRST(rst), .top_RAM_nCS(ram_cs),
        .top_RAM_nWE(ram_we), .top_RAM_nRD(ram_rd), .top_RAM_DQ(ram_dq),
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
    localparam [39:0] ENTER=40'ha0c0e08060, EXIT_KEY=40'ha06080e0c0;
    task send_key(input [39:0] key, input integer count);
        integer j;
        for (j=0;j<count;j=j+1) wr('h4000,key[39-j*8 -: 8]);
    endtask
    task sync_keys;
        begin send_key(EXIT_KEY,5); send_key(ENTER,5); end
    endtask
    task normal;
        begin
            if (dut.flash_mode!==0 || dut.gbdrom.key_step!==0 || dut.ram_bank_id!==0 || dut.gbdram.ram_wren!==0)
                $fatal(1,"bad exit state");
            physical('h4000,'h4000);
            wr('h4000,'h10); a='ha001; ncs=0; nrd=0; #30;
            if (d!==0 || ram_cs!==1) $fatal(1,"exit marker %h",d);
            ncs=1; nrd=1; wr('h4000,0);
        end
    endtask
    task save;
        integer j;
        begin
            wr('h2000,0); wr('h4000,'h90); physical('h4000,0);
            wr('h4000,'hf0); wr('h4000,'hff); wr('h2000,1); wr('h4000,0); wr(0,10);
            for (j=0;j<16;j=j+1) begin
                wr('h4000,j); a='ha000; ncs=0; nwr=0; data=8'ha0; #40;
                if (ram_cs!==0 || ram_we!==0 || ram_dq!==8'ha0 || dut.ram_bank_id!==j || dut.flash_mode)
                    $fatal(1,"save bank %d",j);
                nwr=1; #60; nrd=0; #30;
                if (ram_cs!==0 || ram_we!==1 || ram_rd!==0) $fatal(1,"save read");
                nrd=1; ncs=1;
            end
            wr('h4000,0); wr(0,0); normal();
        end
    endtask
    integer i,k,m,v;
    reg [39:0] key;
    reg [2:0] expected_step;
    reg toggle;
    initial begin
        power(); wr('h4000,'h1a);
        if (dut.flash_mode || dut.ram_bank_id!==5'h1a) $fatal(1,"legacy first write");
        save(); sync_keys(); status(1); send_key(EXIT_KEY,5); normal(); save();
        power(); sync_keys(); status(1); send_key(EXIT_KEY,5); normal();
        // Test the synchronized pins, not just the internal state transition logic.
        for (m=0;m<2;m=m+1) for (k=0;k<5;k=k+1) begin
            key=m?EXIT_KEY:ENTER;
            for (v=0;v<256;v=v+1) begin
                power(); wr(0,'h0a); if(m) send_key(ENTER,5);
                send_key(key,k); wr('h4000,v);
                toggle=k==4 && v==key[7:0];
                expected_step=(v==8'ha0)?1:(k<4 && v==key[39-k*8 -: 8])?k+1:0;
                if(dut.gbdrom.key_step!==expected_step || dut.flash_mode!==(m[0]^toggle))
                    $fatal(1,"next m=%d k=%d v=%h",m,k,v);
            end
            power(); if(m) send_key(ENTER,5); send_key(key,k);
            sync_keys(); status(1); send_key(EXIT_KEY,5); normal();
        end
        power(); send_key(ENTER,4); physical(0,0); wr('h4000,'h60);
        if(dut.flash_mode) $fatal(1,"ROM read did not cancel");
        send_key(ENTER,4); wr('h4080,'h60); if(dut.flash_mode) $fatal(1,"port alias");
        send_key(ENTER,4); wr('ha000,0); wr('h4000,'h60); if(dut.flash_mode) $fatal(1,"other write");
        send_key(ENTER,4); wr('h4000,'ha0); send_key(ENTER,5); status(1);
        send_key(40'ha0c0e08040,5); status(1);
        send_key(EXIT_KEY,4); physical('h4000,'h4000); wr('h4000,'hc0); status(1);
        send_key(EXIT_KEY,5); normal(); wr('h4000,'h1f); wr('ha000,7);
        if (dut.gbdrom.menu_mode || dut.gbdrom.slot_id) $fatal(1,"late menu");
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
        sync_keys(); if (dut.flash_mode || !dut.gbdrom.menu_mode) $fatal(1,"menu unlocked");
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
        wait (rst!==0); #80; sync_keys(); wr('h2100,'hff);
        physical(0,'h700000); physical('h7fff,'h7fffff);
        if(dut.flash_mode || dut.gbdrom.slot_id!==7) $fatal(1,"slot unlocked");
        power(); wr('ha000,0); wr(0,'hff); wr(0,10); sync_keys();
        if (!dut.flash_mode || dut.gbdrom.menu_mode) $fatal(1,"missing unlock");
        for (i=0;i<512;i=i+1) begin
            wr('h3000,i>>8); wr('h2100,i); status(i);
            physical(0,0); physical('h3fff,'h3fff);
            physical('h4000,i<<14); physical('h7fff,(i<<14)+'h3fff);
            wr('haaa,'haa); wr('h555,'h55); wr('h4000,'h25); wr('h4000,'h1f);
            wr('h4000,'ha0); wr('h4001,'h60); wr('h4002,'h80); wr('h4003,'he0); wr('h4004,'hc0);
            wr('h4000,'h29); wr('h7fff,i);
            wr('ha000,7); physical('h4000,i<<14);
            if (dut.ram_bank_id!==0 || dut.gbdrom.slot_id!=0 || !dut.flash_mode)
                $fatal(1,"payload changed mode");
        end
        wr('h3fff,2); wr('h2fff,'h80); status('h80);
        wr('h3000,1); wr('h2000,0); status('h100);
        power(); physical('h4000,'h4000); send_key(ENTER,5);
        wr('h3000,1); wr('h2100,'h34); physical('h4000,'h4d0000);
        send_key(ENTER,5); status('h134); sync_keys(); status(1); send_key(EXIT_KEY,5); save();
        $display("PASS: 2560 transitions, read/write interruption, menu + SLOT, 512 MBC5 banks, FRAM isolation, saves, reset");
        $finish;
    end
    always @(negedge clk) if (resetn && dut.flash_mode &&
        (ram_cs!==1 || ram_we!==1 || ram_rd!==1 || ram_dq!==8'bz || dut.Reg_OutputValid || dut.Flag_CamCapture))
        $fatal(1,"peripherals active in programmer mode");
    initial begin #20000000; $fatal(1,"timeout"); end
endmodule

// Only ROM, RAM and register decoding are exercised.
module alta_adc(input enb,sclk,input [4:0] insel,input stop,output [11:0] db,output eoc);
    assign db=0; assign eoc=1;
endmodule
module block_ram(input [9:0] address_a,address_b,input clock,input [7:0] data_a,data_b,
    input rden_a,rden_b,wren_a,wren_b,output [7:0] q_a,q_b);
    assign q_a=0; assign q_b=0;
endmodule
