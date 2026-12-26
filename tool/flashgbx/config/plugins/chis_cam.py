"""CHIS-CAM whole-NOR sessions for FlashGBX 5.2.1. Never change the global mapper."""
from contextlib import contextmanager
from functools import wraps
import time

from FlashGBX import i18n
from FlashGBX.LK_Device import LK_Device, dprint
from FlashGBX.Mapper import DMG_MBC5
from FlashGBX.RomFileDMG import RomFileDMG
from FlashGBX.app import AppInfo

PLUGIN_NAME = "CHIS-CAM 8 MiB"
PLUGIN_DESCRIPTION = "Identify, back up and program CHIS-CAM with verified 9-bit banking."
PLUGIN_VERSION = "3.0.3"
SIZE = 0x800000
TITLE = b"CHIS MULTI CAM"
_MISSING = object()


class SessionError(Exception):
    pass


class NoSignature(SessionError):
    """An ambiguous camera/blank header may belong to another cartridge."""


def _text(en, zh):
    return zh if i18n.CONFIGURED_LANGUAGE == 'zh_CN' else en


@contextmanager
def _temporary(device, key, value):
    original = vars(device).get(key, _MISSING)
    setattr(device, key, value)
    try:
        yield
    finally:
        if original is _MISSING:
            delattr(device, key)
        else:
            setattr(device, key, original)


def _profile(device):
    if device.MODE == 'DMG':
        for index, profile in enumerate(device.GetSupportedCartridgesDMG()[1]):
            if isinstance(profile, dict) and profile.get('command_set') == 'CHIS-CAM':
                return index, profile
    return None, None


def _beggar(device):
    # Both fixed-3.3 V transports in chisflash_native.py. Do not include Game Bub.
    fw = device.FW
    return (fw.get('cfw_id'), fw.get('pcb_ver'), fw.get('pcb_name')) in (
        ('C', 3, 'ChisFlash Beggar'), ('N', 2, 'ChisFlash Beggar (Native)'))


def _gbflash_dmg(device, stage):
    # GetMode() can return its one-second cache. Read the register the GUI
    # will actually use when choosing the DMG or AGB profile list later.
    mode = device._get_fw_variable('CART_MODE')
    dprint(f'CHIS-CAM GBFlash {stage}: CART_MODE={mode!r}')
    if mode is False or mode not in (0, 1, 2) or device.ERROR:
        raise SessionError(_text('Cannot read GBFlash mode.', '无法读取 GBFlash 模式。'))
    if device.CANCEL:
        raise InterruptedError()
    if mode != 1:
        # Do not call SetMode('DMG'): its default voltage is 5 V. Set the
        # bus and its reported platform separately, then verify on the wire.
        if (device._write(device.DEVICE_CMD['SET_MODE_DMG'], wait=True) is False or
                device._set_fw_variable('CART_MODE', 1) is False):
            raise SessionError(_text('Cannot select Game Boy mode.', '无法切换到 Game Boy 模式。'))
        mode = device._get_fw_variable('CART_MODE')
        dprint(f'CHIS-CAM GBFlash {stage} restored: CART_MODE={mode!r}')
        if mode != 1 or device.ERROR or device.CANCEL:
            raise SessionError(_text('Game Boy mode not confirmed.', '未能确认 Game Boy 模式。'))
    device.MODE = 'DMG'


@contextmanager
def _voltage_guard(device):
    # Stock DMG SetMode (including write cleanup) and DetectFlash request 5 V.
    # Redirect only the command opcode; don't alter data packets or other readers.
    write = device._write
    gbflash = device.DEVICE_NAME == 'GBFlash' and device.MODE == 'DMG'

    def guarded(data, wait=False):
        if data == device.DEVICE_CMD['SET_VOLTAGE_5V']:
            data = device.DEVICE_CMD['SET_VOLTAGE_3_3V']
        result = write(data, wait=wait)
        # The stock AMD writer selects voltage again, including in cleanup.
        # Only handle acknowledged voltage opcodes, never a payload byte.
        if gbflash and wait and data == device.DEVICE_CMD['SET_VOLTAGE_3_3V']:
            if result is False:
                raise SessionError('Cannot select 3.3 V.')
            _gbflash_dmg(device, '3.3V')
        return result

    with _temporary(device, '_write', guarded):
        yield


