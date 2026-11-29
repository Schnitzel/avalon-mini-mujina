#!/usr/bin/env python3
"""Apply the avalon-mini-mujina changes to the stock Mini 3 kernel device tree (dts).

- serial@91403000 (UART3, the ASIC link) and gpio31 (chain RI) enabled
- alias serial3 so the chain is /dev/ttyS3
- UART3 on its own 96 MHz fixed clock (rcS sets the hardware divider to /1),
  so the 8250 driver can reach 4.8 Mbaud

    dt_mujina.py <stock.dts> <out.dts>
"""
import sys


def enable(s: str, node: str) -> str:
    i = s.index(node + " {")
    j = s.index('status = "disabled";', i)
    if j > s.index("};", i):
        raise SystemExit(f"{node}: no disabled status")
    return s[:j] + 'status = "okay";' + s[j + len('status = "disabled";'):]


def main() -> int:
    s = open(sys.argv[1]).read()
    s = enable(s, "serial@91403000")
    s = enable(s, "gpio31@9140b000")
    a = s.index("aliases {")
    e = s.index("};", a)
    s = s[:e] + '\tserial3 = "/soc/serial@91403000";\n\t' + s[e:]
    anchor = "\t\tapb-clock {"
    if s.count(anchor) != 1:
        raise SystemExit("apb-clock node not found once")
    s = s.replace(anchor, "\t\tuart3_clk96: uart3-clk96 {\n\t\t\tcompatible = \"fixed-clock\";\n"
                  "\t\t\tclock-frequency = <96000000>;\n\t\t\tclock-output-names = \"uart3_clk96\";\n"
                  "\t\t\t#clock-cells = <0x00>;\n\t\t};\n\n" + anchor)
    i = s.index("serial@91403000 {")
    k = s.index("};", i)
    node = s[i:k]
    new = node.replace("clock-frequency = <0x2faf080>;", "clock-frequency = <96000000>;")
    new = new.replace("clocks = <0x03>;", "clocks = <&uart3_clk96>;")
    if new.count("96000000") != 1 or "uart3_clk96" not in new:
        raise SystemExit("UART3 clock properties not as expected")
    s = s[:i] + new + s[k:]
    open(sys.argv[2], "w").write(s)
    return 0


if __name__ == "__main__":
    sys.exit(main())
