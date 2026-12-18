# CHIS-CAM 8 MiB 全片烧录（FlashGBX 5.2.1）

适用于装有 MX29GL640EBTI 的 CHIS-CAM。**整片擦除会清空 NOR 上的目录、所有槽位和存在 NOR 里的存档、相册。请先备份需要保留的数据。** 两份配置都只用于整片操作，不支持保留部分槽位。

## 操作顺序

1. 先将仓库根目录的 `ag32gbd_CHIS_CAM_8MiB_batch.bin` 按原有 AG32 更新流程烧入卡带控制器，彻底断电后再使用。这个文件是控制器固件，不能当合卡 ROM 写入 NOR。
2. 将本目录 `config` 下的相应文件按原层级放入 FlashGBX 的配置目录，重启 FlashGBX。GBFlash 纯配置只需要 `fc_DMG_CHIS-CAM_GBFlash.txt`，可以不启用插件。
3. 选择 DMG 模式、**3.3 V**。可在自动分析结果中选择下表对应的配置，也可在主界面 `Profile` 中直接选择后点击 `Write ROM`。若有物理电压开关，先将其置于 3.3 V。选择恰好 **8,388,608 字节**的合卡 ROM，从偏移 0 全片擦写，保留写后校验。不要覆盖为 5 V，也不要选差分写入。
4. 等待写入与校验结束，断电后再用主机启动。发生意外断电或校验失败时，检查固件、供电和配置后重新完整写入，不从旧位置续写。

分析时建议启用 `Limit voltage when analyzing Game Boy carts`。两份配置都参与自动匹配，但 `C2 C2 7E 7E` 也会匹配其他卡带。请确认选中的是与烧录器对应的 CHIS-CAM 配置，不要直接接受 BennVenn 或 ChisFlash 的默认项。

| FlashGBX 中的配置名称 | 使用条件 |
| --- | --- |
| `CHIS-CAM 8 MiB (GBFlash only, MBC5, full erase)` | GBFlash 纯配置，要求能实际断电重启卡带。用上电空读给 AG32 留出启动时间，然后发解锁指令。空读不保证固定延时，**不会在擦除前检查解锁状态或强制校验文件长度**。请先确认固件与镜像大小，不要用于 GBxCart RW。 |
| `CHIS-CAM 8 MiB (MAC-GBD, full erase)` | 需要 `fc_DMG_CHIS-CAM.txt` 和 `plugins/chis_cam.py`。重启时允许加载 CHIS-CAM 插件。适合首次实卡验证、GBxCart RW、Joey Jr 或需要 MAC-GBD 匹配的情况。要求 L12 以上（含 L12）、卡带电源控制及 3.3 V。插件上电等待 200 ms，擦除前检查 BANK 511 和 0 的寄存器状态，失败即中止。未加载插件时本配置不执行擦除。 |

## 上电协议

- AG32 上电后第一次对 `0000–7FFF` 的写入决定模式。精确写入 `4000=1F` 进入原合卡目录，`4000=1A` 开放 9 位 BANKID，其余首写保持常规 MAC-GBD。普通模式和目录运行中再写 `1A` 不会进入烧录模式。
- 解锁后按 MBC5 选 BANK：`2000–2FFF` 写低 8 位（FlashGBX 用 `2100`），`3000–3FFF` 写第 8 位。`0000–3FFF` 固定为 BANK 0；`4000–7FFF` 可选 BANK 0–511，共 512 × 16 KiB。无需选择 SLOT。NOR 使用 `/WR` 和 AMD 指令，缓冲区 32 字节。
- **卡带断电后，解锁状态和 BANKID 均不保留。** 每次重新上电都必须先写 `4000=1A`，再写入目标 BANK 的高低位。纯配置通过 FlashGBX 的 `power_cycle` 和 `unlock` 执行；GBxCart RW 原生上电会抢先写 `0000=FF`，须用插件。插件保留 `mbc=0xFC`，仅在该配置的写入流程中临时使用 MBC5（`0x19`）和 AMD 指令集，无需修改 FlashGBX 源码。

## 验证范围

RTL 仿真覆盖普通模式、目录、选择槽位、512 个 BANK 的地址边界及断电重入。主机测试运行 FlashGBX 的实际配置解析、选 BANK、擦写和 CRC 流程，模拟 USB 对端。已覆盖 GBFlash v1.3（两种方案）、GBxCart RW v1.4/v1.4a 和 Joey Jr V2C（插件）的 L16 路径。测试不连接实卡，不能证明实物上电时序、编程脉冲或 NOR 擦写已通过。

在仓库根目录用 PowerShell 运行（Icarus Verilog 需在 PATH 中）：

```powershell
$f = 'D:\programs\GameBoy\FlashGBX-5.2.1-copy'
& "$f\Python\python.exe" -B tool\flashgbx\check\test_host.py $f
$src = @('ip','rom','reset','ram','reg','cam','sampler','ram_write','bram_ctrl') | ForEach-Object { "logic/ag32gbd_$_.v" }
iverilog -g2012 -s chis_cam_tb -o "$env:TEMP\chis_cam.vvp" tool\flashgbx\check\chis_cam_tb.sv $src
vvp "$env:TEMP\chis_cam.vvp"
```
