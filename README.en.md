# SAO Eye A3

[Русский](README.md)

**An animated electronic eye for a conference badge.** A 40 × 38 mm carrier board holds a Waveshare RP2040‑Zero, a 0.96-inch 160 × 80 color display, and two buttons. It reacts to taps, changes expression, and plays short scenes. HAL 9000 mode keeps the lens still and pulses the light at its center.

![HAL 9000 firmware preview](validation/hal9000-preview.gif)

The six characters include human, cat, robot, alien, coder, and HAL 9000. The alien has three independent irises. The firmware runs at 72 MHz, sends changed scanlines to the display, and offers four backlight levels. The LCD mount and the optional holder for a 29.9 × 19.9 mm oval cabochon are 3D printable.

## Build one

1. **Order the board.** Open the [editable KiCad project](hardware/sao-eye-a3.kicad_pro), or send the [Gerber ZIP](manufacturing/SAO_EYE_A3_Gerber.zip) and [fabrication instructions](manufacturing/ORDER_TO_FACTORY_EN.txt) to your board house.
2. **Get the parts and assemble.** Follow the [English build guide](docs/BUILD.en.md), [schematic](docs/schematic_A3.pdf), and [parts list](BOM.en.md). The [illustrated assembly guide](docs/assembly-guide-ru.pdf) is in Russian. The [exploded view](docs/assembly-exploded.png) shows how the hardware and printed parts fit together.
3. **Print the mount.** Print the [LCD tray](mechanical/tray.stl) and [retainer](mechanical/retainer.stl). The [optional lens holder](mechanical/cabochon/README.md) includes the fitting notes, STL, and editable OpenSCAD file.
4. **Install MicroPython and the application.** Use the [pinned UF2 download script](firmware/get_micropython.py) and the [five application files](firmware/). The [USB updater](tools/usb-updater/README.md) is available for a board already running A3 ECO.

## Controls

- **SW1.** One click changes color, two change mood, and three change character. A hold cycles the backlight through 25%, 50%, 75%, and 100%.
- **SW2.** Click to change character or hold to start or stop the demo.
- **SW1 + SW2.** Click together for a reaction or hold for an easter egg. In HAL mode these gestures trigger a single pulse and a double pulse.

## Status and source files

The reference A3 was assembled and the calibrated LCD profile was tested on it. The current HAL artwork and transition changes passed [72 desktop checks](validation/firmware-72mhz-hal9000-check.json). The PCB passed KiCad DRC with zero violations in the publication check. Current draw, runtime, and the optical fit of the latest lens holder still depend on the physical build.

See [Reproducing the build](docs/REPRODUCE.md) for the exact inputs, commands, and generated outputs. Author: Santry. The original software, artwork, and documentation carry the [existing MIT terms](LICENSE). The bundled standard KiCad footprints retain their [upstream terms](LICENSES/KiCad-footprints.txt).
