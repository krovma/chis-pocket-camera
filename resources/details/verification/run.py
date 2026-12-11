"""Reproduce the focused checks described in details.md (Python 3 + Icarus 11).

Run from any directory. On Windows, run in WSL with Icarus available there,
or use native Icarus binaries. IVERILOG/VVP override executable paths;
IVERILOG_LIB optionally supplies Icarus's -B path for a portable installation.
No RTL in logic/ is modified; compilation outputs live in a temporary folder.
"""

import os
from pathlib import Path
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RTL = ROOT / "logic"
IVERILOG = os.environ.get("IVERILOG", "iverilog")
VVP = os.environ.get("VVP", "vvp")


def main():
    results = {}
    with tempfile.TemporaryDirectory(prefix="chis-logic-details-") as temporary:
        build = Path(temporary)
        source = (RTL / "ag32gbd_ip.v").read_text(encoding="utf-8")
        # Parser accommodation only: the upstream instance ends with a comma.
        source = source.replace(
            ".BlockBufferDataReady(topBlockDataReady),",
            ".BlockBufferDataReady(topBlockDataReady)",
        )
        top = build / "ag32gbd_ip_sim.v"
        top.write_text(source, encoding="utf-8")
        modules = [
            RTL / f"ag32gbd_{name}.v"
            for name in ("rom", "ram", "reg", "cam", "sampler", "bram_ctrl", "ram_write")
        ]
        for case in ("bus", "writer", "capture"):
            output = build / f"{case}.vvp"
            command = [IVERILOG, "-g2012"]
            if os.environ.get("IVERILOG_LIB"):
                command += ["-B", os.environ["IVERILOG_LIB"]]
            command += [
                "-s", f"{case}_tb", "-o", str(output),
                str(HERE / "models.v"), str(HERE / f"{case}_tb.v"),
                str(top), *map(str, modules),
            ]
            subprocess.run(command, check=True)
            result = subprocess.run(
                [VVP, str(output)], check=True, capture_output=True, text=True, timeout=180
            )
            results[case] = result.stdout
            print(result.stdout, end="")

    expected = {
        "bus": [
            "BUS_WRITE bank=23 expected=23",
            "REG_WRITE a000=fe expected=fe",
            "REG_RELEASE nrd=1 ncs=1 valid=1 data=fe",
        ],
        "writer": ["WRITER_CHECK bytes=256 errors=0"],
        "capture": [
            "BLOCK_DURATION ns=65390",
            "CAPTURE nbit=0 samples=16385 blocks=16 packed_bytes=4096 writer_round=0",
            "CAPTURE nbit=1 samples=16129 blocks=15 packed_bytes=4032 writer_round=15",
        ],
    }
    for case, fragments in expected.items():
        for fragment in fragments:
            if fragment not in results[case]:
                raise AssertionError(f"{case}: expected observation absent: {fragment}")
    print("All documented observations reproduced (including known boundary behavior).")


if __name__ == "__main__":
    main()
