# Testbench

cocotb + Icarus Verilog testbench for `tt_um_rhgndf_rv32i_soc`. `tb.v` puts the SoC
on a shared QSPI bus with a behavioural W25Q128 flash (`flash_model.v`, CS0, loaded
with the firmware image) and an APS6404L PSRAM (`psram_model.v`, CS1). The models
check the bus protocol, and firmware reports pass/fail through a PSRAM `tohost` word.
`test.py` picks the test from the image name.

## Setting up

```sh
pip install -r requirements.txt   # cocotb, pytest
```

Firmware images are prebuilt in `fw/`. Rebuild them with `make -C ../sw`.

## How to run

One image (default `fw/hello.hex`):

```sh
make -B HEX=fw/memtest.hex
```

Every image in `fw/`, `JOBS` at a time (default: all cores), without
waveforms. Each image's log and result go to `sim_build/rtl/progs/`; a failing
image's log tail is printed and the target exits nonzero:

```sh
make test-progs
```

Gate-level simulation (hello only): harden the project, copy the netlist to
`gate_level_netlist.v`, then run:

```sh
make -B GATES=yes
```

To get a VCD instead of FST, edit tb.v to use `$dumpfile("tb.vcd");` and run `make -B FST=`.

## How to view the waveform file

Using GTKWave

```sh
gtkwave tb.fst tb.gtkw
```

Using Surfer

```sh
surfer tb.fst
```
