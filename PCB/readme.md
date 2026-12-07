# 关于PCB
## 文件说明
提供了立创EDA项目文件和Gerber，之前提供了比较复杂的选项，现在简化了。

~~`XTAL_RC/*`: 只使用一个简易RC滤波的版本，成本较低，但增益值非常高时能出现一些干扰信号（这些干扰在原版PCB上也会出现）。~~

~~`XTAL_LPFOB/*`: 使用两个运放进行高阶滤波，成本较高，高增益下的抗干扰效果略好。~~

有源晶振可以不焊接，使用AG32内部晶振替代（此时需要使用AGM DAP-LINK以校准内部晶振），对应烧录使用外部晶振或内部晶振的固件即可。

## 制作说明
嘉立创PCB制作参数：4层（JLC04081H-3313），板厚0.8mm，沉金。

## BOM说明
待更新

# About the PCB
## File Descriptions
`*.epro2`: EasyEDA project file.

`Gerber_*`: Gerber file if you don't care about editing.

I provided some options here before but now I believe they are just too complex and redundant. So I just removed them.

~~`XTAL_RC/*`: A version utilizing a simple RC filter. This version is more cost-effective; however, at very high gain settings, some noise signals may occur (note: these noise are also present on the original PCB design).~~

~~`XTAL_LPFOB/*`: A version utilizing two OpAmps for high-order filtering. The cost is higher. It offers slightly better signal at high gain settings.~~

The crystal oscillator is optional (kind of). You may omit it and use the AG32’s internal oscillator instead. If choosing this route, it is recommended to use the **AGM DAP-LINK** to calibrate the internal oscillator; make sure you flash the firmware corresponding to either the internal or external oscillator as appropriate.

## About building your own firmware1
This is more like a warning.

AGMicro’s development tools are incredibly confusing, and using them arguably falls into a "gray area"—you need an old, cracked version of Quartus to generate a netlist, which must then be converted into a proprietary binary format using AGM’s own tools. To make matters worse, their documentation is barely better than trash. The only reason to choose this platform is that it integrates everything required for a MAC-GBD—FPGA, PLL, BRAM, ADC, and a RISC-V core—into a single chip. The company relies almost exclusively on one-on-one communication for technical support, making the development process a truly painful experience. I plan to share some steps for compiling your own firmware later, though it’s highly likely you’ll want to avoid going down that path.

Fortunately, if you only need to flash an existing firmware, the process is much simpler; a standard, inexpensive J-Link clone will suffice. However, if you’re looking to save costs by skipping an active crystal oscillator, you’ll be forced to use AGMicro’s own DAP-Link (which is why I don’t recommend it). Keep in mind that clock accuracy is quite critical for this project.

## Manufacturing Instructions
**JLCPCB Manufacturing Parameters:**
* **Layers:** 4-Layer (Stackup: JLC04081H-3313)
* **Board Thickness:** 0.8mm
* **Surface Finish:** ENIG

## BOM (Bill of Materials)
To be updated.
