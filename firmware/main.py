"""SAO Eye A3 personality-r3: SW1 GP26, SW2 GP27, joint short click = attention.
Single: colour; double: mood; triple: pupil; hold >=700 ms: brightness.
SW2 hold: demo; joint hold: WHERE IS MY EYE? Temporary shows never save settings.
Hold SW1 during reset: display test. Desktop tested; target 25 FPS.
"""
import gc
import json
import os
import time
from machine import Pin, PWM, freq, unique_id
from neopixel import NeoPixel
from st7735 import Display
from eye import Eye, Motion, MOOD_NAMES, PUPIL_NAMES, PALETTE_NAMES, HAL9000, HAL_PALETTE_NAMES, blink_amount, rgb

CPU_HZ = 72_000_000
PERIPHERAL_HZ = 48_000_000
FRAME_MS = 40
FIXATION_FRAME_MS = 120
CHARACTER_COUNT = len(PUPIL_NAMES)
BACKLIGHT_ACTIVE_LOW=False
BRIGHTNESS_LEVELS = (25, 50, 75, 100)
# Keep the existing on-disk indexes, especially index 2 for 100%.
STORED_BRIGHTNESS_LEVELS = (25, 50, 100, 75)
SETTINGS_FILE='eye-settings.json'
PERSPECTIVE_STRENGTH=1.0  # 0 disables projection; 0..1 adjusts it for the lens.


def set_brightness(pwm, percent):
    duty=65535*max(0,min(100,percent))//100
    pwm.duty_u16(65535-duty if BACKLIGHT_ACTIVE_LOW else duty)


def load_settings():
    try:
        with open(SETTINGS_FILE) as f:
            text=f.read(257)
        if len(text)>256:
            return (0,0,1,0)
        data=json.loads(text)
        if not isinstance(data,dict) or type(data.get('v')) is not int or data['v'] not in (1,2):
            return (0,0,1,0)
        values=tuple(data.get(key) for key in ('style','mood','brightness'))
        values+=(0 if data['v']==1 else data.get('pupil_kind'),)
        if data['v']==2 and type(values[3]) is int and values[3]==6:
            values=values[:3]+(HAL9000,)  # R2 DEMON selection.
        brightness_count = 3 if data['v'] == 1 else len(STORED_BRIGHTNESS_LEVELS)
        if all(type(v) is int and 0<=v<limit for v,limit in zip(values,(3,4,brightness_count,CHARACTER_COUNT))):
            style, mood, brightness, pupil_kind = values
            percent = STORED_BRIGHTNESS_LEVELS[brightness]
            return style, mood, BRIGHTNESS_LEVELS.index(percent), pupil_kind
    except (OSError,ValueError):
        pass
    return (0,0,1,0)


def save_settings(values):
    # Write a complete temporary file before replacing the last good settings.
    # This reduces interruption risk; actual flash power-loss tests remain needed.
    style, mood, brightness, pupil_kind = values
    stored_brightness = STORED_BRIGHTNESS_LEVELS.index(BRIGHTNESS_LEVELS[brightness])
    temporary=SETTINGS_FILE+'.tmp'
    try:
        with open(temporary,'w') as f:
            json.dump(dict(v=2,style=style,mood=mood,brightness=stored_brightness,pupil_kind=pupil_kind),f)
        os.rename(temporary,SETTINGS_FILE)
        return True
    except OSError as error:
        print('Settings not saved:',error)
        return False


class Button:
    """One physical switch; all timestamps are wrapping MicroPython ticks."""
    def __init__(self, raw, now, single_click=False):
        self.raw=self.stable=raw
        self.changed=now
        self.pressed=None
        self.pending=None
        self.clicks=0
        self.long_fired=False
        self.single_click=single_click

    def poll(self, raw, now):
        action=None
        if raw!=self.raw:
            self.raw=raw;self.changed=now
        if raw!=self.stable and time.ticks_diff(now,self.changed)>=35:
            self.stable=raw
            if raw==0:
                self.pressed=self.changed;self.long_fired=False
                if self.pending is not None and time.ticks_diff(self.changed,self.pending)<=320:
                    self.pending=None
            elif self.pressed is not None:
                if not self.long_fired:
                    if time.ticks_diff(self.changed,self.pressed)>=700:
                        action='long'
                    elif self.single_click:
                        action='single'
                    else:
                        self.clicks+=1
                        if self.clicks==3:
                            action='triple';self.clicks=0
                        else:self.pending=self.changed
                self.pressed=None
        if self.stable==0 and raw==0 and self.pressed is not None and not self.long_fired:
            if time.ticks_diff(now,self.pressed)>=700:
                action='long';self.long_fired=True
        if action=='long':
            self.clicks=0;self.pending=None
        if self.pending is not None and time.ticks_diff(now,self.pending)>=320:
            # Give the next down-edge within the window time to debounce.
            if not (raw==0 and time.ticks_diff(self.changed,self.pending)<=320):
                action='single' if self.clicks==1 else 'double'
                self.pending=None;self.clicks=0
        return action

    def idle(self):
        return self.raw==1 and self.stable==1 and self.pressed is None and self.pending is None