def _protocol(profile):
    commands = profile.get('commands', {})
    enter, leave = commands.get('chis_unlock'), commands.get('chis_exit')
    if (enter != [[0x4000, v] for v in (0xA0, 0xC0, 0xE0, 0x80, 0x60)] or
            leave != [[0x4000, v] for v in (0xA0, 0x60, 0x80, 0xE0, 0xC0)] or
            profile.get('mbc') != 0xFC or profile.get('write_mbc') != 0x19 or
            profile.get('flash_size') != SIZE or profile.get('voltage') != 3.3 or
            profile.get('first_bank') != 0 or profile.get('start_addr') != 0x4000):
        raise SessionError(_text('Update the CHIS-CAM profile.', '请更新 CHIS-CAM 卡带配置。'))
    return enter, leave


def _send(device, commands):
    # Mapper writes, not NOR data writes. Never read the ROM between key bytes.
    for var in ('DMG_WRITE_CS_PULSE', 'DMG_READ_CS_PULSE'):
        if device._set_fw_variable(var, 0) is False:
            raise SessionError('Cannot configure DMG bus.')
    for address, value in commands:
        if device._cart_write(address, value) is False or device.ERROR:
            raise SessionError('DMG write failed.')
        if device.CANCEL:
            raise InterruptedError()


def _mode_status(device):
    # MAC-GBD reads 00 at camera register A001. In programmer mode the RAM
    # selector is ignored and the same address still reports CA/CB.
    try:
        _send(device, [(0x4000, 0x10)])
        status = device._cart_read(0xA001)
        if type(status) is not int or device.ERROR or device.CANCEL:
            raise SessionError('Cannot read cartridge mode.')
        return status
    finally:
        _send(device, [(0x4000, 0)])
        device._set_fw_variable('DMG_ACCESS_MODE', 1)


def _leave(device, leave, *, unrecognized=False):
    # A user cancellation must not cancel cleanup, or be cleared by _try_write.
    if not device.DEVICE or not device.DEVICE.is_open:
        raise SessionError(_text('Reader disconnected.', '烧录器已断开。'))
    with _temporary(device, 'CANCEL', False), _temporary(device, 'CANCEL_ARGS', {}), \
            _temporary(device, 'ERROR', False), _temporary(device, 'NO_PROG_UPDATE', True):
        for attempt in range(2):
            try:
                _send(device, leave)
                status = _mode_status(device)
            except SessionError:
                if attempt or device.ERROR or device.CANCEL:
                    raise
                continue
            if status == 0:
                device._chis_cam_uncertain = False
                return
            if unrecognized and status not in (0xCA, 0xCB):
                # A blank non-camera board may return FF for both probes. It
                # has no camera window; preserve NoSignature for stock detect.
                device._chis_cam_uncertain = None
                return
    raise SessionError(_text('Exit failed. Analyze again.', '退出烧录模式失败，请重新分析卡带。'))


def _unlock(device, enter, leave):
    if device.CANCEL or device.ERROR:
        raise InterruptedError()
    _send(device, leave + enter)
    mapper = DMG_MBC5(cart_write_fncptr=device._cart_write)
    try:
        for bank in (511, 0):
            mapper.SelectBankROM(bank)
            status = device._cart_read(0xA000, 2)
            dprint('CHIS-CAM bank', bank, 'status:', status)
            if not status or len(status) != 2 or device.CANCEL or device.ERROR:
                raise SessionError('Cannot read CHIS-CAM bank status.')
            if status != bytes([bank & 255, 0xCA | (bank >> 8)]):
                error = NoSignature if bank == 511 and status[1] not in (0xCA, 0xCB) else SessionError
                raise error(_text('Bank check failed. Check AG32 firmware. No erase started.',
                                  'BANK 检查失败，请检查 AG32 固件。未擦除。'))
    finally:
        device._set_fw_variable('DMG_ACCESS_MODE', 1)
    if device.CANCEL or device.ERROR:
        raise InterruptedError()


