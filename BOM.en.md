# Parts for one SAO Eye A3

The [machine-readable BOM](BOM.json) and the [Russian BOM](BOM_RU.md) describe the same board. Reference designators are printed on the PCB.

| Item | Quantity | Specification |
| --- | ---: | --- |
| A3 carrier PCB | 1 | 40 × 38 mm, two-layer 1.6 mm FR4 |
| U1 | 1 | Waveshare RP2040-Zero, its onboard 3.3 V regulator removed for this design |
| U2 | 1 | TI TPS2553DBVR, active-high enable, six-pin DBV SOT-23 |
| LCD | 1 | MSP0961-style ST7735S, 0.96 in, 160 × 80, 3.3 V SPI, logic-level BLK, 30 × 24.04 mm PCB |
| J1 | 1 | RUICHI BH-06 / IDC-06MS, shrouded 2 × 3, 2.54 mm |
| SW1, SW2 | 2 | Normally open 6 × 6 mm through-hole tactile switch, 4.3 mm high |
| R1 | 1 | 210 kΩ, 1%, 0805 |
| R2, R3 | 2 | 33 Ω, 1%, 0805 |
| R4, R5 | 2 | 10 kΩ, 1%, 0805 |
| C1 | 1 | 1 µF, X7R, 10 V or higher, 0805 |
| C2 | 1 | 10 µF, X5R/X7R, 10 V or higher, 0805 |
| C3 | 1 | 100 nF, X7R, 10 V or higher, 0805 |
| Headers | 2 | 1 × 9 pins, 2.54 mm pitch, for the two side rows of U1 |
| LCD wiring | 8 | Flexible insulated AWG 28–30 wires, cut to fit |
| Printed parts | 2 | PETG LCD tray and retainer |
| Mounting hardware | 4 sets | 6 mm M2 through-hole spacer, M2×18 screw with head Ø4 mm or smaller, M2 nut |
| Optional optics | 1 set | 29.9 × 19.9 × 6.5 mm oval cabochon and printed holder r4. Select screw length for the actual stack. |

Check the LCD and connector against the [wiring and assembly guide](docs/BUILD.en.md) before ordering an equivalent module. The mounting hardware lengths above are for the standard LCD mount.
