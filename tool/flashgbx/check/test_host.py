"""Offline only: run with portable Python; arguments: FlashGBX-5.2.1 folder [8 MiB ROM]."""
import os
from pathlib import Path
from random import Random
import struct
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
import zlib

base = Path(__file__).resolve().parents[1]
app = Path(sys.argv[1]).resolve()
config = app/'FlashGBX/config' if os.environ.get('CHIS_CAM_USE_INSTALLED')=='1' else base/'config'
sys.path[:0] = [str(config/'plugins'), str(app), str(app/'FlashGBX/config/plugins')]
from FlashGBX import FlashGBX, hw_GBFlash, hw_GBxCartRW, hw_JoeyJr, hw_GameBub
from FlashGBX.LK_Device import LK_Device
from FlashGBX.Progress import Progress
import chis_cam
try:
    import chisflash_native as native
except ModuleNotFoundError as e:
    if e.name != 'chisflash_native': raise
    native = None

with patch.object(FlashGBX, 'ReadConfigFiles', return_value=(FlashGBX.AppInfo.VERSION,
        list(config.glob('fc_DMG_CHIS-CAM*.txt')))):
    profiles = FlashGBX.LoadConfig({'config_path':'', 'app_path':''})['flashcarts']
assert len(profiles['DMG']) == 1
FULL = 0x800000
ERASE = [(0xaaa,0xaa),(0x555,0x55),(0xaaa,0x80),(0xaaa,0xaa),(0x555,0x55),(0xaaa,0x10)]
CHIP = bytes.fromhex('c2 c2 7e 7e')
ENTER = bytes.fromhex('a0 c0 e0 80 60')
EXIT = bytes.fromhex('a0 60 80 e0 c0')


class Port:
    """C15 identification and the legacy Beggar native serial frames."""
    is_open = True
    timeout = 1
    def __init__(self, peer):
        self.p = peer
        self.queue = bytearray()

    def isOpen(self): return self.is_open
    def close(self): self.is_open = False
    def flush(self): pass
    def reset_input_buffer(self): self.queue.clear()
    def reset_output_buffer(self): pass
    @property
    def in_waiting(self): return len(self.queue)

    def read(self, n):
        assert self.is_open and len(self.queue)>=n, n
        data = bytes(self.queue[:n])
        del self.queue[:n]
        return data

    def write(self, packet):
        p = self.p
        assert self.is_open
        if packet == b'\x55\xaa':
            self.queue.extend(b'\x01' + p.board + b' FW C15 RC39-STM32\r\n')
        else:
            assert p.legacy and struct.unpack_from('<H',packet)[0] == len(packet)
            cmd = packet[2]
            addr, = struct.unpack_from('<I',packet,3)
            if cmd == 0xfb:
                n, = struct.unpack_from('<H',packet,7)
                self.queue.extend(b'\x00\x00' + p.read_bus(addr,n))
            elif cmd == 0xfa:
                assert len(packet)==10
                p.cart(addr,packet[7]); self.queue.append(0xaa)
            elif cmd == 0xfc:
                assert packet[7:9]==b'\x20\x00'
                p.program(addr,packet[9:-2]); self.queue.append(0xaa)
            else: raise AssertionError(hex(cmd))
        return len(packet)


