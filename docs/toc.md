# Chis Pocket Camera

DIY制作手册

## 项目简介

Chis Pocket Camera 是一张原版ポケットカメラ（Game Boy Camera）的烧录版卡带，实现了以下功能

- ✅在AG32VF303上从零实现了MAC-GBD的功能，响应与原版十分接近。
    无损改装原版卡带，不需要拆焊
- ✅可以烧录为合卡或单卡，支持运行自制相机ROM
>    合卡只建议使用本项目的菜单，用作纯相机合卡+存档管理
>    NOR Slot |	NOR Addr Range	| Content
>    ------|-------------------|-----
>    0	| 000000-0FFFFF	| 菜单 ROM
>    1	| 100000-1FFFFF	| SRAM 备份, 可保存8份128KB存档
>    2	| 200000-2FFFFF	| Photo!
>    3	| 300000-3FFFFF	| ポケットカメラ(日版或汉化版)
>    4	| 400000-4FFFFF	| Game Boy Camera rev US/EU
>    5	| 500000-5FFFFF	| Game Boy Camera rev Gold
>    6	| 600000-6FFFFF	| Hello Kitty Pocket Camera
>    7	| 700000-7FFFFF	| デバガメテスター, SECOND IMPACT
- ✅使用 FRAM 保存存档，无需电池。
- ✅支持FlashGBX的Live View（超频模式暂未支持）

