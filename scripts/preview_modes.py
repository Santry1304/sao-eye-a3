#!/usr/bin/env python3
"""Render every SAO Eye A3 character, mood and palette with production artwork."""
import argparse
import os
from pathlib import Path
import random
from struct import unpack

from PIL import Image, ImageDraw, ImageEnhance, ImageFont

from test_firmware import Eye, HAL9000, PUPIL_NAMES, main, rgb
from eye import HAL_PALETTE_NAMES, H, MOOD_NAMES, Motion, PALETTE_NAMES, W


ROOT = Path(__file__).resolve().parents[1]
SCREEN = (W, H)
CANVAS = (584, 314)
BACKGROUND = (13, 16, 20)
CARD = (28, 33, 40)
WHITE = (242, 245, 248)
MUTED = (167, 181, 195)
ACCENTS = ((117, 207, 240), (243, 181, 92), (145, 216, 163))
STEPS_PER_IMAGE = 3
STEP_MS = main.FRAME_MS


def font(name, size):
    try:
        return ImageFont.truetype(name, size)
    except OSError:
        return ImageFont.load_default(size=size)


TITLE_FONT = font('DejaVuSans-Bold.ttf', 20)
LABEL_FONT = font('DejaVuSans-Bold.ttf', 11)
SMALL_FONT = font('DejaVuSans.ttf', 10)


def rgb565_frame(buffer):
    frame = Image.new('RGB', SCREEN)
    frame.putdata([((p >> 11) * 255 // 31, ((p >> 5) & 63) * 255 // 63, (p & 31) * 255 // 31)
                   for p in unpack(f'>{W*H}H', buffer)])
    return frame


def preview_layout(subtitle, item, accent, footer=''):
    canvas = Image.new('RGB', CANVAS, BACKGROUND)
    draw = ImageDraw.Draw(canvas)
    draw.text((17, 15), 'SAO EYE A3', font=TITLE_FONT, fill=WHITE)
    draw.text((17, 43), subtitle, font=LABEL_FONT, fill=accent)
    draw.text((566, 43), item, anchor='ra', font=SMALL_FONT, fill=MUTED)
    for kind, name in enumerate(PUPIL_NAMES):
        y, x = divmod(kind, 3)
        x, y = 17 + 187*x, 65 + 114*y
        draw.rounded_rectangle((x, y, x+175, y+103), radius=7, fill=CARD)
        draw.text((x+8, y+6), name, font=LABEL_FONT, fill=WHITE)
    if footer:
        draw.text((17, 293), footer, font=SMALL_FONT, fill=MUTED)
    return canvas


def start_scene(eyes, style, mood, kind_of_scene):
    states = []
    for kind, eye in enumerate(eyes):
        eye.set_style(style)
        eye.set_mood(mood)
        motion = Motion()
        motion.step(0, mood, kind)
        if kind_of_scene == 'habit':
            if kind == HAL9000:
                motion.story()
            else:
                motion._habit()
        elif kind_of_scene == 'attention':
            motion.attend()
        elif kind_of_scene == 'easter':
            motion.escape()
        elif kind_of_scene == 'story':
            motion.story()
        states.append(motion)
    return states


def render_scene(eyes, motions, template, samples, palette, backlight=100):
    for sample in range(samples):
        canvas = template.copy()
        for kind, (eye, motion) in enumerate(zip(eyes, motions)):
            if sample:
                for _ in range(STEPS_PER_IMAGE):
                    motion.step(STEP_MS, motion.mood, kind)
            eye.render(*motion.pose, expression=motion.expression, alien=motion.alien,
                       iris_offsets=motion.iris_offsets, prop=motion.prop,
                       depth=main.PERSPECTIVE_STRENGTH)
            if motion.caption:
                eye.fb.rect(12, 32, 136, 16, 0, True)
                eye.fb.text(motion.caption, 20, 36, rgb(220, 230, 220))
            lcd = rgb565_frame(eye.buffer)
            if backlight != 100:
                lcd = ImageEnhance.Brightness(lcd).enhance(backlight/100)
            y, x = divmod(kind, 3)
            canvas.paste(lcd, (25+187*x, 85+114*y))
        yield canvas.quantize(palette=palette, dither=Image.Dither.NONE)


def build(output):
    os.chdir(ROOT/'firmware')
    random.seed(21)
    eyes = [Eye() for _ in PUPIL_NAMES]
    for kind, eye in enumerate(eyes):
        eye.set_pupil_kind(kind)

    reference = Image.new('RGB', (CANVAS[0], CANVAS[1] + H * len(PALETTE_NAMES) * len(MOOD_NAMES)))
    reference.paste(preview_layout('ATTENTION · BACKLIGHT', '12 / 12', ACCENTS[0]), (0, 0))
    for style in range(len(PALETTE_NAMES)):
        for mood in range(len(MOOD_NAMES)):
            slot = style*len(MOOD_NAMES) + mood
            for kind, eye in enumerate(eyes):
                eye.set_style(style)
                eye.set_mood(mood)
                frame = rgb565_frame(eye.render(pupil=14 if kind == HAL9000 else 11))
                # Stack the six sample frames in two rows of three.
                row, col = divmod(kind, 3)
                frame = frame.resize((W, H//2), Image.Resampling.NEAREST)
                reference.paste(frame, (col*W, CANVAS[1]+slot*H+row*H//2))
    palette = reference.quantize(colors=128, method=Image.Quantize.MEDIANCUT)

    animation = []
    preset_count = len(PALETTE_NAMES)*len(MOOD_NAMES)
    for style, tone in enumerate(PALETTE_NAMES):
        for mood, emotion in enumerate(MOOD_NAMES):
            item = f'{style*len(MOOD_NAMES)+mood+1:02d} / {preset_count}'
            title = f'{emotion}  ·  {tone} / {HAL_PALETTE_NAMES[style]}'
            template = preview_layout(title, item, ACCENTS[style], 'Character presets')
            motions = start_scene(eyes, style, mood, 'habit')
            animation.extend(render_scene(eyes, motions, template, 16, palette))

    for kind, title, foot, samples in (
        ('story', 'SHORT SCENES', 'Occasional animations', 43),
        ('attention', 'ATTENTION', 'Tap both buttons', 24),
        ('easter', 'EASTER EGG', 'Hold both buttons', 50),
    ):
        template = preview_layout(title, '', ACCENTS[0], foot)
        motions = start_scene(eyes, 0, 0, kind)
        animation.extend(render_scene(eyes, motions, template, samples, palette))

    for brightness in main.BRIGHTNESS_LEVELS:
        template = preview_layout(f'BACKLIGHT  ·  {brightness}%', '', ACCENTS[0],
                                  'Simulated backlight level')
        motions = start_scene(eyes, 0, 0, 'idle')
        animation.extend(render_scene(eyes, motions, template, 8, palette, backlight=brightness))

    output.parent.mkdir(parents=True, exist_ok=True)
    animation[0].save(output, save_all=True, append_images=animation[1:], loop=0,
                      duration=STEPS_PER_IMAGE*STEP_MS, optimize=True)
    print(output, output.stat().st_size)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT/'validation/sao-eye-a3-modes.gif')
    build(parser.parse_args().output.resolve())