class Peer:
    """Stock FlashGBX worker and mapper; only the USB peer/port is simulated."""
    def __init__(self, cls, pcb, fw=16, power=True, family='L', name=None):
        self.d = d = cls()
        self.legacy = family=='N'
        self.pcb = pcb
        self.board = (name or d.DEVICE_NAME).encode('ascii')
        self.power_control = power
        # Keep the firmware register separate from the host FW_VAR cache.
        self.cart_mode = 1
        self.voltage_changes_mode = d.DEVICE_NAME == 'GBFlash'
        self.mode_stuck = False
        d.DEVICE = Port(self)
        d.PORT, d.MODE = 'FAKE-COM5', 'DMG'
        d.FW = dict(ofw_ver=31, fw_ver=fw, cfw_id=family, pcb_ver=pcb, pcb_name=name or d.DEVICE_NAME,
                    cart_power_ctrl=power, fw_ts=1796190648 if family=='C' else 1793184971, device_serial=None)
        d.INFO = dict(action=None, last_action=None, dump_info={},mapper_raw=0xfc)
        d.CANCEL_ARGS, d.ERROR_ARGS = {}, {}
        d.CANCEL = d.ERROR = False
        d.UpdateFlashCarts(profiles)
        self.key, self.profile = chis_cam._profile(d)
        self.old = self.bad_high = self.cancel = False
        self.port_bytes = bytearray()
        self.events, self.bank_reads, self.probes = [], [], []
        self.rom = bytearray(FULL)
        self.chip = CHIP
        self.power, self.session, self.bank = True, False, 1
        self.cycles = self.erase = self.programmed = self.crcs = self.prompts = 0
        self.ident = False
        self.flash = []
        self.reply, self.pending, self.frame = 1, None, []
        self.expected = 0
        self.cmd = d.DEVICE_CMD
        d.SIGNAL = self.progress
        if self.legacy:
            d._native = native.NativeLink(d.DEVICE, lambda: d.CANCEL)
        else:
            d.FW_VAR = dict(AUTO_POWEROFF_ENABLED=int(power and fw>=12),AUTO_POWEROFF_TIME=350)
            d._write, d._read = self.send, self.receive
            if pcb == 6 or (pcb==4 and fw==1): d.MAX_BUFFER_WRITE=256
        if family not in ('C', 'N'):
            d.IsConnected = lambda: d.DEVICE is not None and d.DEVICE.is_open
        self.signals = Progress(self.progress, self.progress)

    def progress(self, msg):
        assert msg['action']!='USER_ACTION', msg
        if msg['action'] in ('ABORT','FINISHED'):
            if msg['action']=='FINISHED':
                assert self.power and not self.session and chis_cam._profile(self.d)[1] is self.profile
            self.events.append(msg.copy())

    def cold(self):
        self.power, self.session, self.bank, self.ident=True,False,1,False
        self.cycles+=1

    def receive(self, n):
        r, self.reply = self.reply, 1
        assert (n==1 and isinstance(r, int)) or len(r)==n, (n,r)
        return r

    def cart(self, addr, value):
        assert self.power
        if addr==0x4000:
            if self.power_control: assert self.d.FW_VAR['AUTO_POWEROFF_ENABLED']==0
            self.port_bytes.append(value)
            if not self.old and self.port_bytes.endswith(EXIT):
                self.session=False; self.bank=1
            if self.port_bytes.endswith(ENTER):
                assert self.port_bytes.endswith(EXIT+ENTER)
                self.session=not self.old; self.bank=1
                if self.cancel:
                    self.d.CANCEL=True; self.d.CANCEL_ARGS={'from_user':True}
            return
        if (addr,value)==(0,0xff) and self.d.FW['pcb_name']=='GBxCart RW':
            return
        if 0x2000 <= addr < 0x4000:
            if addr < 0x3000:
                assert addr==0x2100
                self.bank=(self.bank & 256) | value
            else:
                assert addr==0x3000 and value in (0,1)
                self.bank=(self.bank & 255) | ((0 if self.bad_high else value)<<8)
        else:
            assert self.session, (addr,value)
            self.flash.append((addr,value))
            if (addr,value)==(0xaaa,0x90): self.ident=True
            if (addr,value)==(0,0xf0): self.ident=False
            if (addr,value)==(0xaaa,0x10):
                assert self.flash[-6:]==ERASE and not self.ident
                assert self.probes[-2:]==[511,0]
                self.erase+=1
                self.rom[:]=b'\xff'*FULL

    def read_bus(self, addr, n):
        assert self.power
        if addr==0xa001:
            assert n==1 and self.port_bytes.endswith(EXIT+b'\x10')
            return bytes([0xcb if self.session else 0])
        if addr==0xa000:
            assert n==2
            self.probes.append(self.bank)
            return bytes([self.bank&255,0xca|(self.bank>>8)]) if self.session else b'\xff\xff'
        if self.ident: return self.chip[:n].ljust(n, b'\xff')
        assert 0<=addr<0x8000 and addr+n<=0x8000
        bank = self.bank if addr>=0x4000 else 0
        if addr>=0x4000:
            assert self.session
            if addr==0x4000: self.bank_reads.append(bank)
        offset=bank*0x4000+(addr&0x3fff)
        return self.rom[offset:offset+n]

    def program(self, addr, data):
        assert self.erase==1 and self.session and self.power and not self.ident
        assert self.bank==self.d.FW_VAR['DMG_ROM_BANK'] and 0x4000<=addr<0x8000
        offset=self.bank*0x4000+addr-0x4000
        assert offset>=self.expected and addr+len(data)<=0x8000
        self.expected=offset+len(data)
        self.rom[offset:self.expected]=data
        self.programmed+=len(data)

    def send(self, data, wait=False):
        c, v = self.cmd, self.d.FW_VAR
        if self.pending=='config':
            self.frame.append(data)
            if len(self.frame)==9:
                assert self.frame[:3]==[1,2,1]
                assert [struct.unpack('>IH',b) for b in self.frame[3:]]==[(0xaaa,0xaa),(0x555,0x55),(0,0x25),(0,0),(0,0),(0,0x29)]
                self.pending=None
        elif self.pending=='write':
            assert v['BUFFER_SIZE']==32 and len(data)==v['TRANSFER_SIZE']
            self.pending=None  # the USB packet is complete even if NOR programming fails
            self.program(self.addr,data)
            self.addr+=len(data)
        elif self.pending=='crc':
            offset=self.bank*0x4000
            assert v['ADDRESS']==0x4000 and struct.unpack('>I',data)==(0x4000,)
            self.reply=struct.pack('>I',zlib.crc32(self.rom[offset:offset+0x4000]))
            self.pending=None
            self.crcs+=1
        elif isinstance(data, bytearray):
            if data[0] in (c['DMG_CART_WRITE'],c['DMG_FLASH_WRITE_BYTE']):
                self.cart(*struct.unpack('>IB',data[1:]))
            elif data[0]==c['CART_WRITE_FLASH_CMD']:
                assert data[1]==1 and data[2]*6+3==len(data)
                for a,x in struct.iter_unpack('>IH',data[3:]): self.cart(a,x)
            elif data[0]==c['SET_VARIABLE']:
                if data[1:6]==struct.pack('>BI',1,0) and not self.mode_stuck:
                    self.cart_mode=struct.unpack('>I',data[6:])[0]
                if data[1:6]==b'\x04\x00\x00\x00\x00': self.addr=v['ADDRESS']
            elif data[0]==c['GET_VARIABLE']:
                width,key=struct.unpack('>BI',data[1:])
                name=next(k for k,x in self.d.DEVICE_VAR.items() if x==[8*width,key])
                self.reply=struct.pack('>I',self.cart_mode if name=='CART_MODE' else v.get(name,0))
            elif data[0]==c.get('PING'): self.reply=(~data[1])&255
            elif data[0]!=c['SET_PIN']: raise AssertionError(data[:8])
        elif data==c['QUERY_FW_INFO']:
            self.d.DEVICE.queue.extend(b'\x08'+struct.pack('>cHBIB',b'C',15,self.pcb,1796190648,len(self.board))
                                       +self.board+bytes([self.power_control,0]))
        elif data==c['SET_VOLTAGE_5V']: raise AssertionError('5 V requested')
        elif data==c['SET_VOLTAGE_3_3V'] and self.voltage_changes_mode:
            # Simulate an AGB report after selecting 3.3 V, regardless of
            # whether the DMG bus still works. A host-side MODE patch won't fix it.
            self.cart_mode=2
        elif data==c['SET_FLASH_CMD']: self.pending='config'; self.frame=[]
        elif data==c['FLASH_PROGRAM']: self.pending='write'
        elif data==c['CALC_CRC32']: self.pending='crc'
        elif data==c['CART_PWR_OFF']:
            assert self.power_control
            self.power=False
        elif data==c['QUERY_CART_PWR']:
            assert self.power_control
            self.reply=int(self.power)
        elif data==c['CART_PWR_ON']:
            assert not self.power and self.power_control
            self.cold()
            if self.d.FW['pcb_name']=='GBxCart RW': self.d.DEVICE.queue.append(1)
        elif data==c['DMG_CART_READ']:
            n=v['TRANSFER_SIZE']
            if v['DMG_ACCESS_MODE']==3: assert self.addr in (0xa000,0xa001) and v['DMG_READ_CS_PULSE']==1
            self.reply=self.read_bus(self.addr,n)
            self.addr+=n
            if n==1: self.reply=self.reply[0]
        return 1

    def transfer(self, mode, args):
        # Exercise the same dispatch / prompt / completion path as the GUI.
        # TransferData returns True even for a worker ABORT; inspect the event.
        before=len(self.events)
        self.d.TransferData(dict(args,mode=mode), self.signals.SetProgress)
        assert len(self.events)==before+1, self.events
        return self.events[-1]['action']=='FINISHED'

    def run(self, data, **kw):
        args=dict(path='',buffer=data,mbc=0xfc,cart_type=self.key,override_voltage=False,
                  prefer_chip_erase=not data,verify_write=bool(data),compare_sectors=False)
        args.update(kw)
        original=self.d.SUPPORTED_CARTS
        result=self.transfer(4,args)
        assert self.d.SUPPORTED_CARTS is original and args['mbc']==0xfc
        return result

    def backup(self,path,auto=False):
        args=dict(path=str(path),mbc=0xfc,cart_type=0 if auto else self.key,rom_size=0x100000,fast_read_mode=True)
        result=self.transfer(1,args)
        assert args['mbc']==0xfc and args['rom_size']==0x100000
        return result


