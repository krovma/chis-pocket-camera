"""No hardware. Run with the portable Python, passing its FlashGBX-5.2.1 directory."""
import struct
import sys
import zlib
from pathlib import Path
from unittest.mock import patch

base = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
sys.path.insert(0, str(base/'config/plugins'))
from FlashGBX import FlashGBX, hw_GBFlash, hw_GBxCartRW, hw_JoeyJr, hw_GameBub
import chis_cam

# Load real profiles without writing any settings, then use real mapper, worker,
# power control, chip erase, CRC and programming logic. Only emulate the USB peer.
with patch.object(FlashGBX, 'ReadConfigFiles', return_value=(FlashGBX.AppInfo.VERSION,
        list((base/'config').glob('fc_DMG_CHIS-CAM*.txt')))):
    profiles = FlashGBX.LoadConfig({'config_path':'', 'app_path':''})['flashcarts']
assert len(profiles['DMG']) == 2
FULL = 0x800000
ERASE = [(0xaaa,0xaa),(0x555,0x55),(0xaaa,0x80),(0xaaa,0xaa),(0x555,0x55),(0xaaa,0x10)]


class Peer:
    is_open = True
    in_waiting = 1  # ACK during GBxCart power on
    def read(self, n): return b'\x01'

    def __init__(self, driver, pcb, pure=False, old=False, firmware=16):
        d = self.d = driver.GbxDevice()
        d.DEVICE = self
        d.MODE = 'DMG'
        d.FW = dict(fw_ver=firmware, pcb_ver=pcb, pcb_name=d.DEVICE_NAME, cart_power_ctrl=True, fw_ts=1793184971)
        d.INFO = dict(action=None, last_action=None)
        d.FW_VAR, d.CANCEL_ARGS = {}, {}
        d.UpdateFlashCarts(profiles)
        self.key = next(i for i, name in enumerate(d.SUPPORTED_CARTS['DMG'])
                        if name.startswith('CHIS-CAM') and ('GBFlash only' in name) == pure)
        self.old = old
        self.events = []
        d.SetProgress = lambda msg: self.events.append(msg) if msg['action'] in ('ABORT','FINISHED') else None
        self.rom = bytearray(FULL)
        self.power, self.session, self.bank = True, False, 1  # header already read, locked
        self.cycles, self.erase, self.programmed, self.crcs = 0, 0, 0, 0
        self.ident = False
        self.flash = []
        self.reply, self.pending, self.frame = 1, None, []
        self.expected = 0
        self.cmd = d.DEVICE_CMD
        d._write, d._read = self.send, self.receive

    def receive(self, n):
        r, self.reply = self.reply, 1
        assert (n==1 and isinstance(r, int)) or len(r)==n
        return r

    def cart(self, addr, value):
        if self.session is None:
            assert (addr, value)==(0x4000, 0x1a), (addr, value)
            self.session = not self.old
        if 0x2000 <= addr < 0x4000:
            if addr < 0x3000:
                assert addr == 0x2100
                self.bank = (self.bank & 256) | value
            else:
                assert addr == 0x3000 and value in (0,1)
                self.bank = (self.bank & 255) | value<<8
        elif addr==0 and value==0xf0:
            self.ident = False

    def send(self, data, wait=False):
        c, v = self.cmd, self.d.FW_VAR
        if self.pending == 'config':
            self.frame.append(data)
            if len(self.frame)==9:
                assert self.frame[:3]==[1,2,1]  # AMD, buffered, /WR
                assert [struct.unpack('>IH', b) for b in self.frame[3:]] == [(0xaaa,0xaa),(0x555,0x55),(0,0x25),(0,0),(0,0),(0,0x29)]
                self.pending = None
        elif self.pending == 'write':
            assert self.erase==1 and self.session and self.power and not self.ident
            assert v['BUFFER_SIZE']==32 and len(data)==v['TRANSFER_SIZE']
            assert self.bank==v['DMG_ROM_BANK'] and 0x4000<=self.addr<0x8000
            offset = self.bank*0x4000 + self.addr-0x4000
            assert offset >= self.expected and self.addr+len(data)<=0x8000
            self.expected = offset+len(data)
            self.rom[offset:self.expected] = data
            self.programmed += len(data)
            self.addr += len(data)
            self.pending = None
        elif self.pending == 'crc':
            offset = self.bank*0x4000
            assert v['ADDRESS']==0x4000 and struct.unpack('>I',data)==(0x4000,)
            self.reply = struct.pack('>I',zlib.crc32(self.rom[offset:offset+0x4000]))
            self.pending = None
            self.crcs += 1
        elif isinstance(data, bytearray):
            if data[0]==c['DMG_CART_WRITE']:
                self.cart(*struct.unpack('>IB',data[1:]))
            elif data[0]==c['CART_WRITE_FLASH_CMD']:
                assert data[1]==1 and data[2]*6+3==len(data)
                for a,x in struct.iter_unpack('>IH',data[3:]):
                    assert self.session
                    self.flash.append((a,x))
                    if (a,x)==(0xaaa,0x90): self.ident=True
                    if (a,x)==(0,0xf0): self.ident=False
                    if (a,x)==(0xaaa,0x10):
                        assert self.flash[-6:]==ERASE and not self.ident
                        self.erase+=1
                        self.rom[:]=b'\xff'*FULL
            elif data[0]==c['SET_VARIABLE']:
                if data[1:6]==b'\x04\x00\x00\x00\x00': self.addr=v['ADDRESS']
            elif data[0]==c['GET_VARIABLE']:
                self.reply=bytes(4)
            else: raise AssertionError(data[:8])
        elif data==c['SET_FLASH_CMD']:
            self.pending='config'
        elif data==c['FLASH_PROGRAM']:
            self.pending='write'
        elif data==c['CALC_CRC32']:
            self.pending='crc'
        elif data==c['CART_PWR_OFF']:
            self.power=False
        elif data==c['QUERY_CART_PWR']:
            self.reply=int(self.power)
        elif data==c['CART_PWR_ON']:
            assert not self.power
            self.power, self.session, self.bank, self.ident=True,None,1,False
            self.cycles+=1
        elif data==c['DMG_CART_READ']:
            n=v['TRANSFER_SIZE']
            if v['DMG_ACCESS_MODE']==3:
                assert v['ADDRESS']==0xa000 and v['DMG_READ_CS_PULSE']==1
                self.reply=bytes([self.bank&255,0xca|(self.bank>>8)]) if self.session else b'\xff\xff'
            elif self.ident:
                self.reply=b'\xc2\xc2\x7e\x7e'[:n]
            else:
                self.reply=self.rom[:n]
            if n==1: self.reply=self.reply[0]
        return 1

    def run(self, data):
        args=dict(path='',buffer=data,mbc=0xfc,cart_type=self.key,override_voltage=False,
                  prefer_chip_erase=not data,verify_write=bool(data),compare_sectors=False)
        original=self.d.SUPPORTED_CARTS
        result=self.d._FlashROM(args)
        assert self.d.SUPPORTED_CARTS is original and args['mbc']==list(original['DMG'].values())[self.key]['mbc']
        return result