class Buttons:
    """Arbitrate a joint gesture before either switch changes a setting."""
    def __init__(self, first, second, now):
        self.first=Button(first,now)
        self.second=Button(second,now,single_click=True)
        self.chord_at=None
        self.chord_end=None;self.chord_fired=False

    def poll(self, first, second, now):
        a=self.first.poll(first,now)
        b=self.second.poll(second,now)
        if self.chord_at is not None:
            event=None
            # Remember the first validated release; holding only one switch
            # after a brief overlap must not turn into a joint hold.
            for button in (self.first,self.second):
                if button.stable==1 and (self.chord_end is None or
                        time.ticks_diff(button.changed,self.chord_end)<0):
                    self.chord_end=button.changed
            end=now if self.chord_end is None else self.chord_end
            if (not self.chord_fired and time.ticks_diff(end,self.chord_at)>=700
                    and (self.chord_end is not None or first==second==0)):
                self.chord_fired=True;event='easter'
            # Keep swallowing events until BOTH switches are stably released.
            if first==second==self.first.stable==self.second.stable==1:
                # Classify the raw release edge, excluding debounce latency.
                released=(self.first.changed if time.ticks_diff(self.first.changed,self.second.changed)>0
                          else self.second.changed)
                short=not self.chord_fired and time.ticks_diff(released,self.chord_at)<700
                self.first=Button(1,now)
                self.second=Button(1,now,single_click=True)
                self.chord_at=None
                self.chord_end=None;self.chord_fired=False
                return None,None,'attention' if short else event
            return None,None,event
        left,right=self.first.pressed,self.second.pressed
        # Use validated levels: the first raw release may coincide with the
        # second debounced press after a genuine short overlap.
        if (self.first.stable==self.second.stable==0
                and left is not None and right is not None
                and abs(time.ticks_diff(left,right))<=160):
            self.chord_at=left if time.ticks_diff(left,right)<=0 else right
            return None,None,None
        return a,b,None

    def idle(self):
        return self.chord_at is None and self.first.idle() and self.second.idle()


class Demo:
    """Temporary selections. Character transitions through HAL are direct."""
    def __init__(self, eye, selection=None):
        self.original=((eye.style,eye.mood,eye.pupil_kind) if selection is None
                       else (selection[0],selection[1],selection[3]))
        self.index=0;self.elapsed=0;self.phase=0

    def advance(self, eye, index):
        self.index=index
        style,mood,kind=self.original
        eye.set_pupil_kind(kind+index)
        group=index//CHARACTER_COUNT
        eye.set_mood(mood+group)
        style=(style+group)%3
        if eye.style!=style:eye.set_style(style)

    def step(self, dt, eye):
        self.elapsed+=min(200,max(0,dt))
        if self.phase==0:
            if self.elapsed>=8000:
                index=(self.index+1)%(CHARACTER_COUNT*len(MOOD_NAMES)*3)
                self.elapsed=0
                if HAL9000 in (eye.pupil_kind,(self.original[2]+index)%CHARACTER_COUNT):
                    self.advance(eye,index)
                else:
                    self.phase=1
            return 0
        if self.phase==1:
            blink=min(1,self.elapsed/160)
            if blink==1:self.phase=2;self.elapsed=0
            return blink
        if self.phase==2:
            self.advance(eye,(self.index+1)%(CHARACTER_COUNT*len(MOOD_NAMES)*3))
            self.phase=3;self.elapsed=0
            return 1
        blink=max(0,1-self.elapsed/240)
        if blink==0:self.phase=0;self.elapsed=0
        return blink

    def restore(self, eye):
        style,mood,kind=self.original
        eye.set_pupil_kind(kind);eye.set_mood(mood)
        if eye.style!=style:eye.set_style(style)


