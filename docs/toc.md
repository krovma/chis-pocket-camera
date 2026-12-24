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

![项目实物图片占位](resources/placeholder.svg)

项目实物 · 图片占位

## PCB 与 BOM，焊接指南

项目的 [PCB 目录](https://github.com/krovma/chis-pocket-camera/tree/master/PCB)提供立创 EDA 工程和 Gerber 文件。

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

> **待补充**：完整 BOM、位号、数量、封装、采购编号及替代料注释。

### 焊接指南

> **待补充**：焊接顺序、器件方向、焊接操作、摄像头排线方向与安装步骤。

![PCB 位号与焊接示意图片占位](resources/placeholder.svg)

PCB 位号与焊接图 · 图片占位

## 固件烧录

AG32 固件推荐使用 DAP-Link 烧录。

> **待补充**：固件下载入口、版本说明及固件文件与晶振配置的对照表。

### DAP-Link / AGM 专用烧录器操作

使用 AG32 内部晶振时，通过 AGM DAP-Link 完成校准。

> **待补充**：烧录器型号、接线与供电、软件安装、芯片选择、固件加载、烧录及校准步骤。

### J-Link 操作

J-Link 需要更换为烧录工具使用的驱动。之后继续使用 STM32Cube 时，需要将驱动切换回原来的配置。

> **待补充**：驱动名称、更换与恢复步骤、接线、烧录软件配置及烧录命令。

![固件烧录接线与软件操作图片占位](resources/placeholder.svg)

烧录器接线与固件烧录界面 · 图片占位

## 合卡 ROM 打包操作

> **待补充**：打包工具下载与版本、所需 ROM 文件、支持版本、打包选项、输出格式及完整操作步骤。

![合卡 ROM 打包工具界面图片占位](resources/placeholder.svg)

合卡 ROM 打包界面 · 图片占位

## 烧录 ROM 操作

使用 FlashGBX 烧录卡带 ROM，并安装 Chis Pocket Camera 对应的插件和卡带配置文件。

### FlashGBX 插件与配置文件安装

插件和卡带配置文件位于项目的 [`tool/flashgbx/config`](https://github.com/krovma/chis-pocket-camera/tree/master/tool/flashgbx/config) 目录。

| 文件 | 用途 |
| --- | --- |
| `fc_DMG_CHIS-CAM.txt` | Chis Pocket Camera 卡带配置 |
| `plugins/chis_cam.py` | Chis Pocket Camera 插件 |

> **待补充**：FlashGBX 下载与适用版本、配置目录位置、文件复制及插件启用步骤。

### GBFlash / GBxCart 等通用烧录器

> **待补充**：支持的烧录器与固件版本、卡带连接、供电设置、卡带识别、备份、ROM 选择、写入及校验步骤。

![FlashGBX 配置与 ROM 烧录界面图片占位](resources/placeholder.svg)

FlashGBX 配置与 ROM 烧录界面 · 图片占位

### 盖中盖 / 碳酸钙 Chis 专用烧录器操作

> **待补充**：烧录器型号、配套软件与驱动、连接与供电、ROM 写入及校验步骤。

![Chis 专用烧录器与操作界面图片占位](resources/placeholder.svg)

Chis 专用烧录器与操作界面 · 图片占位

## 合卡存档操作

> **待补充**：存档管理入口、按键说明、备份与恢复步骤、存档导入导出，以及切换 ROM 时的存档处理方式。

![合卡存档管理界面图片占位](resources/placeholder.svg)

合卡存档管理界面 · 图片占位