def check_platform(p):
    if p.d.DEVICE_NAME=='GBFlash':
        # The GUI asks again after LK_Device's one-second cache has expired.
        p.d.LAST_CHECK_ACTIVE = None
        assert p.d.GetMode()=='DMG', (p.cart_mode,p.d.MODE)
        assert chis_cam._profile(p.d)[0]==p.key


def exercise(case, image, path):
    p=Peer(*case)
    d=p.d
    print('Testing',d.DEVICE_NAME,d.FW['pcb_ver'],d.FW['fw_ver'],flush=True)
    p.rom[:]=image
    original=d.SUPPORTED_CARTS
    assert p.transfer(5,dict(limitVoltage=False,checkSaveType=True)),p.events
    check_platform(p)
    result=d.INFO['detect_cart']
    assert result[5:7]==([p.key],p.key) and result[-1]==FULL and not p.erase
    assert d.SUPPORTED_CARTS is original and p.probes==[511,0]
    assert p.backup(path), p.events
    check_platform(p)
    assert not p.erase and path.read_bytes()==image and not d.INFO['loop_detected']
    report=d.GetDumpReport()
    assert 'MBC5' in report and p.profile['names'][0] in report and '8388608 bytes' in report
    assert p.bank_reads==list(range(1,512)),p.bank_reads[:15]
    assert d.INFO['dump_info']['mapper_type']==0x19 and d.INFO['mapper_raw']==result[0]['mapper_raw']
    # Use a path like the GUI's regular file dialog, not only a memory buffer.
    assert p.transfer(4,dict(path=str(path),mbc=0xfc,cart_type=p.key,override_voltage=False,
                             prefer_chip_erase=False,verify_write=True,flash_offset=0,
                             fast_read_mode=True,compare_sectors=False)),p.events
    check_platform(p)
    assert p.rom==image and p.erase==1 and p.events[-1].get('verified'),p.events
    assert p.probes==[511,0]*3 and not p.prompts and not p.cycles
    assert d.SUPPORTED_CARTS is original and p.profile['mbc']==0xfc
    assert d.INFO['mapper_raw']==result[0]['mapper_raw']
    # The stock writer can also select RAM bank zero during cleanup.
    assert p.power and not p.session and p.port_bytes.count(EXIT+ENTER)==3
    assert p.port_bytes.count(EXIT+b'\x10\x00')==3 and p.port_bytes.count(0xa0)==9
    if p.power_control:
        assert d.FW_VAR['AUTO_POWEROFF_ENABLED']==1 and d.FW_VAR['AUTO_POWEROFF_TIME']==350
    if not p.legacy and d.FW['fw_ver']>=10: assert p.crcs==512
    print('PASS: analyze, 512-bank backup, erase/write/verify, USB prompts:',p.prompts,'bytes:',p.programmed)


