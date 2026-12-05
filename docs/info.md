## How it works

The chip is a complete 32-bit RISC-V SoC built around [SERV](https://github.com/olofk/serv), the bit-serial RV32I CPU, vendored here at release 1.4.0 (no CSR, no compressed extension). Code executes directly out of an external QSPI flash chip over command 0xEB (quad fast read) and data is stored in an external QSPI PSRAM chip, written with command 0x38 (quad write enable mode). Both chips share one SPI bus; the PSRAM also holds the register file — registers x1..x31 are stored at PSRAM address 0x7FFF00..0x7FFF7C, and a dedicated engine streams them to/from SERV's serial register interface on top of normal memory traffic.

Memory map (addresses with bit 31 clear go to the QSPI bus; bit 31 set selects on-chip peripherals):

| Address | Function |
|---------|----------|
| `0x0000_0000`+ | QSPI flash, CS0. Read-only to software; holds the program image, linked at 0x0 |
| `0x0100_0000`+ | QSPI PSRAM, CS1. Data RAM for loads/stores (the linker uses the first 128 KB). The register file occupies PSRAM `0x7FFF00..0x7FFF7F` (CPU `0x017F_FF00`; on a 128 KB part it mirrors to `0x0101_FF00`) |
| `0x8000_0000` | `GPIO` data register: write `uo_out[7:0]`; read `[7:0]=ui_in`, `[8]=uio[7]` pin |
| `0x8000_0004` | `GPIO_IO`: write bit0 = `uio[7]` output value, bit1 = `uio[7]` output enable; read = same as `GPIO` |
| `0x8000_0008` | `TIMER`: free-running 16-bit counter, read-only (`0x8000_000C` reads it too) |
| `0x8000_002C` | `FLASH_STATUS`: bit0 `TIMEOUT` (sticky, write-1-to-clear, cleared when a new op starts), bit1 `WEN` (write enable, resets to 0) |
| `0x9000_0000+a` | `FLASH_PROG` window: a `sb`/`sh`/`sw` store quad-programs 1/2/4 bytes at flash address `a` |
| `0xA000_0000+a` | `FLASH_ERASE` window: any store erases the 4 KiB sector containing `a` |

Flash program/erase is performed in hardware by the same serial engine that serves the bus: the store stalls until the controller has issued WREN + 0x20 (sector erase) or 0x32 (quad page program) on CS0 and polled the flash status register (0x05) until BUSY clears, with a bounded retry limit that sets `TIMEOUT` instead of hanging. A `PROG`/`ERASE` store while `WEN=0` is acknowledged and ignored. Software should treat `WEN` as a per-operation arming bit and check `TIMEOUT` afterwards.

Pin use: `uio[7:0]` is the shared SPI bus — uio0 CS0 (flash), uio1..2 SD0..SD1, uio3 SCK, uio4..5 SD2..SD3 (quad I/O), uio6 CS1 (PSRAM), uio7 bidirectional GPIO (input after reset). On the [QSPI Pmod](https://github.com/mole99/qspi-pmod) uio7 is CS2, the chip select of the second PSRAM ("RAM B"): driving it low selects that chip, which then answers on the shared bus and collides with the flash/RAM A. Leave uio7 as an input (the Pmod pulls it high) unless the CS2 trace on the Pmod is cut. `uo[0]` doubles as a software UART TX (the provided `sw/common/print.c` bit-bangs 8N1 at a fixed 3810 clocks per bit: about 13,123 baud at 50 MHz, exactly 9600 baud with a 36.576 MHz clock — 115200 is not reachable; the CPU executes from QSPI). All programs are linked at address `0x0` and boot from flash via `crt0.S`.

**Requirement:** the flash chip must have its QE (quad enable) bit set: every instruction fetch uses 0xEB (quad I/O read) and flash programming uses 0x32. The SoC cannot set QE itself, so set it once when loading the image: WREN `0x06`, then write status register 2 with `0x31 0x02` (QE is non-volatile). The W25Q128JV**SIM** fitted on the QSPI Pmod ships with QE=0 (only the -IQ/-JQ variants have QE fixed at 1).

## How to test

Firmware lives in `sw/`: `make` builds each program into `test/fw/<name>.hex` (RISC-V, linked at 0x0; set `CROSS=` to pick the toolchain prefix, default `riscv-none-elf-`). In simulation, `cd test && make HEX=fw/hello.hex` runs the cocotb testbench with behavioral flash/PSRAM models; `make test-progs` runs the whole suite (41 riscv-tests + hello, memtest, rftest, flashtest, flashtimeout, periphtest). See [architecture.md](architecture.md) for the detailed design.

On hardware, connect the QSPI Pmod to `uio[7:0]` (CS0 flash, CS1 PSRAM A; leave uio7 = CS2 as an input, see above), or emulate both chips with an RP2350. Load any `fw/*.elf.bin` image into the flash at offset 0 (the `.hex` files are the same images in `$readmemh` format) and set QE. For a standard UART rate, clock the design at 36.576 MHz (9600 baud) or set the terminal to the rate above. `hello` prints over the software UART on `uo[0]`; `flashtest` exercises the FLASH_PROG/ERASE windows and FLASH_STATUS on sector `0x10000` — watch the UART output (or scope `uo[0]`) for the PASS/FAIL banner.

## External hardware

- [QSPI Pmod](https://github.com/mole99/qspi-pmod) (W25Q128JVSIM flash on CS0, APS6404L PSRAM on CS1; its second APS6404L sits on uio7/CS2 and is not used), or an RP2350 emulating both chips on the same bus
- UART receiver on `uo[0]` (software bit-bang, 8N1 at a fixed 3810 clocks per bit: about 13,123 baud at 50 MHz, exactly 9600 baud with a 36.576 MHz clock)
