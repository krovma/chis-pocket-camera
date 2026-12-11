# chis-pocket-camera: Logic Modules, Data Flow, and Timing

The AG32 `logic/` directory implements the camera cartridge controller. It provides ROM/RAM banking and camera registers to the Game Boy, controls exposure and readout of the M64282FP, converts the sensor's analog output into a 2bpp image through ADC sampling and threshold comparison, and writes the image to FRAM in Game Boy tile format. The RISC-V program performs board initialization; the logic modules handle pixel processing and image transfer.

The board connections correspond to the `ChisPocketCamera_v3_XTAL` schematic and PCB in [`ProDoc_XTALv3_2026-12-08.epro2`](PCB/ProDoc_XTALv3_2026-12-08.epro2).

## Contents

- [1. Module Structure and Responsibilities](#s1)
- [2. Clocks, Reset, and Clock-Domain Sampling](#s2)
- [3. Cartridge Bus and Memory Map](#s3)
- [4. Camera Register Interface](#s4)
- [5. Camera Control State Machine](#s5)
- [6. Pixel Sampling and Threshold Quantization](#s6)
- [7. BRAM Arbitration, Handshakes, and Double Buffering](#s7)
- [8. Tile Conversion and External FRAM Write Timing](#s8)
- [9. Complete Capture Sequence](#s9)
- [10. Pin Mapping and PCB Layout](#s10)
- [11. References](#s11)

<a id="s1"></a>

## 1. Module Structure and Responsibilities

![Module relationships and main data paths](resources/details/en/01-architecture.png)

`ag32gbd_ip` connects the control registers, pixel acquisition, double buffering, and external RAM transfer modules. U4 Flash shares the cartridge data bus, with `rom` supplying its upper address bits and chip select. U3 FRAM connects to the AG32's separate RAM bus, where `ram` selects between host access and image writes.

| File / instance | Main responsibility | Main inputs | Main outputs |
|---|---|---|---|
| [`ag32gbd_ip.v`](logic/ag32gbd_ip.v) / top level | Instantiation, bus write sampling, and `top_D` read-data selection | Cartridge pins, system clock, and reset | ROM/RAM/sensor pins and LEDs |
| [`ag32gbd_rom.v`](logic/ag32gbd_rom.v) / `gbdrom` | Fixed ROM bank 0 and switchable ROM bank | Address and synchronized write transaction | `Rom_a[22:14]`, `Rom_nCS` |
| [`ag32gbd_ram.v`](logic/ag32gbd_ram.v) / `gbdram` | RAM banking, host write enable, and external RAM ownership | Host bus and internal writer | FRAM address/data/control and readback data |
| [`ag32gbd_reg.v`](logic/ag32gbd_reg.v) / `gbdreg` | Camera registers, threshold writes to BRAM, and status readback | Bank, cartridge reads/writes, and capture completion | A000–A005, `Cam_Capture`, and threshold write requests |
| [`ag32gbd_cam.v`](logic/ag32gbd_cam.v) / `gbdcam` | Sensor protocol, exposure, pixel coordinates, byte packing, and buffer switching | Parameters, PHI, and sampler / writer status | Six sensor control signals, BRAM writes, and block notifications |
| [`ag32gbd_sampler.v`](logic/ag32gbd_sampler.v) / `gbdcam.sampler_inst` | ADC control, three threshold reads, and 8-bit to 2-bit quantization | Start, X/Y, ADC result, and BRAM results | `SampleDone`, `SampledValue[1:0]` |
| [`ag32gbd_bram_ctrl.v`](logic/ag32gbd_bram_ctrl.v) / `gbdbram_ctrl` | BRAM port A arbitration and independent port B reads | Four request types and `FlipBuffer` | Four completion signals and read data |
| [`ag32gbd_ram_write.v`](logic/ag32gbd_ram_write.v) / `gbdram_write` | Buffer readout, bitplane conversion, and asynchronous FRAM write pulses | Complete-block notification and BRAM data | RAM ownership, 12-bit address, data, and nCS/nWE |
| [`block_ram.v`](logic/block_ram.v) | 1024×8 dual-port memory wrapper | Shared clock and two sets of addresses/enables | Two 8-bit read ports |

The instance hierarchy is: top level → `rom / ram / reg / cam / bram_ctrl / ram_write`; `cam` → `sampler` → `alta_adc`; `bram_ctrl` → `block_ram` → `altsyncram`.

[`block_ram_bb.v`](logic/block_ram_bb.v) declares the memory IP black box, and [`block_ram.qip`](logic/block_ram.qip) lists the IP files. [`ag32gbd_ip_tb.v`](logic/ag32gbd_ip_tb.v) provides bus and capture simulation stimuli.

### 1.1 MCU Initialization and Status Indicators

[`src/main.c`](src/main.c) calls `board_init()`, disables the JTAG functions on three pins, and enters an empty loop. Image processing follows `sampler → cam → BRAM → writer → FRAM`; the top-level AHB, DMA, and interrupt ports remain as IP template interfaces.

`top_nLED_REC = ~Cam_Capture` lights REC while capture is busy. `top_nLED_RAMIO = ~isGbdWritingRam & ~isAccessingRam` lights RAMIO while the writer owns RAM or the host address selects the RAM region. The two LEDs connect to 3V3 through R5 and R6 (470 Ω) and are driven active-low by U2.

### 1.2 Board Components Associated with the Logic

| Reference | Component | Relationship to the logic |
|---|---|---|
| U2 | AG32VF303VCT6, LQFP100 | Contains the MCU, programmable logic, BRAM, ADC, and clock resources |
| U4 | MX29GL640ETTI-70G, 64 Mbit NOR Flash | Stores ROM; `rom` supplies banked addresses and chip select |
| U3 | FM28V100-TGTR, 128 KiB FRAM | Stores images and save data; `ram` selects between the host and writer |
| CONN2 | Game Boy cartridge edge connector | Power, address, data, read/write control, and PHI input |
| CONN3 | B9B-ZR-SM4-TF camera connector | Six sensor control signals, VOUT, 5 V, and ground |
| U1 / X1 | TLV75733PDBVR / 25 MHz active oscillator | 3.3 V supply and external system clock |

<a id="s2"></a>

## 2. Clocks, Reset, and Clock-Domain Sampling

### 2.1 Three Timing Scales

[`gbd.ve`](gbd.ve) configures `SYSCLK 100`, `BUSCLK 12.5`, and `HSECLK 25`: 100 MHz system logic, a 12.5 MHz ADC input clock, and a 25 MHz external clock source. PHI calculations use the standard Game Boy frequency of approximately 1.048576 MHz.

| Signal | Source / frequency | Purpose |
|---|---|---|
| `sys_clock` | 100 MHz, `Tsys=10 ns` | Drives control registers and state machines |
| `bus_clock → adc_clock` | 12.5 MHz, 80 ns | Drives `alta_adc.sclk` |
| `top_CLK → Cart_CLK` | Game Boy PHI; normally about 1.048576 MHz | Sensor timing reference; edges are detected by logic sampling |
| `Sens_XCK` | Toggles on each detected PHI rising edge | About 524.288 kHz, `TXCK≈1.907349 µs` |

The relationships are `fXCK=fPHI/2` and `TXCK=2Tphi`. One pixel period spans approximately 190.7 system clock cycles. The camera FSM runs on `sys_clock`, using detected XCK edges to enable its state-specific actions.

`Last_CLK_Reg <= {Last_CLK_Reg[0], Cart_CLK}` keeps a two-bit PHI history; `Last_XCK_Reg` then tracks the generated XCK. External PHI edges are typically detected after about 1–2 Tsys. An XCK transition generated on a system clock edge is detected by the camera FSM two system clock edges later.

### 2.2 Reset and Capture Enable

- `resetn/sys_resetn`: active-low reset supplied by the AG32 system to the logic IP, returning modules to their initial states.
- `top_nRST`: U2.68 connects to `~RST~`, which is pulled up to 5V0 through R7 (10 kΩ) and connected to cartridge pin CONN2.30 through R4 (100 Ω). The top level always drives `Z`. U2's own NRST is pin 14 and connects to 3V3.
- `Sens_RESET`: active-low sensor reset, normally 1. The camera FSM changes it near XCK falling edges so that the low pulse spans the sampling edge.
- `RamNewRun`: asserted in `S_RESET0`. The writer uses `nAnyReset = sys_resetn && !NewRunReset` to asynchronously clear the block count and transfer state.
- `Cam_Capture=0`: holds the cam main FSM state. XCK division, the sampler, and the writer continue according to their own logic. Setting it back to 1 resumes cam from the retained state.

Sensor parameters, the exposure target, and the N bit come directly from A000–A005 and take effect when each is used.

### 2.3 Board Power and Clock Sources

![Power and clock sources](resources/details/en/12-power-clock.png)

CONN2.1 supplies 5V0, which feeds both CONN3.9 for camera power and U1. U1's IN and EN connect to 5V0; OUT supplies 3V3 to U2, U3, U4, and X1. C1 and C2 are the regulator's 10 µF input and output capacitors, respectively; C9 is a 10 µF capacitor on the camera's 5V0 supply.

X1 is a 25 MHz active oscillator. OUT (pin 3) connects to U2.12 OSC_IN, and Enable (pin 1) connects to 3V3. U2.13 OSC_OUT is unconnected.

Sensor XCK is derived by dividing cartridge PHI. X1 supplies the system timing used to detect PHI, execute the state machines, and operate the ADC interface. These two timing sources meet in cam's edge-detection logic.

Two ferrite-bead branches also derive from 3V3: FB1 feeds U2.21 VREFP and U2.22 VDDA for the ADC reference and analog supply, while FB2 feeds U2.50 VDD33. The relationship between the ADC front end and threshold quantization is described in §6.2.

<a id="s3"></a>

## 3. Cartridge Bus and Memory Map

![Cartridge bus and the two external memories](resources/details/en/10-board-bus.png)

CONN2 signals enter the board through 100 Ω series resistors. Each resistor array has four channels with pin pairs `1↔8, 2↔7, 3↔6, 4↔5`:

| Resistor array | Signals |
|---|---|
| RN4 / RN3 / RN2 / RN1 | A0–A3 / A4–A7 / A8–A11 / A12–A15 |
| RN7 / RN5 | D0–D3 / D4–D7 |
| RN6 | CLK, nWR, nRD, nCS |

Nets on the connector side use `EXT_*` names; the board side uses the internal signal names. Active-low nets are labeled `~WR~`, `~RD~`, and so on.

### 3.1 Address Decoding

| Game Boy address | Read behavior | Write behavior |
|---|---|---|
| `0000–1FFF` | ROM bank 0 | Enables ordinary RAM writes when the low nibble is `A`; otherwise disables them |
| `2000–3FFF` | ROM bank 0 | Selects the ROM bank using the low 6 data bits |
| `4000–5FFF` | Selected ROM bank | Selects the RAM / camera bank using the low 5 data bits |
| `6000–7FFF` | Selected ROM bank | No bank control decoded in this range |
| `A000–BFFF`, bank `00–0F` | RAM; returns 0 while the internal writer owns RAM | RAM; requires `ram_wren=1` and an idle writer |
| `A000–BFFF`, bank `10` | Camera registers, mirrored through the low 7 address bits | Camera register writes |
| `A000–BFFF`, bank `11–1F` | No RAM/camera decoding | No RAM/camera decoding |

The camera mapper uses a 6-bit ROM bank and a 5-bit RAM/camera bank. `ram_wren` controls ordinary RAM writes; camera register writes are decoded separately by bank and address.

### 3.2 Write Transactions: Committing the Last nWR-Low Sample

On each system clock cycle, the top level samples `/WR` and the required bus information in parallel:

```text
cart_nwr_samples = three-stage nWR history
cart_write_sample → cart_write_sync → cart_write_previous
Bus sample = {nCS, A[15:13], A[6:0], D[7:0]}, 19 bits total
cart_write_end = !cart_nwr_samples[2] && cart_nwr_samples[1]
```

![Cartridge write sampling and commit timing](resources/details/en/02-cart-write.png)

e0 is the last system edge that samples nWR low, and e1 is the first that samples it high. `cart_write_end` asserts after e2. At e3, the destination module reads the pre-edge value of `cart_write_previous`, committing the address, data, and chip select sampled at e0.

The delay from the physical nWR rising edge to the register update is approximately **2–3 Tsys (20–30 ns)**, depending on the phase of nWR relative to the system clock.

ROM bank, RAM bank, and RAM write-enable updates are decoded from `Cart_WriteRegion`. Camera register writes additionally require sampled `nCS=0` and region=`101`.

**Synchronized commits apply to control register writes.** For ordinary FRAM writes, address, data, and nWR pass directly through the combinational logic in `ag32gbd_ram`.

### 3.3 ROM: 1 MiB Addressable by the Logic

`bank_id` resets to 1 and accepts `00–3F`; writing 0 selects bank 0:

```text
A[15:14] = 00: ROM_A[22:14] = 0
Other addresses: ROM_A[22:14] = {3'b000, bank_id[5:0]}
ROM_nCS = A[15]
```

Within the ROM region, `0000–3FFF` is fixed to bank 0 and `4000–7FFF` is switchable. Each bank is 16 KiB, giving 1 MiB across 64 banks.

U4's BYTE# (pin 47) is grounded for x8 operation. A0 in the Flash symbol is a word-address bit, whereas board nets `ROM_A*` and cartridge nets `A*` use byte-address numbering, creating a one-bit offset:

| Byte address / control | U4 connection |
|---|---|
| Cartridge A0 | Pin 45, DQ15/A−1; selects a byte within a word |
| Cartridge A1–A13 | Flash A0–A12 |
| `ROM_A14–ROM_A22` | Flash A13–A21 |
| Cartridge D0–D7 | Flash Q0–Q7; Q8–Q14 are unconnected |
| `top_ROM_nCS` | Pin 26, CE# |
| Cartridge nRD / nWR | Pin 28, OE# / pin 11, WE# |
| 3V3 | Pin 37, VCC; pin 12, RESET# |

During ROM reads, the host directly supplies the low 14 byte-address bits, and `bank_id` supplies the upper bits. U4 returns data directly to the host through the shared D0–D7 bus.

Host nWR connects directly to U4's WE#, while the AG32 commits mapper register writes after nWR is released. `ROM_A20–ROM_A22` connect to U4 and are held at 0 by the RTL; banking uses the other six upper address bits.

### 3.4 RAM: Combinational Selection Between Host and Image Writer

When the writer does not own RAM:

```text
Ram_addr = {regRamBankId[3:0], Cart_a[12:0]}
Ram_nCS  = is_accessing_ram ? Cart_nCS : 1
Ram_nWE  = ram_wren ? Cart_nWR : 1
Ram_nRD  = !Cart_nCS ? Cart_nRD : 1
Ram_dq   = (!Ram_nCS && !Ram_nWE) ? Cart_d : Z
```

There are 16 banks × 8 KiB = 128 KiB. `ram_wren` controls writes only and is enabled when the control value's low nibble equals `A`, as in `0A` or `1A`.

U3's DQ0–DQ7 connect only to `RAM_DQ*` on U2.35–42, separate from cartridge D0–D7. CE2 (pin 6) is tied to 3V3. Active-low CE1# (pin 30), OE# (pin 32), and WE# (pin 5) are controlled by `top_RAM_nCS/nRD/nWE`, respectively. R1 and R2 pull CE1# and WE# up to 3V3 through 10 kΩ resistors, keeping the device deselected and writes inactive while the interface is undriven.

When `isGbdWritingRam=1`, the writer owns the FRAM bus. The address becomes `{5'b0, in_Writing_Addr_low[11:0]}`, targeting the first 4 KiB of RAM bank 0. nCS/nWE come from the writer, nRD is forced to 1, and the writer drives DQ. Ordinary host RAM reads return 0, and host writes are blocked. The host can still access ordinary RAM during exposure and between block transfers.

The priority for driving top-level `top_D` is `Reg_OutputValid` → valid RAM read → `Z`. When the logic outputs `Z`, the Game Boy or U4 Flash drives the cartridge data bus.

<a id="s4"></a>

## 4. Camera Register Interface

### 4.1 Address Mirroring, Storage, and Sensor Parameters

Only bank `0x10` is enabled. Decoding uses only `A[6:0]`, so `A000/A080/A100/…` all mirror the same registers. The host should select the bank, write the parameters, and then write A000 to trigger capture.

| Register | Current implementation | Sensor meaning / destination |
|---|---|---|
| A000 | Stores all 8 bits; bit 0 directly drives `Cam_Capture` | Low 3 bits select start and the P/M parameters |
| A001 | Stores 8 bits → sensor R1 | N, VH edge-processing mode, and analog gain G |
| A002 | Stores 8 bits → sensor R2 | Exposure high byte |
| A003 | Stores 8 bits → sensor R3 | Exposure low byte |
| A004 | Stores 8 bits → sensor R7 | Edge enhancement, inversion, and bias |
| A005 | Stores 8 bits → sensor R0 | Zero calibration and output reference adjustment |
| A006–A035 | Written to BRAM `0x200–0x22F` | Three L/M/H thresholds at each position in a 4×4 matrix |
| Low addresses `36–7F` | Default BRAM write branch | Writes to `0x230–0x279`, after the threshold matrix |

A000–A005 clear on system reset. The threshold BRAM retains its contents; the host updates it by writing A006–A035.

The threshold write address is:

```text
Bram_Addr = 0x200 | (Cart_WriteAddr - 6)
```

The control module asserts `Bram_Req_Write` and holds the address and data until it sees `Bram_WriteRegDone`, then deasserts the request. This interface handles one write request at a time. While waiting for completion, the `if (Bram_Req_Write)` branch is active and new `Cart_Write` transactions do not enter register decoding.

### 4.2 Completion Feedback

After detecting the rising edge of `Cam_Capture_Finish` through a two-bit history, the register module clears all eight bits of A000. This assignment is at the end of the same always block as host writes to A000, so the completion clear takes priority if both occur on the same cycle.

Reading A000 returns all eight stored bits. Other register reads return 0.

### 4.3 Read Response Triggered by the nCS Edge

Register reads latch data on nCS edges:

1. `last_nCS` stores a two-bit history. When a falling nCS edge is detected while current nRD=0, the current register value is latched and `Reg_OutputValid` is set to 1.
2. `Reg_OutputValid` is cleared only when a rising nCS edge is detected while current nRD is still 0.
3. The latched value is held until the next valid read event, so one read transaction returns a stable value.

nCS edge handling is inside `if (!Cart_nRD)`. When nRD=1, both the read data and `Reg_OutputValid` retain their previous values.

<a id="s5"></a>

## 5. Camera Control State Machine

![Capture main state machine](resources/details/en/03-capture-fsm.png)

The camera main FSM has 11 states and runs on `sys_clock`. XCK↑/↓ and PHI↑/↓ in the diagram denote detected edges; conditions use pre-edge values. The current state holds while `Cam_Capture=0`. Diagram aliases are `c=exposure_counter`, `s=small_counter`, `r=counter_read`, and `pulse=reset_pulse_send`; `E=A002:A003` and `R=N ? 16128 : 16384`. `R0.D0` means that the configuration register is R0 and the bit mask is D0.

The cam main state and serial bit mask use one-hot encoding, as do the sampler's six states. BRAM and writer states use ordinary binary constants.

### 5.1 States and Outputs

| State | Main actions | Exit condition |
|---|---|---|
| `S_IDLE` | On Capture=1, wait for XCK rising edge; restore initial sensor controls and clear Finish | Enter `S_RESET0` |
| `S_RESET0` | `RamNewRun=1`; `FlipBuffer=0`; on XCK falling edge, check `reset_pulse_send`: if 0, drive RESET low and set the flag; if 1, drive RESET high | After RESET goes high, proceed to configuration |
| `S_CONFIG` | `RamNewRun=0`; serially write eight sensor registers | LOAD pulse for final R0 write completes |
| `S_WAIT0` | Align to XCK rising edge and clear exposure counter | Enter `S_START` |
| `S_START` | Across two detected PHI **rising edges**, set START=1 and then 0; count becomes 1 | Enter exposure |
| `S_EXPOSURE` | Compare / increment exposure count on each XCK rising edge | Counter equals `8E` |
| `S_WAIT1` | Three XCK rising edges: first advances the small counter; second initializes coordinates, queues the first sample, and sets READ=1; third enters READ | Enter the read loop |
| `S_READ` | Advance coordinates on XCK; perform sample waits, result packing, and BRAM handshakes on system clocks | Old counter value equals read length R |
| `S_WAIT2` | Complete BRAM write handshakes while waiting four XCK rising edges | Old small-counter value is 3 |
| `S_RESET1` | Generate the ending RESET low pulse across adjacent XCK falling edges | Enter FINISH |
| `S_FINISH` | Wait for writer to become idle | Set Finish=1 and return to IDLE |

### 5.2 Sensor Serial Configuration: 11 Bits × 8 Registers

Each register word is `{3-bit register number, 8-bit data}`, sent MSB first. `config_bit_state` is an 11-bit one-hot mask that shifts right from bit 10 to bit 0; the expression `|(DataReg & mask)` selects SIN.

| Send order | Sensor register | Data source |
|---|---|---|
| 1 | R1 | A001 |
| 2 | R2 | A002 |
| 3 | R3 | A003 |
| 4 | R4 / P | `Reg4(A000[2:0])` |
| 5 | R5 / M | `Reg5(A000[2:0])` |
| 6 | R6 / X | Fixed `01` |
| 7 | R7 | A004 |
| 8 | R0 | A005 |

| A000 low 3 bits | P | M | X | Reference meaning |
|---|---|---|---|---|
| `001` | 00 | 01 | 01 | Negative 1D processing |
| `011` | 01 | 00 | 01 | Positive processing, used for ordinary capture |
| `101` / `111` | 01 | 02 | 01 | Edge-extraction-related mode |

`Reg4/Reg5` select P/M from the low three A000 bits. The M64282FP performs filtering, analog gain, and bias according to these register settings.

![Sensor bit order and LOAD waveform](resources/details/en/04-sensor-config.png)

Cam updates SIN after detecting an XCK falling edge, and the sensor samples it at the next physical XCK rising edge. XCK changes on a system edge; cam detects that transition and updates SIN on the second subsequent system edge:

![System-clock detail of SIN update](resources/details/en/04-sensor-config-detail.png)

After detecting the XCK rising edge for D0, cam sets `need_load_sig`. The next detected PHI falling edge raises LOAD, and the following one lowers it. LOAD stays high for about `Tphi=TXCK/2≈0.954 µs`, spanning an XCK falling edge.

### 5.3 Exposure and Read Length

```text
E = (A002 << 8) | A003
exposure_steps_xck = E × 8              // 19 bits
N = A001[7]
R = N ? 16128 : 16384                  // 126 or 128 rows × 128 pixels
```

Each exposure increment is about `8×TXCK = 15.258789 µs`. For example, E=`0030` gives about 732.42 µs of exposure increments; E=`0300` gives about 11.71875 ms. The readout body takes about 30.761719 ms (N=1) or 31.25 ms (N=0). Reset, the 88-bit configuration, wait states, and writer completion add to the time from trigger to Finish.

**Counter behavior when E=0:** At the end of START, `exposure_counter=1`. EXPOSURE waits for the counter to equal target 0. The 19-bit counter wraps before the exit condition is met, corresponding to about `2^19×TXCK=1 s`.

### 5.4 Pixel Coordinates, Packing, and the Frame Tail

`PixelX` and `PixelY` are both 7 bits wide. During readout, each XCK rising edge advances X from 0 through 127. At X=127, X returns to 0 and Y increments. When the old coordinate is the end of a group of eight rows (`X=127 && Y[2:0]=7`), cam switches buffers and notifies the writer.

After the sampler finishes:

```text
ByteDataBuffer = {old ByteDataBuffer[5:0], SampledValue[1:0]}
```

Four consecutive pixels `p0,p1,p2,p3` become `{p0,p1,p2,p3}`, with the leftmost pixel in the high bits. When `PixelX[1:0]==3` and the write interface is idle, cam submits one BRAM byte. The 8-bit `write_offset_cnt` increments from 0 through 255, then wraps to 0 for the next block.

The write request and the shift for the final pixel occur on the same edge. The BRAM controller accepts the request on a later edge, so it sees the updated complete byte.

**Sample and write counts in one frame:**

| Mode | Sample results accepted by cam | Packed bytes submitted | Complete blocks / FRAM bytes | Logical coordinate of last sample |
|---|---:|---:|---:|---|
| N=0 | 16385 | 4096 | 16 / 4096 | `(0,0)`, after Y wraps |
| N=1 | 16129 | 4032 | 15 / 3840 | `(0,126)` |

WAIT1 queues the first `(0,0)` sample. READ then advances the coordinate R times and requests samples, producing R+1 results. The final result lands at the start of the next four-pixel group and remains in the packing register.

The writer transfers complete 8-row blocks from the top of the image. N=0 produces 16 blocks. N=1 has 126 rows and produces 15 blocks, leaving the last 6 rows (192 bytes) in BRAM.

<a id="s6"></a>

## 6. Pixel Sampling and Threshold Quantization

### 6.1 From XCK to Sample Start

![Single-pixel requests and data flow](resources/details/en/05-pixel-pipeline.png)

ADC conversion overlaps with threshold reads. In the threshold address, `x=X mod 4` and `y=Y mod 4`.

![Waveform from pixel tick to ADC start](resources/details/en/05-pixel-launch.png)

In the steady-state pixel loop in `S_READ`, let e0 be the physical XCK rising edge. At e2, cam detects the edge, updates the coordinates, and sets `RequestSampleStart=1`. It begins checking `SampleWaitCnt > 39` at e3; old counter values 0 through 40 take **41 executions**, so `SampleStart=1` at e43. After its two-bit history detects the start, the sampler accepts it at e45, raises `adc_en`, and requests threshold L. Thus XCK-to-ADC-enable latency is **45 Tsys (450 ns)**, including **41 Tsys (410 ns)** in the wait-counter segment. This delay gives VOUT and the board's RC front end time to settle.

The sampler accepts the SampleStart rising edge in `S_IDLE`. Cam advances the pixel coordinates on XCK independently; the sampler completes conversion and quantization between adjacent pixel ticks.

### 6.2 Analog Front End and ADC Interface

![Sensor analog output and ADC front end](resources/details/en/11-analog-front-end.png)

CONN3.2 `SENS_VOUT` passes through R3 (1 kΩ) to `SENS_VO_ADC`, then to U2.15 ADC_IN10. C11 (180 pF) connects the ADC node to ground and forms a first-order RC low-pass filter with R3:

```text
τ = R × C = 1 kΩ × 180 pF = 180 ns
fc = 1 / (2πRC) ≈ 884 kHz
```

D1 is a BAT54W with its anode connected to the ADC node and cathode to 3V3. If the node exceeds 3V3 by a forward diode drop, current can flow through D1 to 3V3. TP2 also connects to `SENS_VO_ADC`.

U2's VREFP and VDDA connect to the `VDDA` net after FB1, with 3V3 as the reference source. The camera uses 5V0 power, and its six control signals connect directly to AG32 I/O. Control labels with the `_3V` suffix in the schematic connect to the CONN3-side labels and are merged into `SENS_*` nets on the PCB.

`alta_adc` is configured as follows:

```text
enb  = !adc_en          // active-low enable interface
sclk = adc_clock
insel = 5'b01011        // ADC_IN10
stop = 0
```

The ADC output is 12 bits wide. The sampler uses `adc_db[11:4]` as the 8-bit intensity value for threshold comparisons.

EOC is stored in a three-bit history. Completion is detected on the **falling edge** using `AdcEocEdge[1] && !AdcEocEdge[0]`. On detecting this event, the sampler latches `db[11:4]`, disables the ADC, and proceeds to threshold comparison.

### 6.3 Threshold Matrix Addresses

Each of 16 positions in a 4×4 repeating pattern stores three thresholds. Entries are ordered by row, then column, with L/M/H consecutive at each position:

```text
m = 4 × (Y & 3) + (X & 3)
addr_L = 0x200 + 3m
addr_M = 0x200 + 3m + 1
addr_H = 0x200 + 3m + 2
```

For example, `(X,Y)=(5,6)` selects repeating-pattern position `(1,2)`, so m=9 and the addresses are `21B/21C/21D`, corresponding to host registers `A021/A022/A023`. Threshold selection repeats every four pixels in X and Y, creating a spatial ordered-dither pattern.

Thresholds are compared in L, M, H order:

| Condition | 2bpp output | Gray level |
|---|---|---|
| `AdcOutput < L` | `11` | Black |
| Otherwise, `< M` | `10` | Dark gray |
| Otherwise, `< H` | `01` | Light gray |
| Otherwise | `00` | White |

Equality continues to the next comparison. When L<M<H, the four gray levels represent `<L`, `L≤value<M`, `M≤value<H`, and `≥H`, respectively. Reordering thresholds merges or removes some ranges.

Using the same thresholds at all 16 pattern positions gives a uniform four-level quantizer across the image. Different thresholds distribute nearby intensity values among gray levels over the 4×4 area, producing a dither texture. Sensor gain, bias, and ADC reference voltage all affect the resulting pixel value.

### 6.4 Sampler State Machine and Completion Handshake

| State | Action |
|---|---|
| `S_IDLE` | Detect start rising edge, enable ADC, request L; wait for old Ready to clear, then enter LOW |
| `S_REQUEST_LOW` | Capture L, deassert request, then request M |
| `S_REQUEST_MID` | Capture M, deassert request, then request H |
| `S_REQUEST_HIGH` | Capture H, deassert request, then enter WAIT |
| `S_WAIT` | Wait for EOC falling edge, latch the ADC upper 8 bits, and disable ADC |
| `S_OUTPUT` | Compare thresholds, assert `regSampleDone` once, and return to IDLE |

`ReadyToTransit/ReadyToTransit2` distinguish completion signals from adjacent reads. The internal completion pulse `regSampleDone` shifts through the 7-bit `HoldSampleDone` history; OR-ing its bits stretches `SampleDone` to **7 Tsys** and delays the output by one system edge.

![EOC completion, 2bpp output and cam acceptance waveform](resources/details/en/05-pixel-completion.png)

Let f0 be the first system edge that samples EOC=0, with L/M/H already read. At f1 the sampler latches the ADC output; at f2 it produces 2bpp and the internal Done pulse; at f3 `SampleDone` rises. At f4 cam accepts the result using `SampleDone && SampleStart` and clears `SampleStart`, so the stretched Done signal packs the result only once.

<a id="s7"></a>

## 7. BRAM Arbitration, Handshakes, and Double Buffering

### 7.1 1 KiB Memory Layout

| BRAM range | Bytes | Use |
|---|---:|---|
| `000–0FF` | 256 | Image buffer A: 128 pixels × 8 rows × 2 bits |
| `100–1FF` | 256 | Image buffer B: same layout |
| `200–22F` | 48 | 4×4×3 threshold matrix |
| `230–279` | 74 | Write area for register low addresses `36–7F` |
| `27A–3FF` | 390 | Unused; idle port address is `3FF` |

Each image row occupies 32 bytes. The starting offsets for rows 0–7 within a block are `00, 20, 40, 60, 80, A0, C0, E0`.

`block_ram.v` wraps a 1024×8 dual-port memory. Both ports use `sys_clock`, and read data passes through output registers. `bram_ctrl` schedules addresses, enables, and completion signals for the synchronous read latency.

### 7.2 Port Roles and Arbitration

When port A is idle, it selects requests in this order:

```text
RequestWriteReg > RequestReadReg > RequestWriteBuffer
threshold write    threshold read    image byte write
```

Each time the controller returns to Idle, it accepts one request according to this priority and arbitrates again after completion.

Port B is read-only and supplies complete image blocks to the writer. It operates in parallel with port A.

Both FSMs check request **levels** in Idle. A requester holds its request until the completion signal arrives, then withdraws it. If the request is still high when the controller returns to Idle, it accepts the request again.

### 7.3 Exact Cycle Counts from Request Acceptance

![BRAM read requests and data flow](resources/details/en/06-bram-handshake.png)

e0 is when the controller in Idle accepts a request that is already high. If the requester also uses a nonblocking assignment at e0 to raise the request, acceptance is delayed by one system edge.

![BRAM read states and handshake waveforms](resources/details/en/06-bram-handshake-wave.png)

| Transaction | State after e0 | Intermediate steps | Completion goes high after | Next request can be accepted |
|---|---|---|---|---|
| Port A threshold read | RegRead | e1 RegOutput; e2 Wait2 | e3, when data is latched | e5 |
| Port B buffer read | Reading | e1 Output; e2 Wait1 | e3, when data is latched | e5 |
| Port A threshold write | RegWrite | e1 wait; e2 Wait_RegWrite | e3 | e5 |
| Port A buffer write | BufferWrite | e1 Wait_BufferWrite | e2 | e4 |

Each completion signal is held for one system cycle. On the next edge, the requester observes it and withdraws its request. Read data remains valid until the next read.

For threshold writes, `wren_a` remains high from after e0 until after e3. For buffer writes it remains high until after e2, so the same address and data span multiple write edges and the byte retains its value.

### 7.4 Double Buffering: Switching Read and Write Roles

```text
FlipBuffer=0: port A writes buffer A; port B reads buffer B
FlipBuffer=1: port A writes buffer B; port B reads buffer A
```

When a request is accepted, the controller latches the current buffer base and offset as the BRAM address for that transaction. Later requests use the buffer base selected by the current `FlipBuffer`.

![Double-buffer producer and consumer flow](resources/details/en/07-ping-pong.png)

The writer is idle while the first block is captured. After each group of eight rows, cam toggles `FlipBuffer` and sends a block notification, handing the full buffer to the writer while it starts filling the other buffer. After accepting the notification, the writer reads 256 bytes in sequence, writes them out, and returns to Idle.

At PHI=1.048576 MHz, one block takes:

```text
1024 × TXCK = 1.953125 ms
```

The writer takes about 65.39 µs to copy the previous block from BRAM to FRAM, or 3.35% of the block interval.

<a id="s8"></a>

## 8. Tile Conversion and External FRAM Write Timing

### 8.1 From Packed Pixels to Bitplanes

Each byte in the cam buffer contains four consecutive 2-bit pixels. A Game Boy tile row contains eight pixels stored in two bytes, one per bitplane. The writer rearranges the pixel bitplanes and reads the buffer in tile order.

![Packed pixel bytes to tile bitplanes](resources/details/en/08-tile-format.png)

The low bitplane collects bit0 from all eight pixels; the high bitplane collects bit1. The leftmost pixel maps to bit7 of each plane byte.

Represent the bits of two input bytes as:

```text
Cache_iajbkcld = i a j b k c l d
Cache_menfogph = m e n f o g p h
```

The even address receives `a b c d e f g h`, and the odd address receives `i j k l m n o p`. The respective source bit positions are `6,4,2,0` and `7,5,3,1` across the two input bytes. For example, pixels `[0,1,2,3,0,1,2,3]` pack into `1B 1B` and rearrange into low bitplane `55` and high bitplane `33`.

### 8.2 Access Order and Address Formula

`ix` is the byte index within a buffer row and takes values `0,2,…,30`; `iy` is the row number within a block, from 0 to 7.

```text
Read address 0 = 32iy + ix
Read address 1 = 32iy + ix + 1
```

For a given ix, the writer iterates through all eight iy values before incrementing ix by 2. Each run of 16 consecutive writes forms one 8×8 tile; 16 horizontal tiles make a 256-byte block.

For a pixel `(X,Y)`, the corresponding plane byte is:

```text
block  = floor(Y / 8)
tile_x = floor(X / 8)
tile_y = Y mod 8
addr   = block×256 + tile_x×16 + tile_y×2 + plane
plane=0: low bitplane; plane=1: high bitplane
bit   = 7 - (X mod 8)
```

`round_cnt` is the 4-bit block number; the external address `{round_cnt, offset_cnt}` is 12 bits. The writer starts at `0000` in bank 0 and writes 16 blocks across `0000–0FFF`, mapping to Game Boy `A000–AFFF`; the block number then wraps to 0.

### 8.3 Writer States and Handshake

| State | Operation |
|---|---|
| `S_IDLE` | Detect a block notification rising edge using bits `[2]/[3]` of a four-bit history; select FRAM and set `WriteStart` |
| IDLE wait | Count old values 0–9, then enter READ_0 on the next edge; RAM is occupied while `WriteStart` is high |
| `S_WORK_READ_0` | Request the first buffer byte of the current tile row |
| `S_WORK_READ_1` | Capture the first byte, preset the even FRAM address, and request the second byte |
| `S_WORK_WAIT_READ` | Capture the second byte and begin pulling nWE low |
| `S_WORK_WRITE_0` | Wait, then set low-bitplane data |
| `S_WORK_WRITE_1` | Allow data to settle, raise nWE to complete the first write; change address while nWE is high; then pull nWE low and set high-bitplane data |
| `S_WORK_WAIT` | Allow data to settle and raise nWE; advance iy/ix, returning to IDLE at block end |

`Gbd_Writing_Ram = (State != S_IDLE || WriteStart)`. RAM ownership starts when `WriteStart=1` and includes startup wait, BRAM reads, and FRAM writes. All steps use the 100 MHz system clock.

### 8.4 Actual Cycles for the Two FRAM Writes

Let c0 be the edge when a block is accepted and nCS goes low; `Tsys=10 ns`. Startup wait and two BRAM reads finish by c24. The writer then outputs the two bitplane bytes for the first group of eight pixels:

![Low-bitplane write waveform for the first pixel group](resources/details/en/09-fram-write.png)

![High-bitplane write and byte spacing for the first pixel group](resources/details/en/09-fram-write-high.png)

| System cycle | Event | Meaning at the external FRAM |
|---:|---|---|
| c24 | nWE changes from 1 to 0 | First byte write window begins |
| c30 | Set low-bitplane data | 110 ns before the terminating edge |
| c41 | nWE changes from 0 to 1 | Latches low bitplane; low pulse is 170 ns |
| c44 | Address changes to the next odd address | Old address is held for 30 ns after the first write |
| c49 | nWE goes low again | 80 ns high interval between writes |
| c51 | Set high-bitplane data | 110 ns before the terminating edge |
| c62 | nWE goes high again | Latches high bitplane; low pulse is 130 ns |

Because the counter condition uses the old value, “wait until 5” takes six executions starting from 0, while “wait until 10” takes eleven.

Subsequent groups advance every 51 Tsys. Each block contains 128 groups:

```text
First group completes at c62
Final group completes at c62 + 127×51 = c6539
Total block occupancy = 6539×10 ns = 65.39 µs
```

After the final byte is written, the writer raises nWE/nCS and returns to IDLE. `Gbd_Writing_Ram` deasserts, and the FRAM interface returns to host access.

<a id="s9"></a>

## 9. How a Complete Capture Works

1. The host writes `10` to `4000–5FFF`, mapping A000–BFFF to camera registers.
2. It writes parameters to A001–A005 and the 48 thresholds to A006–A035. Thresholds pass through `reg → bram_ctrl port A` into the fixed matrix area.
3. It writes a value such as `03` with bit0=1 to A000. This sets `Cam_Capture=1` and activates the REC indicator.
4. Cam aligns to XCK, resets and configures the sensor, and uses `RamNewRun` to make the writer start at block 0.
5. A START pulse begins exposure. When exposure ends, READ becomes active and cam advances the logical pixel position on XCK ticks.
6. For each pixel, the sampler starts conversion and coordinates ADC sampling with three threshold reads. It produces 2bpp data, and cam writes one BRAM byte for every four pixels.
7. Every eight rows, cam switches buffers and sends a block notification. The writer reads the previous block through BRAM port B, converts the bitplanes, and owns FRAM for about 65.39 µs while cam fills the next block.
8. When the read counter reaches its limit, cam deasserts READ, sends the ending RESET pulse, and waits for the writer to become idle.
9. The rising edge of `Cam_Capture_Finish` makes the register module clear A000. The host can observe the busy bit becoming 0 on a new valid read transaction.

<a id="s10"></a>

## 10. Pin Mapping and PCB Layout

### 10.1 Logic Ports and U2 Pins

Top-level ports in `gbd.ve` connect to U2 pads and PCB nets as follows. Vector pin numbers are listed in ascending bit order.

| Logic port | U2 pins | PCB net / destination |
|---|---|---|
| `top_CLK / top_nWR / top_nRD / top_nCS` | 80 / 81 / 82 / 83 | CLK, WR, RD, CS, through RN6 to CONN2 |
| `top_A[15:0]` | 84,85,86,87,88,89,90,91,95,96,97,98,79,78,71,70 | A0–A15, through RN4–RN1 to CONN2 |
| `top_D[7:0]` | 1,2,3,4,5,7,92,93 | D0–D7, shared with U4, through RN7/RN5 to CONN2 |
| `top_ROM_A[22:14]` | 65,66,67,69,61,62,77,64,63 | ROM_A14–ROM_A22 → U4 |
| `top_ROM_nCS` | 30 | U4.26 CE# |
| `top_RAM_A[16:0]` | 34,33,32,31,48,47,46,51,58,59,44,60,52,57,53,55,54 | RAM_A0–RAM_A16 → U3 |
| `top_RAM_DQ[7:0]` | 35,36,37,38,39,40,41,42 | RAM_DQ0–RAM_DQ7 → U3 |
| `top_RAM_nCS / top_RAM_nWE / top_RAM_nRD` | 43 / 56 / 45 | U3.30 CE1# / U3.5 WE# / U3.32 OE# |
| `top_SENS_READ / XCK / RESET / LOAD / SIN / START` | 16 / 17 / 23 / 18 / 24 / 25 | CONN3.3 / .4 / .5 / .6 / .7 / .8 |
| ADC_IN10 | 15 | `SENS_VO_ADC`, through R3 to CONN3.2 |
| `top_nRST` | 68 | R4 → CONN2.30 |
| `top_nLED_REC / top_nLED_RAMIO` | 29 / 26 | LED1 / LED2 cathodes, active-low |

ADC_IN10 is selected by `alta_adc.insel`. Full connections are listed in the [PCB pad and net table](resources/details/hardware/pcb-pad-nets.csv) and the [logic pin cross-reference](resources/details/hardware/gbd-pin-check.csv).

### 10.2 Component Placement and Routing

On the PCB, camera connector CONN3 is at the top, U1's power section is at the upper left, U3 FRAM is on the left, U2 AG32 is in the lower-left area, and U4 Flash is on the right. RN1–RN7 sit between the cartridge edge connector and the main devices: cartridge signals pass through series resistors into the internal bus, then branch to AG32 and Flash.

Camera control signals run from CONN3 to U2. VOUT passes through R3 to U2.15, with C11 and D1 branching from that node for filtering and clamping. X1 sits between U2 and U4, with its output connected to U2.12 OSC_IN. The 17 FRAM address lines, 8 data lines, and 3 control lines connect U2 and U3.

The PCB has Top, Bottom, and two inner layers named `GND` and `VCC`; both inner layers include GND copper pours. The fabrication parameters in [`PCB/readme.md`](PCB/readme.md) specify four layers, 0.8 mm thickness, and ENIG finish.

<a id="s11"></a>

## 11. References

- [`logic/`](logic/): module implementations, state machines, and cycle counters.
- [`gbd.ve`](gbd.ve), [`platformio.ini`](platformio.ini), [`src/main.c`](src/main.c): pins, clocks, IP configuration, and MCU initialization.
- [`ProDoc_XTALv3_2026-12-08.epro2`](PCB/ProDoc_XTALv3_2026-12-08.epro2): schematic P1, PCB, components, and symbol libraries.
- [`README.md`](README.md), [`PCB/readme.md`](PCB/readme.md): project overview and board fabrication parameters.
- [Game Boy Camera Technical Information v1.1.1](../gb_camera_doc_v1_1_1.pdf), Antonio Niño Díaz: §2.1–2.2 for mapper, registers, and thresholds; §2.3 for camera timing; §3.1 for sensor registers.