def check_gbflash_mode(image):
    case = (native.GBFlashDevice if native else hw_GBFlash.GbxDevice,13)
    detect = dict(limitVoltage=False,checkSaveType=True)
    p = Peer(*case)
    p.rom[:]=image
    p.d.FW_VAR['AUTO_POWEROFF_ENABLED']=0
    assert p.transfer(5,detect),p.events
    check_platform(p)
    assert p.d.INFO['detect_cart'][6]==p.key
    assert p.run(image,compare_sectors=True) and p.events[-1].get('verified')
    check_platform(p)
    assert p.erase==1 and p.rom==image and not p.cycles

    # A late mode change during cleanup must be handled before FINISHED.
    for stuck in (False,True):
        p = Peer(*case)
        p.rom[:]=image
        p.voltage_changes_mode=False
        raw = p.cart
        def late_switch(address,value):
            raw(address,value)
            if (address,value)==(0x4000,0) and not p.session:
                p.cart_mode=2
                p.mode_stuck=stuck
        with patch.object(p,'cart',late_switch):
            assert p.transfer(5,detect) is not stuck,p.events
        if not stuck: check_platform(p)
        else: assert not p.d.INFO['detect_cart'] and p.events[-1]['action']=='ABORT'
        assert not p.session and not p.erase and p.d.FW_VAR['AUTO_POWEROFF_ENABLED']==1

    # An ACK without a matching device readback must not reach the NOR.
    p = Peer(*case)
    p.mode_stuck=True
    assert not p.run(image) and not p.port_bytes and not p.erase and not p.flash
    assert p.d.FW_VAR['AUTO_POWEROFF_ENABLED']==1
    # Neither a transport failure (False == 0 in Python), an unknown mode,
    # nor a failed bus command may be treated as a recoverable mode switch.
    for fault in ('read', 'unknown', 'voltage_ack', 'mode_ack'):
        p = Peer(*case)
        get = p.d._get_fw_variable
        def get_variable(name):
            if name=='CART_MODE' and fault in ('read','unknown'):
                return False if fault=='read' else 3
            return get(name)
        def send(data,wait=False):
            if data==p.cmd['SET_VOLTAGE_3_3V'] and fault=='voltage_ack': return False
            if data==p.cmd['SET_MODE_DMG'] and fault=='mode_ack': return False
            return p.send(data,wait)
        with patch.object(p.d,'_get_fw_variable',get_variable), patch.object(p.d,'_write',send):
            assert not p.run(image),fault
        assert not p.port_bytes and not p.flash and not p.erase and p.d.FW_VAR['AUTO_POWEROFF_ENABLED']==1, fault
    # Exact bad dispatch from the log: don't use the last AGB profile (-1).
    p = Peer(*case)
    p.d.MODE='AGB'
    p.d.INFO['game_title']=chis_cam.TITLE.decode()
    assert not p.transfer(4,dict(cart_type=-1,mbc=0,buffer=image)),p.events
    assert 'CHIS-CAM' in p.events[-1]['info_msg'] and not p.flash and not p.port_bytes
    print('PASS: GBFlash DMG after voltage/cleanup, uncached GetMode, stuck register and stale -1 selection')


