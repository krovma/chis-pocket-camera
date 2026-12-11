`default_nettype none
`timescale 1ps/1ps

/*
 * Writing SRAM bank0[000-FFF]
 */

module ag32gbd_ram_write (
    input                 sys_clock,
    input                 cart_CLK,
    input                 sys_resetn,

    input                  NewRunReset,
    input                  BlockDataReady,

    output                 Gbd_Writing_Ram,
    output   reg [11:0]    Ram_Writing_Addr_Low,
    output   reg [7:0]     Ram_Writing_Data,
    output   reg           Ram_Writing_nCS,
    output   reg           Ram_Writing_nWE,

    output   reg           RequestReadBuffer,
    output   reg [9:0]     ReadBufferOffset,
    input    [7:0]         BufferReadResult,
    input                  BufferDataReady
);

reg [3:0] BlockDataReadyEdge;
always @(negedge sys_resetn or posedge sys_clock) begin
    if (!sys_resetn) begin
        BlockDataReadyEdge <= 4'b00;
    end else begin 
        BlockDataReadyEdge[3:0] <= {BlockDataReadyEdge[2:0], BlockDataReady};
    end
end


// Each round offset runs from 00-FF
// Total Runs 0??-F??
reg [3:0] round_cnt;
reg [7:0] offset_cnt;

// Buffer layout: [y,x]aabbccdd --> MSB is leftmost pixel
// [0,0]00101111 [0,1]11111000 [0,2].... [0,3]....... [0, 1F]........
// [1,0]00110000 [1,1]00001100 [1,2].... [1,3]....... [1, 1F]........
// [2,0].....
// ....
// [7,0]00101111 [7,1]11100000 [7,2].... [7,3]....... [7, 1F]........

// Writing pattern:
// x from 00 to 1E in step of 2
// y from 0 to E in step of 2
    // read: iajbkcld = buffer[(y<<5) + x]
    // read: menfogph = buffer[(y<<5) + x + 1]
    // 
    // write to SRAM [Round_Cnt,offset_cnt] = abcdefgh
    // write to SRAM [Round_Cnt,offset_cnt+1] = ijklmnop
    // offset_cnt += 2

// 4 pixel per byte
// 32 bytes per row: ix = 0 to 1F
// 8 rows per buffer: iy = 0 to 7, offset = 0 to FF: offset = {iy[2:0], ix[4:0]};
// 128 rows per picture: round_cnt = 0 to F, ram_addr = {round_cnt[3:0], offset_cnt[7:0]}; --> 12 bits


reg [4:0] ix;
reg [2:0] iy;

localparam S_IDLE           = 3'b000;
localparam S_WORK_READ_0    = 3'b001;
localparam S_WORK_READ_1    = 3'b010;
localparam S_WORK_WAIT_READ = 3'b011;
localparam S_WORK_WRITE_0   = 3'b100;
localparam S_WORK_WRITE_1   = 3'b101;
localparam S_WORK_WAIT      = 3'b110;


reg [2:0] State;
reg [7:0] Cache_iajbkcld;
reg [7:0] Cache_menfogph;

reg [3:0] Wait12;
// Data should hold for tDS >= 15ns --> about 1.5 ticks, do 10
// for second write need to wait for tWZ + tDS about 2.5 ticks, still do 10
// actually do a tWLA
reg [3:0] bWaitTDS;
reg ReadyToTransit;
reg ReadyToTransit2;
reg [3:0] heatUpCnt;
reg WriteStart;

wire nAnyReset = !(!sys_resetn || NewRunReset);

