# chis-pocket-camera：logic 模块、数据流与时序详解

AG32 的 `logic/` 实现相机卡带控制器：向 Game Boy 提供 ROM/RAM 分页和相机寄存器接口，控制 M64282FP 曝光与读取，将传感器模拟输出经 ADC 和阈值比较转换为 2bpp 图像，再编码为 Game Boy tile 格式写入 FRAM。RISC-V 程序负责板级初始化，像素处理与图像搬运由逻辑模块完成。

板级连接对应 [`ProDoc_XTALv3_2026-12-08.epro2`](PCB/ProDoc_XTALv3_2026-12-08.epro2) 中的 `ChisPocketCamera_v3_XTAL` 原理图及 PCB。

## 阅读导航

- [1. 模块结构和职责](#s1)
- [2. 时钟、复位与跨时钟采样](#s2)
- [3. 卡带总线和存储器映射](#s3)
- [4. 相机寄存器接口](#s4)
- [5. 相机控制状态机](#s5)
- [6. 单像素采样与阈值量化](#s6)
- [7. BRAM 仲裁、握手和双缓冲](#s7)
- [8. tile 转换与外部 FRAM 写时序](#s8)
- [9. 一次完整拍照如何协作](#s9)
- [10. 引脚对应与 PCB 布局](#s10)
- [11. 参考资料](#s11)

<a id="s1"></a>

## 1. 模块结构和职责

![模块关系与主要数据流](resources/details/01-architecture.png)

`ag32gbd_ip` 连接控制寄存器、像素采集、双缓冲和外部 RAM 搬运模块。U4 Flash 与卡带共用数据总线，由 `rom` 提供高位地址和片选；U3 FRAM 则接到 AG32 的独立 RAM 总线，由 `ram` 选择主机访问或图像写入。

| 文件 / 实例 | 核心职责 | 主要输入 | 主要输出 |
|---|---|---|---|
| [`ag32gbd_ip.v`](logic/ag32gbd_ip.v) / 顶层 | 实例化、总线写采样、`top_D` 读数据选择 | 卡带引脚、系统时钟和复位 | ROM/RAM/传感器引脚、LED |
| [`ag32gbd_rom.v`](logic/ag32gbd_rom.v) / `gbdrom` | 固定 ROM bank 0 与可切换 bank | 地址、同步写事务 | `Rom_a[22:14]`、`Rom_nCS` |
| [`ag32gbd_ram.v`](logic/ag32gbd_ram.v) / `gbdram` | RAM bank、主机写使能、外部 RAM 所有权选择 | 主机总线、内部 writer | FRAM 地址/数据/控制、读回数据 |
| [`ag32gbd_reg.v`](logic/ag32gbd_reg.v) / `gbdreg` | 相机寄存器、阈值写 BRAM、状态读回 | bank、卡带读写、拍照完成 | A000–A005、`Cam_Capture`、阈值写请求 |
| [`ag32gbd_cam.v`](logic/ag32gbd_cam.v) / `gbdcam` | 传感器协议、曝光、像素坐标、字节打包、翻转缓冲 | 参数、PHI、sampler / writer 状态 | 六根传感器控制线、BRAM 写、块提交 |
| [`ag32gbd_sampler.v`](logic/ag32gbd_sampler.v) / `gbdcam.sampler_inst` | ADC 控制、读三个阈值、8 位到 2 位量化 | 开始、X/Y、ADC 和 BRAM 结果 | `SampleDone`、`SampledValue[1:0]` |
| [`ag32gbd_bram_ctrl.v`](logic/ag32gbd_bram_ctrl.v) / `gbdbram_ctrl` | BRAM A 口仲裁、B 口独立读 | 四类请求、`FlipBuffer` | 四类完成信号及读数据 |
| [`ag32gbd_ram_write.v`](logic/ag32gbd_ram_write.v) / `gbdram_write` | 缓冲读出、位平面重排、异步 FRAM 写脉冲 | 完整块通知、BRAM 数据 | RAM 占用、12 位地址、数据、nCS/nWE |
| [`block_ram.v`](logic/block_ram.v) | 1024×8 双端口存储器封装 | 共用时钟、两套地址/使能 | 两个 8 位读口 |

实例层级为：顶层 → `rom / ram / reg / cam / bram_ctrl / ram_write`；`cam` → `sampler` → `alta_adc`；`bram_ctrl` → `block_ram` → `altsyncram`。

[`block_ram_bb.v`](logic/block_ram_bb.v) 声明存储器 IP 黑盒，[`block_ram.qip`](logic/block_ram.qip) 列出 IP 文件；[`ag32gbd_ip_tb.v`](logic/ag32gbd_ip_tb.v) 提供总线与拍照仿真激励。

### 1.1 MCU 初始化与状态指示

[`src/main.c`](src/main.c) 调用 `board_init()`，关闭三个 JTAG 引脚功能后进入空循环。图像通过 `sampler → cam → BRAM → writer → FRAM` 路径处理；顶层的 AHB、DMA 和中断端口保留为 IP 模板接口。

`top_nLED_REC = ~Cam_Capture`，拍照忙时点亮 REC；`top_nLED_RAMIO = ~isGbdWritingRam & ~isAccessingRam`，writer 占用或主机地址命中 RAM 区时点亮 RAMIO。两个 LED 经 R5、R6（470 Ω）接 3V3，由 U2 低电平驱动。

### 1.2 逻辑模块对应的板上器件

| 位号 | 器件 | 与逻辑的关系 |
|---|---|---|
| U2 | AG32VF303VCT6，LQFP100 | 容纳 MCU、可编程逻辑、BRAM、ADC 和时钟资源 |
| U4 | MX29GL640ETTI-70G，64 Mbit NOR Flash | 保存 ROM，`rom` 模块提供分页地址和片选 |
| U3 | FM28V100-TGTR，128 KiB FRAM | 保存图像与存档，`ram` 模块统一选择主机和 writer |
| CONN2 | Game Boy 卡带金手指 | 供电、地址、数据、读写控制和 PHI 输入 |
| CONN3 | B9B-ZR-SM4-TF，相机连接器 | 连接传感器的六路控制、VOUT、5 V 和地 |
| U1 / X1 | TLV75733PDBVR / 25 MHz 有源振荡器 | 提供 3.3 V 电源和系统外部时钟 |

<a id="s2"></a>

## 2. 时钟、复位与跨时钟采样

### 2.1 三个时间尺度

[`gbd.ve`](gbd.ve) 配置 `SYSCLK 100`、`BUSCLK 12.5`、`HSECLK 25`，即系统逻辑 100 MHz、ADC 输入时钟 12.5 MHz、外部时钟源 25 MHz。PHI 按常规 Game Boy 的约 1.048576 MHz 计算。

| 信号 | 来源 / 频率 | 作用 |
|---|---|---|
| `sys_clock` | 100 MHz，`Tsys=10 ns` | 驱动控制寄存器和状态机 |
| `bus_clock → adc_clock` | 12.5 MHz，80 ns | `alta_adc.sclk` |
| `top_CLK → Cart_CLK` | Game Boy PHI；常规约 1.048576 MHz | 传感器节拍参考，通过逻辑采样识别边沿 |
| `Sens_XCK` | 每识别一次 PHI 上升沿翻转一次 | 约 524.288 kHz，`TXCK≈1.907349 µs` |

关系为 `fXCK=fPHI/2`、`TXCK=2Tphi`。一个像素周期约为 190.7 个系统时钟。相机 FSM 由 `sys_clock` 驱动，以检测到的 XCK 边沿作为状态分支的执行条件。

`Last_CLK_Reg <= {Last_CLK_Reg[0], Cart_CLK}` 用两位历史识别 PHI；`Last_XCK_Reg` 再记录生成的 XCK。对于外部 PHI，识别延迟通常约 1–2 个 Tsys；对于已经在系统沿改变的 XCK，相机状态机在后续两个系统沿后识别该边沿。

### 2.2 复位与拍照使能

- `resetn/sys_resetn`：AG32 系统送入逻辑 IP 的低有效复位，使各模块进入初始状态。
- `top_nRST`：U2.68 接 `~RST~`，由 R7（10 kΩ）上拉到 5V0，经 R4（100 Ω）接卡带 CONN2.30；顶层始终输出 `Z`。U2 自身的 NRST 位于 14 脚，接 3V3。
- `Sens_RESET`：传感器低有效复位，正常为 1；相机 FSM 在 XCK 下降沿附近改变它，让低脉冲跨过采样边沿。
- `RamNewRun`：在 `S_RESET0` 拉高，writer 使用 `nAnyReset = sys_resetn && !NewRunReset` 异步清零轮次和搬运状态。
- `Cam_Capture=0`：cam 主 FSM 保持状态；XCK 分频、sampler 和 writer 继续按各自逻辑运行。再次置 1 后，cam 从保留状态继续。

传感器参数、曝光目标和 N 位直接取自 A000–A005，在各自使用时刻生效。

### 2.3 电源与时钟的板级来源

![电源和时钟的来源](resources/details/12-power-clock.png)

CONN2.1 输入 5V0，一路送 CONN3.9 给相机供电，一路进入 U1。U1 的 IN、EN 同接 5V0，OUT 输出 3V3，供 U2、U3、U4 和 X1 使用。C1、C2 分别是稳压器输入、输出侧的 10 µF 电容，C9 是相机 5V0 侧的 10 µF 电容。

X1 是 25 MHz 有源振荡器，OUT（3 脚）接 U2.12 OSC_IN，Enable（1 脚）接 3V3；U2.13 OSC_OUT 留空。

传感器 XCK 的频率来自卡带 PHI 分频；X1 则给检测 PHI、执行状态机和 ADC 接口提供系统节拍。两者在 cam 的边沿检测逻辑中汇合。

3V3 还分为两条经过磁珠的支路：FB1 接 U2.21 VREFP 和 U2.22 VDDA，作为 ADC 参考及模拟供电；FB2 接 U2.50 VDD33。ADC 前端和阈值编码的关系见 §6.2。

<a id="s3"></a>

## 3. 卡带总线和存储器映射

![卡带总线与两种存储器的连接](resources/details/10-board-bus.png)

CONN2 的信号经 100 Ω 串阻进入板内总线。排阻的四个通道分别为引脚 `1↔8、2↔7、3↔6、4↔5`：

| 排阻 | 对应信号 |
|---|---|
| RN4 / RN3 / RN2 / RN1 | A0–A3 / A4–A7 / A8–A11 / A12–A15 |
| RN7 / RN5 | D0–D3 / D4–D7 |
| RN6 | CLK、nWR、nRD、nCS |

串阻外侧使用 `EXT_*` 网名，内侧使用板内信号名；低有效网络标记为 `~WR~`、`~RD~` 等。

### 3.1 当前地址译码

| Game Boy 地址 | 读行为 | 写行为 |
|---|---|---|
| `0000–1FFF` | ROM bank 0 | 低四位为 `A` 时开启普通 RAM 写，否则关闭 |
| `2000–3FFF` | ROM bank 0 | 取数据低 6 位作为 ROM bank |
| `4000–5FFF` | 已选择的 ROM bank | 取数据低 5 位作为 RAM / 相机 bank |
| `6000–7FFF` | 已选择的 ROM bank | 本逻辑无对应 bank 控制 |
| `A000–BFFF`，bank `00–0F` | RAM，内部 writer 占用时返回 0 | RAM；需 `ram_wren=1`，且 writer 未占用 |
| `A000–BFFF`，bank `10` | 相机寄存器，低 7 位地址镜像 | 相机寄存器写 |
| `A000–BFFF`，bank `11–1F` | 无 RAM/相机译码 | 无 RAM/相机译码 |

相机 mapper 使用 6 位 ROM bank 和 5 位 RAM/相机 bank。`ram_wren` 控制普通 RAM 写入；相机寄存器写由 bank 和地址单独译码。

### 3.2 写事务：提交最后一个 nWR 低电平样本

顶层每个系统时钟同步采样 `/WR`，并平行采样所需总线信息：

```text
cart_nwr_samples = 3 级 nWR 历史
cart_write_sample → cart_write_sync → cart_write_previous
总线样本 = {nCS, A[15:13], A[6:0], D[7:0]}，共 19 bit
cart_write_end = !cart_nwr_samples[2] && cart_nwr_samples[1]
```

![卡带写事务采样和提交](resources/details/02-cart-write.png)

e0 是最后一次采到 nWR 低电平的系统沿，e1 是首次采到高电平的系统沿。e2 后 `cart_write_end` 拉高，目标模块在 e3 读取沿前的 `cart_write_previous`，提交 e0 采得的地址、数据和片选。

物理 nWR 上升沿到寄存器更新约为 **2–3 个 Tsys（20–30 ns）**，差异来自 nWR 与系统时钟的相位。

ROM bank、RAM bank 和 RAM 写使能按 `Cart_WriteRegion` 译码；相机寄存器写还要求样本 `nCS=0` 且 region=`101`。

**同步提交用于控制寄存器写。** 普通 FRAM 写的地址、数据和 nWR 经 `ag32gbd_ram` 的组合逻辑直接传递。

### 3.3 ROM：逻辑可见 1 MiB

`bank_id` 复位为 1，可写 `00–3F`；写入 0 即选择 bank 0：

```text
A[15:14] = 00：ROM_A[22:14] = 0
其余地址：      ROM_A[22:14] = {3'b000, bank_id[5:0]}
ROM_nCS = A[15]
```

在有效 ROM 区内，`0000–3FFF` 固定 bank 0，`4000–7FFF` 可切换。每 bank 16 KiB，64 bank 合计 1 MiB。

U4 的 BYTE#（47 脚）接地，按 x8 模式连接。Flash 符号中的 A0 是字地址位，板上 `ROM_A*` 和卡带 `A*` 则按字节地址命名，因而相差一位：

| 字节地址 / 控制 | U4 实际连接 |
|---|---|
| 卡带 A0 | 45 脚 DQ15/A−1，选择一个字中的字节 |
| 卡带 A1–A13 | Flash A0–A12 |
| `ROM_A14–ROM_A22` | Flash A13–A21 |
| 卡带 D0–D7 | Flash Q0–Q7；Q8–Q14 留空 |
| `top_ROM_nCS` | 26 脚 CE# |
| 卡带 nRD / nWR | 28 脚 OE# / 11 脚 WE# |
| 3V3 | 37 脚 VCC、12 脚 RESET# |

ROM 区读事务中，低 14 位字节地址直接来自主机，高位来自 `bank_id`，U4 通过共用的 D0–D7 直接向主机返回数据。

主机 nWR 直接到达 U4 的 WE#，AG32 则在 nWR 释放后提交 mapper 寄存器写。`ROM_A20–ROM_A22` 接到 U4 并由 RTL 固定为 0，分页使用其余 6 位高位地址。

### 3.4 RAM：主机与图像 writer 的组合选择

当 writer 未占用时：

```text
Ram_addr = {regRamBankId[3:0], Cart_a[12:0]}
Ram_nCS  = is_accessing_ram ? Cart_nCS : 1
Ram_nWE  = ram_wren ? Cart_nWR : 1
Ram_nRD  = !Cart_nCS ? Cart_nRD : 1
Ram_dq   = (!Ram_nCS && !Ram_nWE) ? Cart_d : Z
```

16 个 bank × 8 KiB = 128 KiB。`ram_wren` 只控制写入；其开启条件是控制字低四位等于 `A`，例如 `0A` 和 `1A`。

U3 的 DQ0–DQ7 只接 U2.35–42 的 `RAM_DQ*`，与卡带 D0–D7 分开。CE2（6 脚）固定接 3V3，低有效 CE1#（30 脚）、OE#（32 脚）和 WE#（5 脚）分别由 `top_RAM_nCS/nRD/nWE` 控制。R1、R2 各用 10 kΩ 将 CE1# 和 WE# 上拉到 3V3，使接口未被驱动时保持非选中、非写入。

`isGbdWritingRam=1` 时，writer 取得 FRAM 总线所有权：地址变为 `{5'b0, in_Writing_Addr_low[11:0]}`，固定在 RAM bank 0 的前 4 KiB；nCS/nWE 使用 writer 输出，nRD 强制为 1，DQ 由 writer 驱动。主机普通 RAM 读返回 0，写入被屏蔽。曝光期间和块搬运间隙，主机仍可访问普通 RAM。

顶层 `top_D` 的优先级是：`Reg_OutputValid` → 有效 RAM 读 → `Z`。输出 `Z` 时，卡带数据总线由 Game Boy 或 U4 Flash 驱动。

<a id="s4"></a>

## 4. 相机寄存器接口

### 4.1 地址镜像、存储与传感器参数

只有 bank `0x10` 有效；译码只使用 `A[6:0]`，所以 `A000/A080/A100/…` 对应同一个寄存器。主机应先选 bank，再写参数，最后写 A000 触发。

| 寄存器 | 当前实现 | 传感器含义 / 去向 |
|---|---|---|
| A000 | 保存完整 8 位；bit0 直接作为 `Cam_Capture` | 低 3 位决定启动与 P/M 参数 |
| A001 | 保存 8 位 → sensor R1 | N、VH 边缘处理模式、G 模拟增益 |
| A002 | 保存 8 位 → sensor R2 | 曝光高字节 |
| A003 | 保存 8 位 → sensor R3 | 曝光低字节 |
| A004 | 保存 8 位 → sensor R7 | 边缘增强、反相、偏置 |
| A005 | 保存 8 位 → sensor R0 | 零点校准、输出参考调整 |
| A006–A035 | 写入 BRAM `0x200–0x22F` | 4×4 个位置，每位置 L/M/H 三个阈值 |
| 低地址 `36–7F` | 默认 BRAM 写分支 | 写到阈值矩阵之后的 `0x230–0x279` |

A000–A005 在系统复位时清零；阈值 BRAM 保留原内容，由主机写 A006–A035 更新。

阈值写地址公式为：

```text
Bram_Addr = 0x200 | (Cart_WriteAddr - 6)
```

控制模块拉高 `Bram_Req_Write` 并保持地址和数据，看到 `Bram_WriteRegDone` 后撤销。这个接口一次处理一个写请求；等待完成期间执行 `if (Bram_Req_Write)` 分支，新的 `Cart_Write` 不进入寄存器译码。

### 4.2 完成反馈

`Cam_Capture_Finish` 经两位历史检测上升沿后，将 A000 的全部 8 位清零。该赋值位于同一 always 块的末尾，与主机写 A000 同周期发生时，完成清零优先。

读取 A000 返回保存的完整 8 位值，其他寄存器返回 0。

### 4.3 读响应依赖 nCS 边沿

寄存器读采用 nCS 边沿触发的数据锁存：

1. `last_nCS` 采样两位历史；检测到 nCS 下降沿、同时当前 nRD=0 时，锁存当前寄存器读值并置 `Reg_OutputValid=1`。
2. 检测到 nCS 上升沿、同时当前 nRD 仍为 0 时，才清除 `Reg_OutputValid`。
3. 锁存值保持到下一次有效读事件，因此同一次读事务始终返回同一数据。

nCS 边沿处理位于 `if (!Cart_nRD)` 内，因此 nRD=1 时，读数据和 `Reg_OutputValid` 均保持原值。

<a id="s5"></a>

## 5. 相机控制状态机

![拍照主状态机](resources/details/03-capture-fsm.png)

相机主 FSM 包含 11 个状态，由 `sys_clock` 驱动。图中的 XCK↑/↓、PHI↑/↓ 表示边沿识别事件，条件判断使用沿前值；`Cam_Capture=0` 时保持当前状态。图中 `c=exposure_counter`、`s=small_counter`、`r=counter_read`、`pulse=reset_pulse_send`，`E=A002:A003`，`R=N ? 16128 : 16384`；`R0.D0` 表示配置寄存器为 R0、位掩码为 D0。

cam 主状态和串行位掩码采用 one-hot 编码，sampler 的 6 个状态也采用 one-hot；BRAM 和 writer 状态使用普通二进制常量。

### 5.1 状态与输出

| 状态 | 关键动作 | 离开条件 |
|---|---|---|
| `S_IDLE` | Capture=1 时等 XCK 上升沿；恢复传感器初始控制值，清 Finish | 进入 `S_RESET0` |
| `S_RESET0` | `RamNewRun=1`；`FlipBuffer=0`；XCK 下降沿检查 `reset_pulse_send`：为 0 时拉低 RESET 并置标志，为 1 时拉高 RESET | RESET 拉高后进入配置 |
| `S_CONFIG` | `RamNewRun=0`；串行写传感器 8 个寄存器 | 最后 R0 的 LOAD 脉冲结束 |
| `S_WAIT0` | 对齐 XCK 上升沿，清曝光计数 | 进入 `S_START` |
| `S_START` | 在连续两次 PHI **上升沿**识别事件中置 START=1、再置 0，计数变为 1 | 进入曝光 |
| `S_EXPOSURE` | 每个 XCK 上升沿比较/增加曝光计数 | 等于 `8E` |
| `S_WAIT1` | 三次 XCK 上升沿：第 1 次推进小计数；第 2 次初始化坐标、排队首次采样并置 READ=1；第 3 次进入 READ 状态 | 进入读取循环 |
| `S_READ` | 按 XCK 推进坐标；系统时钟下执行采样等待、结果打包、BRAM 握手 | 计数旧值等于读取长度 R |
| `S_WAIT2` | 四次 XCK 上升沿后进入结束复位；仍可收尾 BRAM 写握手 | 小计数旧值为 3 |
| `S_RESET1` | 相邻 XCK 下降沿产生结束 RESET 低脉冲 | 进入 FINISH |
| `S_FINISH` | 等待 writer 空闲 | Finish=1，回 IDLE |

### 5.2 传感器串行配置：11 bit × 8

每个寄存器的配置字是 `{3 bit 寄存器号, 8 bit 数据}`，MSB 先行。`config_bit_state` 是 11 位 one-hot 掩码，从 bit10 右移到 bit0，表达式 `|(DataReg & mask)` 选出 SIN。

| 发送次序 | sensor 地址 | 数据来源 |
|---|---|---|
| 1 | R1 | A001 |
| 2 | R2 | A002 |
| 3 | R3 | A003 |
| 4 | R4 / P | `Reg4(A000[2:0])` |
| 5 | R5 / M | `Reg5(A000[2:0])` |
| 6 | R6 / X | 固定 `01` |
| 7 | R7 | A004 |
| 8 | R0 | A005 |

| A000 低三位 | P | M | X | 参考含义 |
|---|---|---|---|---|
| `001` | 00 | 01 | 01 | 负向 1D 处理 |
| `011` | 01 | 00 | 01 | 正向处理，常规拍照使用 |
| `101` / `111` | 01 | 02 | 01 | 边缘提取相关模式 |

`Reg4/Reg5` 根据 A000 的低三位选择 P/M。滤波、模拟增益和偏置由 M64282FP 按这些寄存器配置执行。

![传感器配置位序与 LOAD 波形](resources/details/04-sensor-config.png)

cam 在检测到 XCK 下降沿后更新 SIN，传感器在下一次物理 XCK 上升沿采样。XCK 由系统沿生成，cam 在后续第二个系统沿识别该边沿并更新 SIN：

![SIN 更新的系统时钟展开](resources/details/04-sensor-config-detail.png)

识别到 D0 对应的 XCK 上升沿后，cam 置 `need_load_sig`。随后第一次 PHI 下降沿识别事件拉高 LOAD，再下一次拉低。LOAD 高宽约 `Tphi=TXCK/2≈0.954 µs`，横跨 XCK 下降沿。

### 5.3 曝光和读取长度

```text
E = (A002 << 8) | A003
exposure_steps_xck = E × 8              // 19 bit
N = A001[7]
R = N ? 16128 : 16384                  // 126 或 128 行 × 128 像素
```

曝光增量每步约 `8×TXCK = 15.258789 µs`。例如 E=`0030`，仅曝光增量约 732.42 µs；E=`0300` 时约 11.71875 ms。读取主体分别约 30.761719 ms（N=1）和 31.25 ms（N=0）。触发到 Finish 还包含复位、88 bit 配置、等待状态和 writer 收尾。

**E=0 时的计数：** START 结束时 `exposure_counter=1`，EXPOSURE 等待计数等于目标 0。19 位计数器回绕后才满足退出条件，对应约 `2^19×TXCK=1 s`。

### 5.4 像素坐标、打包与帧尾

`PixelX`、`PixelY` 都为 7 位。读取期间每次 XCK 上升沿：X 从 0 到 127；X=127 时归零并使 Y 加一。当旧坐标为某组第 8 行末端（`X=127 && Y[2:0]=7`）时，翻转缓冲并通知 writer。

sampler 完成后：

```text
ByteDataBuffer = {旧 ByteDataBuffer[5:0], SampledValue[1:0]}
```

连续 4 个像素 `p0,p1,p2,p3` 变成 `{p0,p1,p2,p3}`，左侧像素在高位。`PixelX[1:0]==3` 且写接口空闲时，cam 提交一个 BRAM 字节。8 位的 `write_offset_cnt` 从 0 递增到 255 后回绕到 0，衔接下一块。

写请求与最后一个像素的移位在同一沿产生，BRAM 控制器在后续沿才接受，因此会看到更新后的完整字节。

**一帧内的采样和写入数量：**

| 模式 | cam 接受的采样结果数 | 提交的打包字节 | 完整块 / FRAM 字节 | 最后一次采样逻辑坐标 |
|---|---:|---:|---:|---|
| N=0 | 16385 | 4096 | 16 / 4096 | `(0,0)`，Y 回绕 |
| N=1 | 16129 | 4032 | 15 / 3840 | `(0,126)` |

WAIT1 排队首个 `(0,0)` 采样，READ 再推进 R 次坐标并请求采样，共产生 R+1 个结果。最后一个结果落在下一组像素的开头，留在打包寄存器中。

writer 按完整的 8 行块写出，从顶部块开始。N=0 输出 16 块；N=1 的 126 行输出 15 块，末尾 6 行的 192 字节保留在 BRAM 中。

<a id="s6"></a>

## 6. 单像素采样与阈值量化

### 6.1 从 XCK 到采样开始

![单像素请求与数据流](resources/details/05-pixel-pipeline.png)

ADC 转换与阈值读取部分重叠；阈值地址中的 `x=X mod 4`、`y=Y mod 4`。

![像素节拍到 ADC 启动的波形](resources/details/05-pixel-launch.png)

在 `S_READ` 的稳态像素循环中，将物理 XCK 上升沿记为 e0。cam 在 e2 识别边沿、更新坐标并置 `RequestSampleStart=1`；e3 开始检查 `SampleWaitCnt > 39`，计数旧值从 0 到 40 共 **41 次执行**，e43 置 `SampleStart=1`。sampler 经两位历史在 e45 接受开始请求，同时拉高 `adc_en` 并请求 L 阈值。因此，XCK 到 ADC 使能为 **45 个 Tsys（450 ns）**，其中等待计数段为 **41 个 Tsys（410 ns）**。这段等待给 VOUT 及板上 RC 前端留出建立时间。

sampler 在 `S_IDLE` 接受 SampleStart 上升沿。cam 按 XCK 独立推进像素坐标；sampler 在相邻像素节拍之间完成采样和量化。

### 6.2 模拟前端与 ADC 接口

![传感器模拟输出与 ADC 前端](resources/details/11-analog-front-end.png)

CONN3.2 的 `SENS_VOUT` 经 R3（1 kΩ）串入 `SENS_VO_ADC`，再到 U2.15 ADC_IN10。C11（180 pF）从 ADC 节点接地，与 R3 构成一阶 RC 低通：

```text
τ = R × C = 1 kΩ × 180 pF = 180 ns
fc = 1 / (2πRC) ≈ 884 kHz
```

D1 为 BAT54W，阳极接 ADC 节点，阴极接 3V3；节点高于 3V3 一个正向压降时，电流可经 D1 流向 3V3。TP2 也接在 `SENS_VO_ADC` 上。

U2 的 VREFP 和 VDDA 同接 FB1 后的 `VDDA` 网络，参考电压来自 3V3。相机由 5V0 供电，六路控制信号直接接 AG32 IO；原理图中带 `_3V` 后缀的控制标签与 CONN3 侧标签相连，PCB 合并为 `SENS_*` 网络。

`alta_adc` 配置为：

```text
enb  = !adc_en          // 低有效使能接口
sclk = adc_clock
insel = 5'b01011        // ADC_IN10
stop = 0
```

ADC 输出为 12 位，sampler 取 `adc_db[11:4]` 作为阈值比较的 8 位强度值。

EOC 记录在三位历史中，完成判断使用 `AdcEocEdge[1] && !AdcEocEdge[0]` 检测**下降沿**。sampler 在识别到该事件时锁存 `db[11:4]`，随后关闭 ADC 并进入阈值比较。

### 6.3 阈值矩阵地址

每个 4×4 周期位置存三个阈值，排列为逐行、逐列、每列 L/M/H：

```text
m = 4 × (Y & 3) + (X & 3)
addr_L = 0x200 + 3m
addr_M = 0x200 + 3m + 1
addr_H = 0x200 + 3m + 2
```

例如 `(X,Y)=(5,6)` 取周期位置 `(1,2)`，m=9，地址为 `21B/21C/21D`，对应主机寄存器 `A021/A022/A023`。阈值选择随 X/Y 每 4 个像素重复，形成有序抖动的空间周期。

阈值按 L、M、H 的顺序比较：

| 条件 | 输出 2bpp | 灰阶 |
|---|---|---|
| `AdcOutput < L` | `11` | 黑 |
| 否则 `< M` | `10` | 深灰 |
| 否则 `< H` | `01` | 浅灰 |
| 否则 | `00` | 白 |

等于阈值时继续下一项比较。L<M<H 时，四档灰阶分别对应 `<L`、`L≤值<M`、`M≤值<H`、`≥H`。改变阈值顺序会使部分区间合并或消失。

16 个周期位置使用相同阈值时，整幅图采用统一的四级量化；设置不同阈值时，相近亮度会在 4×4 区域内分配到不同灰阶，形成抖动纹理。传感器增益、偏置和 ADC 参考电压共同决定像素的量化结果。

### 6.4 sampler 状态机与完成握手

| 状态 | 动作 |
|---|---|
| `S_IDLE` | 检测开始上升沿，开启 ADC，发 L 读取请求；等旧 Ready 清除后进入 LOW |
| `S_REQUEST_LOW` | 捕获 L，撤销请求，再发 M 请求 |
| `S_REQUEST_MID` | 捕获 M，撤销请求，再发 H 请求 |
| `S_REQUEST_HIGH` | 捕获 H，撤销请求，转 WAIT |
| `S_WAIT` | 等 EOC 下降沿，锁存 ADC 高 8 位并关闭 ADC |
| `S_OUTPUT` | 比较阈值，置一次 `regSampleDone`，返回 IDLE |

`ReadyToTransit/ReadyToTransit2` 区分相邻读取的完成信号。内部完成脉冲 `regSampleDone` 移入 7 位历史 `HoldSampleDone`，各位经 OR 得到 `SampleDone`，将脉冲展宽为 **7 个 Tsys**，输出比内部脉冲晚一个系统沿。

![EOC 结束、2bpp 输出与 cam 接收波形](resources/details/05-pixel-completion.png)

以首次采到 EOC=0 的系统沿为 f0，且 L/M/H 已读完：f1 锁存 ADC 输出，f2 产生 2bpp 和内部 Done，f3 拉高 `SampleDone`。cam 在 f4 使用 `SampleDone && SampleStart` 接受结果并清除 `SampleStart`，使展宽的 Done 只打包一次。

<a id="s7"></a>

## 7. BRAM 仲裁、握手和双缓冲

### 7.1 1 KiB 存储布局

| BRAM 范围 | 字节数 | 实际用途 |
|---|---:|---|
| `000–0FF` | 256 | 图像缓冲 A：128 像素 × 8 行 × 2 bit |
| `100–1FF` | 256 | 图像缓冲 B：同上 |
| `200–22F` | 48 | 4×4×3 阈值矩阵 |
| `230–279` | 74 | 对应寄存器低地址 `36–7F` 的写入区 |
| `27A–3FF` | 390 | 未使用；空闲端口地址为 `3FF` |

每行占 32 字节，块内第 0–7 行的起始偏移依次为 `00、20、40、60、80、A0、C0、E0`。

`block_ram.v` 封装 1024×8 双端口存储器，两个端口共用 `sys_clock`，读数据经过输出寄存器。`bram_ctrl` 按同步读延迟安排地址、使能和完成信号。

### 7.2 端口分工与仲裁

端口 A 在空闲时按顺序选择：

```text
RequestWriteReg > RequestReadReg > RequestWriteBuffer
阈值写            阈值读           图像字节写
```

控制器每次回到 Idle 时按上述优先级接受一个请求，完成后再仲裁下一次请求。

端口 B 为只读端口，供 writer 读取完整图像块，与端口 A 并行工作。

两个 FSM 都在 Idle 检查请求**电平**。请求方保持请求直到收到完成信号，再撤销请求；如果回到 Idle 时请求仍为高，控制器会再次接受它。

### 7.3 从接受请求起计算的精确周期

![BRAM 读取请求与数据流](resources/details/06-bram-handshake.png)

e0 表示控制器在 Idle 中接受已经拉高的请求；若请求方也在 e0 用非阻塞赋值才拉高请求，接受还要再晚一个系统沿。

![BRAM 读取的状态与握手波形](resources/details/06-bram-handshake-wave.png)

| 事务 | e0 后状态 | 中间过程 | 完成信号在何沿后为 1 | 何时重新可接受请求 |
|---|---|---|---|---|
| A 口阈值读 | RegRead | e1 RegOutput；e2 Wait2 | e3，数据同时锁存 | e5 |
| B 口缓冲读 | Reading | e1 Output；e2 Wait1 | e3，数据同时锁存 | e5 |
| A 口阈值写 | RegWrite | e1 等待；e2 Wait_RegWrite | e3 | e5 |
| A 口缓冲写 | BufferWrite | e1 Wait_BufferWrite | e2 | e4 |

完成信号均保持一个系统周期。请求方在下一沿看到完成信号并撤销请求，读数据则保持到下一次读取。

阈值写的 `wren_a` 从 e0 后到 e3 后保持为高，缓冲写保持到 e2 后，因此同一地址和数据跨越多个写入沿，最终保留该字节。

### 7.4 双缓冲：翻转读写角色

```text
FlipBuffer=0：A 口写缓冲 A；B 口读缓冲 B
FlipBuffer=1：A 口写缓冲 B；B 口读缓冲 A
```

控制器接受请求时，将当前缓冲基址与 offset 锁存为 BRAM 地址，整个事务使用该地址；后续请求按新的 `FlipBuffer` 取基址。

![双缓冲与生产消费关系](resources/details/07-ping-pong.png)

首块采集期间 writer 处于 IDLE。每完成 8 行，cam 翻转 `FlipBuffer` 并发出块通知，将填满的缓冲交给 writer，同时开始填另一块。writer 接受通知后连续读取 256 字节，写出后回到 IDLE。

PHI=1.048576 MHz 时，一块的采集时间为：

```text
1024 × TXCK = 1.953125 ms
```

writer 用约 65.39 µs 将上一块从 BRAM 转存到 FRAM，占块周期的 3.35%。

<a id="s8"></a>

## 8. tile 转换与外部 FRAM 写时序

### 8.1 从打包像素到位平面

cam 缓冲中每个字节包含连续 4 个 2 位像素；Game Boy tile 每行 8 像素，按低位平面、高位平面两个字节存储。writer 重排像素位平面，并按 tile 顺序读取缓冲。

![像素字节到 tile 位平面](resources/details/08-tile-format.png)

低位平面收集 8 个像素的 bit0，高位平面收集 bit1，左侧像素对应平面字节的 bit7。

两个输入字节按位记为：

```text
Cache_iajbkcld = i a j b k c l d
Cache_menfogph = m e n f o g p h
```

则偶地址写 `a b c d e f g h`，奇地址写 `i j k l m n o p`。对应取位分别为两个输入的 `6,4,2,0` 和 `7,5,3,1`。例如像素 `[0,1,2,3,0,1,2,3]` 打包为 `1B 1B`，重排得到低位平面 `55`、高位平面 `33`。

### 8.2 访问顺序与地址公式

`ix` 是缓冲行内字节下标，只取 `0,2,…,30`；`iy` 是块内行号 `0…7`。

```text
读地址 0 = 32iy + ix
读地址 1 = 32iy + ix + 1
```

writer 对某个 ix 先遍历全部 8 个 iy，再令 ix+=2。这样每次连续写 16 字节正好是一张 8×8 tile，16 张横向 tile 构成一个 256 字节块。

对于像素 `(X,Y)` 的平面字节：

```text
block  = floor(Y / 8)
tile_x = floor(X / 8)
tile_y = Y mod 8
addr   = block×256 + tile_x×16 + tile_y×2 + plane
plane=0：低位平面；plane=1：高位平面
bit   = 7 - (X mod 8)
```

`round_cnt` 是 4 位块号，外部地址 `{round_cnt, offset_cnt}` 共 12 位。writer 从 bank 0 的 `0000` 开始写入，16 块依次覆盖 `0000–0FFF`，映射到 Game Boy `A000–AFFF`，随后块号回绕到 0。

### 8.3 writer 状态与握手

| 状态 | 操作 |
|---|---|
| `S_IDLE` | 通过四位历史中 `[2]/[3]` 检测块通知上升沿；选中 FRAM，置 `WriteStart` |
| IDLE 内等待 | 计数旧值 0–9，然后下一沿进入 READ_0；`WriteStart` 期间占用 RAM |
| `S_WORK_READ_0` | 请求当前 tile 行的第一个缓冲字节 |
| `S_WORK_READ_1` | 捕获首字节，预置偶数 FRAM 地址，发第二个读取请求 |
| `S_WORK_WAIT_READ` | 捕获第二字节，开始拉低 nWE |
| `S_WORK_WRITE_0` | 等待后设置低位平面数据 |
| `S_WORK_WRITE_1` | 等数据建立，拉高 nWE 完成首写；高电平期间换地址；再拉低 nWE 并设置高位平面数据 |
| `S_WORK_WAIT` | 等数据建立后拉高 nWE；推进 iy/ix，块尾返回 IDLE |

`Gbd_Writing_Ram = (State != S_IDLE || WriteStart)`，RAM 占用从 `WriteStart=1` 开始，涵盖启动等待、BRAM 读取和 FRAM 写入。所有步骤均由 100 MHz 系统时钟驱动。

### 8.4 FRAM 双字节写的实际周期

以块被接受、nCS 拉低的沿为 c0，`Tsys=10 ns`。c0 到 c24 完成启动等待和两次 BRAM 读取，随后写出第一个 8 像素组的两个位平面字节：

![首个像素组的低位平面写入波形](resources/details/09-fram-write.png)

![首个像素组的高位平面写入及字节间隔](resources/details/09-fram-write-high.png)

| 系统周期 | 事件 | 对外部 FRAM 的意义 |
|---:|---|---|
| c24 | nWE 从 1 到 0 | 开始首字节写窗口 |
| c30 | 设置低位平面数据 | 距结束沿 110 ns |
| c41 | nWE 从 0 到 1 | 锁存低位平面；低脉宽 170 ns |
| c44 | 地址变为下一个奇地址 | 首写后旧地址保持 30 ns |
| c49 | nWE 再次为 0 | 两次写之间高电平 80 ns |
| c51 | 设置高位平面数据 | 距结束沿 110 ns |
| c62 | nWE 再次为 1 | 锁存高位平面；低脉宽 130 ns |

计数条件使用旧值，因此“等到 5”从 0 开始实际经过 6 次执行，“等到 10”对应 11 次。

普通组随后以 51 个 Tsys 的间隔推进，每块有 128 组：

```text
首组完成 c62
最终组完成 c62 + 127×51 = c6539
一块总占用时间 = 6539×10 ns = 65.39 µs
```

最后一个字节写完时，writer 拉高 nWE/nCS 并返回 IDLE，`Gbd_Writing_Ram` 随之撤销，FRAM 接口切回主机访问。

<a id="s9"></a>

## 9. 一次完整拍照如何协作

1. 主机向 `4000–5FFF` 写 `10`，将 A000–BFFF 映射到相机寄存器。
2. 写 A001–A005 参数和 A006–A035 的 48 个阈值。阈值经 `reg → bram_ctrl A口` 写入固定矩阵区。
3. 向 A000 写 `03` 等 bit0=1 的值；`Cam_Capture` 随之为 1，REC 指示有效。
4. cam 对齐 XCK，复位/配置传感器，同时通过 `RamNewRun` 让 writer 从块 0 开始。
5. START 脉冲启动曝光；曝光结束后 READ 有效，cam 以 XCK 节拍推进逻辑像素。
6. 每像素启动 sampler，ADC 与三个阈值读取配合，生成 2bpp；cam 每 4 像素写一个 BRAM 字节。
7. 每 8 行翻转缓冲并发块通知。writer 通过 BRAM B 口读取上一块，转换位平面并占用 FRAM 约 65.39 µs；cam 同时填下一块。
8. 读取计数结束后 cam 关闭 READ，发送结束 RESET，并等待 writer 空闲。
9. `Cam_Capture_Finish` 上升，经 reg 模块清 A000；主机在新的有效读事务中可观察到忙位变为 0。

<a id="s10"></a>

## 10. 引脚对应与 PCB 布局

### 10.1 逻辑端口与 U2 引脚

`gbd.ve` 的顶层端口通过 U2 焊盘连接到 PCB 网络。下表按功能归组，向量对应的引脚号均按位号从低到高排列。

| 逻辑端口 | U2 引脚 | PCB 网络 / 去向 |
|---|---|---|
| `top_CLK / top_nWR / top_nRD / top_nCS` | 80 / 81 / 82 / 83 | CLK、WR、RD、CS，经 RN6 接 CONN2 |
| `top_A[15:0]` | 84,85,86,87,88,89,90,91,95,96,97,98,79,78,71,70 | A0–A15，经 RN4–RN1 接 CONN2 |
| `top_D[7:0]` | 1,2,3,4,5,7,92,93 | D0–D7，与 U4 共用，经 RN7/RN5 接 CONN2 |
| `top_ROM_A[22:14]` | 65,66,67,69,61,62,77,64,63 | ROM_A14–ROM_A22 → U4 |
| `top_ROM_nCS` | 30 | U4.26 CE# |
| `top_RAM_A[16:0]` | 34,33,32,31,48,47,46,51,58,59,44,60,52,57,53,55,54 | RAM_A0–RAM_A16 → U3 |
| `top_RAM_DQ[7:0]` | 35,36,37,38,39,40,41,42 | RAM_DQ0–RAM_DQ7 → U3 |
| `top_RAM_nCS / top_RAM_nWE / top_RAM_nRD` | 43 / 56 / 45 | U3.30 CE1# / U3.5 WE# / U3.32 OE# |
| `top_SENS_READ / XCK / RESET / LOAD / SIN / START` | 16 / 17 / 23 / 18 / 24 / 25 | CONN3.3 / .4 / .5 / .6 / .7 / .8 |
| ADC_IN10 | 15 | SENS_VO_ADC，经 R3 接 CONN3.2 |
| `top_nRST` | 68 | R4 → CONN2.30 |
| `top_nLED_REC / top_nLED_RAMIO` | 29 / 26 | LED1 / LED2 阴极，低有效 |

ADC_IN10 由 `alta_adc.insel` 选通。完整连接见 [焊盘网络表](resources/details/hardware/pcb-pad-nets.csv) 和 [引脚对照表](resources/details/hardware/gbd-pin-check.csv)。

### 10.2 器件分区与布线

PCB 上，相机连接器 CONN3 位于顶部，U1 电源区位于左上，U3 FRAM 位于左侧，U2 AG32 位于下部偏左，U4 Flash 位于右侧。RN1–RN7 位于底部金手指与核心器件之间：卡带信号先经过串阻进入内部总线，再分别到 AG32 和 Flash。

相机控制线从 CONN3 引向 U2；VOUT 经 R3 串入 U2.15，C11 和 D1 从该节点分支，分别提供滤波和钳位。X1 位于 U2 与 U4 之间，其输出接 U2.12 OSC_IN。FRAM 的 17 根地址线、8 根数据线和 3 根控制线连接 U2 与 U3。

PCB 设有 Top、Bottom 及命名为 `GND`、`VCC` 的两个内层；两内层均包含 GND 铺铜区域。[`PCB/readme.md`](PCB/readme.md) 的制作参数为四层、0.8 mm、沉金。

<a id="s11"></a>

## 11. 参考资料

- [`logic/`](logic/)：模块实现、状态机和周期计数。
- [`gbd.ve`](gbd.ve)、[`platformio.ini`](platformio.ini)、[`src/main.c`](src/main.c)：引脚、时钟、IP 配置和 MCU 初始化。
- [`ProDoc_XTALv3_2026-12-08.epro2`](PCB/ProDoc_XTALv3_2026-12-08.epro2)：原理图 P1、PCB、器件和符号库。
- [`README.md`](README.md)、[`PCB/readme.md`](PCB/readme.md)：项目说明和制板参数。
- [Game Boy Camera Technical Information v1.1.1](../gb_camera_doc_v1_1_1.pdf)，Antonio Niño Díaz：§2.1–2.2 的 mapper、寄存器和阈值；§2.3 的相机时序；§3.1 的传感器寄存器。
