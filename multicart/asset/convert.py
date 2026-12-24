"""Render original 2-bit menu art. Only Python's standard library is needed."""
from pathlib import Path
import json
from itertools import product

ROOT = Path(__file__).resolve().parent
# Seven rows of 5-bit pixels per character, MSB on the left.
FONT = {
    " ": "00000000000000", "A": "0E11111F111111", "B": "1E11111E11111E",
    "C": "0F10101010100F", "D": "1E11111111111E", "E": "1F10101E10101F",
    "F": "1F10101E101010", "G": "0F10101711110F", "H": "1111111F111111",
    "I": "0E04040404040E", "J": "0702020202120C", "K": "11121418141211",
    "L": "1010101010101F", "M": "111B1515111111", "N": "11191515131111",
    "O": "0E11111111110E", "P": "1E11111E101010", "Q": "0E11111115120D",
    "R": "1E11111E141211", "S": "0F10100E01011E", "T": "1F040404040404",
    "U": "1111111111110E", "V": "11111111110A04", "W": "1111111515150A",
    "X": "11110A040A1111", "Y": "11110A04040404", "Z": "1F01020408101F",
    "0": "0E11131519110E", "1": "040C040404040E", "2": "1E01010E10101F",
    "3": "1E01010E01011E", "4": "02060A121F0202", "5": "1F10101E01011E",
    "6": "0E10101E11110E", "7": "1F010102040808", "8": "0E11110E11110E",
    "9": "0E11110F01010E", "!": "04040404040004", ".": "00000000000606",
    "-": "0000001F000000", "<": "01020408040201", ">": "10080402040810",
    "/": "01010204081010", "?": "0E110102040004", ":": "00040000000400",
}
T = json.loads((ROOT / 'menu.json').read_text(encoding='utf8'))
ICONS = {}
for block in (ROOT / 'icons.txt').read_text().strip().split('\n\n'):
    key, *rows = block.splitlines()
    ICONS[key] = rows

def box(x, y, w, h, c):
    assert 0 <= x <= x+w <= 160 and 0 <= y <= y+h <= 144
    for row in canvas[y:y+h]:
        row[x:x+w] = bytes([c])*w

def label(s, y, x=None, color=3, step=6):
    if x is None:
        x = (161-len(s)*step)//2
    for ch in s:
        for j, bits in enumerate(bytes.fromhex(FONT[ch])):
            for i in range(5):
                if bits & (16 >> i):
                    assert 0 <= x+i < 160
                    canvas[y+j][x+i] = color
        x += step

def icon(key, x, y, invert=False):
    for j, row in enumerate(ICONS[key]):
        for i, c in enumerate(row):
            if c != ".":
                canvas[y+j][x+i] = 3-int(c) if invert else int(c)

def start(title, glyph="file"):
    global canvas
    canvas = [bytearray(160) for _ in range(144)]
    box(0, 0, 160, 14, 3)
    icon(glyph, 5, 1, True)
    label(title, 3, 26, 0)
    for x in (146,150,154):
        box(x,3,2,7,2)

