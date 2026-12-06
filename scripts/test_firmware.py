#!/usr/bin/env python3
"""Run real firmware under desktop models of MicroPython's external modules.

These checks do not measure device FPS, heap use, SPI waveforms or PWM light output.
Only this script requires Pillow; no test hooks are added to the firmware.
"""
from pathlib import Path
import argparse
import hashlib
import json
import struct
import sys
import types
import os
import tempfile
import random
import time as desktop_time

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / 'firmware'))
TICKS_PERIOD = 1 << 30
hw = None


class StopSimulation(Exception):
    pass


class Hardware:
    def __init__(self, events=(), boot=False, frames=40, wrap=False, extra_ms=0, events2=(), boot2=False):
        self.now_us = (TICKS_PERIOD - 500 if wrap else 0) * 1000
        self.events = events
        self.boot = boot
        self.events2, self.boot2 = events2, boot2
        self.frame_limit = frames
        self.extra_ms = extra_ms
        self.loop_start = None
        self.frames = []
        self.transfers = []
        self.visible = None
        self.pending_frame_time = None
        self.fbs = []
        self.spis = []
        self.pwms = []
        self.pixel_writes = []
        self.pins = {}
        self.pin_events = []
        self.sleeps = []
        self.cpu_hz = None
        self.peripheral_hz = None

    def ticks_ms(self):
        if self.loop_start is None:
            self.loop_start = self.now_us // 1000
        return self.now_us // 1000 % TICKS_PERIOD

    def sleep_ms(self, ms):
        assert ms >= 0, 'firmware requested a negative sleep'
        self.sleeps.append(ms)
        self.now_us += ms * 1000

    def button(self, second=False):
        # Sample the image held by LCD at the end of each animation tick,
        # even when the firmware did not send a new frame during that tick.
        if not second and self.pending_frame_time is not None:
            assert self.visible is not None, 'first animation tick did not draw'
            self.frames.append(dict(self.visible, at=self.pending_frame_time))
            self.pending_frame_time = None
        if len(self.frames) >= self.frame_limit:
            raise StopSimulation
        if self.loop_start is None:
            return 0 if (self.boot2 if second else self.boot) else 1
        elapsed = self.now_us // 1000 - self.loop_start
        value = 0 if (self.boot2 if second else self.boot) else 1
        for when, state in (self.events2 if second else self.events):
            if elapsed >= when:
                value = state
        return value


class FB:
    """Small RGB565 model; ellipse/text are approximate desktop rasterizers."""
    def __init__(self, b, w, h, fmt):
        self.b, self.w, self.h = b, w, h
        hw.fbs.append(self)

    def pixel(self, x, y, c=None):
        if not (0 <= x < self.w and 0 <= y < self.h):
            return 0
        i = 2 * (y * self.w + x)
        if c is None:
            return self.b[i] | self.b[i + 1] << 8
        self.b[i], self.b[i + 1] = c & 255, c >> 8

    def fill(self, c):
        self.b[:] = struct.pack('<H', c) * (self.w * self.h)

    def vline(self, x, y, h, c):
        for yy in range(max(0, y), min(self.h, y + h)):
            self.pixel(x, yy, c)

    def blit(self, other, x, y, key=-1):
        if isinstance(other,(tuple,list)):
            data,w,h,fmt,stride=other
            assert len(data)>=2*((h-1)*stride+w)
            for yy in range(h):
                for xx in range(w):
                    at=2*(yy*stride+xx);c=data[at]|(data[at+1]<<8)
                    if c!=key:self.pixel(x+xx,y+yy,c)
            return
        for yy in range(other.h):
            for xx in range(other.w):
                c = other.pixel(xx, yy)
                if c != key:
                    self.pixel(x + xx, y + yy, c)

    def ellipse(self, x, y, xr, yr, c, fill=False):
        assert fill
        for yy in range(y - yr, y + yr + 1):
            for xx in range(x - xr, x + xr + 1):
                if ((xx - x) / xr) ** 2 + ((yy - y) / yr) ** 2 <= 1:
                    self.pixel(xx, yy, c)

    def rect(self, x, y, w, h, c, fill=False):
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                if fill or xx in (x, x + w - 1) or yy in (y, y + h - 1):
                    self.pixel(xx, yy, c)

    def poly(self, x, y, coords, c, fill=False):
        from array import array
        from PIL import Image, ImageDraw
        assert isinstance(coords,array) and coords.typecode=='h'
        points=[(x+coords[i],y+coords[i+1]) for i in range(0,len(coords),2)]
        mask=Image.new('1',(self.w,self.h))
        draw=ImageDraw.Draw(mask)
        draw.polygon(points,fill=1 if fill else None,outline=1)
        for yy in range(max(0,min(v[1] for v in points)),min(self.h,max(v[1] for v in points)+1)):
            for xx in range(max(0,min(v[0] for v in points)),min(self.w,max(v[0] for v in points)+1)):
                if mask.getpixel((xx,yy)):self.pixel(xx,yy,c)

    def line(self, x1, y1, x2, y2, c):
        dx=abs(x2-x1);sx=1 if x1<x2 else -1
        dy=-abs(y2-y1);sy=1 if y1<y2 else -1;err=dx+dy
        while True:
            self.pixel(x1,y1,c)
            if x1==x2 and y1==y2:break
            e=2*err
            if e>=dy:err+=dy;x1+=sx
            if e<=dx:err+=dx;y1+=sy

    def text(self, text, x, y, c):
        # Use Pillow only for a visible desktop diagnostic label, not glyph fidelity.
        from PIL import Image, ImageDraw
        im = Image.new('1', (self.w, self.h))
        ImageDraw.Draw(im).text((x, y), text, fill=1)
        for yy in range(self.h):
            for xx in range(self.w):
                if im.getpixel((xx, yy)):
                    self.pixel(xx, yy, c)


class Pin:
    OUT, IN, PULL_UP = 1, 0, 2

    def __init__(self, n, *args, value=1):
        self.n, self.v = n, value
        hw.pins[n] = self
        hw.pin_events.append((n, args, value, hw.now_us))

    def value(self, v=None):
        if v is not None:
            if self.n == 4 and self.v == 0 and v == 1 and hw.spis:
                hw.spis[-1].finish_transaction()
            self.v = v
        if self.n in (26,27) and v is None:
            return hw.button(self.n == 27)
        return self.v