def main():
    synthetic = bytearray().join(struct.pack('<H',i)*8192 for i in range(512))
    image = Path(sys.argv[2]).read_bytes() if len(sys.argv)>2 else None
    if image: assert len(image)==FULL
    p = Peer(hw_GBFlash,13)
    assert p.run(synthetic) is False and not p.erase and not p.programmed
    print('PASS: plugin disabled -> no erase')
    for driver, pcb, pure in [(hw_GBFlash,13,True),(hw_GBFlash,13,False),(hw_GBxCartRW,5,False),
                              (hw_GBxCartRW,6,False),(hw_JoeyJr,2,False)]:
        if not pure: chis_cam.plugin_entry()
        for payload in [synthetic]+([image] if image and driver==hw_GBFlash else []):
            p = Peer(driver,pcb,pure)
            if pcb==6: p.d.MAX_BUFFER_WRITE=256
            assert p.run(payload) is True, p.events
            assert p.rom==payload and p.erase==1 and p.crcs==512
            if payload is synthetic: assert p.programmed==FULL
            assert p.cycles==(4 if pure else 1) and p.events[-1]['verified']
            print('PASS:',p.d.DEVICE_NAME,pcb,'config' if pure else 'plugin',
                  'erases',p.erase,'bytes sent',p.programmed,'CRC banks',p.crcs,'cycles',p.cycles)
    for p in (Peer(hw_GBFlash,13,old=True), Peer(hw_GBFlash,13,firmware=11),Peer(hw_GameBub,1)):
        assert p.run(synthetic) is False and not p.erase and p.events[-1]['action']=='ABORT'
    for length in (0x400000,0x800001):
        p=Peer(hw_GBFlash,13)
        assert p.run(bytearray(length)) is False and not p.erase
    p=Peer(hw_GBFlash,13)
    assert p.run(bytearray()) and p.erase==1 and not p.programmed
    print('PASS: safe refusal (old AG32, L11, fixed voltage, wrong sizes); explicit erase only')


if __name__ == '__main__':
    with patch('time.sleep', lambda _: None): main()