def footer(s):
    box(0,128,160,16,3)
    # Center each key hint in its own half of the display.
    if isinstance(s, tuple):
        for x, segment in zip((0,80),s):
            assert len(segment)*6-1 <= 80, segment
            label(segment,133,x+(81-len(segment)*6)//2,0)
    else:
        label(s,133,color=0)

def highlight(y):
    for row in canvas[y:y+11]:
        for x in range(3,157):
            row[x] ^= 3
    icon('arrow',6,y+1,True)

def game():
    start(T['title'],'camera')
    footer("UP/DOWN MOVE    A OPEN")

def game_row(i,selected):
    box(0,16,160,16,0)
    if i == 6:
        box(5,16,150,1,2)
    label(f'{i+1}.',20,18,3,6)
    label(T['games'][i],20,35,3,8)
    if selected:
        highlight(19)

def manager(choose):
    start(T['choose'] if choose else T['manager'], 'file' if choose else 'tsop')
    footer(("B SKIP", "A BACKUP HERE") if choose else tuple(T['help'].split()))

def pair(i, mask, last, selected):
    box(0,16,160,24,0)
    for k in range(2):
        top = 16+12*k
        if i==4:
            label('BACK',top+1,25,3,8)
            break
        full = bool(mask & (1<<k))
        label(T['slots'][2*i+k],top+1,25,3,8)
        box(46,top+1,1,7,1)
        label(T['states'][full],top+1,65 if full else 57,3 if full else 2,8)
        if last == k:
            icon('star',145,top+1)
    if selected != 2:
        highlight(16+12*selected)

def dialog(title, lines, hint=("B CANCEL", "A CONFIRM")):
    start(title)
    box(5,29,150,86,2)
    box(6,30,148,84,0)
    box(6,30,148,19,1)
    for i,s in enumerate(lines):
        label(s,[36,61,78,96][i])
    footer(hint)

def save_page(i, used):
    name=T['slots'][i]
    dialog('SRAM BACKUP',["SRAM > "+name,"OVERWRITE "+name+"?" if used else "USE EMPTY SLOT?",
                          "128 KB","KEEP POWER ON"])

def load_page(src,dest,used):
    a,b=T['slots'][src],T['slots'][dest]
    dialog("SRAM RECOVER",["LOAD "+a+" INTO SRAM?", "1. SRAM > "+b,"2. "+a+" > SRAM",
                           "OVERWRITE "+b+"!" if used else b+" IS EMPTY"])

def interrupted(src,dest):
    a,b=T['slots'][src],T['slots'][dest]
    dialog("RECOVER INTERRUPTED",["SRAM INCOMPLETE","CHOOSE A VERIFIED SAVE","KEEP POWER ON"],
           ("B ROLLBACK "+b, "A RETRY "+a))

def skip_page(src):
    a=T['slots'][src]
    dialog("SRAM RECOVER",["LOAD "+a+" INTO SRAM?",*T['skip'],"KEEP POWER ON"])

def retry_page(src):
    dialog("RECOVER INTERRUPTED",["SRAM INCOMPLETE","NO ROLLBACK SLOT","A  RETRY "+T["slots"][src]],
           "A RETRY")

def busy(i):
    start("SRAM MANAGER")
    icon('file',74,38)
    label(T['busy'][i],63,step=7)
    box(15,87,130,10,2)
    box(16,88,128,8,1)
    footer("KEEP POWER ON")

def result(i):
    a,b=T['results'][i]
    dialog("SRAM MANAGER" if i!=7 else "CHIS MULTI CAMERA",
           ["DONE" if i<3 else "NOTICE",a,b],"B      CONTINUE      A")

def tiles(x=0,y=0,w=160,h=144):
    for j in range(y,y+h,8):
        for i in range(x,x+w,8):
            raw=bytearray()
            for row in canvas[j:j+8]:
                for plane in [0,1]:
                    raw.append(sum(((v>>plane)&1)<<(7-k) for k,v in enumerate(row[i:i+8])))
            yield bytes(raw)

def group(bank, render, count):
    # $4000 tile length, $4002 tiles, $5000 maps, $5200 list patches.
    chars={bytes(16):0, bytes([255]*16):1}
    def encode(seq):
        return bytes(chars.setdefault(tile,len(chars)) for tile in seq)
    maps=bytearray()
    for n in range(count):
        render(n)
        try:
            maps.extend(encode(tiles()))
        except ValueError:
            raise ValueError(f"Screen {bank} page {n} uses too many tiles")
    patches=bytearray()
    def add_patch(rows):
        ids=encode(tiles(0,16,160,rows*8))
        patches.extend(ids.ljust(64,b'\xff'))
    if bank == 1:
        for i, selected in product(range(7), (False,True)):
            game_row(i,selected)
            add_patch(2)
    elif bank in (32,33):
        for i, mask, last, selected in product(range(4), range(4), range(3), range(3)):
            pair(i,mask,last,selected)
            add_patch(3)
        for selected in (0,2):
            pair(4,0,2,selected)
            add_patch(2)
    chars_raw=b''.join(chars)
    if patches:
        print(f'Bank {bank}: {len(chars)} tiles including every cursor and save state')
    assert len(chars_raw)<=4094 and len(maps)<=4096
    if patches:
        maps=maps.ljust(512,b'\xff')+patches
    assert len(maps)<=12288
    return (len(chars_raw).to_bytes(2,'little')+chars_raw).ljust(4096,b'\xff')+maps

def generate():
    inc=[]
    data=bytearray()
    def add(name, bank, draw, count):
        raw=group(bank,draw,count)
        if name:
            inc.append(f'DEF {name} EQU {bank}')
        inc.append(f'SECTION "Art{bank}", ROMX[$4000], BANK[{bank}]')
        inc.append(f'    INCBIN "asset/menu.bin", {len(data)}, {len(raw)}')
        data.extend(raw)
    add("MAIN",1,lambda _:game(),1)
    add("MANAGER",32,lambda _:manager(False),1)
    add("CHOOSE",33,lambda _:manager(True),1)
    for used in range(2):
        add("BACKUP" if not used else None,4+used,lambda i:save_page(i,used),8)
    for used,src in product(range(2),range(8)):
        add("RECOVER" if not used and not src else None,6+8*used+src,
            lambda dest:load_page(src,dest,used),8)
    add("BUSY",22,busy,len(T['busy']))
    for n,count,bank in [(0,4,2),(4,3,3),(7,3,23)]:
        add("RESULT" if not n else None,bank,lambda i:result(i+n),count)
    for src in range(8):
        add("RESUME" if not src else None,24+src,lambda dest:interrupted(src,dest),8)
    add("SKIP",34,skip_page,8)
    add("RETRY",35,retry_page,8)
    # CRC-16/CCITT-FALSE lookup table, high and low bytes in separate pages.
    import binascii
    crc=[binascii.crc_hqx(bytes([i]),0) for i in range(256)]
    (ROOT/'crc.bin').write_bytes(bytes(v>>8 for v in crc)+bytes(v&255 for v in crc))
    (ROOT/'menu.bin').write_bytes(data)
    (ROOT/'menu.inc').write_text('\n'.join(inc)+'\n',encoding='ascii')

if __name__=='__main__':
    generate()