class Transition:
    """One latest selection; no queue of obsolete intermediate characters."""
    def __init__(self, eye):
        self.target=(eye.style,eye.mood,eye.pupil_kind)
        self.phase=0;self.elapsed=0;self.blink=0;self.start_blink=0
        self.mood_mix=None;self.mood_start=None;self.mood_elapsed=0

    @property
    def switching(self):
        return self.phase!=0

    def apply_target(self, eye):
        style,mood,kind=self.target
        eye.set_pupil_kind(kind);eye.set_mood(mood)
        if eye.style!=style:eye.set_style(style)
        self.mood_mix=None;self.mood_start=None
        gc.collect()

    def request(self, eye, selection, expression=None, blink=0):
        self.target=(selection[0],selection[1],selection[3])
        if (eye.style,eye.pupil_kind)!=(self.target[0],self.target[2]) or self.switching:
            if HAL9000 in (eye.pupil_kind,self.target[2]):
                self.apply_target(eye)
                self.phase=0;self.elapsed=0;self.blink=0;self.start_blink=0
            elif self.phase not in (1,2):
                self.phase=1;self.elapsed=0;self.start_blink=max(self.blink,blink)
        elif eye.mood!=self.target[1]:
            if eye.pupil_kind==HAL9000:
                eye.set_mood(self.target[1])
                return
            if self.mood_mix is None:
                target,blend=expression if expression is not None else (eye.mood,0)
                self.mood_mix=tuple((1-blend)*(i==eye.mood)+blend*(i==target) for i in range(4))
            self.mood_start=self.mood_mix;self.mood_elapsed=0
            eye.set_mood(self.target[1])

    def step(self, dt, eye):
        dt=min(200,max(0,dt))
        if self.mood_mix is not None:
            self.mood_elapsed+=dt
            t=min(1,self.mood_elapsed/360);t=t*t*(3-2*t)
            self.mood_mix=(None if t==1 else tuple(a*(1-t)+(i==eye.mood)*t
                                                for i,a in enumerate(self.mood_start)))
        if not self.phase:return 0
        self.elapsed+=dt
        if self.phase==1:
            t=min(1,self.elapsed/160);t=t*t*(3-2*t)
            self.blink=self.start_blink+(1-self.start_blink)*t
            if self.blink==1:self.phase=2;self.elapsed=0
        elif self.phase==2:
            self.apply_target(eye)
            self.phase=3;self.elapsed=0;self.blink=1
        else:
            t=min(1,self.elapsed/200);t=t*t*(3-2*t)
            self.blink=1-t
            if self.blink==0:self.phase=0;self.elapsed=0
        return self.blink


