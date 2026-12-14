`timescale 1ns/1ps

module camera_bus_tb;
    reg sys_clock = 0;
    always #5 sys_clock = ~sys_clock;
    reg resetn = 1;
    reg [15:0] address = 0;
    reg [7:0] host_data = 0;
    reg host_drive = 0;
    reg ncs = 1, nrd = 1, nwr = 1;
    tri [7:0] data;
    assign data = host_drive ? host_data : 8'bz;

    wire [16:0] ram_address;
    tri [7:0] ram_data;
    wire ram_ncs, ram_nrd, ram_nwe;
    reg [7:0] fram [0:131071];
    assign ram_data = (!ram_ncs && !ram_nrd && ram_nwe)
                    ? fram[ram_address] : 8'bz;

    ag32gbd_ip dut(
        .top_A(address), .top_D(data), .top_CLK(1'b0),
        .top_nCS(ncs), .top_nRD(nrd), .top_nWR(nwr),
        .sys_clock(sys_clock), .bus_clock(sys_clock), .resetn(resetn),
        .top_RAM_A(ram_address), .top_RAM_DQ(ram_data),
        .top_RAM_nCS(ram_ncs), .top_RAM_nRD(ram_nrd), .top_RAM_nWE(ram_nwe)
    );

    integer phase, gap_index, gap, start_order, end_order, end_index, cases = 0, i;
    reg [7:0] next_value;

    task check_released;
        begin
            // Check before another FPGA clock can hide an output-enable latch.
            #0.001;
            if (dut.Reg_OutputValid !== 1'b0 || data !== 8'bz)
                $fatal(1, "bus held: phase=%0d gap=%0d start=%0d end=%0d valid=%b data=%h",
                       phase, gap, start_order, end_order, dut.Reg_OutputValid, data);
        end
    endtask

    task write_byte(input [15:0] target, input [7:0] value);
        begin
            @(negedge sys_clock);
            address = target;
            host_data = value;
            host_drive = 1;
            ncs = (target[15:13] != 3'b101);
            #40;
            nwr = 0;
            #100;
            if (data !== value)
                $fatal(1, "host write contention at %h: expected=%h bus=%h", target, value, data);
            nwr = 1;
            #40;
            ncs = 1;
            host_drive = 0;
            #40;
        end
    endtask

    task register_read;
        begin
            @(negedge sys_clock);
            #(phase);
            address = 16'ha000;
            // Exercise RD-first (GBFlash/Joey), CS-first (GBxCart), and
            // simultaneous assertion, independently of the release order.
            case (start_order)
                0: begin nrd = 0; check_released; #(gap); ncs = 0; end
                1: begin ncs = 0; check_released; #(gap); nrd = 0; end
                2: begin ncs = 0; nrd = 0; end
            endcase
            #80;
            if (dut.Reg_OutputValid !== 1'b1 || data !== 8'h06)
                $fatal(1, "register read missed: phase=%0d gap=%0d start=%0d end=%0d data=%h",
                       phase, gap, start_order, end_order, data);
            case (end_order)
                0: begin ncs = 1; check_released; #(gap); nrd = 1; end
                1: begin nrd = 1; check_released; #(gap); ncs = 1; end
                2: begin ncs = 1; nrd = 1; check_released; end
            endcase
            #40;
        end
    endtask

    initial begin
        for (i = 0; i < 131072; i = i + 1) fram[i] = 8'h5a;
        #1; resetn = 0; #100; resetn = 1; #100;
        write_byte(16'h4000, 8'h10);
        write_byte(16'ha000, 8'h06); // Keep the capture bit clear.

        for (phase = 0; phase < 10; phase = phase + 1)
            for (gap_index = 0; gap_index < 5; gap_index = gap_index + 1) begin
                gap = 5 << gap_index;
                for (start_order = 0; start_order < 3; start_order = start_order + 1)
                    for (end_index = 0; end_index < 3; end_index = end_index + 1) begin
                        // Check the GBFlash RD-first release first.
                        end_order = (end_index + 1) % 3;
                        register_read;
                        // A status read is followed by configuration writes
                        // and a bank switch in FlashGBX's live capture flow.
                        next_value = cases[0] ? 8'h24 : 8'he4;
                        write_byte(16'ha001, next_value);
                        if (dut.Reg_A001 !== next_value)
                            $fatal(1, "configuration write after status read was corrupted");
                        write_byte(16'h4000, 8'h00);
                        if (dut.ram_bank_id !== 5'h00)
                            $fatal(1, "RAM bank switch after status read was corrupted");
                        address = 16'ha100;
                        nrd = 0;
                        ncs = 0;
                        #100;
                        if (dut.Reg_OutputValid !== 1'b0 || data !== 8'h5a)
                            $fatal(1, "RAM image byte was masked by register output: %h", data);
                        ncs = 1;
                        nrd = 1;
                        check_released;
                        #40;
                        write_byte(16'h4000, 8'h10);
                        cases = cases + 1;
                    end
            end

        // Register addresses mirror every 0x80 bytes. Only offset 0 reads A000.
        address = 16'ha080;
        ncs = 0;
        nrd = 0;
        #40;
        if (data !== 8'h06) $fatal(1, "A000 mirror read failed");
        address = 16'ha001;
        #40;
        if (data !== 8'h00) $fatal(1, "non-status register must read zero");
        address = 16'hc000;
        check_released;
        address = 16'h9fff;
        check_released;
        ncs = 1;
        nrd = 1;
        $display("PASS camera register bus: cases=%0d phases=10 orders=9 mirrors=1 contention=0", cases);
        $finish;
    end

    initial begin
        #2000000;
        $fatal(1, "camera bus regression timed out");
    end
endmodule
