# SAO Eye A3

[Русский](README.ru.md) · [Project on Hackaday.io](https://hackaday.io/project/207589-sao-eye-a3-animated-badge-eye) · [Build story on Substack (in Russian)](https://santry.substack.com/p/gpt)

**SAO Eye A3 is an animated eye for a conference badge.** It plugs into a six-pin Simple Add-On (SAO) header and gets 3.3 V power from the badge. The eye blinks, looks around, and occasionally acts out a short scene. Two buttons control its character, mood, palette, and brightness.

![A powered SAO Eye A3 mounted on a conference badge](docs/photos/sao-eye-a3-on-badge.jpg)

## Demo

![All six SAO Eye A3 characters, presets and reactions in one GIF](validation/sao-eye-a3-modes.gif)

The preview shows all six characters, four moods, three palettes per character, occasional scenes, and both two-button reactions. It ends with the four backlight levels. The firmware renders the frames; backlight intensity is approximated.

## Six characters

- **Human** glances and blinks, adjusting its expression to the selected mood.
- **Cat** watches through a vertical slit pupil and snaps its gaze sideways.
- **Robot** changes its hexagonal aperture as it refocuses.
- **Alien** has three independently moving irises. One keeps wandering off, and the other two exchange glances and nudge it back. The scene stores 34 key poses in 714 bytes. The firmware calculates the motion between poses as it draws each frame.
- **Coder** reads line by line. Visible blood vessels move with the eye.
- **HAL 9000** keeps its lens fixed and pulses the light at its center.

The first five characters use four moods — normal, curious, sleepy, and angry — and blue, amber, or green palettes. HAL has three shades of red. Demo mode cycles through the presets. Holding both buttons starts a short hidden animation.

## Inside the badge add-on

A custom **40 × 38 mm** carrier holds a Waveshare RP2040‑Zero, a **0.96-inch, 160 × 80** SPI color display, and two buttons. It connects through the badge’s six-pin SAO header. Two 3D-printed parts hold the screen. An optional four-arm frame holds an oval glass cabochon over it.

The **72 MHz MicroPython** firmware uses precomputed textures and sends changed scanlines to the display. Each board gets slightly different movement and timing from its device ID. Character, mood, palette, and brightness are saved between sessions.

| Back of the PCB | Cabochon in its printed frame |
| --- | --- |
| ![The RP2040-Zero on the back of the PCB](docs/photos/sao-eye-a3-pcb-back.jpg) | ![The cabochon in its printed frame with two buttons below the display](docs/photos/sao-eye-a3-cabochon.jpg) |

## Build one

1. **Order the board and parts.** Open the [editable KiCad project](hardware/sao-eye-a3.kicad_pro) or send the [Gerber ZIP](manufacturing/SAO_EYE_A3_Gerber.zip) and [fabrication instructions](manufacturing/ORDER_TO_FACTORY_EN.txt) to your board house. The [English BOM](BOM.en.md) lists the parts for one board.
2. **Assemble.** Follow the [English build guide](docs/BUILD.en.md), [schematic](docs/schematic_A3.pdf), and [exploded view](docs/assembly-exploded.png). The [illustrated assembly PDF](docs/assembly-guide-ru.pdf) is in Russian.
3. **Print the mount.** Print the [LCD tray](mechanical/tray.stl) and [retainer](mechanical/retainer.stl), and optionally the [holder for a 29.9 × 19.9 mm cabochon](mechanical/cabochon/README.md). Both mounts have editable OpenSCAD sources.
4. **Flash the board.** Use the [pinned UF2 download script](firmware/get_micropython.py) and the [five application files](firmware/). The [USB updater](tools/usb-updater/README.md) is available for a board already running A3 ECO.

## Controls

- **SW1.** One click changes color, two change mood, and three change character. A hold cycles the backlight through 25%, 50%, 75%, and 100%.
- **SW2.** Click to change character or hold to start or stop the demo.
- **SW1 + SW2.** Click together for a reaction or hold for an easter egg. In HAL mode these gestures trigger a single pulse and a double pulse.

## Reproducibility

[Reproduce the build](docs/REPRODUCE.md) covers PCB checks, STL export, textures, the animated overview, and the USB updater. The firmware passed [72 desktop checks](validation/firmware-72mhz-hal9000-check.json), and the PCB passed KiCad DRC with zero violations. The reference LCD profile and row-wise transfer were tested on the assembled A3. Check that profile if you use a different display.

Author: Santry. The original software, artwork, and documentation carry the [existing MIT terms](LICENSE). The bundled standard KiCad footprints retain their [upstream terms](LICENSES/KiCad-footprints.txt).
