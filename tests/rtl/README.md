Run the cartridge bus regression from the repository root with Python 3 and Icarus Verilog:

```sh
python3 tests/rtl/run.py
```

On Windows, run this command in WSL or provide native Icarus executables. `IVERILOG` and `VVP` select the executables; `IVERILOG_LIB` optionally selects the compiler's library directory. `--rtl PATH` selects another checkout's `logic` directory.

The test connects the full cartridge RTL to a shared host data bus and a FRAM model. It covers:

- All nine combinations of `/CS` and `/RD` assertion and release order, across ten FPGA clock phases and five signal gaps: 450 reads.
- Data-bus release immediately after either read control is deasserted.
- A configuration write, RAM bank switch, and image RAM read after every status read, matching the transition used by FlashGBX live capture.
- The A000 register mirror, zero readback from other register offsets, and address-range qualification.

The test uses behavioral models of the AG32 primitives. Build files are temporary; the ROM program and physical camera are not required.
