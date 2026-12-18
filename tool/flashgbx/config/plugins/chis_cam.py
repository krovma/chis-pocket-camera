"""FlashGBX 5.2.1: cold-start a CHIS-CAM before handing it to the stock MBC5 writer."""
from contextlib import contextmanager
from functools import wraps
import time

from FlashGBX.LK_Device import LK_Device
from FlashGBX.Mapper import DMG_MBC5

PLUGIN_NAME = "CHIS-CAM 8 MiB"
PLUGIN_DESCRIPTION = "Only for CHIS-CAM: power cycle, unlock and check 9-bit banking before full NOR erase."
PLUGIN_VERSION = "1.0"


@contextmanager
def _temporary(device, key, value):
    # Only shadow attributes on this device, never on other connected readers.
    original = vars(device).copy()
    setattr(device, key, value)
    try:
        yield
    finally:
        if key in original:
            setattr(device, key, original[key])
        else:
            delattr(device, key)


def _start(device, unlock):
    device.CartPowerOff()
    time.sleep(0.2)
    if device._write(device.DEVICE_CMD["SET_VOLTAGE_3_3V"], wait=True) is False:
        return False

    # Keep the GBxCart driver's ACK handling, but not its bootleg-only 0000=FF.
    def boot_write(address, value, **kwargs):
        if (address, value) != (0, 0xFF) or device.FW["pcb_name"] != "GBxCart RW":
            raise RuntimeError("CHIS-CAM: unexpected cartridge write at power-on")

    with _temporary(device, "_cart_write", boot_write):
        if device.CartPowerOn() is False or device.CANCEL:
            return False
    time.sleep(0.2)  # AG32 must finish decompressing the FPGA image first.
    device._cart_write(*unlock)
    # Probe both A22 states before issuing any AMD erase command. No ROM dump.
    mapper = DMG_MBC5(cart_write_fncptr=device._cart_write)
    try:
        for bank, expected in ((0x1FF, b"\xff\xcb"), (0, b"\x00\xca")):
            mapper.SelectBankROM(bank)
            if device._cart_read(0xA000, 2) != expected:
                return False
        return not device.CANCEL
    finally:
        device._set_fw_variable("DMG_ACCESS_MODE", 1)


def plugin_entry():
    worker = LK_Device._FlashROM_Worker
    if getattr(worker, "chis_cam", False):
        return

    @wraps(worker)
    def write(device, args):
        if device.MODE != "DMG" or not args.get("cart_type"):
            return worker(device, args)
        carts = device.SUPPORTED_CARTS["DMG"]
        name = list(carts)[args["cart_type"]]
        profile = carts[name]
        if not isinstance(profile, dict) or profile.get("command_set") != "CHIS-CAM":
            return worker(device, args)

        def abort(message):
            device.SetProgress({"action": "ABORT", "info_type": "msgbox_critical",
                                "info_msg": "CHIS-CAM: " + message, "abortable": False})
            return False

        if device.FW["fw_ver"] < 12 or not device.CanPowerCycleCart():
            return abort("Firmware L12+ and cartridge power control required.")
        if (args.get("override_voltage", False) not in (False, 3.3) or
                not (device.CanSetVoltageByCode() or device.CanSetVoltageBySwitch())):
            return abort("Use a reader that supports 3.3 V in DMG mode.")
        if args.get("flash_offset") or args.get("start_addr") or args.get("bl_layout") or args.get("flash_sectors"):
            return abort("Only full-chip erase and full 8 MiB writes are supported.")
        # Use the exact bytes checked here, including the GUI's empty erase-only buffer.
        args = args.copy()
        if "buffer" not in args:
            with open(args["path"], "rb") as rom:
                args["buffer"] = bytearray(rom.read(0x800001))
        erase_only = not args["buffer"] and not args.get("path") and args.get("prefer_chip_erase")
        if not erase_only and len(args["buffer"]) != 0x800000:
            return abort("Select an 8 MiB (8388608 byte) multicart ROM.")

        # Leave the UI, ROM header and normal camera operations at MAC-GBD.
        # An unmodified FlashGBX refuses command_set CHIS-CAM if this plugin is off.
        commands = profile["commands"].copy()
        unlock, = commands.pop("unlock")
        active = dict(profile, mbc=profile["write_mbc"], command_set="AMD", commands=commands)
        selection = dict(device.SUPPORTED_CARTS, DMG={**carts, name: active})
        try:
            if not _start(device, unlock):
                return abort("Unlock or bank check failed. Check the AG32 firmware and power cycle. Erase not started.")
            with _temporary(device, "SUPPORTED_CARTS", selection):
                return worker(device, args)
        finally:
            if device.DEVICE is not None and device.DEVICE.is_open:
                device.CartPowerOff()  # leave the next session in normal camera mode

    write.chis_cam = True
    LK_Device._FlashROM_Worker = write
