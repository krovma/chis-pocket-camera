"""Build the menu without reading any game ROM. Python 3.9+ and RGBDS."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

root=Path(__file__).resolve().parent
os.chdir(root)
out=Path('build')
out.mkdir(exist_ok=True)
subprocess.run([sys.executable,'asset/convert.py'],check=True)
def find_tool(name):
    """Use RGBDS from the environment variable, bundle, or PATH."""
    configured=os.environ.get('RGBDS')
    candidates=[]
    if configured:
        base=Path(configured)
        candidates.extend((base/name,base/(name+'.exe')))
    bundled=root/'rgbds'
    candidates.extend((bundled/name,bundled/(name+'.exe')))
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    found=shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(
        f'RGBDS tool {name} was not found. Put RGBDS in {bundled} '
        'or set the RGBDS environment variable.'
    )
def run(cmd,*args):
    subprocess.run([find_tool(cmd),*args],check=True)
run('rgbasm','-Wall','-o','build/menu.o','menu.asm')
run('rgblink','-p','0xFF','-m','build/menu.map','-n','build/menu.sym','-o','build/menu.gb','build/menu.o')
data=Path('build/menu.gb').read_bytes()
assert len(data)<=0xe0000
Path('build/menu.gb').write_bytes(data.ljust(0x100000,b'\xff'))
run('rgbfix','-v','-p','0xFF','-c','-t','CHIS MULTI CAM','-m','0xFC','-r','4','build/menu.gb')
data=Path('build/menu.gb').read_bytes()
assert len(data)==0x100000
assert data[0x147:0x14a]==bytes([0xfc,5,4])  # MAC-GBD, 1 MiB ROM, 128 KiB SRAM
assert data[0x14d]==(-sum(data[0x134:0x14d])-25)&255
assert int.from_bytes(data[0x14e:0x150],'big')==(sum(data)-sum(data[0x14e:0x150]))&65535
Path('menu.gb').write_bytes(data)
print('menu.gb  1 MiB')