def check_nor_probe(image):
    # Distinguish wire opcodes: a simulated bus write looks identical after
    # decoding, so the regular end-to-end test alone can't catch a regression.
    cases = [(hw_GBFlash.GbxDevice,13), (hw_GBxCartRW.GbxDevice,6)]
    if native:
        cases.extend([(native.GBFlashDevice,13), (native.BeggarDevice,3,15,False,'C')])
    probe = [(0,0xf0),(0xaaa,0xaa),(0x555,0x55),(0xaaa,0x90),(0,0xf0)]
    for case in cases:
        p = Peer(*case)
        p.rom[:]=image
        p.rom[:4]=b'\xff'*4  # Real CHIS MULTI CAM also begins with FF.
        gbflash = p.d.DEVICE_NAME=='GBFlash'
        writes, reads = [], []
        def wire(data,wait=False):
            if isinstance(data,bytearray) and data[0] in (0xb2,0xd1,0xd4):
                writes.append(data[0])
                if gbflash and data[0]==0xd4:
                    # Model a valid batch ACK without any NOR bus activity.
                    p.reply=1
                    return 1
                if data[0]==0xd1: assert wait
            if data==p.cmd['DMG_CART_READ'] and p.addr==0 and p.session:
                reads.append(p.d.FW_VAR['TRANSFER_SIZE'])
            return p.send(data,wait)
        with patch.object(p.d,'_write',wire), patch.object(chis_cam,'dprint') as log:
            assert p.transfer(5,dict(limitVoltage=False,checkSaveType=True)), p.events
        assert p.probes==[511,0] and p.flash==probe and not p.session and not p.ident
        assert writes[:14]==[0xb2]*14 and writes[-7:]==[0xb2]*7
        assert writes[14:-7]==([0xd1]*5 if gbflash else [0xd4]*3), writes
        assert reads[:2]==([0x800]*2 if gbflash else [4]*2), reads
        assert 'ROM=[FF FF FF FF] ID=[C2 C2 7E 7E]' in str(log.call_args_list)
        assert [r['data'] for r in p.d.INFO['flash_diagnostics']['reads']]==[b'\xff'*4,CHIP]
        assert not p.erase and not p.programmed

    for fault in ('ff','wrong','same_prefix','short','cancel','error','failed_command','failed_reset'):
        p = Peer(hw_GBFlash.GbxDevice,13)
        p.rom[:4]=b'\xff'*4
        if fault=='ff': p.chip=b'\xff'*4
        if fault=='wrong': p.chip=b'\x01\x02\x03\x04'
        if fault=='same_prefix': p.rom[:4]=CHIP  # The rest of the two blocks differs.
        read, write = p.d._cart_read, p.d._cart_write
        def read_sample(address,length=0,**kwargs):
            data = read(address,length,**kwargs)
            if p.ident and address==0:
                if fault=='short': return data[:4]  # Correct ID, truncated transfer.
                if fault=='cancel': p.d.CANCEL=True; p.d.CANCEL_ARGS={'from_user':True}
                if fault=='error': p.d.ERROR=True  # Cleared by the next successful F0.
            return data
        def send(address,value,**kwargs):
            if fault=='failed_command' and (address,value)==(0x555,0x55): return False
            result = write(address,value,**kwargs)
            if fault=='failed_reset' and (address,value)==(0,0xf0) and len(p.flash)>1: return False
            return result
        with patch.object(p.d,'_cart_read',read_sample), patch.object(p.d,'_cart_write',send):
            assert not p.run(image), fault
        assert p.events[-1]['action']=='ABORT' and not p.erase and not p.programmed, fault
        assert p.flash==([probe[0],probe[1],probe[-1]] if fault=='failed_command' else probe), fault
        assert not p.ident and not p.session, fault
    print('PASS: GBFlash byte/2 KiB ID probe, other readers batch/4 B, rejected ID/I/O faults before erase')