class SPI:
    def __init__(self, bus, **kw):
        self.bus, self.config, self.writes = bus, kw, []
        self.peripheral_hz = hw.peripheral_hz
        self._pixels = bytearray(25600)
        self._rows = []
        self._command = None
        self._y = None
        self._buffer_id = None
        hw.spis.append(self)

    def write(self, b):
        if len(self.writes) < 400:
            self.writes.append(bytes(b) if len(b) < 32 else ('row', len(b)))
        if hw.pins[5].v == 0:
            assert len(b) == 1
            self._command = b[0]
        elif self._command == 0x2B:
            assert len(b) == 4 and b[:2] == b[2:]
            self._y = int.from_bytes(b[:2], 'big') - 24
        elif self._command == 0x2C:
            assert len(b) == 320 and 0 <= self._y < 80
            offset = self._y * 320
            self._pixels[offset:offset + 320] = b
            self._rows.append(self._y)
            self._buffer_id = id(b.obj) if isinstance(b, memoryview) else id(b)
        hw.now_us += (len(b) * 8 * 1_000_000 + self.config['baudrate'] - 1) // self.config['baudrate']

    def finish_transaction(self):
        if not self._rows:
            return
        frame_data = bytes(self._pixels)
        iris = hw.fbs[2].b if len(hw.fbs) >= 3 else b''
        frame = {
            'at': hw.now_us // 1000 - hw.loop_start if hw.loop_start is not None else None,
            'black': not any(frame_data), 'buffer_id': self._buffer_id,
            'iris': hashlib.sha256(iris).hexdigest(), 'data': frame_data,
            'rows': tuple(self._rows),
        }
        self._rows.clear()
        hw.transfers.append(frame)
        hw.visible = frame
        if hw.loop_start is None:
            hw.frames.append(frame)
        hw.now_us += hw.extra_ms * 1000


class PWM:
    def __init__(self, pin, *, freq, duty_u16):
        self.pin, self.frequency, self.values = pin, freq, [duty_u16]
        self.cpu_hz = hw.cpu_hz
        self.active = True
        hw.pwms.append(self)

    def duty_u16(self, value):
        assert 0 <= value <= 65535
        self.values.append(value)

    def deinit(self):
        self.active = False


class NeoPixel:
    def __init__(self, pin, n):
        self.pin, self.pixels = pin, [(255, 255, 255)] * n

    def __setitem__(self, index, value):
        self.pixels[index] = value

    def write(self):
        hw.pixel_writes.append((self.pin.n, tuple(self.pixels)))


