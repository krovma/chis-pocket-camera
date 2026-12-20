`default_nettype none
`timescale 1ps/1ps

module ag32gbd_rom (
    input       [15:0]    Cart_a,
    input                 Cart_nRD,
    input                 Cart_ReadROM,
    input                 Cart_Write,
    input       [2:0]     Cart_WriteRegion,
    input                 Cart_WriteRam,
    input                 Cart_WritePageZero,
    input                 Cart_WriteA12,
    input       [6:0]     Cart_WriteAddr,
    input       [7:0]     Cart_WriteData,

    input                 sys_resetn,
    input                 cart_resetn,
    input                 sys_clock,

    output                Reset_Request,
    output reg            Flash_Mode,
    output [7:0]          Flash_Status,
    output [22:14]        Rom_a,
    output                Rom_nCS
);

reg [2:0] slot_id = 3'b000;
reg       first_pending = 1'b1;
reg       menu_mode = 1'b0;
reg       control_bank = 1'b0;
reg [8:0] bank_id = 9'h001;
reg [2:0] key_step = 3'd0;

wire is_rom_bank0_addr = (Cart_a[15:14] == 2'b0); // 0000-3FFF
wire is_rom_bank_id = (Cart_WriteRegion == 3'b001); // 2000-3FFF
wire is_ram_bank_id = (Cart_WriteRegion == 3'b010); // 4000-5FFF
// Only writes to 0000-7FFF count. The first write also takes effect
// normally in the ROM/RAM bank and write-enable registers.
wire first_mbc_write = Cart_Write && !Cart_WriteRegion[2] && first_pending;
wire at_4000 = is_ram_bank_id && Cart_WritePageZero && (Cart_WriteAddr == 7'h00);
wire menu_entry = at_4000 && (Cart_WriteData == 8'h1F);

// Same port, two directions: enter A0 C0 E0 80 60, exit A0 60 80 E0 C0.
// Only slot zero outside the menu is eligible, even after a host /RESET.
wire key_write = Cart_Write && at_4000 && !menu_mode && (slot_id == 3'd0);
wire change_mode = key_write && (key_step == 3'd4) &&
                   (Cart_WriteData == (Flash_Mode ? 8'hC0 : 8'h60));

always @(negedge cart_resetn or posedge sys_clock) begin
    if (!cart_resetn) begin
        key_step <= 3'd0;
    end else if (key_write) begin
        if (Cart_WriteData == 8'hA0)
            key_step <= 3'd1;
        else case (key_step)
            3'd1: key_step <= (Cart_WriteData == (Flash_Mode ? 8'h60 : 8'hC0)) ? 3'd2 : 3'd0;
            3'd2: key_step <= (Cart_WriteData == (Flash_Mode ? 8'h80 : 8'hE0)) ? 3'd3 : 3'd0;
            3'd3: key_step <= (Cart_WriteData == (Flash_Mode ? 8'hE0 : 8'h80)) ? 3'd4 : 3'd0;
            default: key_step <= 3'd0;
        endcase
    end else if (Cart_Write || Cart_ReadROM) begin
        key_step <= 3'd0;
    end
end

// Cart_WriteRam qualifies /CS and A000-BFFF at the sampled /WR release.
// Offset 00 repeats every 80h, just like the camera register window.
assign Reset_Request = menu_mode && control_bank && Cart_WriteRam &&
                       (Cart_WriteAddr == 7'h00) &&
                       (Cart_WriteData >= 8'h02) && (Cart_WriteData <= 8'h07);

// Only the AG32 reset unlocks the slot. The host reset starts on the
// same clock edge as the slot change and leaves the new prefix intact.
always @(negedge sys_resetn or posedge sys_clock) begin
    if (!sys_resetn) begin
        slot_id <= 3'b000;
        Flash_Mode <= 1'b0;
        first_pending <= 1'b1;
        menu_mode <= 1'b0;
        control_bank <= 1'b0;
    end else if (first_mbc_write) begin
        // Only the menu relies on the first MBC write. A0 already counts above.
        first_pending <= 1'b0;
        menu_mode <= menu_entry;
        control_bank <= menu_entry;
    end else if (change_mode) begin
        Flash_Mode <= !Flash_Mode;
    end else if (Reset_Request) begin
        slot_id <= Cart_WriteData[2:0];
        menu_mode <= 1'b0;
        control_bank <= 1'b0;
    end else if (menu_mode && Cart_Write && is_ram_bank_id) begin
        // Require the full 1Fh byte so e.g. FFh cannot arm a launch.
        // The menu may switch back to FRAM and still access all 2 MiB.
        control_bank <= (Cart_WriteData == 8'h1F);
    end
end

always @(negedge cart_resetn or posedge sys_clock) begin
    if (!cart_resetn) begin
        bank_id <= 9'h001;
    end else if (change_mode) begin
        bank_id <= 9'h001;
    end else if (Cart_Write && is_rom_bank_id) begin
        if (Flash_Mode) begin
            // Standard MBC5. FlashGBX selects the low byte at 2100h.
            if (Cart_WriteA12) // 3000-3FFF
                bank_id[8] <= Cart_WriteData[0];
            else              // 2000-2FFF
                bank_id[7:0] <= Cart_WriteData;
        end else begin
            bank_id <= {2'b00, menu_mode && Cart_WriteData[6], Cart_WriteData[5:0]};
        end
    end
end

// Read back the selected bank and a signature before permitting host erase.
assign Flash_Status = Cart_a[0] ? {7'b1100101, bank_id[8]} : bank_id[7:0];

// Keep bank register writes off the flash bus. The AMD unlock addresses
// are below 2000h and the programmer uses 4000-7FFF even for bank zero.
assign Rom_nCS = Cart_a[15] || !cart_resetn ||
                 (Flash_Mode && Cart_a[14:13] == 2'b01 && Cart_nRD);
assign Rom_a[22:14] = is_rom_bank0_addr ? {slot_id, 6'b0} :
                       Flash_Mode ? bank_id :
                       {slot_id[2:1], slot_id[0] | bank_id[6], bank_id[5:0]};

endmodule
`default_nettype wire