def check_random_headers(cases):
    args=dict(limitVoltage=False,checkSaveType=True)
    rng=Random(0xCA05)
    for i,case in enumerate(cases):
        raw=bytearray(rng.randbytes(0x180))
        if i==0: raw[0x147:0x14a]=b'\x00\xe0\x80'  # GBFlash log: not FC or erased
        assert raw[0x147]!=0xfc and chis_cam.RomFileDMG.GetParser(raw).CalcChecksumHeader()!=raw[0x14d]
        p=Peer(*case); p.rom[:len(raw)]=raw
        p.d.INFO.update(logo_correct=True,header_checksum_correct=True)  # stale previous cart
        with patch.object(p.d,'_DetectCartridge_Worker',return_value='generic') as host:
            assert p.transfer(5,args) and not host.called, (case,p.probes,p.events)
        info=p.d.INFO
        assert info['detect_cart'][6]==p.key and info['detect_cart'][10]==FULL
        assert info['detect_cart'][0]['raw']==raw and not info['logo_correct']
        assert info['flash_diagnostics']['reads'][1]['data']==CHIP and p.probes==[511,0]
        assert not p.erase and not p.programmed and not p.session and not p.ident
        check_platform(p)
    print('PASS: stable random NOR headers, verified BANK + ID on',len(cases),'reader configurations')

    # Keep plausible ROMs, disconnected buses and unsupported readers on stock detection.
    valid=raw.copy(); chis_cam.RomFileDMG.GetParser(valid).CalcChecksumHeader(fix=True)
    gb=cases[0]
    for case,data,probes in [(gb,valid,[]),(gb,bytes(0x180),[]),(gb,raw,[511]),
                             ((hw_GBFlash.GbxDevice,13,11),raw,[]),((hw_GameBub.GbxDevice,1),raw,[])]:
        p=Peer(*case); p.old=True; p.rom[:len(data)]=data
        with patch.object(p.d,'_DetectCartridge_Worker',return_value='generic') as host:
            assert p.transfer(5,args) and host.call_count==1 and p.d.INFO['detect_cart']=='generic'
        assert p.probes==probes and p.bank==1 and not p.flash and not p.session
        if not probes: assert not p.port_bytes

    changed=raw.copy(); changed[0x104]^=1
    for reads in ([raw[:-1]], [raw,raw[:-1]], [raw,changed], [raw,OSError('link lost')]):
        p=Peer(*gb); p.rom[:len(raw)]=raw
        with patch.object(p.d,'ReadROMHeader',side_effect=reads), \
                patch.object(p.d,'_DetectCartridge_Worker',return_value='generic') as host:
            assert not p.transfer(5,args) and not host.called and not p.d.INFO['detect_cart']
        assert not p.port_bytes and not p.flash
    p=Peer(*gb); p.rom[:len(raw)]=raw
    read=p.read_bus
    def missing_second_bank(addr,n):
        data=read(addr,n)
        return b'\xff\xff' if addr==0xa000 and p.bank==0 else data
    with patch.object(p,'read_bus',missing_second_bank), \
            patch.object(p.d,'_DetectCartridge_Worker',return_value='generic') as host:
        assert not p.transfer(5,args) and not host.called and not p.d.INFO['detect_cart']
    assert p.probes==[511,0] and not p.flash and not p.session
    for fault in ('bad_high','cancel','wrong_id'):
        p=Peer(*gb); p.rom[:len(raw)]=raw
        if fault=='wrong_id': p.chip=b'\xff'*4
        else: setattr(p,fault,True)
        with patch.object(p.d,'_DetectCartridge_Worker',return_value='generic') as host:
            assert not p.transfer(5,args) and not host.called and not p.d.INFO['detect_cart']
        assert not p.erase and not p.programmed and not p.session
        if fault!='wrong_id': assert not p.flash
    print('PASS: stock fallback, unstable/short reads, I/O error, partial signature, cancel and wrong ID')


