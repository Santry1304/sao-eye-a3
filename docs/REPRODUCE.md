# Reproducing the build

[Русский README](../README.md) · [English README](../README.en.md)

## Board and printed parts

- KiCad 9 project: [hardware/sao-eye-a3.kicad_pro](../hardware/sao-eye-a3.kicad_pro). Footprint tables and the required footprint files are local to the project. Open the board and use its plot and drill outputs, or use the supplied [Gerber ZIP](../manufacturing/SAO_EYE_A3_Gerber.zip).
- [PCB schematic PDF](schematic_A3.pdf), [illustrated assembly guide](assembly-guide-ru.pdf), [English build guide](BUILD.en.md), and [BOM JSON](../BOM.json).
- OpenSCAD source for the [standard mount](../mechanical/holder.scad) and for the [lens holder r4](../mechanical/cabochon/cabochon-45deg-r4.scad). The standard mount accepts `part="tray"` or `part="retainer"`. The lens holder accepts `part="holder"`.

Run these from the root of the repository. The examples below use POSIX shell quoting for OpenSCAD.

```sh
kicad-cli pcb drc --exit-code-violations hardware/sao-eye-a3.kicad_pcb
openscad -o tray.stl -D 'part="tray"' mechanical/holder.scad
openscad -o retainer.stl -D 'part="retainer"' mechanical/holder.scad
openscad -o cabochon-45deg-r4.stl mechanical/cabochon/cabochon-45deg-r4.scad
```

STL triangle ordering can vary between exports. In the publication check, the r4 source generated the same 5,652 triangles as the supplied STL, with four 4.06 mm mounting posts.

## Firmware and tools

The five files required on the board are in [firmware/](../firmware/). For a clean board, [get_micropython.py](../firmware/get_micropython.py) downloads the official UF2 for Waveshare RP2040‑Zero and verifies the pinned SHA‑256. See the [installation instructions](BUILD.en.md#flash-and-test).

Use Python 3.12 and the Pillow version in [requirements-dev.txt](../requirements-dev.txt) to regenerate the texture pack and run the desktop checks.

```sh
python -m pip install -r requirements-dev.txt
python scripts/build_textures.py
python scripts/test_firmware.py
python scripts/test_optimizations.py
python scripts/test_personality.py
python scripts/test_shows.py
python scripts/test_lifelike.py
python scripts/preview_modes.py
python tools/usb-updater/build.py
```

`build_textures.py` rebuilds `firmware/eye-textures-v1.bin` from `eye.py`. If you change the alien scene in [alien_story.json](../scripts/alien_story.json), run `python scripts/build_alien_story.py` to update the packed timeline in `eye.py`. `preview_modes.py` generates the overview GIF from the firmware renderer.
The USB updater build embeds the current application files and their SHA‑256 values in the standalone HTML.

Hardware references: [Waveshare RP2040‑Zero](https://www.waveshare.com/wiki/RP2040-Zero), [MSP0961 LCD](https://www.lcdwiki.com/0.96inch_IPS_Module), and [TPS2553](https://www.ti.com/product/TPS2553).