def _identify(device, profile):
    # The stock writer only warns on a wrong flash ID. Require a real transition
    # to autoselect mode and a matching ID before handing it an erase operation.
    cmds = profile['commands']
    # Official GBFlash and chisflash_native.GBFlashDevice share this name.
    # The short batch probe returned FFs both before and after autoselect on
    # GBFlash L16. Use one ACK per flash write and DetectFlash's block size.
    # Leave the other readers, mapper writes and the AMD writer unchanged.
    gbflash = device.DEVICE_NAME == 'GBFlash'
    length = 0x800 if gbflash else 4

    def check(result=None):
        # LK_Device._cart_write returns None on success. Check the flags now:
        # a later successful _try_write (including F0) can clear them.
        if device.ERROR or result is False:
            raise SessionError(_text('NOR communication failed.', 'NOR 通信失败。'))
        if device.CANCEL:
            raise InterruptedError()

    def send(sequence):
        if gbflash:
            for address, value in sequence:
                check(device._cart_write(address, value, flashcart=True))
        else:
            check(device._cart_write_flash(sequence, flashcart=True))

    def sample():
        data = device._cart_read(0, length)
        check(data)
        if not isinstance(data, (bytes, bytearray)) or len(data) != length:
            raise SessionError(_text('Incomplete NOR read.', 'NOR 读取不完整。'))
        return data

    check()
    check(device._set_we_pin_wr())
    send(cmds['reset'])
    baseline = sample()
    try:
        send(cmds['read_identifier'])
        time.sleep(0.001)
        check()
        chip = sample()
    finally:
        # F0 is cleanup, not permission to continue. A previous check() has
        # already raised on failed I/O or cancellation, even if F0 clears it.
        send(cmds['reset'])
    dprint(f'CHIS-CAM NOR v{PLUGIN_VERSION} {device.DEVICE_NAME} '
           f'write={"byte" if gbflash else "batch"} read={length} '
           f'ROM=[{baseline[:4].hex(" ").upper()}] ID=[{chip[:4].hex(" ").upper()}] '
           f'rom_all_ff={baseline.count(0xFF) == length} '
           f'id_all_ff={chip.count(0xFF) == length} unchanged={chip == baseline}')
    # A change elsewhere in the block is not evidence of autoselect mode.
    baseline, chip = baseline[:4], chip[:4]
    check()
    if chip == baseline or list(chip) not in profile['flash_ids']:
        raise SessionError(_text('Unexpected NOR ID. No erase started.', 'NOR 型号检查失败，未执行擦除。'))
    return baseline, chip


def _reader_error(device):
    fw = device.FW
    legacy = (device.DEVICE_NAME == 'GBxCart RW' and fw.get('pcb_ver') == 4 and
              fw.get('cfw_id') == 'L' and fw.get('fw_ver') == 1)
    if fw['fw_ver'] < 12 and not legacy:
        return 'Unsupported reader firmware.'
    if not (_beggar(device) or device.CanSetVoltageByCode() or device.CanSetVoltageBySwitch()):
        return 'DMG mode must support 3.3 V.'