[项目仓库 ↗](https://github.com/krovma/chis-pocket-camera)

![成品卡带实拍](resources/IMG_0406.JPG)

## PCB 与 BOM，焊接指南

项目的 [PCB 目录](https://github.com/krovma/chis-pocket-camera/tree/master/PCB)下有立创 EDA 工程和 Gerber 文件。

### 嘉立创 PCB 下单参数

| 项目 | 参数 |
| --- | --- |
| 层数 | 4 层 |
| 叠层/阻抗 | 不关键，`JLC04081H-7628`和`JLC04081H-3313`均使用过 |
| 板厚 | 0.8 mm |
| 铜厚 | 外层1oz/内层0.5oz（默认） |
| 焊盘喷镀 | 沉金，建议2u更耐用 |
| 用户编号 | 二维码，板上已经预留6*6mm白色方块 |
其他的看心情

### BOM 详情与器件说明
>> 英文版使用LCSC链接
|No.|	总量|	位号|	说明|
|--|--|--|--|
|1|	2|	C1,C2|	10uF 0603 MLCC|
|2	|7	|C3,C4,C5,C6,C7,C8,C10|	100nF 0603 MLCC|
|3	|1	|C9|	47uF 1206 25V+ MLCC|
|4	|1	|C11|	不焊|
|6	|1	|CONN3|	"JST型号：B9B-ZR-SM4-TF\n替代料：立创商城 [C7529396](https://item.szlcsc.com/8629783.html) \nLCSC [C722677]|(https://www.lcsc.com/product-detail/C722677.html)"|
|7	|1	|D1|	BAT54W SOD-123|
|8	|2	|FB1, FB2|	使用0Ω即可|
|10|	1|	LED1|	红色或者其他喜欢的颜色，非透明壳可以不焊，限流电阻为R5|
|11|	1|	LED2|	绿色或者其他喜欢的颜色，非透明壳可以不焊，限流电阻为R6|
|12|	3|	R1,R2,R7|	10kΩ 0603|
|13|	1|	R3|	1kΩ 0603|
|14|	1|	R4|	100Ω或者470Ω 0603|
|15|	2|	R5,R6|	红色建议5.1k，绿色建议10k|
|16|	1|	R8|	不焊 或者 470Ω|
|17|	7|	RN1,RN2,RN3,RN4,RN5,RN6,RN7|	470Ω排阻 0603*4|
|19|	1|	U1|	3.3V LDO， 建议型号 ME6211或TLV757-33|
|20|	1|	U2|	AG32VF303VCT6，建议从淘宝购买比较便宜|
|21|	1|	U3|	FRAM，型号 FM28V100TG(TR)，全新的比较贵可以用回收的|
|22|	1|	U4|	NOR Flash，型号 MX29GL640EBTI-70G|
|23|	1|	X1|	25MHz 有源晶振 3225规格，参考型号为YXC OT322525MJBA4SL|


### 焊接指南

准备好PCB（拍摄使用的PCB少一个电阻R8，不影响）
![PCB](resources/IMG_0262.JPG)
按图片焊接元件，有一定难度，建议使用热风枪或加热台焊接。
![焊接参考图](resources/guide.png) >>英文版使用guide_en.png
芯片方向参考
![成品参考](resources/IMG_0265.JPG)

>> 下面这行做一个强调块
** 焊接不熟练的请仔细检查排阻、三个IC的引脚、9P插座是否有连锡、虚焊等焊接不良 **

## 固件烧录
烧录通过PCB预留的SWD接口进行，需要使用一个2.56mm * 4的烧录夹/烧录针（实在没有的话用四根带针的杜邦线凑合）。

**烧录器需要可以对目标供电，推荐使用 DAP-Link 烧录。**
![烧录夹](resources/IMG_0266.JPG)
![DAPLINK](resources/IMG_0267.JPG)

### 接线方式
1. DAP-Link
|PCB|DAP-Link|
|--|--|
|3v3|3.3V供电引脚|
|CLK|CLK|
|DIO|DIO|
|GND|GND|
2. J-Link / AGM 专用烧录器
|PCB|烧录器|
|--|--|
|3v3|供电引脚(各烧录器不同)|
|CLK|TCK|
|DIO|TMS|
|GND|GND|

### DAP-Link / AGM 专用烧录器操作
1. 打开 Downloader.exe
2. 选择 Download Adapter为CMSIS-DAP，连接烧录器与卡带
3. 如果连接正常，点击Query Device ID可以读出ID为`0x40200001`
4. 选择固件文件 `ag32gbd_release_batch.bin`，点击下方 `Download` 开始烧录
5. 烧录成功显示`Download image file ag32gbd_release_batch.bin to device done with code 0`
![Downloader](resources/downloader.png)

### J-Link 操作
J-Link 需要先使用Zadig更改设备驱动。之后继续如果继续使用 STM32 Cube 等软件时，需要将驱动切换回原来的配置，相对麻烦一点。
1. 连接J-Link和电脑，启动 [Zadig](https://zadig.akeo.ie/)，找到J-Link并将驱动替换为WinUSB。
![zadig](resources/zadig.png)
2. 打开 Downloader.exe，选择 Download Adapter为JLink
3. 剩余烧录过程参考DAP-Link
4. 恢复驱动的方法：在Windows设备管理器中找到JLink设备，卸载设备和驱动后重新连接即可。具体操作问问AI吧


## 合卡 ROM 打包操作

**建议至少准备一份原始卡带的存档**

>> 这部分使用 D:\programs\GameBoy\chiscamcart\CHIS-Multi-Camera-Tools\ROMS下的ROM和BackupTest下的sav文件生成操作说明
>> 简单叙述一下原版卡带的存档中包含摄像头的校准信息、卡带序列号，Photo!会复用这些数据。
>> 打包示例说明自动识别ROM和存档的逻辑，示例截图以额外写入1份日版存档为例

## 烧录 ROM 操作

准备好[FlashGBX](https://github.com/lesserkuma/FlashGBX)，建议版本 >= 5.2.1。

烧录插件和卡带配置文件位于项目的 [`tool/flashgbx/config`](https://github.com/krovma/chis-pocket-camera/tree/master/tool/flashgbx/config) 目录，找到FlashGBX安装路径，部署这些文件

| 文件 | 用途 | 部署路径 |
| --- | --- |
| `fc_DMG_CHIS-CAM.txt` | Chis Pocket Camera 卡带配置 | `FlashGBX/config` |
| `plugins/chis_cam.py` | Chis Pocket Camera 插件 | `FlashGBX/config/plugins` |
安装版的部署路径在`%LOCALAPPDATA%`下，请参考FlashGBX的说明安装插件和配置文件。
插件没有在Linux/macOS上测试过，欢迎反馈。

>> 括号里的英文是对应词语的英译
### GBFlash / GBxCart 等通用烧录器
在FlashGBX v5.2.1版本上，运行L1固件的GBxCart可能无法运行，可以使用老版本的FlashGBX，或使用这个插件![FlashGBX Rescue](https://github.com/ChisLightyear/flashgbx-rescue)

1. 连接电脑、烧录器、卡带，启动FlashGBX
2. 选择平台为`Game Boy`，点击分析烧录卡(Analyze Flash Cart)。如果一切正常，应该分析出flash cart profile为`Chis Pocket Camera 8 MiB (MAC-GBD)`，应用之。
![Analyze](resources/analyze.png)
3. 初次焊接的卡带，建议运行`写入存档-运行压力测试`(`Write Save Data-Run stress test`)，特别是使用非全新的FRAM的情况。
4. 点击`写入 ROM`(`Write ROM`)，选择刚才的合卡ROM（或者单卡ROM），等待完整擦除和烧录完成。
5. 将卡带插入主机(console)，启动卡带，进入`7. SRAM Manage`，将刚才带入的存档恢复到FRAM中。详情参考##合卡存档操作。
    1. 也可以在FlashGBX中直接烧录存档，此时选择`Restore from save data`即可。
    2. 从FlashGBX中烧录的存档不会影响菜单中的星号存档指示。详情参考##合卡存档操作。
6. 需要导出存档的情况下，使用`备份 ROM`(`Backup ROM`)的功能导出完整的8MB ROM文件，然后在合卡工具中操作导出。详情参考##合卡存档操作。

### 盖中盖 / 碳酸钙 Chis 专用烧录器操作
盖中盖和碳酸钙都需要安装![FlashGBX Rescue](https://github.com/ChisLightyear/flashgbx-rescue)插件才能在FlashGBX使用。
安装后的操作与GBFlash/GBxCart没有区别。

## Photo!的说明
使用Photo!的NOR相册备份功能需要在设置中先将`Cart Type`改为`iG AIO`。（期待更新）
![igaio](resources/igaio.png)


## 合卡存档操作
>> 模拟运行、截图，生成说明
>> 包括以下内容，分好章节
>> 怎样菜单中操作SRAM备份，怎样合卡工具从ROM中导出存档。
### 存档补充说明
日版、US/EU版、Rev Gold三个版本，存档完全互通，仅不同语言版本互相读取用户名数据可能出现乱码。
Photo!可以使用以上三个版本的存档，其专属设置保存在未使用的区段内。因此大多数时候，这四个软件使用时可以不区分存档。
Hello Kitty和Debagame分别使用各自的存档格式，使用前后建议进行存档操作。