always @(negedge nAnyReset or posedge sys_clock) begin
    if (!nAnyReset) begin
        State <= S_IDLE;
        round_cnt <= 4'b0;
        bWaitTDS <= 3'b0;
        offset_cnt <= 8'b0;
        Ram_Writing_Addr_Low <= 12'b0;
        Ram_Writing_Data <= 8'b0;
        Ram_Writing_nCS <= 1'b1;
        Ram_Writing_nWE <= 1'b1;
        RequestReadBuffer <= 1'b0;
        ReadBufferOffset <= 10'b0;
        ix <= 5'b0;
        iy <= 3'b0;
        Cache_iajbkcld <= 8'b0;
        Cache_menfogph <= 8'b0;
        ReadyToTransit <= 0;
        WriteStart <= 0;
        heatUpCnt <= 0;
    end else begin
        case (State)
            S_IDLE: begin
                if (!BlockDataReadyEdge[3] && BlockDataReadyEdge[2]) begin
                    offset_cnt <= 8'b0;
                    ix <= 5'b0;
                    iy <= 3'b0;
                    Ram_Writing_nCS <= 1'b0; // ~CE to LOW, CE2 is tied high
                    Ram_Writing_Addr_Low <= 12'b0;
                    Ram_Writing_Data <= 8'b0;
                    Ram_Writing_nWE <= 1'b1;
                    bWaitTDS <= 3'b0;
                    Cache_iajbkcld <= 8'b0;
                    Cache_menfogph <= 8'b0;
                    RequestReadBuffer <= 1'b0;
                    ReadBufferOffset <= 10'b0;
                    ReadyToTransit <= 0;
                    ReadyToTransit2 <= 0;
                    WriteStart <= 1;
                    heatUpCnt <= 0;
                    // only round_cnt is not reset
                end
                if (WriteStart) begin
                    if (heatUpCnt < 4'd10) begin
                        heatUpCnt <= heatUpCnt + 4'd1; // wait for some ticks to let CE stabilize
                    end else begin
                        WriteStart <= 0;
                        heatUpCnt <= 0;
                        // transition
                        State <= S_WORK_READ_0;
                    end
                end
            end

            S_WORK_READ_0: begin
                ReadBufferOffset[9:0] <= {2'b0, iy[2:0], ix[4:1], 1'b0}; // iy << 5 + ix
                RequestReadBuffer <= 1'b1;
                ReadyToTransit <= 1'b1;
                // transition
                if (ReadyToTransit && !BufferDataReady) begin
                    ReadyToTransit <= 0;
                    ReadyToTransit2 <= 0;
                    State <= S_WORK_READ_1;
                end
            end // 2 ticks

            S_WORK_READ_1: begin
                if (BufferDataReady && !ReadyToTransit) begin
                    // first read done
                    RequestReadBuffer <= 1'b0;
                    Cache_iajbkcld <= BufferReadResult;
                    ReadyToTransit <= 1'b1;
                    ReadyToTransit2 <= 0;
                end
                if (ReadyToTransit) begin
                    // pre-hauliing ram addr
                    Ram_Writing_Addr_Low[11:0] <= {round_cnt[3:0], offset_cnt[7:0]};
                    // prepare second read
                    ReadBufferOffset[9:0] <= {2'b0, iy[2:0], ix[4:1], 1'b1}; // iy << 5 + (ix + 1)
                    RequestReadBuffer <= 1'b1;
                    ReadyToTransit2 <= 1'b1;
                    // transition
                    if (ReadyToTransit2 && !BufferDataReady) begin
                        ReadyToTransit <= 0;
                        ReadyToTransit2 <= 0;
                        State <= S_WORK_WAIT_READ;
                    end
                end
            end

            S_WORK_WAIT_READ: begin
                if (BufferDataReady && !ReadyToTransit) begin
                    // second read done
                    RequestReadBuffer <= 1'b0;
                    Cache_menfogph <= BufferReadResult;
                    ReadyToTransit <= 1'b1;
                end
                if (ReadyToTransit) begin
                    bWaitTDS <= 0;
                    Ram_Writing_nWE <= 1'b0;
                    State <= S_WORK_WRITE_0;
                end
            end

            S_WORK_WRITE_0: begin
            // now we have both cache, write to RAM
                if (bWaitTDS != 4'd5) begin
                    bWaitTDS <= bWaitTDS + 4'd1;  // keep nWE low before presenting data
                end else begin
                    Ram_Writing_Data[7:0] <= { 
                        Cache_iajbkcld [6], //a
                        Cache_iajbkcld [4], //b
                        Cache_iajbkcld [2], //c
                        Cache_iajbkcld [0], //d
                        Cache_menfogph [6], //e
                        Cache_menfogph [4], //f
                        Cache_menfogph [2], //g
                        Cache_menfogph [0]  //h
                    }; // abcdefgh
                    //Ram_Writing_Data[7:0] <= Cache_iajbkcld[7:0];
                    bWaitTDS <= 0;
                    offset_cnt <= offset_cnt + 8'd1; // +1C
                    // transition
                    State <= S_WORK_WRITE_1;
                end 
            end

            S_WORK_WRITE_1: begin
                if (bWaitTDS != 4'd10) begin
                    bWaitTDS <= bWaitTDS + 4'd1;  // wait for tDS
                    Wait12 <= 0;
                end else begin
                    // done writing one byte
                    // wait for tWX = 5ns --> 1 tick
                    if (Wait12 < 4'd10) begin
                        Wait12 <= Wait12 + 4'd1;

                        if (Wait12 < 4'd8) begin
                            Ram_Writing_nWE <= 1'b1; // pull up ~WE, data latched
                        end else begin
                            Ram_Writing_nWE <= 1'b0;
                        end

                        if (Wait12 >= 4'd3) begin
                            Ram_Writing_Addr_Low[11:0] <= {round_cnt[3:0], offset_cnt[7:0]};
                        end

                    end else begin
                        Ram_Writing_nWE <= 1'b0;
                        Ram_Writing_Data[7:0] <= { 
                            Cache_iajbkcld [7], //i
                            Cache_iajbkcld [5], //j
                            Cache_iajbkcld [3], //k
                            Cache_iajbkcld [1], //l
                            Cache_menfogph [7], //m
                            Cache_menfogph [5], //n
                            Cache_menfogph [3], //o
                            Cache_menfogph [1]  //p
                        }; // ijklmnop
                        //Ram_Writing_Data[7:0] <= Cache_menfogph[7:0];

                        bWaitTDS <= 0;
                        offset_cnt <= offset_cnt + 8'd1; // +1
                        // transit
                        State <= S_WORK_WAIT;
                    end
                end
            end
            S_WORK_WAIT: begin
                if (bWaitTDS != 4'd10) begin
                    bWaitTDS <= bWaitTDS + 4'd1;  // wait for tDS + tWZ
                end else begin
                    Ram_Writing_nWE <= 1'b1;
                    if (iy == 3'd7) begin
                        // end of column
                        iy <= 3'd0;
                        if (ix == 5'h1E) begin
                            // end of buffer
                            // all done
                            ix <= 5'd0;
                            Ram_Writing_nCS <= 1'b1; // ~CE to HIGH
                            Ram_Writing_nWE <= 1'b1;
                            Ram_Writing_Addr_Low <= 12'b0;
                            Ram_Writing_Data <= 8'b0;
                            round_cnt <= round_cnt + 4'd1; // round + 1
                            ReadyToTransit <= 0;
                            ReadyToTransit2 <= 0;
                            State <= S_IDLE;
                        end else begin
                            ix <= ix + 5'd2;
                            ReadyToTransit <= 0;
                            ReadyToTransit2 <= 0;
                            State <= S_WORK_READ_0;
                        end
                    end else begin
                        iy <= iy + 3'd1;
                        ReadyToTransit <= 0;
                        ReadyToTransit2 <= 0;
                        State <= S_WORK_READ_0;
                    end
                end
            end

            default: begin
                State <= S_IDLE;
            end
        endcase
    end
    
end
assign Gbd_Writing_Ram = (State != S_IDLE || WriteStart);

endmodule
`default_nettype wire