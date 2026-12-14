"""Run the cartridge read-bus regression with Python 3 and Icarus Verilog."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rtl', type=Path, default=ROOT / 'logic',
                        help='RTL directory; defaults to this checkout')
    args = parser.parse_args()
    rtl = args.rtl.resolve()
    with tempfile.TemporaryDirectory(prefix='chis-camera-bus-') as temporary:
        build = Path(temporary)
        # The AG32 source accepts a trailing instance-port comma; Icarus does not.
        top = build / 'ag32gbd_ip.v'
        top.write_text((rtl / 'ag32gbd_ip.v').read_text(encoding='utf-8').replace(
            '.BlockBufferDataReady(topBlockDataReady),',
            '.BlockBufferDataReady(topBlockDataReady)'), encoding='utf-8')
        binary = build / 'camera_bus.vvp'
        command = [os.environ.get('IVERILOG', 'iverilog'), '-g2012']
        if os.environ.get('IVERILOG_LIB'):
            command += ['-B', os.environ['IVERILOG_LIB']]
        command += ['-s', 'camera_bus_tb', '-o', str(binary),
                    str(HERE / 'models.v'), str(HERE / 'camera_bus_tb.v'), str(top)]
        command += [str(rtl / f'ag32gbd_{name}.v') for name in
                    ('rom', 'ram', 'reg', 'cam', 'sampler', 'bram_ctrl', 'ram_write')]
        subprocess.run(command, check=True)
        result = subprocess.run([os.environ.get('VVP', 'vvp'), str(binary)],
                                capture_output=True, text=True, timeout=60)
        print(result.stdout, end='')
        print(result.stderr, end='', file=sys.stderr)
        result.check_returncode()
        if 'PASS camera register bus: cases=450' not in result.stdout:
            raise AssertionError('camera bus regression did not complete')


if __name__ == '__main__':
    main()
