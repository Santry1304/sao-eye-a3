"""On-device measurements: stop main.py, then import benchmark; benchmark.run().
Prints JSON lines over USB using the application clocks. Does not save settings.
"""
import gc
import json
import sys
import time
from machine import Pin, PWM, freq, unique_id
from neopixel import NeoPixel
from eye import Eye, Motion, MOOD_NAMES, PUPIL_NAMES
from st7735 import Display
from main import BACKLIGHT_ACTIVE_LOW, CPU_HZ, PERIPHERAL_HZ, PERSPECTIVE_STRENGTH, set_brightness


def run(frames=30, scene='attention'):
    if type(frames) is not int or not 1<=frames<=1000:
        raise ValueError('frames must be an integer from 1 to 1000')
    if scene not in ('attention','projection','story'):
        raise ValueError('scene must be attention, projection or story')
    off=1 if BACKLIGHT_ACTIVE_LOW else 0
    bl_pin=Pin(7,Pin.OUT,value=off)
    freq(CPU_HZ, PERIPHERAL_HZ)
    backlight=PWM(bl_pin,freq=1000,duty_u16=65535*off)
    try:
        led=NeoPixel(Pin(16,Pin.OUT),1)
        led[0]=(0,0,0);led.write()
        display=Display()
        gc.collect()
        started=time.ticks_us()
        eye=Eye()
        init_us=time.ticks_diff(time.ticks_us(),started)
        gc.collect()
        print(json.dumps({'firmware':'A3-personality-r3','runtime':sys.implementation.name,
                          'cpu_hz':freq(),'spi':str(display.spi),'eye_init_us':init_us,
                          'mem_free_after_init':gc.mem_free(),
                          'framebuffer_bytes':len(eye.buffer)+len(eye.base_bytes)+len(eye.iris_bytes)}))
        set_brightness(backlight,25)
        for kind in range(len(PUPIL_NAMES)):
            for mood in range(4):
                gc.collect()
                started=time.ticks_us()
                eye.set_pupil_kind(kind)
                if eye.style!=kind%3:eye.set_style(kind%3)
                eye.set_mood(mood)
                motion=Motion(unique_id());motion.step(0,mood,kind)
                if scene=='attention':motion.attend();motion.attend();motion.attend()
                elif scene=='story':motion.story()
                setup_us=time.ticks_diff(time.ticks_us(),started)
                motion_total=motion_max=render_total=spi_total=render_max=spi_max=frame_max=overruns=0
                # Sample after setup and complete frames, outside timing windows.
                # This is an observed minimum, not the peak inside native calls.
                mem_free_min=gc.mem_free()
                for n in range(frames):
                    started=time.ticks_us()
                    pose=motion.step(40,mood,kind)
                    if scene=='projection':pose=(25 if n%2 else -25,3,0,11)
                    moved=time.ticks_us()
                    eye.render(*pose,expression=motion.expression,alien=motion.alien,
                               iris_offsets=motion.iris_offsets,depth=PERSPECTIVE_STRENGTH,prop=motion.prop)
                    rendered=time.ticks_us()
                    display.show(eye.buffer)
                    finished=time.ticks_us()
                    mem_free_min=min(mem_free_min,gc.mem_free())
                    motion_us=time.ticks_diff(moved,started)
                    render_us=time.ticks_diff(rendered,moved)
                    spi_us=time.ticks_diff(finished,rendered)
                    frame_us=time.ticks_diff(finished,started)
                    motion_total+=motion_us;motion_max=max(motion_max,motion_us)
                    render_total+=render_us;spi_total+=spi_us
                    render_max=max(render_max,render_us);spi_max=max(spi_max,spi_us)
                    frame_max=max(frame_max,frame_us)
                    if frame_us>40000:overruns+=1
                gc.collect()
                print(json.dumps({'character':PUPIL_NAMES[kind],'mood':MOOD_NAMES[mood],
                                  'frames':frames,'scene_setup_us':setup_us,'scene':scene,
                                  'motion_us_mean':motion_total//frames,'motion_us_max':motion_max,
                                  'render_us_mean':render_total//frames,'render_us_max':render_max,
                                  'spi_us_mean':spi_total//frames,'spi_us_max':spi_max,
                                  'frame_us_max':frame_max,'over_40ms':overruns,
                                  'mem_free_min_sampled':mem_free_min,
                                  'mem_free_after_gc':gc.mem_free()}))
    finally:
        set_brightness(backlight,0)
        backlight.deinit()
        Pin(7,Pin.OUT,value=off)
