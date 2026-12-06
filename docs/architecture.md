# RV32I SoC for Tiny Tapeout (ttsky26d) — architecture

Top module `tt_um_rhgndf_rv32i_soc`, one **1x1 tile** (sky130, 50 MHz). The tile is
almost full (~95% utilisation after placement), so area dominates every design
choice; speed is secondary. Verilog-2005, `default_nettype none`, verilator `-Wall`
clean outside the vendored SERV sources, no latches.

```
           ibus/dbus            QSPI bus (uio)
 SERV ───────────────┐      ┌──────────────────────── CS0  flash  (code, read-only data)
 (bit-serial RV32I)  ├─ qspi_rf ─ SCK, SD0..SD3 (shared)
  serial RF port ────┘      └──────────────────────── CS1  PSRAM  (data + register file)
       │
       └── dbus adr[31]=1 ── GPIO / GPIO_IO / TIMER / FLASH_STATUS (top + gpio.v)
```

## Blocks

| File | Contents |
|---|---|
| `src/serv/` | [SERV](https://github.com/olofk/serv) 1.4.0, vendored unmodified by `scripts/vendor_serv.sh`. Instantiated with `W=1`, `WITH_CSR=0`, `COMPRESSED=0`, `MDU=0`, `ALIGN=0`, `PRE_REGISTER=1`, `RESET_STRATEGY="MINI"`, reset PC `0x0`. No CSRs, traps or interrupts. |
| `src/qspi_rf.v` | The only memory engine: serves instruction fetches, data loads/stores, the register file held in PSRAM, and the flash erase/program controller. |
| `src/gpio.v` | Output registers for `uo_out[7:0]` and the `uio[7]` bidirectional pin. |
| `src/tt_um_rhgndf_rv32i_soc.v` | Address decode, single-cycle acks for peripherals, 16-bit free-running timer, read mux, pad mapping. |

## Memory map

| Address | Function |
|---|---|
| `0x0000_0000`+ | QSPI flash (CS0), `adr[23:0]`. Fetch and loads; stores are acknowledged and dropped. Programs are linked and boot here. |
| `0x0100_0000`+ | QSPI PSRAM (CS1), `adr[23:0]`. Loads and byte/half/word stores. The linker uses the first 128 KB (`0x0100_0000..0x0101_FEFF`). |
| `0x8000_0000` | `GPIO`: write `[7:0]` -> `uo_out`; read `[7:0]` = `ui_in`, `[8]` = `uio[7]` pin |
| `0x8000_0004` | `GPIO_IO`: write bit0 = `uio[7]` out value, bit1 = `uio[7]` output enable (reset: input); read = as `GPIO` |
| `0x8000_0008` | `TIMER`: 16-bit free-running counter at `clk`, read-only, not reset (`0x8000_000C` aliases it) |
| `0x8000_002C` | `FLASH_STATUS`: bit0 `TIMEOUT` (write 1 to clear; also cleared when an op starts), bit1 `WEN` (rw, reset 0) |
| `0x9000_0000 + a` | `FLASH_PROG` window: `sb`/`sh`/`sw` quad-programs 1/2/4 bytes at flash address `a[23:0]` |
| `0xA000_0000 + a` | `FLASH_ERASE` window: any store erases the 4 KiB sector containing `a[23:0]` |

`adr[31]=0` selects the QSPI bus, `adr[24]` picks CS1 (PSRAM) over CS0 (flash);
`adr[30:25]` are ignored, so both devices mirror through the low 2 GB. With
`adr[31]=1`, `adr[29:28]=00` is the peripheral block (only `adr[5]` and
`adr[3:2]` are decoded, so registers alias), `adr[28]` the PROG window and `adr[29]` the ERASE window
(ERASE wins if both are set). Loads from the windows return undefined data.

Reset PC is `0x0` (flash). `sw/common/crt0.S` sets the stack to `0x0101_FE00`,
copies `.data` from flash to PSRAM, clears `.bss` and calls `main`.

## QSPI engine (`qspi_rf.v`)

* SCK = clk/2, SPI mode 0. All pad outputs (`cs*_n`, `sd_out`, `sd_oe`) are
  combinational on the engine state and only change on the clk edge that lowers
  SCK.
* `sd_in` is sampled **late**, on the clk edge that lowers SCK, which is the
  same edge on which the memory launches its next nibble. The path from the
  SCK pad to the memory and back through the input pad and the Tiny Tapeout
  IO mux therefore gets a whole SCK period (40 ns at 50 MHz) rather than half
  of one. Hold is covered by the same round trip plus the memory's output
  hold time.
* One 5-bit step counter counts SCK periods. Steps 0-7 command (serial, SD0),
  8-13 24-bit address (quad, MSN first), then:
  * **Read `0xEB`** (flash and PSRAM): 14-15 mode byte driven `0x00` (never
    enters continuous-read mode), 16-19 bus released (4 dummy), 20-27 eight data
    nibbles, wire order b0hi, b0lo, ... b3lo, captured as SCK falls at the end
    of each step. The transaction ends one clk later, on the low half of step
    28. That is 6 wait cycles, the W25Q128JV default and the APS6404L
    requirement.
  * **Write `0x38`** (PSRAM): 2/4/8 data nibbles for 1/2/4 bytes starting at the
    first selected byte lane, so sub-word stores need no read-modify-write.
* CS# is high for at least 2 clk (40 ns at 50 MHz) between transactions, and 3 clk
  (60 ns) after a flash program/erase command (W25Q128JV tSHSL2 = 50 ns).
* Two 32-bit data registers, both loaded straight from the pads:
  **B1** = rs1 stream and rd capture, **B2** = rs2 stream, ibus/dbus read data and
  the flash poll counter.

### Register file in PSRAM

`x[i]` lives at PSRAM byte address `0x7FFF00 + 4*i` (CPU `0x017F_FF00`, inside the
8 MB APS6404L; on a 128 KB part, such as the simulation model, it mirrors to
`0x0101_FF00`, just above the linker's RAM). Words are stored least-significant
nibble first, so the first nibble read lands in `B1[3:0]`.

* On `o_rf_rreq`, the engine reads `x[rs1]` into B1 and `x[rs2]` into B2 (two
  0xEB transactions; reads of `x0` still run but the data is masked to zero), then
  pulses `i_rf_ready` and streams B1/B2 out LSB first for 32 cycles.
* `i_rf_ready` for writes is `o_rf_wreq` passed straight through. Every `wen0` bit
  rotates B1 right, inserting `wdata0` at bit 31, so after the 32 write cycles B1
  holds `rd`. A `dirty` flag forces a 4-byte 0x38 write of B1 to `x[wreg0]`
  before the next memory, RF or flash-op transaction. SERV never writes `x0`.

### Flash erase/program controller

A store to the PROG/ERASE window while `WEN=1` stalls the bus while the engine
runs, on CS0:

1. `0x06` WREN; CS# high.
2. `0x20` + 24-bit serial address (erase), or `0x32` + 24-bit serial address +
   1/2/4 quad data bytes (program); CS# high for at least 3 clk.
3. `0x05` read status (8 SCK command, 8 SCK released, BUSY taken from SD1 as
   SCK falls after the last bit), repeated until BUSY is clear. After `2^POLL_BITS` busy polls
   (`POLL_BITS=20` in silicon: about 34 clk per poll, ~0.7 s at 50 MHz, above the
   W25Q128JV 400 ms maximum sector-erase time), the op ends anyway and sets
   `TIMEOUT`. The counter is a 20-bit XNOR LFSR in `B2[31:12]`.

The store is then acknowledged. With `WEN=0` the store is acknowledged and
ignored. `WEN` is not cleared by an op.

The flash must have its non-volatile QE bit set (status register 2, bit 1)
for `0xEB` and `0x32`. Nothing on chip can set it, so it is set once when the
image is loaded. The W25Q128JVSIM on the QSPI Pmod ships with QE=0.

## Pinout

| Pin | Function |
|---|---|
| `ui_in[7:0]` | GPIO inputs (unsynchronised) |
| `uo_out[7:0]` | GPIO outputs; `uo_out[0]` is the software (bit-banged) UART TX |
| `uio[0]` | CS0# flash (out) |
| `uio[1]`, `uio[2]`, `uio[4]`, `uio[5]` | SD0, SD1, SD2, SD3 (bidir) |
| `uio[3]` | SCK (out) |
| `uio[6]` | CS1# PSRAM (out) |
| `uio[7]` | bidirectional GPIO (input after reset) |

This matches the [QSPI Pmod](https://github.com/mole99/qspi-pmod): W25Q128JVSIM flash
on CS0 and APS6404L PSRAM "RAM A" on CS1, all at 3.3 V. Its second APS6404L ("RAM B") has its
CS# on uio7/CS2. The SoC never addresses it, but driving uio7 low as a GPIO selects
it, and it would then answer the next read on the shared SD lines (bus contention).
Keep uio7 an input (the Pmod pulls CS2 high) unless the Pmod's CS2 trace is cut.

`uo_out[0]` is a software UART: `sw/common/print.c` takes a fixed 3860 clocks per
bit (12,953 baud at 50 MHz; 9600 baud at 37.056 MHz). Each extra `UART_DELAY`
iteration adds about 1700 clocks, too coarse to reach a standard rate at 50 MHz.

## Hardening

`src/config.json` keeps the template defaults except: `PL_TARGET_DENSITY_PCT` 85, no cell padding, `_1`
drive-strength cells allowed in synthesis (`src/no_synth_area.cells`),
`SYNTH_STRATEGY "AREA 1"`, and zero resizer hold-slack margins. Area estimate:
`LIB=<sky130_fd_sc_hd liberty> scripts/area.sh`. Local hardening: `scripts/harden.sh`.

Detailed routing is the limit, not cell area: placement sits at 86-90 %
utilisation and the router starts from 4000-5000 violations. The flow is
deterministic, but any netlist change re-rolls routing. Smaller netlists have
needed anywhere from 17 to 41+ iterations (1 to 3+ hours in CI), and some never
finished inside the 6-hour job limit. Run the `gds` workflow on every RTL
change before merging it.

## Tests

`test/` is a cocotb + Icarus testbench with behavioural W25Q128 (`flash_model.v`)
and APS6404L (`psram_model.v`) models on one shared bus. The models check the
protocol (phase lengths, who drives the bus, CS# deselect time after
program/erase), and `tb.v` flags CS0/CS1 low together or both devices driving.
Firmware (`sw/`, built into `test/fw/` with `make -C sw`) reports pass/fail
through a PSRAM `tohost` word.

* `make HEX=fw/<name>.hex` runs one image. `make test-progs` runs all of them
  in parallel: hello, memtest, rftest, flashtest, flashtimeout, periphtest and
  the 41 rv32ui riscv-tests. In the testbench `POLL_BITS=4`, so the timeout path is reachable.
* `GATES=yes` runs hello against the gate-level netlist (CI `gl_test`).