@contextmanager
def _session(device, profile, *, program=False):
    enter, leave = _protocol(profile)
    error = _reader_error(device)
    if error:
        raise SessionError(error)
    fw = device.FW
    power = device.CanPowerCycleCart()
    progress = device.SetProgress
    terminal = None

    def forward(args, signal=None):
        # GUI callbacks may immediately start another operation or read the
        # report. Restore the profile, mapper and power before notifying them.
        nonlocal terminal
        if args['action'] in ('FINISHED', 'ABORT'):
            terminal = (args, signal)
        else:
            progress(args, signal=signal)

    with _voltage_guard(device):
        # The default GUI timeout (350 ms) is shorter than FPGA startup.
        # Keep power stable until the complete operation, including verify.
        auto_off = device._get_fw_variable('AUTO_POWEROFF_ENABLED') if power else 0
        if auto_off is False:
            raise SessionError('Cannot query automatic power-off.')
        try:
            if auto_off and device._set_fw_variable('AUTO_POWEROFF_ENABLED', 0) is False:
                raise SessionError('Cannot suspend automatic power-off.')
            if device.CanSetVoltageByCode():
                if device._write(device.DEVICE_CMD['SET_VOLTAGE_3_3V'], wait=fw['fw_ver'] >= 12) is False:
                    raise SessionError('Cannot select 3.3 V.')
            if power:
                if device.CartPowerOn() is False:
                    raise SessionError('Cannot power on cartridge.')
                time.sleep(0.5)  # Allow a recently auto-powered-off AG32 to boot.
            mapper = device.INFO.get('mapper_raw', _MISSING)
            with _temporary(device, 'SetProgress', forward):
                device._chis_cam_uncertain = True
                nor_idle = True
                unrecognized = False
                try:
                    with _temporary(device, 'NO_PROG_UPDATE', True):
                        _unlock(device, enter, leave)
                        if program:
                            _identify(device, profile)
                    # A failed AMD write may have left a buffer open or an erase
                    # in progress. Do not feed the exit key to a busy NOR.
                    nor_idle = not program
                    yield
                    nor_idle = not program or (terminal is not None and terminal[0]['action'] == 'FINISHED')
                except NoSignature:
                    unrecognized = True
                    raise
                finally:
                    if mapper is _MISSING:
                        device.INFO.pop('mapper_raw', None)
                    else:
                        device.INFO['mapper_raw'] = mapper
                    if nor_idle:
                        _leave(device, leave, unrecognized=unrecognized)
                        if unrecognized:
                            # A non-CHIS mapper ignores EXIT, and some native
                            # readers have no MBC reset before stock detection.
                            _send(device, [(0x3000, 0), (0x2100, 1)])
                        if device.DEVICE_NAME == 'GBFlash' and not (device.CANCEL or device.ERROR):
                            _gbflash_dmg(device, 'exit')
        finally:
            if auto_off and device.DEVICE is not None and device.DEVICE.is_open:
                device._set_fw_variable('AUTO_POWEROFF_ENABLED', auto_off)
    if terminal:
        progress(*terminal)


def _abort(device, error):
    device.INFO.update(action=None, last_action=0)
    event = dict(action='ABORT', abortable=False)
    if isinstance(error, InterruptedError):
        event['from_user'] = True
    else:
        event.update(info_type='msgbox_critical', info_msg='CHIS-CAM: ' + str(error))
        if device.SIGNAL is None:
            print(event['info_msg'])
        if device.DEVICE is None:
            event['fatal'] = True
    device.SetProgress(event)
    return False


def _read_header(device):
    raw = device.ReadROMHeader()
    if device.CANCEL:
        raise InterruptedError()
    if device.ERROR or not isinstance(raw, (bytes, bytearray)) or len(raw) != 0x180:
        raise SessionError(_text('Incomplete ROM header.', 'ROM 头读取不完整。'))
    return bytearray(raw)


def _probe_candidate(device, raw):
    if raw[0x147] == 0xFC or raw[0x134:0x150] == b'\xff' * 28:
        return True
    # Unprogrammed NOR need not read FF. Never rely on cached INFO from a
    # previous cart, and leave plausible games and all-zero buses to the host.
    header = RomFileDMG.GetParser(raw).GetHeader()
    if (header['empty_nocart'] or header['logo_correct'] or header['header_checksum_correct']
            or _reader_error(device)):
        return False
    if _read_header(device) != raw:
        raise SessionError(_text('Unstable ROM header.', 'ROM 头读取不稳定。'))
    dprint('CHIS-CAM: stable invalid logo and header checksum; probing BANK signature')
    return True


