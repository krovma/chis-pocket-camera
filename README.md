# Chis Pocket Camera

**[阅读项目详情](https://krovma.com/chis-pocket-camera/?lang=zh)**

**[Read detailed Project Guide here](https://krovma.com/chis-pocket-camera/?lang=en)**

本项目旨在实现一个一款不需要从PocketCamera/GameBoy Camera卡带上搬运 MAC-GBD 主控芯片的 GameBoy 可烧录相机卡带。
既然是衍生自Chis那就叫Chis相机吧 (w

**注意，本项目仍然需要一个来自原版卡带的M64282FP摄像头模组才能工作，只是免去了拆焊主控的麻烦，以及完全用在产芯片制作，避免了一些其他可烧录相机项目中可能用到停产芯片的问题。**


> [!NOTE]
> lceda项目文件和Gerber已上传至[PCB目录](https://github.com/krovma/chis-pocket-camera/tree/master/PCB)

A PocketCamera/GameBoy Camera replication. This project try to make a flashable GameBoy Camera that doesn't require harvesting MAC-GBD chip from the original cartridge.

Because this project is derived from ChisFlash universe, I'll call it ChisPocketCamera. :)

**Notice: You still need the M64282FP camera module from the original cartridge to work. The only purpose of this project is to keep your cartridge PCB intact and still get a flashable camera cartridge.**
> [!NOTE]
> EasyEDA project file, gerber files, BOMs were uploaded to [PCB folder](https://github.com/krovma/chis-pocket-camera/tree/master/PCB).

FPGA: AGMicro AG32VF303VCT6
> Great chip btw. Low-cost, integrates with ADC and XTL, and even includes a RISC-V core.

ROM: MX29GL640EBTI
> Why use a 8MB NOR flash? Because it's cheaper than 1MB version.

RAM: FM28V100
> no batteries required.

# Credit
本项目大量参考了 AntonioND 的[卡带原理逆向](https://github.com/AntonioND/gbcam-rev-engineer)，Raphael-Boichot 的[存档解析](https://github.com/Raphael-Boichot/Inject-pictures-in-your-Game-Boy-Camera-saves/tree/main)。

[Mori](https://oshwhub.com/morinaka/works) 绘制了第三版Layout，并提供了一些器件选型建议。

[linscon](https://oshwhub.com/linscon/works)提供了开发上的一些建议，并协助修复画面撕裂问题。

This project is based on AntonioND's marvelous reverse job [gbcam-rev-engineer](https://github.com/AntonioND/gbcam-rev-engineer), and Raphael-Boichot's research on sav file [Inject-pictures-in-your-Game-Boy-Camera-saves](https://github.com/Raphael-Boichot/Inject-pictures-in-your-Game-Boy-Camera-saves/tree/main).

[Mori](https://oshwhub.com/morinaka/works) drew the layout of current PCB. Do check his other projects like [ChisFlash MBC5 project](https://oshwhub.com/morinaka/chisflash-mbc5-gbc-shao-lu-ka). 

[linscon](https://oshwhub.com/linscon/works) helped fixing gliches in pictures.

# Progress
<details>
<summary>Click if you want to see some dev logs.</summary>

刚发布的汉化的日版相机ROM也通过了测试。

The recently released translated Rev. JPN ROM also passed the test.

-------Update---------

基本上完成了，合卡烧录和菜单也OK，整理文档中……

Almost finished everything. Added 6-in-1 feature and adapted ROM logic for menu/flashing.

Now writing guides to reproduce one.

NOR Slot |	NOR Addr Range	| Content
------|-------------------|-----
0	| 000000-0FFFFF	| Menu ROM
1	| 100000-1FFFFF	| SRAM backup zone, holdes 8*128KB SRAM backup
2	| 200000-2FFFFF	| gb-photo
3	| 300000-3FFFFF	| JP
4	| 400000-4FFFFF	| US/EU
5	| 500000-5FFFFF	| Gold
6	| 600000-6FFFFF	| Hello Kitty
7	| 700000-7FFFFF	| Debagame Proto

Photo! uses only 1MB ROM space even with all backup slot used, which perfectly fits here.

------Update------

各机型启动已正常。

Photo!和FlashGBX的自动曝光在光照不足的情况下容易收敛到严重欠曝的参数，而同样场景使用原版GB Camera的ROM却能正常曝光（正常指肉眼看起来正常）。可能是ADC特性与原版MAC-GBD不一致，继续迭代。

Booting for all types of console is now functioning correctly.

In low-light conditions, the AE algorithms of Photo! and FlashGBX tend to converge on settings that result in severe underexposure. In contrast, the original GB Camera ROM produces proper (by eyeballing) exposure under the same conditions. This is likely due to discrepancies between the current ADC characteristics and those of the original MAC-GBD hardware; keep iterating.

------Update------

目前有一个新问题，GB和GBP无法启动这张卡带，也许是固件原因，也许是PCB设计原因，待查。

First, a new problem was found. This cart can't boot on the OG Game Boy and Game Boy Pocket. Only Game Boy Color and Game Boy Advance works. It could be bugs in FPGA firmware or PCB design, still needs to figure out.

撕裂和噪声基本解决。只看图片应该看不出哪个是原版卡的效果了。

And from last update, most visible gliches and noises are fixed. One of photos below is the original cart, and I would say there is no major difference.

|Cart A|CartB|
|------|-----|
|![compare1](https://github.com/krovma/pocket-free-cam/blob/master/resources/original.png)|![compare2](https://github.com/krovma/pocket-free-cam/blob/master/resources/fixed.png)|


------Update------

仍有bug，屏幕上可见撕裂，以及一些噪声。

Obvious glitches and noise, still WIP.

![glichy](https://github.com/krovma/pocket-free-cam/blob/master/resources/glichy-but-good-progress.png)

------Update------

可以运行[Photo!](https://github.com/untoxa/gb-photo)，ROM写入亦正常。

Compatible with [Photo!](https://github.com/untoxa/gb-photo), and flashing camera rolls to ROM is also working!

![gb-photo](https://github.com/krovma/pocket-free-cam/blob/master/resources/photo-01.png)
![gb-photo-flash](https://github.com/krovma/pocket-free-cam/blob/master/resources/photo-02.png)

第一个可用PCB

First working PCB

![First working version of the PCB](https://github.com/krovma/pocket-free-cam/blob/master/resources/IMG_5523.jpg)
</details>