def ticks_diff(a, b):
    return (a - b + TICKS_PERIOD // 2) % TICKS_PERIOD - TICKS_PERIOD // 2


hw = Hardware()
def cpu_freq(hz=None, peripheral_hz=48_000_000):
    if hz is not None:
        hw.cpu_hz = hz
        hw.peripheral_hz = peripheral_hz
    return hw.cpu_hz

sys.modules['framebuf'] = types.SimpleNamespace(FrameBuffer=FB, RGB565=1)
sys.modules['machine'] = types.SimpleNamespace(
    SPI=SPI, Pin=Pin, PWM=PWM, freq=cpu_freq, unique_id=lambda:b'')
sys.modules['neopixel'] = types.SimpleNamespace(NeoPixel=NeoPixel)
desktop_time.ticks_ms = lambda: hw.ticks_ms()
desktop_time.ticks_diff = ticks_diff
desktop_time.sleep_ms = lambda ms: hw.sleep_ms(ms)
from eye import Eye, HAL9000, PUPIL_NAMES, rgb
from st7735 import Display
import main

# Model LittleFS replacement semantics without changing the host os module.
main.os = types.SimpleNamespace(rename=os.replace)

reference = Eye()
STYLE_HASHES = []
for style in range(3):
    reference.set_style(style)
    STYLE_HASHES.append(hashlib.sha256(reference.iris_bytes).hexdigest())

ALIEN_STYLE_HASHES=[]
reference.set_pupil_kind(3)
for style in range(3):
    reference.set_style(style)
    ALIEN_STYLE_HASHES.append(hashlib.sha256(reference.iris_bytes).hexdigest())
reference.set_pupil_kind(0)


def scenario(settings=None, directory=None, **kwargs):
    from unittest.mock import patch
    global hw
    story_at=kwargs.pop('story_at',None)
    hw = Hardware(**kwargs)
    original = Path.cwd()
    temporary = tempfile.TemporaryDirectory() if directory is None else None
    destination = Path(temporary.name) if temporary else Path(directory)
    os.chdir(destination)
    if settings is not None:
        Path('eye-settings.json').write_text(json.dumps(settings))
    random.seed(43)
    class ObservedMotion(main.Motion):
        story_forced=False
        def step(self, *args):
            hw.pending_frame_time = hw.now_us // 1000 - hw.loop_start
            if story_at is not None and not self.story_forced and hw.pending_frame_time>=story_at:
                self.story();self.story_forced=True
            return super().step(*args)
    try:
        try:
            with patch.object(main, 'Motion', ObservedMotion):
                main.run()
        except StopSimulation:
            pass
        else:
            raise AssertionError('main.run returned unexpectedly')
        hw.saved = Path('eye-settings.json').read_text() if Path('eye-settings.json').exists() else None
    finally:
        os.chdir(original)
        if temporary:
            temporary.cleanup()
    assert len(hw.frames) == hw.frame_limit
    assert len(hw.fbs) == 3, 'main allocated extra framebuffers'
    assert sum(len(fb.b) for fb in hw.fbs) == 59392
    assert len({f['buffer_id'] for f in hw.frames}) == 1, 'frame buffer not reused'
    return hw


def styles(sim):
    return [(STYLE_HASHES+ALIEN_STYLE_HASHES).index(f['iris'])%3 for f in sim.frames if f['at'] is not None]


def check_render():
    for colour, expected in (((255, 0, 0), b'\xf8\x00'), ((0, 255, 0), b'\x07\xe0'), ((0, 0, 255), b'\x00\x1f')):
        assert struct.pack('<H', rgb(*colour)) == expected
    eye = Eye()
    assert len(eye.buffer) == 25600 and not any(eye.render(blink=1))
    assert bytes(eye.render(999, -999, -1, 99)) == bytes(eye.render(25, -5, 0, 14))
    assert bytes(eye.render(pupil=8)) != bytes(eye.render(pupil=14))
    assert len(set(STYLE_HASHES)) == 3


def check_second_button():
    sim=scenario(events2=((80,0),(200,1)),frames=88)
    assert sim.saved is not None, 'SW2 did not cause a persisted change'
    assert json.loads(sim.saved)=={'v':2,'style':0,'mood':0,'brightness':1,'pupil_kind':1}
    assert sim.frames[4]['data'] != sim.frames[8]['data']
    assert any(n==27 and args==(Pin.IN,Pin.PULL_UP) for n,args,_,_ in sim.pin_events)


def check_second_button_edges():
    assert hasattr(main,'Button')
    cases=[
        (1,((80,0),(200,1)),['single']),
        (1,((80,0),(90,1),(100,0),(120,1)),[]),
        (1,((80,0),(90,1),(100,0),(240,1),(250,0),(260,1)),['single']),
        (1,((80,0),(900,1)),['long']),
        (0,((200,1),),[]),
        (1,((80,0),(200,1),(300,0),(420,1)),['single','single']),
    ]
    for offset in (0,TICKS_PERIOD-200):
        for initial,events,expected in cases:
            b=main.Button(initial,offset,single_click=True);got=[]
            for t in range(0,1500,10):
                raw=initial
                for when,value in events:
                    if t>=when:raw=value
                action=b.poll(raw,(offset+t)%TICKS_PERIOD)
                if action:got.append(action)
            assert got==expected,(events,got,expected)
            assert b.idle()


def check_second_button_hold_and_boot():
    held=scenario(events2=((80,0),(1200,1)),frames=45)
    booted=scenario(boot2=True,events2=((200,1),),frames=20)
    assert held.saved is None and booted.saved is None
    assert held.pwms[0].values==[0,32767], 'SW2 must not change brightness'


def check_second_button_blocks_save():
    sim=scenario(events=((80,0),(200,1)),events2=((3000,0),(4200,1)),frames=95)
    assert sim.saved is None, 'do not write settings while SW2 is held'


def check_display_profile():
    display=Display(x_offset=0,y_offset=24,madctl=0x68,invert=False)
    assert b'\x20' in display.spi.writes and b'\x21' not in display.spi.writes
    assert display.spi.writes[display.spi.writes.index(b'\x36')+1]==b'\x68'
    display.spi.writes.clear();display.show(reference.buffer)
    assert display.spi.writes[:6]==[b'\x2a',b'\x00\x00\x00\x9f',
                                    b'\x2b',b'\x00\x18\x00\x18',b'\x2c',('row',320)]
    for kw in ({'x_offset':-1},{'x_offset':3},{'y_offset':53},{'madctl':0x08}):
        try:Display(**kw)
        except ValueError:pass
        else:raise AssertionError('invalid landscape LCD address contract accepted: '+str(kw))


def check_display():
    display = Display()
    display.spi.writes.clear()
    display.show(reference.buffer)
    assert display.spi.writes[:2] == [b'\x2a', b'\x00\x00\x00\x9f']
    assert len(display.spi.writes) == 2 + 80 * 4
    for row in range(80):
        start = 2 + row * 4
        y = 24 + row
        assert display.spi.writes[start:start + 4] == [
            b'\x2b', bytes((0,y,0,y)), b'\x2c', ('row',320)]
    assert hw.visible['data'] == bytes(reference.buffer)
    assert display.cs.value() == 1
    try:
        display.show(b'bad')
    except ValueError:
        pass
    else:
        raise AssertionError('Invalid frame length accepted')


def check_changed_lcd_rows():
    from unittest.mock import patch
    import st7735

    display = Display()
    pixels = bytearray(reference.buffer)
    display.show_changed(pixels)
    assert hw.visible['rows'] == tuple(range(80))

    changed_rows = (0, 20, 79)
    for row in changed_rows:
        pixels[row * 320 + 31] ^= 255
    display.spi.writes.clear()
    display.show_changed(pixels)
    assert hw.visible['rows'] == changed_rows
    assert hw.visible['data'] == bytes(pixels)
    assert len(display.spi.writes) == 2 + len(changed_rows) * 4
    for index, row in enumerate(changed_rows):
        y = row + 24
        assert display.spi.writes[2 + index * 4:6 + index * 4] == [
            b'\x2b', bytes((0, y, 0, y)), b'\x2c', ('row', 320)]
    display.spi.writes.clear()
    display.show_changed(pixels)
    assert display.spi.writes == [], 'identical frame must not start an SPI transaction'

    # An interrupted write can leave the LCD ahead of the comparison buffer.
    # Retry with the old image to check that the changed row really is recovered.
    saved = bytes(pixels)
    pixels[0] ^= 255
    pixels[320] ^= 255
    write = display.spi.write
    rows_written = 0

    def interrupt_second_row(data):
        nonlocal rows_written
        if len(data) == 320:
            rows_written += 1
            if rows_written == 2:
                raise OSError('injected SPI error')
        write(data)

    with patch.object(display.spi, 'write', interrupt_second_row):
        try:
            display.show_changed(pixels)
        except OSError:
            pass
        else:
            raise AssertionError('SPI error was suppressed')
    assert display.cs.value() == 1
    display.show_changed(saved)
    assert hw.visible['rows'] == tuple(range(80)) and hw.visible['data'] == saved

    display.show(pixels)
    display.show_changed(saved)
    assert hw.visible['rows'] == tuple(range(80)) and hw.visible['data'] == saved

    low_memory_display = Display()
    with patch.object(st7735, 'bytearray', side_effect=MemoryError, create=True) as allocate:
        low_memory_display.show_changed(saved)
        low_memory_display.show_changed(pixels)
        assert allocate.call_count == 1
    assert hw.visible['rows'] == tuple(range(80)) and hw.visible['data'] == bytes(pixels)


def check_fixation_frame_rate():
    from unittest.mock import patch

    class ControlledMotion(main.Motion):
        frame_index = 0

        def step(self, *args):
            index = self.frame_index
            self.frame_index += 1
            self.move_ms = 40 if 5 <= index <= 7 else 0
            return (index, 0, 0, 11)

    with patch.object(main, 'Motion', ControlledMotion):
        sim = scenario(frames=15, wrap=True)
    assert [frame['at'] for frame in sim.frames] == list(range(0, 600, 40))
    assert [frame['at'] // 40 for frame in sim.transfers] == [0, 3, 5, 6, 7, 8, 11, 14]
    assert sim.pwms[0].values == [0, 32767]


def check_spi_rate():
    sim = scenario(frames=2)
    spi = sim.spis[0]
    assert spi.peripheral_hz == 48_000_000, 'configure the peripheral clock before SPI initialization'
    assert spi.bus == 0 and spi.config['baudrate'] == 12_000_000, 'SPI must explicitly request 12 MHz'
    assert spi.config['sck'].n == 2 and spi.config['mosi'].n == 3


def check_neopixel_off():
    sim = scenario(frames=2)
    assert sim.pixel_writes == [(16, ((0, 0, 0),))], 'startup must send one black WS2812 pixel'


def check_backlight_startup():
    sim = scenario(frames=2)
    assert sim.pin_events[0][:3] == (7, (Pin.OUT,), 0), 'GP7 must be driven low before other initialization'
    assert sim.cpu_hz == 72_000_000
    assert len(sim.pwms) == 1, 'GP7 PWM was not initialized'
    pwm = sim.pwms[0]
    assert pwm.cpu_hz == 72_000_000, 'configure the CPU clock before PWM initialization'
    assert pwm.pin.n == 7 and pwm.frequency == 1000
    assert pwm.values == [0, 32767], 'active-HIGH startup must be off, then 50%'


def check_main_blink():
    sim = scenario(frames=260)
    animation = sim.frames
    closed = [f for f in animation if f['black']]
    assert len(closed) >= 4, 'main loop never sustained repeated full blinks'
    assert all(39 <= b['at'] - a['at'] <= 41 for a, b in zip(animation, animation[1:])), '40 ms frame budget drifted'


def check_blink_offsets():
    assert hasattr(main, 'blink_amount'), 'blink timing needs a directly testable helper'
    for offset in range(40):
        values = [main.blink_amount(t) for t in range(offset, 440, 40)]
        assert sum(v == 1 for v in values) >= 2, 'full closure skipped at offset %d' % offset
        assert all(0 <= v <= 1 for v in values)


def check_button_debounce():
    sim = scenario(events=((80, 0), (120, 1), (160, 0), (240, 1), (280, 0), (320, 1)), frames=30)
    colours=styles(sim)
    assert all(style==0 for frame,style in zip(sim.frames,colours) if frame['at']<640)
    assert colours[-1]==1 and sum(a!=b for a,b in zip(colours,colours[1:]))==1, 'bounce caused a duplicate colour change'
    changed=next(f['at'] for f,s in zip(sim.frames,colours) if s==1)
    assert 640<=changed<=1040,'debounced change did not complete within one transition'


def check_long_press():
    events = ((80, 0), (760, 1), (1160, 0), (2400, 1), (2700, 0), (3460, 1),
              (3800, 0), (4600, 1), (4900, 0), (5700, 1))
    sim = scenario(events=events, frames=150)
    assert styles(sim)[18] == 0, 'short press must change colour on release, not press'
    assert styles(sim)[-1] == 1, 'long press incorrectly changed iris colour'
    assert sim.pwms and sim.pwms[0].values == [0, 32767, 49151, 65535, 16383, 32767], 'long holds must cycle brightness once per press'


def check_boot_selftest():
    events = ((400, 1), (720, 0), (920, 1), (1400, 0), (2240, 1))
    sim = scenario(events=events, boot=True, frames=66)
    boot_frames = [f for f in sim.frames if f['at'] is None]
    assert len(boot_frames) == 6, 'startup hold must display five colours and one border/text frame'
    for frame, colour in zip(boot_frames, ((255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255), (0, 0, 0))):
        assert frame['data'] == struct.pack('<H', rgb(*colour)) * 12800
    assert any(boot_frames[5]['data'])
    animation = [f for f in sim.frames if f['at'] is not None]
    colours=styles(sim)
    assert all(s==0 for f,s in zip(animation,colours) if f['at']<1240), 'boot hold leaked into normal controls'
    assert colours[-1]==1 and sum(a!=b for a,b in zip(colours,colours[1:]))==1
    assert sim.pwms and sim.pwms[0].values == [0, 32767, 49151]


def check_tick_wrap():
    sim = scenario(events=((80, 0), (880, 1), (1040, 0), (1240, 1)), wrap=True, frames=45)
    assert styles(sim)[-1] == 1 and sim.pwms and sim.pwms[0].values == [0, 32767, 49151], 'button timing failed across ticks wrap'
    assert all(39 <= b['at'] - a['at'] <= 41 for a, b in zip(sim.frames, sim.frames[1:]))


def check_overrun():
    sim = scenario(frames=15, extra_ms=30)
    assert all(b['at'] > a['at'] for a, b in zip(sim.frames, sim.frames[1:])), 'slow frames stopped progress'


def check_double_press():
    sim = scenario(events=((80, 0), (200, 1), (360, 0), (480, 1)), frames=110)
    assert all(s == 0 for s in styles(sim)), 'double click must not also change colour'
    assert sim.saved is not None, 'changed mood was not persisted'
    assert json.loads(sim.saved) == {'v': 2, 'style': 0, 'mood': 1, 'brightness': 1, 'pupil_kind': 0}


def check_separated_singles():
    sim = scenario(events=((80, 0), (200, 1), (560, 0), (680, 1)), frames=120)
    assert styles(sim)[-1] == 2, 'clicks more than 320 ms apart must both change colour'
    assert json.loads(sim.saved)['mood'] == 0


def check_double_then_hold():
    sim = scenario(events=((80, 0), (200, 1), (360, 0), (1600, 1)), frames=120)
    assert all(s == 0 for s in styles(sim)), 'tap then hold must not leak a colour change'
    assert sim.pwms[0].values == [0, 32767, 49151]
    assert json.loads(sim.saved)['mood'] == 0


def check_settings_roundtrip():
    sim = scenario(events=((80, 0), (200, 1)), frames=120)
    assert sim.saved is not None, 'a colour change was not saved'
    saved = json.loads(sim.saved)
    assert saved == {'v': 2, 'style': 1, 'mood': 0, 'brightness': 1, 'pupil_kind': 0}
    restored = scenario(settings=saved, frames=3)
    assert styles(restored) == [1, 1, 1], 'saved colour was not restored at startup'
    bright = scenario(settings={'v': 1, 'style': 2, 'mood': 3, 'brightness': 2}, frames=3)
    assert styles(bright) == [2, 2, 2] and bright.pwms[0].values == [0, 65535]
    previous = dict(v=2, style=2, mood=3, brightness=2, pupil_kind=HAL9000)
    assert scenario(settings=previous, frames=3).pwms[0].values == [0, 65535]
    selected = scenario(settings={**previous, 'brightness': 1},
                        events=((80, 0), (880, 1)), frames=110)
    assert selected.pwms[0].values == [0, 32767, 49151]
    saved = json.loads(selected.saved)
    assert saved == {**previous, 'brightness': 3}
    restored = scenario(settings=saved, events=((80, 0), (880, 1)), frames=110)
    assert restored.pwms[0].values == [0, 49151, 65535]
    assert json.loads(restored.saved) == previous


def check_settings_quiet_period():
    early = scenario(events=((80, 0), (200, 1)), frames=70)
    assert early.saved is None, 'settings written before the 3 s quiet period'
    idle = scenario(frames=110)
    assert idle.saved is None, 'startup/idle must not write flash'


def check_bad_settings():
    for data in ({'v': 1, 'style': -1, 'mood': 0, 'brightness': 1},
                 {'v': 1, 'style': True, 'mood': 0, 'brightness': 1},
                 {'v': 1, 'style': 1, 'mood': 4, 'brightness': 1}, [], None):
        with tempfile.TemporaryDirectory() as d:
            Path(d, 'eye-settings.json').write_text(json.dumps(data) if data is not None else '{truncated')
            sim = scenario(directory=d, frames=3)
            assert styles(sim) == [0, 0, 0] and sim.pwms[0].values == [0, 32767]


def check_moods():
    eye = Eye()
    assert hasattr(eye, 'set_mood'), 'no mood selection exists'
    frames = []
    for mood in range(4):
        eye.set_mood(mood)
        frames.append(bytes(eye.render()))
        assert not any(eye.render(blink=1)), 'eyelids do not close completely in mood %d' % mood
    assert len(set(frames)) == 4, 'the four moods must have visibly distinct eyelids'
    visible = [sum(v != 0 for v in struct.unpack('>12800H', b)) for b in frames]
    assert visible[1] > visible[0] > visible[2], 'curious/normal/sleepy opening ordering is wrong'


def check_gaze_fixations():
    import eye as eye_module
    assert hasattr(eye_module, 'Motion'), 'no fixation-based gaze generator exists'
    random.seed(17)
    motion = eye_module.Motion()
    frames = [motion.step(40, 0) for _ in range(400)]
    xy = [(int(f[0]), int(f[1])) for f in frames]
    assert len(set(xy)) > 8, 'gaze does not explore multiple targets'
    holds = sum(all(xy[i+j] == xy[i] for j in range(8)) for i in range(len(xy)-8))
    assert holds > 20, 'gaze should pause on targets for >=320 ms'
    assert all(-25 <= x <= 25 and -5 <= y <= 5 and 0 <= b <= 1 and 8 <= p <= 14 for x,y,b,p in frames)
    closed = [i for i, f in enumerate(frames) if f[2] == 1]
    assert any(b == a+1 for a,b in zip(closed,closed[1:])), 'natural blinks must retain full closure'


def check_settings_replace_failure():
    assert hasattr(main, 'save_settings'), 'no settings persistence exists'
    from unittest.mock import patch
    with tempfile.TemporaryDirectory() as d:
        original = Path.cwd()
        os.chdir(d)
        try:
            Path('eye-settings.json').write_text('{"v":1,"style":2,"mood":3,"brightness":0}')
            before = Path('eye-settings.json').read_bytes()
            with patch.object(main.os, 'rename', side_effect=OSError('injected full filesystem')):
                assert main.save_settings((1, 0, 1, 0)) is False
            assert Path('eye-settings.json').read_bytes() == before, 'failed save destroyed old settings'
            assert main.load_settings() == (2, 3, 0, 0)
        finally:
            os.chdir(original)


def check_button_boundaries():
    assert hasattr(main, 'Button'), 'no controller for single/double/hold exists'
    # Catch edge handling independently of renderer/SPI timing, including wrap.
    cases = [
        (((80,0),(200,1),(480,0),(600,1)), ['double']),
        (((80,0),(200,1),(560,0),(680,1)), ['single','single']),
        (((80,0),(800,1)), ['long']),
        (((80,0),(760,1)), ['single']),
        (((80,0),(200,1),(360,0),(1600,1)), ['long']),
        (((80,0),(200,1),(480,0),(520,1)), ['single']),
    ]
    for offset in (0, TICKS_PERIOD-300):
        for events, expected in cases:
            button = main.Button(1, offset)
            actions=[]
            for elapsed in range(0, 2200, 40):
                raw=1
                for when,value in events:
                    if elapsed>=when:raw=value
                action=button.poll(raw,(offset+elapsed)%TICKS_PERIOD)
                if action:actions.append(action)
            assert actions == expected, (events,actions,expected)


def check_settings_trailing_garbage():
    with tempfile.TemporaryDirectory() as d:
        Path(d,'eye-settings.json').write_text('{"v":1,"style":2,"mood":3,"brightness":0}'.ljust(256)+'broken')
        sim=scenario(directory=d,frames=3)
        assert styles(sim)==[0,0,0], 'oversized invalid JSON must fall back to defaults'


def check_slow_blink_closure():
    from eye import Motion
    for dt in (60,80,110,200):
        random.seed(72)
        motion=Motion()
        frames=[motion.step(dt,0) for _ in range(10000//dt)]
        assert sum(f[2]==1 for f in frames)>=2, 'slow %d ms frames never fully close the eye'%dt


def check_triple_press():
    events=((80,0),(200,1),(360,0),(480,1),(640,0),(760,1))
    sim=scenario(events=events,frames=110)
    assert all(v==0 for v in styles(sim)), 'triple press leaked into a colour change'
    assert json.loads(sim.saved)=={'v':2,'style':0,'mood':0,'brightness':1,'pupil_kind':1}, 'triple press must only change pupil'
    restored=scenario(settings=json.loads(sim.saved),frames=3)
    human=scenario(frames=3)
    assert restored.frames[0]['data']!=human.frames[0]['data'], 'saved pupil was not restored in actual renderer'


def check_triple_button_edges():
    cases=[
        (((80,0),(200,1),(360,0),(480,1)),['double']),
        (((80,0),(200,1),(360,0),(480,1),(640,0),(760,1)),['triple']),
        (((80,0),(200,1),(360,0),(480,1),(640,0),(1600,1)),['long']),
        (((80,0),(200,1),(360,0),(480,1),(840,0),(960,1)),['double','single']),
        (((80,0),(200,1),(360,0),(480,1),(640,0),(760,1),(920,0),(1040,1)),['triple','single']),
    ]
    for offset in (0,TICKS_PERIOD-300):
        for events,expected in cases:
            b=main.Button(1,offset);got=[]
            for t in range(0,2200,40):
                raw=1
                for when,value in events:
                    if t>=when:raw=value
                action=b.poll(raw,(t+offset)%TICKS_PERIOD)
                if action:
                    assert not(action=='double' and t<800), 'double fired before third-click window expired'
                    got.append(action)
            assert got==expected,(events,got,expected)


def check_pupil_geometry():
    eye=Eye()
    assert hasattr(eye,'set_pupil_kind'), 'pupil selection missing'
    black=rgb(8,8,8)
    eye.set_pupil_kind(0);eye.render(pupil=8)
    assert eye.fb.pixel(80,60)!=black, 'human pupil must stay round and small'
    eye.set_pupil_kind(1);eye.render(pupil=8)
    assert eye.fb.pixel(80,60)==black and eye.fb.pixel(86,40)!=black, 'cat slit must be narrow and vertical'
    eye.render(pupil=14)
    assert eye.fb.pixel(86,40)==black, 'cat slit should widen with dilation'
    eye.set_pupil_kind(2);eye.render(pupil=14)
    assert eye.fb.pixel(80,40)==black and eye.fb.pixel(93,40)==black, 'robot aperture lost center or horizontal vertices'
    assert eye.fb.pixel(80,53)!=black, 'robot opening must have flat hexagon sides, not be circular'


def check_pupil_combinations():
    eye=Eye()
    assert hasattr(eye,'set_pupil_kind'), 'pupil selection missing'
    frames=[]
    for kind in range(HAL9000):
        eye.set_pupil_kind(kind)
        for style in range(3):
            eye.set_style(style)
            for mood in range(4):
                eye.set_mood(mood)
                frames.append(bytes(eye.render()))
                assert not any(eye.render(blink=1)), 'pupil/mood combination fails to close'
            eye.set_mood(0)
            assert bytes(eye.render(pupil=8))!=bytes(eye.render(pupil=14)), 'pupil shape does not dilate'
            for x,y in ((-25,-5),(25,5)):
                eye.render(x,y)
    assert len(set(frames))==60, 'colour/pupil/mood combinations must remain independent'
    eye.set_pupil_kind(len(PUPIL_NAMES))
    assert eye.pupil_kind==0, 'pupil selection must wrap'


def check_settings_migration():
    with tempfile.TemporaryDirectory() as d:
        original=Path.cwd();os.chdir(d)
        try:
            Path('eye-settings.json').write_text('{"v":1,"style":2,"mood":3,"brightness":0}')
            assert main.load_settings()==(2,3,0,0), 'r0.4 settings must retain old values and use human pupil'
            for kind in (True,-1,7,None):
                Path('eye-settings.json').write_text(json.dumps({'v':2,'style':2,'mood':3,'brightness':0,'pupil_kind':kind}))
                assert main.load_settings()==(0,0,1,0), 'invalid pupil settings should fall back safely'
            for old_kind in (5,6):
                old=dict(v=2,style=2,mood=3,brightness=0,pupil_kind=old_kind)
                Path('eye-settings.json').write_text(json.dumps(old))
                assert main.load_settings()==(2,3,0,HAL9000)
            assert main.save_settings((2,3,0,2))
            assert main.load_settings()==(2,3,0,2), 'new pupil setting does not round-trip'
        finally:os.chdir(original)


def check_expressive_lids():
    eye=Eye();eye.set_mood(2);eye.render()
    assert eye.fb.pixel(80,31)==0, 'sleepy upper lid is not drooped enough'
    eye.set_mood(3);eye.render()
    assert eye.fb.pixel(80,26)!=0, 'angry brow is missing'
    assert eye.fb.pixel(80,65)==0, 'angry lower lid should tighten the opening'


def check_sleepy_blink():
    from eye import Motion
    def longest(mood):
        random.seed(12);motion=Motion();run=best=0
        for _ in range(200):
            b=motion.step(40,mood)[2]
            run=run+1 if b==1 else 0
            best=max(best,run)
        return best
    assert longest(2)>=longest(0)+2, 'sleepy blink should stay closed longer'


def check_alien_three_pupils():
    eye=Eye();eye.set_pupil_kind(3);eye.render(pupil=10)
    dark=rgb(8,8,8)
    assert all(eye.fb.pixel(x,y)==dark for x,y in ((80,24),(58,52),(102,52))), 'alien eye needs three separate pupils'
    assert eye.fb.pixel(80,40)!=dark, 'alien pupils must not merge into one central pupil'
    assert eye.base.pixel(35,40)!=Eye().base.pixel(35,40), 'alien sclera must differ from human white'


def check_coder_redness_and_restore():
    eye=Eye();normal=bytes(eye.base_bytes);iris=bytes(eye.iris_bytes)
    eye.set_pupil_kind(4)
    assert bytes(eye.base_bytes)!=normal, 'coder sclera not red or veined'
    eye.render()
    word=struct.unpack('>H',bytes(eye.buffer[2*(40*160+35):2*(40*160+35)+2]))[0]
    red=((word>>11)&31)*255//31;green=((word>>5)&63)*255//63
    assert red-green>=35, 'coder sclera needs visible redness'
    eye.set_pupil_kind(3);eye.set_pupil_kind(0)
    assert bytes(eye.base_bytes)==normal and bytes(eye.iris_bytes)==iris, 'changing character leaves old surface behind'


def check_new_characters_persist():
    for kind in (3,4):
        data={'v':2,'style':1,'mood':0,'brightness':1,'pupil_kind':kind}
        restored=scenario(settings=data,frames=3)
        assert styles(restored)==[1,1,1], 'new character configuration fell back to defaults'
        plain=scenario(settings={**data,'pupil_kind':0},frames=3)
        assert restored.frames[0]['data']!=plain.frames[0]['data'], 'new character was not restored'
        assert json.loads(restored.saved)==data, 'startup changed saved configuration'
    for initial, expected in ((4, HAL9000), (HAL9000, 0), (6, 0)):
        data={'v':2,'style':1,'mood':0,'brightness':1,'pupil_kind':initial}
        sim=scenario(settings=data,events2=((80,0),(200,1)),frames=110)
        assert json.loads(sim.saved)['pupil_kind']==expected
        restored=scenario(settings=json.loads(sim.saved),frames=3)
        assert restored.frames[0]['data'] != sim.frames[0]['data']
    data={'v':2,'style':1,'mood':0,'brightness':1,'pupil_kind':4}
    triple=scenario(settings=data,events=((80,0),(200,1),(360,0),(480,1),(640,0),(760,1)),frames=110)
    assert json.loads(triple.saved)['pupil_kind']==HAL9000


def check_hal_artwork_and_pulse():
    eye = Eye()
    eye.set_pupil_kind(HAL9000)
    styles = []
    for style in range(3):
        eye.set_style(style)
        resting = bytes(eye.render())
        styles.append(resting)
        assert eye.fb.pixel(80, 40) != 0 and eye.fb.pixel(0, 40) == 0
        pixels = [struct.unpack_from('>160H', resting, y*320) for y in range(80)]
        assert pixels == pixels[::-1] and all(row == row[::-1] for row in pixels)
        mask = [(x,y) for y,row in enumerate(pixels) for x,pixel in enumerate(row) if pixel]
        xs,ys = zip(*mask)
        aspect = (max(xs)-min(xs)+1)/(max(ys)-min(ys)+1)
        assert 1.04 <= aspect <= 1.09, 'HAL optical compensation is outside its target'
        assert resting == bytes(eye.render(25, 5, depth=1))
        for mood in range(4):
            eye.set_mood(mood)
            assert resting == bytes(eye.render())
        pulse = bytes(eye.render(pupil=14))
        rows = [y for y in range(80) if resting[y*320:(y+1)*320] != pulse[y*320:(y+1)*320]]
        assert rows and min(rows) >= 33 and max(rows) <= 45
        assert resting == bytes(eye.render(blink=1, expression=(3,1), iris_offsets=(128,128,128)))
    assert len(set(styles)) == 3
    settings=dict(v=2,style=0,mood=0,brightness=1,pupil_kind=HAL9000)
    stationary=scenario(settings=settings,frames=100)
    assert len(stationary.transfers)==1
    chord=((400,0),(560,1))
    reacting=scenario(settings=settings,events=chord,events2=chord,frames=100)
    assert len(reacting.transfers)>2
    assert all(set(f['rows']).issubset(range(33,46)) for f in reacting.transfers[1:])
    assert reacting.pwms[0].values==stationary.pwms[0].values
    assert reacting.frames[-1]['data']==stationary.frames[0]['data']
    assert json.loads(reacting.saved)==settings
    auto=scenario(settings=settings,frames=900)
    assert len(auto.transfers)>2 and auto.frames[-1]['data']==auto.frames[0]['data']
    clipped=scenario(settings=settings,events=((400,0),(560,1)),frames=100)
    assert not any(frame['black'] for frame in clipped.frames), 'HAL palette switch blinked'
    assert json.loads(clipped.saved)['style']==1
    lens_pixels=[(y*160+x)*2 for x,y in mask]
    reference={tuple(frame[i:i+2] for i in lens_pixels) for frame in styles}
    for frame in clipped.frames:
        assert tuple(frame['data'][i:i+2] for i in lens_pixels) in reference, 'label cut into the HAL lens'
    held=((400,0),(1560,1))
    egg=scenario(settings=settings,events=held,events2=held,frames=100)
    assert len(egg.transfers)>2 and not any(frame['black'] for frame in egg.frames)
    assert all(set(f['rows']).issubset(range(34,46)) for f in egg.transfers[1:])
    assert egg.frames[-1]['data']==stationary.frames[0]['data']
    eye.set_pupil_kind(0)
    restored = Eye()
    assert bytes(eye.base_bytes) == bytes(restored.base_bytes)
    restored.set_style(eye.style)
    assert bytes(eye.iris_bytes) == bytes(restored.iris_bytes)


def check_base_animation_timing():
    from unittest.mock import patch
    import eye as artwork

    with patch.object(artwork, 'between', side_effect=lambda low, high: (low+high)/2):
        motion = artwork.Motion()
        assert (motion.hold_ms, motion.next_blink, motion.habit_wait) == (400, 1700, 3700)
        motion.hold_ms = 0
        motion.step(0, 0, 0)
        assert (motion.hold_ms, motion.move_duration) == (1650, 120)

    # Nominal lengths of the prior motifs, with the corresponding number
    # of ticks the old run loop needed to show every endpoint.
    original = ((2010, 51), (2550, 66), (1720, 44), (2190, 56), (2290, 59))
    for kind, (old_ms, old_ticks) in enumerate(original):
        for mood in range(4):
            motion = artwork.Motion()
            motion.character, motion.mood = kind, mood
            motion._habit()
            if mood == 2:
                old_ms, old_ticks = 2450, 64
            else:
                old_ms, old_ticks = original[kind]
            assert len(motion.scene) == (7 if mood != 2 and kind == 2 else 8)
            assert sum(point[0] for point in motion.scene) == old_ms*1.25
            sampled = []
            while motion.scene is not None:
                sampled.append(motion.step(main.FRAME_MS, mood, kind))
            assert len(sampled) == round(old_ticks*1.25)
            assert any((a[0],a[1]) != (b[0],b[1]) for a,b in zip(sampled, sampled[1:]))

    hal = artwork.Motion()
    hal.step(0, 0, HAL9000)
    hal.attend()
    assert len(hal.scene) == 3 and sum(point[0] for point in hal.scene) == 1075
    hal.story()
    assert len(hal.scene) == 3 and sum(point[0] for point in hal.scene) == 1000


def check_three_separate_irises():
    eye=Eye();eye.set_pupil_kind(3)
    dark=rgb(8,8,8)
    for style in range(3):
        eye.set_style(style)
        for gx,gy in ((0,0),(-25,-5),(25,5)):
            eye.render(gx,gy,pupil=10)
            # These gaps must show the violet surface, not one large shared iris.
            for x,y in ((80,42),(80,52),(99,24)):
                assert eye.fb.pixel(x+gx,y+gy)==eye.base.pixel(x+gx,y+gy), 'shared iris remains between the three discs'
            for x,y in ((80,24),(58,52),(102,52)):
                assert eye.fb.pixel(x+gx,y+gy)==dark, 'iris lost its own centered pupil'
                assert eye.fb.pixel(x+gx+10,y+gy) not in (dark,eye.base.pixel(x+gx+10,y+gy)), 'iris needs its own textured ring'


def check_coder_vessels_follow_gaze():
    eye=Eye();eye.set_pupil_kind(4)
    eye.render(0,0)
    vessel=eye.fb.pixel(12,34)
    assert vessel==rgb(180,49,58), 'reference vessel missing'
    eye.render(14,3)
    assert eye.fb.pixel(26,37)==vessel, 'vessels must move by the same gaze offset as the iris'
    assert eye.fb.pixel(12,34)!=vessel, 'vessels are still painted on the stationary background'
    eye.render(-8,-3)
    assert eye.fb.pixel(4,31)==vessel, 'vessel translation fails in the opposite direction'
    assert not any(eye.render(14,3,blink=1)), 'moving vessels leak through closed eyelids'


def previews(out):
    from PIL import Image, ImageDraw, ImageFont
    from eye import Motion, HAL_PALETTE_NAMES
    def image(data):
        im=Image.new('RGB',(160,80))
        im.putdata([(((v>>11)&31)*255//31,((v>>5)&63)*255//63,(v&31)*255//31) for v in struct.unpack('>12800H',data)])
        return im.resize((320,160),Image.Resampling.NEAREST)
    try:font=ImageFont.truetype('DejaVuSans.ttf',18)
    except OSError:font=ImageFont.load_default()
    names=('Человек','Кошка','Диафрагма','Инопланетный','Программист','HAL 9000')
    moods=('Обычный','Любопытный','Сонный','Сердитый')
    eyes=[[Eye() for _ in names] for _ in moods]
    for mood,row in enumerate(eyes):
        for kind,eye in enumerate(row):
            eye.set_pupil_kind(kind);eye.set_style((0,1,2,2,0,0)[kind]);eye.set_mood(mood)
    random.seed(24);motions=[Motion() for _ in range(4)]
    animation=[]
    for n in range(320):
        mood=n//80
        canvas=Image.new('RGB',(640,224),(16,20,24));draw=ImageDraw.Draw(canvas)
        draw.text((12,4),'Настроение: '+moods[mood],font=font,fill=(230,235,240))
        state=motions[mood].step(40,mood)
        for col,kind in enumerate((3,4)):
            draw.text((col*320+12,32),names[kind],font=font,fill=(190,205,215))
            canvas.paste(image(eyes[mood][kind].render(*state)),(col*320,60))
        if n==0:canvas.save(out/'eye-new-characters-preview.png')
        animation.append(canvas)
    animation[0].save(out/'eye-new-characters-preview.gif',save_all=True,append_images=animation[1:],duration=40,loop=0)
    canvas=Image.new('RGB',(320*len(names),808),(16,20,24));draw=ImageDraw.Draw(canvas)
    for mood,row in enumerate(eyes):
        y=mood*202
        for kind,eye in enumerate(row):
            x=kind*320
            draw.text((x+10,y+5),names[kind]+' · '+moods[mood],font=font,fill=(220,225,230))
            canvas.paste(image(eye.render(pupil=(11,13,10,9)[mood])),(x,y+34))
    canvas.save(out/'eye-all-characters.png')

    canvas = Image.new('RGB', (984, 192), (22, 23, 29))
    draw = ImageDraw.Draw(canvas)
    eye = Eye()
    eye.set_pupil_kind(HAL9000)
    for style, palette in enumerate(HAL_PALETTE_NAMES):
        eye.set_style(style)
        x = 6 + style * 328
        draw.text((x, 4), 'HAL 9000 · ' + palette, font=font, fill=(235,230,220))
        canvas.paste(image(eye.render()), (x, 28))
    canvas.save(out/'hal9000-preview.png')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='append', help='run only a named check (repeatable)')
    parser.add_argument('--output-dir', type=Path, default=R / 'validation')
    args = parser.parse_args()
    checks = {name.removeprefix('check_'): value for name, value in tuple(globals().items()) if name.startswith('check_')}
    selected = args.check or list(checks)
    unknown = set(selected) - checks.keys()
    if unknown:
        parser.error('Unknown checks: ' + ', '.join(sorted(unknown)))
    results = []
    for name in selected:
        try:
            checks[name]()
            results.append({'check': name, 'status': 'PASS'})
        except (AssertionError, AttributeError, TypeError, ValueError) as error:
            results.append({'check': name, 'status': 'FAIL', 'reason': str(error)})
        print(json.dumps(results[-1]))
    report = {
        'status': 'PASS' if all(r['status'] == 'PASS' for r in results) else 'FAIL',
        'checks': results,
        'method': 'CPython runs actual main.run, Eye and Display; external machine/time/neopixel/framebuf models; approximate ellipse/polygon/text rasterization',
        'model_framebuffer_bytes': 59392,
        'blink_offsets_ms': list(range(40)) if 'blink_offsets' in selected else [],
        'MicroPython_hardware_test': False, 'FPS_measured': False, 'device_heap_measured': False,
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / 'firmware-check.json').write_text(json.dumps(report, indent=2) + '\n')
    if report['status'] == 'PASS' and not args.check:
        previews(args.output_dir)
    sys.exit(0 if report['status'] == 'PASS' else 1)