def main(path):
    print('Testing',chis_cam.__file__,chis_cam.PLUGIN_VERSION,'config',config)
    synthetic=bytearray().join(struct.pack('<H',i)*8192 for i in range(512))
    synthetic[0x134:0x142]=chis_cam.TITLE
    synthetic[0x147:0x14a]=b'\x1b\x08\x04'
    p=Peer(hw_GBFlash.GbxDevice,13)
    assert p.run(synthetic) is False and not p.erase and not p.programmed
    chis_cam.plugin_entry(); chis_cam.plugin_entry()
    check_gbflash_mode(synthetic)
    check_nor_probe(synthetic)
    print('PASS: plugin disabled -> no erase')
    cases=[(hw_GBFlash.GbxDevice,13),(hw_GBxCartRW.GbxDevice,5),(hw_GBxCartRW.GbxDevice,6),(hw_JoeyJr.GbxDevice,2)]
    if native:
        cases.extend([(native.BeggarDevice,3,15,False,'C'), (native.GbxDevice,2,15,False,'N'),
                      (native.CarbonateDevice,2,15,True,'C','ChisFlash'),
                      (native.CarbonateDevice,2,15,False,'C','ChisFlash Original'),
                      (native.GBFlashDevice,13), (native.GBxCartRWDevice,4,1,False,'L',''),
                      (native.GBxCartRWDevice,6), (native.GBFlashDevice,12,16,False),
                      (native.GBFlashDevice,12,16,True)])
    check_random_headers(cases)
    for case in cases: exercise(case,synthetic,path)
    if len(sys.argv)>2:
        image=bytearray(Path(sys.argv[2]).read_bytes()); assert len(image)==FULL
        for case in [cases[0]]+(cases[4:6] if native else []): exercise(case,image,path)
    for p in (Peer(hw_GBFlash.GbxDevice,13,11),Peer(hw_GameBub.GbxDevice,1)):
        assert p.run(synthetic) is False and not p.erase and p.events[-1]['action']=='ABORT'
    for attr in ('old','bad_high','cancel'):
        p=Peer(hw_GBFlash.GbxDevice,13,power=False); setattr(p,attr,True)
        path.write_bytes(b'untouched')
        assert p.backup(path) is False and path.read_bytes()==b'untouched' and not p.erase
        p=Peer(hw_GBFlash.GbxDevice,13,power=False); setattr(p,attr,True)
        assert p.run(synthetic) is False and not p.erase and not p.programmed
    for data in (bytearray(0x400000),bytearray(0x800001),synthetic[:0x100000]*8):
        p=Peer(hw_GBFlash.GbxDevice,13)
        assert p.run(data) is False and not p.erase and not p.cycles
    p=Peer(hw_GBFlash.GbxDevice,13); p.chip=b'\xff'*4
    assert p.run(synthetic) is False and not p.erase
    p=Peer(hw_GBFlash.GbxDevice,13)
    assert p.run(bytearray()) and p.erase==1 and not p.programmed
    p=Peer(hw_GBFlash.GbxDevice,13)
    assert not p.run(synthetic,voltage_fallback=5) and not p.cycles and not p.erase
    print('PASS: wrong FW/voltage/size/ID, old AG32, stuck A22, cancel, repeated dump; erase only')

    # A raw CHIS title also covers Backup ROM before selecting a profile.
    p=Peer(hw_GBFlash.GbxDevice,13)
    p.d.INFO['game_title']=chis_cam.TITLE.decode()
    p.rom[:]=synthetic
    assert p.backup(path,auto=True) and path.read_bytes()==synthetic and p.probes==[511,0]
    assert not p.flash  # read-only backup must not even enter NOR ID mode
    # Erased NOR and camera headers require the same two-bank signature + ID.
    detect_args=dict(limitVoltage=False,checkSaveType=True)
    for blank in (True, False):
        p=Peer(hw_GBFlash.GbxDevice,13)
        if blank: p.rom[:]=b'\xff'*FULL
        else: p.rom[0x147]=0xfc
        assert p.transfer(5,detect_args) and p.d.INFO['detect_cart'][6]==p.key
        assert not p.erase
    # An ordinary cart goes straight to the host. A retail camera may look
    # like a CHIS-CAM but must not be selected by a common NOR ID alone.
    for camera in (False, True):
        p=Peer(hw_GBFlash.GbxDevice,13)
        p.old=True
        if camera: p.rom[0x147]=0xfc
        p.d.SIGNAL=None
        with patch.object(p.d,'_DetectCartridge_Worker',return_value='other cart') as host:
            assert p.d._DetectCartridge(detect_args) and p.d.INFO['detect_cart']=='other cart'
            host.assert_called_once()
        assert not p.flash and p.probes==([511] if camera else [])
    p=Peer(hw_GBFlash.GbxDevice,13,power=False)
    p.d.SIGNAL=None
    p.rom[:]=synthetic
    with patch('builtins.input',side_effect=AssertionError('no USB prompts')):
        assert p.d._DetectCartridge(detect_args) and p.d.INFO['detect_cart'][6]==p.key
    assert not p.cycles and not p.prompts
    # A legacy or incomplete profile is not allowed to issue any cartridge writes.
    for field,bad in [('chis_unlock',[[0x4000,0x1a]]),('chis_exit',[]),('chis_exit',[[0x4001,x] for x in EXIT])]:
        p=Peer(hw_GBFlash.GbxDevice,13)
        with patch.dict(p.profile['commands'],{field:bad}):
            assert not p.run(synthetic) and not p.port_bytes and not p.flash
    p=Peer(hw_GBxCartRW.GbxDevice,6); p.power=False; p.rom[:]=synthetic
    assert p.transfer(5,detect_args) and p.cycles==1 and not p.session
    print('PASS: default backup, empty/FC detection, ordinary cart fallback, CLI, invalid profiles, GBxCart cold boot')


if __name__=='__main__':
    import serial
    import serial.tools.list_ports
    with TemporaryDirectory() as temp, patch('time.sleep',lambda _:None), \
            patch.object(serial.tools.list_ports,'comports',return_value=[]), \
            patch.object(serial,'Serial',side_effect=AssertionError('physical serial disabled')), \
            patch.object(LK_Device,'_OpenSerial',side_effect=AssertionError('physical serial disabled')):
        FlashGBX.AppContext.CONFIG_PATH=str(app/'FlashGBX/config')
        main(Path(temp)/'backup.gbc')