def run():
    bl_pin=Pin(7,Pin.OUT,value=1 if BACKLIGHT_ACTIVE_LOW else 0)
    freq(CPU_HZ, PERIPHERAL_HZ)
    backlight=PWM(bl_pin,freq=1000,duty_u16=65535 if BACKLIGHT_ACTIVE_LOW else 0)
    led=NeoPixel(Pin(16,Pin.OUT),1)
    led[0]=(0,0,0);led.write()
    switch=Pin(26,Pin.IN,Pin.PULL_UP)
    character_switch=Pin(27,Pin.IN,Pin.PULL_UP)
    display=Display()
    eye=Eye()
    saved=selected=load_settings()
    style,mood,brightness,pupil_kind=saved
    if style:eye.set_style(style)
    eye.set_mood(mood)
    eye.set_pupil_kind(pupil_kind)
    set_brightness(backlight,BRIGHTNESS_LEVELS[brightness])
    if switch.value()==0:
        for colour in ((255,0,0),(0,255,0),(0,0,255),(255,255,255),(0,0,0)):
            eye.fb.fill(rgb(*colour));display.show(eye.buffer);time.sleep_ms(700)
        eye.fb.fill(0)
        eye.fb.rect(0,0,160,80,rgb(255,255,255))
        eye.fb.text('SAO EYE A3',20,35,rgb(255,255,255))
        display.show(eye.buffer);time.sleep_ms(1500)
    gc.collect()
    previous=time.ticks_ms()
    controls=Buttons(switch.value(),character_switch.value(),previous)
    identity=unique_id()
    motion=Motion(identity)
    transition=Transition(eye)
    demo=None
    pending_gesture=None;pending_pokes=0
    dirty_at=None;label_at=None;label='';last_frame=None;visible_blink=0
    last_render_at = None
    was_animating = False
    while True:
        now=time.ticks_ms()
        dt=time.ticks_diff(now,previous)
        action,character_action,gesture=controls.poll(switch.value(),character_switch.value(),now)
        was_demo=demo is not None
        visible_expression=motion.expression
        if action or character_action or gesture:
            if demo is not None:
                demo=None
            motion.cancel_escape()
            motion.cancel_story()
        if action=='long':
            brightness=(brightness+1)%len(BRIGHTNESS_LEVELS)
            set_brightness(backlight,BRIGHTNESS_LEVELS[brightness])
            label='LIGHT %d%%'%BRIGHTNESS_LEVELS[brightness]
        elif action=='single':
            style=(style+1)%3
            label=(HAL_PALETTE_NAMES if pupil_kind==HAL9000 else PALETTE_NAMES)[style]
        elif action=='double':
            mood=(mood+1)%4
            label=MOOD_NAMES[mood]
        if action=='triple' or character_action=='single':
            pupil_kind=(pupil_kind+1)%CHARACTER_COUNT
            label=PUPIL_NAMES[pupil_kind]
        if action or character_action=='single':
            selected=(style,mood,brightness,pupil_kind)
            dirty_at=now;label_at=now
        if action or character_action or (was_demo and gesture):
            transition.request(eye,selected,visible_expression,visible_blink)
            pending_gesture=None;pending_pokes=0
        if character_action=='long':
            if not was_demo:demo=Demo(eye,selected)
            label_at=None
        if gesture=='attention':
            pending_pokes=min(3,pending_pokes+1) if pending_gesture=='attention' else 1
            pending_gesture='attention'
            label_at=None
        elif gesture=='easter':
            pending_gesture='easter';pending_pokes=0
            label_at=None
        manual_blink=transition.step(dt,eye)
        demo_blink=demo.step(dt,eye) if demo is not None and not transition.switching else 0
        if pending_gesture and not transition.switching:
            motion.step(0,eye.mood,eye.pupil_kind)
            if pending_gesture=='attention':
                for _ in range(pending_pokes):motion.attend()
            else:motion.escape()
            pending_gesture=None;pending_pokes=0
        frame=motion.step(dt,eye.mood,eye.pupil_kind)
        if demo_blink or manual_blink:frame=frame[:2]+(max(frame[2],demo_blink,manual_blink),frame[3])
        visible_blink=frame[2]
        previous=now
        label_expired = label_at is not None and time.ticks_diff(now, label_at) >= 1000
        if label_expired:
            label_at=None
        visible_label=('DEMO '+PUPIL_NAMES[eye.pupil_kind] if demo is not None
                       else label if label_at is not None else '')
        animating = ((demo is not None and demo.phase != 0) or transition.switching
                     or transition.mood_mix is not None
                     or motion.scene is not None or motion.move_ms > 0
                     or motion.blink_ms is not None or visible_blink > 0)
        # Include the final pose when a movement or transition ends this tick.
        active_frame = animating or was_animating or action or character_action or gesture or label_expired
        was_animating = animating
        if (active_frame or last_render_at is None
                or time.ticks_diff(now, last_render_at) >= FIXATION_FRAME_MS):
            state=(int(frame[0]),int(frame[1]),frame[2],int(frame[3]),
                   eye.style,eye.mood,eye.pupil_kind,visible_label,motion.expression,motion.alien,
                   motion.iris_offsets,motion.caption,transition.mood_mix,motion.prop,PERSPECTIVE_STRENGTH)
            if state!=last_frame:
                eye.render(*frame,expression=motion.expression,alien=motion.alien,
                           iris_offsets=motion.iris_offsets,depth=PERSPECTIVE_STRENGTH,
                           mood_mix=transition.mood_mix,prop=motion.prop)
                if visible_label:
                    colour=rgb(200,200,200)
                    if eye.pupil_kind==HAL9000:
                        # The label stays in the margin so it cannot shave off the bezel.
                        for line,word in enumerate(visible_label.split()):
                            eye.fb.text(word,2,1+8*line,colour)
                    else:
                        eye.fb.rect(0,0,160,10,0,True)
                        eye.fb.text(visible_label,3,1,colour)
                if motion.caption:
                    eye.fb.rect(12,32,136,16,0,True)
                    eye.fb.text(motion.caption,20,36,rgb(220,230,220))
                display.show_changed(eye.buffer)
                last_frame = state
                last_render_at = now
        if dirty_at is not None and controls.idle() and time.ticks_diff(now,dirty_at)>=3000:
            if selected!=saved and save_settings(selected):saved=selected
            # Retry after another deliberate user change, not every frame on failure.
            dirty_at=None
        wait=FRAME_MS-time.ticks_diff(time.ticks_ms(),now)
        if wait>0:time.sleep_ms(wait)


if __name__=='__main__':
    run()