def _analyze(device, index, profile):
    device.SetProgress(dict(action='INITIALIZE', method='DETECT_CART', abortable=False))
    with _session(device, profile):
        baseline, chip = _identify(device, profile)
        raw = _read_header(device)
        header = RomFileDMG.GetParser(raw).GetHeader()
        header.update(raw=raw, flash_type=index, has_rtc=False, rtc_dict={}, rtc_string='')
    # The flash-mode A000 window is a status register, not a save chip. Never
    # run generic RAM-size probes there. MAC-GBD has 128 KiB of SRAM/FRAM.
    name = profile['names'][0]
    device.INFO.update(header)
    dump = device.INFO.setdefault('dump_info', {})
    dump.pop('batteryless_sram', None)
    dump['header'] = header
    device.INFO['flash_diagnostics'] = dict(version=1, flashgbx=AppInfo.VERSION,
        firmware=device.GetFirmwareVersion(), device=device.DEVICE_NAME, mode='DMG', voltage=3.3,
        matches=[name], reads=[dict(type=kind, we='WR', bank=0, address=0, length=4,
            status='ok', data=bytes(data), commands=commands, reset=profile['commands']['reset'])
            for kind, data, commands in [('rom', baseline, []), ('id', chip, profile['commands']['read_identifier'])]])
    report = '[     ROM     ] ' + baseline.hex(' ').upper() + '\n[WR   / AAA/AA] ' + chip.hex(' ').upper() + '\n'
    device.INFO['detect_cart'] = (header, 0x20000, 4, None, False, [index], index, '', False, report, SIZE)
    device.INFO['last_action'] = device.ACTIONS['DETECT_CART']
    device.INFO['action'] = None
    device.SetProgress({'action': 'FINISHED'})
    return True


