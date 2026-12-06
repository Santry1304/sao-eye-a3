# Build and bring up SAO Eye A3

The [illustrated assembly PDF](assembly-guide-ru.pdf) gives the component orientations and soldering sequence. Keep it open alongside the [schematic](schematic_A3.pdf) and the [parts list](../BOM.en.md).

## Fabrication and mechanical parts

The A3 board is 40 × 38 mm, two layers, 1.6 mm FR4. Use the [Gerber ZIP](../manufacturing/SAO_EYE_A3_Gerber.zip) and the [fabricator notes](../manufacturing/ORDER_TO_FACTORY_EN.txt). Choose the six-pin TPS2553DBVR and a 3.3 V LCD module with a logic-level BLK input. The reference LCD has a 30 × 24.04 mm PCB and separate mounting holes.

Print [tray.stl](../mechanical/tray.stl) and [retainer.stl](../mechanical/retainer.stl) flat, in PETG at 0.15–0.20 mm layer height, with at least three perimeters. Mount the tray on four 6 mm spacers. The LCD sits on the tray locating pins, and the retainer bears on the tray posts to locate the LCD PCB. Check clearance around the glass and wires before tightening the four M2 screws. The [cabochon holder](../mechanical/cabochon/README.md) is optional.

## Assembly and wiring

1. With the board unpowered, fit U2, the resistors, the capacitors, and the switches on the front. Fit the SAO header on the back with its key up. Check pin 1 against the schematic and the actual mating connector.
2. For this A3 power circuit, the stock 3.3 V regulator is removed from the RP2040‑Zero. Leave the removed regulator pads separate. Mount the module using the two side header rows. Supply the board through J1.1 (regulated 3.3 V) and J1.2 (ground). USB is used for data on this build. The [illustrated steps](assembly-guide-ru.pdf) show the modification.
3. Solder the LCD wires by signal label. On the reference screen, SCL and SDA are the SPI clock and data inputs. Check the names on your own module before soldering, since their order can vary between revisions.

| J2 pin | Carrier marking | LCD label | RP2040 |
| --- | --- | --- | --- |
| 1 | G | GND | Ground |
| 2 | V | VCC | Protected 3.3 V |
| 3 | CK | SCL / CLK | GP2 |
| 4 | DI | SDA / DIN | GP3 |
| 5 | RS | RES / RST | GP6 |
| 6 | DC | DC | GP5 |
| 7 | CS | CS | GP4 |
| 8 | BL | BLK / BL | GP7, logic-level backlight control |

Check continuity and neighboring pins before power-up. Follow the [acceptance checklist](ACCEPTANCE_RU.md) for first power, with a regulated 3.3 V supply and current limiting. The [acceptance record](ACCEPTANCE_RECORD.txt) has fields for supply voltage, current, and observed operation.

## Flash and test

For a fresh Zero, run `python firmware/get_micropython.py` from the repository root. The script downloads the pinned official UF2 and verifies its SHA‑256. With external power applied, hold BOOT, briefly press RESET, release BOOT, and copy the verified UF2 to the `RPI-RP2` drive.

In Thonny or via the MicroPython REPL, copy `main.py`, `eye.py`, `st7735.py`, `display_config.py`, and `eye-textures-v1.bin` from [firmware/](../firmware/) to the root of the board filesystem. Reset the board. For an on-screen color test, hold SW1 while resetting.

The reference panel uses X = 0, Y = 24, MADCTL = 0x68, and INVERT = False. If the panel variant changes, verify orientation, offsets, and inversion with the test pattern before changing [display_config.py](../firmware/display_config.py). Keep the [row-wise LCD driver](../firmware/st7735.py) for the panel used in this build.
