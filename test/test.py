import os
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer, ClockCycles, with_timeout

CLK_NS = 20            # 50 MHz
GATES = os.getenv("GATES") == "yes"

# which firmware image this sim run loaded (via +HEX=... plusarg)
HEX = cocotb.plusargs.get("HEX", "")


async def uart_rx(dut, edges, timeout_ns=60_000_000):
    """Record uo_out[0] edges; decode frames afterwards. Bit width is the
    minimum observed pulse width (a 'start bit' may merge with leading zero
    data bits, so it cannot be measured from a single pulse)."""
    tx = dut.uo_out
    t = 0
    prev = 0
    armed = False  # ignore edges until the line has gone idle-high once
    while t < timeout_ns:
        await Timer(200, unit="ns")
        t += 200
        try:
            v = int(tx.value[0])
        except ValueError:
            v = prev
        if not armed:
            if v == 1:
                armed = True
            prev = v
            continue
        if v != prev:
            edges.append((t, v))
            prev = v


def uart_decode(edges):
    """Decode 8N1 frames from a (time, level) edge list."""
    if not edges:
        return b""
    bit = min((b - a for (a, _), (b, _) in zip(edges, edges[1:]) if b - a >= 400),
              default=None)
    if bit is None:
        return b""
    n = len(edges)

    def level_at(time):
        lvl = 1
        for (te, le) in edges:
            if te <= time:
                lvl = le
            else:
                break
        return lvl

    out = bytearray()
    i = 0
    while i < n:
        # a falling edge after idle = start bit
        t0, v = edges[i]
        if v != 0:
            i += 1
            continue
        byte = 0
        for b in range(8):
            if level_at(t0 + int(bit * (b + 1.5))):
                byte |= 1 << b
        if level_at(t0 + int(bit * 9.5)) == 1:  # stop bit
            out.append(byte)
        # skip edges inside this frame (~10 bit cells)
        t_end = t0 + int(bit * 10)
        while i < n and edges[i][0] < t_end:
            i += 1
    return bytes(out)


async def reset(dut):
    dut.ena.value = 1
    dut.ui_in.value = 0x00   # GPIO in
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 20)
    dut.rst_n.value = 1


async def wait_tohost(dut, timeout_ns=200_000_000):
    try:
        await with_timeout(RisingEdge(dut.tohost_flag), timeout_ns, "ns")
    except Exception:
        return None
    return int(dut.tohost_val.value)


# Per-image expectations, keyed by the HEX basename (all rv32ui-p-* share one
# entry). An image with no entry fails, so `make test-progs` can never report
# PASS for an image nothing checked.
#   uart        string that must appear in the UART output
#   op_count    program/erase ops that must reach the flash, each exactly once
#   stuck_busy  flash never clears BUSY (exercises the TIMEOUT path)
#   gates       also run under GATES=yes (gate-level CI runs hello only)
#   timeout_ns  limit for the tohost write
IMAGES = {
    "hello":        dict(uart=b"Hello RV32I\n", gates=True),
    "memtest":      dict(uart=b"memtest done\n"),
    "rftest":       dict(uart=b"rftest done\n"),
    # main.c: 1 erase + 2 sw + 1 sh + 2 sb WEN=1 window stores
    "flashtest":    dict(uart=b"flashtest done\n", op_count=6),
    "flashtimeout": dict(uart=b"flashtimeout done\n", op_count=1,
                         stuck_busy=True),
    "periphtest":   dict(uart=b"periphtest done\n"),
    "rv32ui":       dict(timeout_ns=400_000_000),
}
NAME = os.path.basename(HEX).removesuffix(".hex")
CFG = IMAGES.get("rv32ui" if NAME.startswith("rv32ui-") else NAME)


@cocotb.test(skip=CFG is not None and GATES and not CFG.get("gates"))
async def test_image(dut):
    assert CFG is not None, f"no IMAGES entry for HEX={HEX!r} in test/test.py"
    cocotb.start_soon(Clock(dut.clk, CLK_NS, unit="ns").start())
    edges = []
    rx = cocotb.start_soon(uart_rx(dut, edges))
    await reset(dut)
    dut.flash.stuck_busy.value = int(CFG.get("stuck_busy", False))
    val = await wait_tohost(dut, CFG.get("timeout_ns", 200_000_000))
    rx.cancel()
    if os.getenv("UART_DEBUG"):
        print("EDGES", edges)
    chars = uart_decode(edges)
    assert val is not None, f"{NAME}: no tohost write (uart={chars!r})"
    assert int(dut.psram_error.value) == 0, f"{NAME}: PSRAM protocol error"
    assert int(dut.flash_error.value) == 0, f"{NAME}: flash protocol error"
    assert int(dut.bus_error.value) == 0, f"{NAME}: shared QSPI bus error"
    assert val == 1, f"{NAME}: tohost={val:#x} (uart={chars!r})"
    if "uart" in CFG:
        assert CFG["uart"] in chars, \
            f"{NAME}: expected {CFG['uart']!r} in uart output {chars!r}"
    if "op_count" in CFG:
        n = int(dut.flash.op_count.value)
        assert n == CFG["op_count"], \
            f"{NAME}: op_count={n}, expected {CFG['op_count']}"