def _write_args(args):
    if (args.get('override_voltage', False) not in (False, 3.3) or args.get('voltage_fallback') or
            any(args.get(k) for k in ('flash_offset', 'start_addr', 'bl_layout', 'flash_sectors'))):
        raise SessionError('Only 3.3 V full-chip operation is supported.')
    args = args.copy()
    if 'buffer' not in args:
        with open(args['path'], 'rb') as rom:
            args['buffer'] = bytearray(rom.read(SIZE + 1))
    data = args['buffer']
    erase_only = not data and not args.get('path') and args.get('prefer_chip_erase')
    if not erase_only and len(data) != SIZE:
        raise SessionError(_text('Select an 8 MiB (8388608 byte) multicart ROM.',
                                 '请选择完整的 8 MiB（8388608 字节）合卡 ROM。'))
    if data[0x134:0x134+len(TITLE)] == TITLE and data[:SIZE//2] == data[SIZE//2:]:
        raise SessionError(_text('Repeated CHIS-CAM data. Do not program an overdump; make a fresh backup.',
                                 '检测到重复的 CHIS-CAM 镜像，已阻止写入。请重新备份。'))
    return args


def plugin_entry():
    detect = LK_Device._DetectCartridge
    backup = LK_Device._BackupROM_Worker
    write = LK_Device._FlashROM_Worker
    save = LK_Device._BackupRestoreRAM_Worker
    if getattr(write, 'chis_cam', False):
        return

    @wraps(detect)
    def analyze(device, args):
        index, profile = _profile(device)
        if not profile:
            return detect(device, args)
        try:
            # Only read the header as a hint. Neither a ROM title nor an ID
            # shared with other boards is sufficient to select this profile.
            # manual_select blocks only stock ID-only matching. We supply the
            # matching index directly to FlashGBX after both signature tests.
            device.INFO['detect_cart'] = False
            if device.CanPowerCycleCart():
                device.CartPowerOn()
            raw = _read_header(device)
            if raw.startswith(TITLE, 0x134):
                return _analyze(device, index, profile)
            if _probe_candidate(device, raw):
                try:
                    return _analyze(device, index, profile)
                except NoSignature:
                    # Never fall back on cancellation, I/O failure, a partial
                    # BANK match or an unexpected NOR ID.
                    dprint('CHIS-CAM: no BANK signature; using standard detection')
            if _beggar(device):
                with _voltage_guard(device):
                    return detect(device, dict(args, limitVoltage=True))
            return detect(device, args)
        except (SessionError, OSError, EOFError, NotImplementedError) as error:
            return _abort(device, error)

    @wraps(backup)
    def read_rom(device, args):
        index, profile = _profile(device)
        if (not profile or 'verify_write' in args or 'bl_offset' in args or
                (args.get('cart_type') != index and not (not args.get('cart_type') and
                 device.INFO.get('game_title') == TITLE.decode()))):
            return backup(device, args)
        try:
            # Do not open/truncate the requested file until the bank probe passes.
            with _session(device, profile):
                return backup(device, dict(args, cart_type=index, mbc=profile['write_mbc'],
                                           rom_size=SIZE, agb_rom_size=SIZE))
        except (SessionError, OSError, EOFError, NotImplementedError) as error:
            return _abort(device, error)

    @wraps(write)
    def write_rom(device, args):
        # A stale GUI may pass -1 from the empty AGB combo. Never let Python
        # use the last profile or infer permission to erase from a ROM title.
        if (args.get('cart_type') == -1 and device.DEVICE_NAME == 'GBFlash' and
                device.INFO.get('game_title') == TITLE.decode()):
            device.VOLTAGE_FALLBACK_PENDING = False
            return _abort(device, SessionError(_text('Select Game Boy and analyze again.',
                                                      '请选择 Game Boy 并重新分析卡带。')))
        index, profile = _profile(device)
        if not profile or args.get('cart_type') != index:
            return write(device, args)
        try:
            # Never let TransferData turn a rejected operation into a 5 V retry.
            device.VOLTAGE_FALLBACK_PENDING = False
            checked = _write_args(args)
            with _session(device, profile, program=True):
                # Use FlashGBX's own AMD writer, including its integrated verify.
                # The ID has already been checked strictly, not just warned on.
                active = dict(profile, mbc=profile['write_mbc'], command_set='AMD')
                active.pop('flash_ids')
                active['commands'] = {k: v for k, v in profile['commands'].items()
                                      if k not in ('unlock', 'chis_unlock', 'chis_exit')}
                name = profile['names'][0]
                selection = dict(device.SUPPORTED_CARTS, DMG={**device.SUPPORTED_CARTS['DMG'], name: active})
                with _temporary(device, 'SUPPORTED_CARTS', selection):
                    return write(device, checked)
        except (SessionError, OSError, EOFError, NotImplementedError) as error:
            return _abort(device, error)

    @wraps(save)
    def save_ram(device, args):
        index, profile = _profile(device)
        if not profile or not (args.get('cart_type') == index or device.INFO.get('game_title') == TITLE.decode()):
            return save(device, args)
        try:
            uncertain = getattr(device, '_chis_cam_uncertain', None)
            if uncertain:
                raise SessionError(_text('Analyze the cartridge first.', '请先重新分析卡带。'))
            if uncertain is None:
                # App restart with a still-powered CHIS-CAM: never treat the
                # status window as save data. Normal saves never send a key.
                with _temporary(device, 'NO_PROG_UPDATE', True):
                    status = _mode_status(device)
                    if status in (0xCA, 0xCB):
                        device._chis_cam_uncertain = True
                        _leave(device, _protocol(profile)[1])
                    elif status != 0:
                        raise SessionError(_text('Check the cartridge mode.', '请检查卡带模式。'))
                    device._chis_cam_uncertain = False
        except (SessionError, OSError, EOFError, NotImplementedError) as error:
            return _abort(device, error)
        return save(device, args)

    write_rom.chis_cam = True
    LK_Device._DetectCartridge = analyze
    LK_Device._BackupROM_Worker = read_rom
    LK_Device._FlashROM_Worker = write_rom
    LK_Device._BackupRestoreRAM_Worker = save_ram
