#!/usr/bin/env python3
"""Personality-r2: temporary shows, control arbitration and persistence."""
import argparse
import hashlib
import json
import random
from pathlib import Path
from unittest.mock import patch

import test_firmware as t
from eye import Motion

R=Path(__file__).resolve().parents[1]


def check_long_chord():
    cases=[
        (((80,0),(1200,1)),((120,0),(1280,1)),['easter']),
        (((80,0),(760,1)),((80,0),(760,1)),['attention']),
        (((80,0),(800,1)),((80,0),(800,1)),['easter']),
        # Releasing one early and holding only the other is not a joint hold.
        (((80,0),(240,1)),((120,0),(1280,1)),[]),
        (((80,0),(1200,1),(1440,0),(1600,1)),
         ((80,0),(1200,1),(1440,0),(1600,1)),['easter','attention']),
    ]
    for wrap in (0,t.TICKS_PERIOD-400):
        for left,right,want in cases:
            buttons=t.main.Buttons(1,1,wrap);got=[]
            for ms in range(0,2100,40):
                levels=[]
                for events in (left,right):
                    levels.append(next((v for at,v in reversed(events) if ms>=at),1))
                a,b,event=buttons.poll(*levels,(wrap+ms)%t.TICKS_PERIOD)
                assert not a and not b,'a chord leaked a setting change'
                if event:got.append(event)
            assert got==want,(left,right,got,want)
            assert buttons.idle()


def check_demo_cycle_and_closed_switch():
    assert hasattr(t.main,'Demo'),'autodemo is missing'
    eye=t.Eye();eye.set_style(2);eye.set_mood(3);eye.set_pupil_kind(4)
    original=(eye.style,eye.mood,eye.pupil_kind)
    demo=t.main.Demo(eye);seen={original};last=original;previous_blink=0
    for _ in range(72*230):
        blink=demo.step(40,eye)
        current=(eye.style,eye.mood,eye.pupil_kind)
        if current!=last:
            if t.HAL9000 in (last[2],current[2]):
                assert previous_blink==blink==0,'demo blinked on a HAL switch'
            else:
                assert previous_blink==blink==1,'selection changes before closed lids were displayed'
            seen.add(current)
        if current[2]==t.HAL9000:
            assert blink==0
        assert 0<=blink<=1
        last=current;previous_blink=blink
    assert len(seen)==72,'demo does not cover all character/mood/colour combinations'
    demo.restore(eye)
    assert (eye.style,eye.mood,eye.pupil_kind)==original,'demo did not restore the selection'


def observed_scenario(**kwargs):
    frames=[];writes=[]
    render=t.Eye.render
    save=t.main.save_settings
    def observe_render(self,*args,**kw):
        frames.append((t.hw.now_us//1000-t.hw.loop_start,self.style,self.mood,self.pupil_kind,kw))
        return render(self,*args,**kw)
    def observe_save(values):
        writes.append(tuple(values))
        return save(values)
    with patch.object(t.Eye,'render',observe_render),patch.object(t.main,'save_settings',observe_save):
        sim=t.scenario(**kwargs)
    return sim,frames,writes


def check_demo_persistence_and_exit():
    assert hasattr(t.main,'Demo'),'autodemo is missing'
    settings=dict(v=2,style=2,mood=3,brightness=0,pupil_kind=4)
    # Enter, let the displayed character change, then toggle off. No writes.
    events=((80,0),(1200,1),(10000,0),(11200,1))
    sim,frames,writes=observed_scenario(settings=settings,events2=events,frames=300,wrap=True)
    assert any(f[3]!=4 for f in frames),'demo never advanced'
    assert frames[-1][1:4]==(2,3,4),'toggle did not restore the original character'
    assert not writes and json.loads(sim.saved)==settings
    assert sim.pwms[0].values==[0,16383],'demo changed backlight'
    # A normal click exits, restores, then applies exactly once to that selection.
    sim,frames,writes=observed_scenario(settings=settings,
        events2=((80,0),(1200,1),(10000,0),(10160,1)),frames=350)
    assert frames[-1][1:4]==(2,3,t.HAL9000)
    assert writes==[(2,3,0,t.HAL9000)],'demo persisted a temporary selection or lost the manual command'
    # A dirty manual colour selection must still save while demo is running.
    sim,frames,writes=observed_scenario(events=((80,0),(200,1)),
        events2=((900,0),(1900,1)),frames=330)
    assert writes==[(1,0,1,0)],'a pending manual save was lost or polluted by demo'
    assert json.loads(sim.saved)==dict(v=2,style=1,mood=0,brightness=1,pupil_kind=0)


def check_easter_render_and_recovery():
    assert hasattr(Motion,'escape'),'easter animation is missing'
    eye=t.Eye()
    for kind in range(len(t.PUPIL_NAMES)):
        eye.set_pupil_kind(kind)
        if kind==t.HAL9000:
            motion=Motion();motion.step(0,0,kind);motion.escape()
            pulses=0;last=11
            for _ in range(100):
                pose=motion.step(40,0,kind)
                assert pose[:3]==(0,0,0) and motion.iris_offsets is None and not motion.caption
                pulses+=last<=11<pose[3]
                last=pose[3]
            assert pulses==2 and last==11
            continue
        # Both directions put every iris completely off-screen, leaving the same sclera.
        empty=bytes(eye.render(iris_offsets=(128,128,128)))
        assert empty==bytes(eye.render(iris_offsets=(-128,-128,-128)))
        assert empty!=bytes(eye.render()),'iris did not leave the eye'
        for mood in range(4):
            motion=Motion();motion.step(40,mood,kind);motion.escape()
            states=[]
            for _ in range(170):
                pose=motion.step(40,mood,kind)
                states.append((pose,motion.iris_offsets,motion.caption))
            assert any(s[2]=='WHERE IS MY EYE?' for s in states)
            assert any(s[1]==(128,128,128) for s in states)
            if kind==3:
                assert any(s[1]==(0,0,128) for s in states),'third iris does not lag behind'
            assert any(s[0][2]==1 for s in states),'easter return skipped closed lids'
            assert motion.egg_ms is None and motion.iris_offsets is None and not motion.caption
            assert motion.mood==mood and motion.character==kind
        for dt in (110,200,2000):
            motion=Motion();motion.step(0,0,kind);motion.escape()
            closed=False
            for _ in range(80):
                pose=motion.step(dt,0,kind);closed|=pose[2]==1
            assert closed and motion.egg_ms is None,'stalled frame broke easter recovery'
    eye.set_pupil_kind(4);eye.set_mood(3)
    assert not any(eye.render(blink=1,iris_offsets=(12,40,128)))


def check_main_easter_and_interruptions():
    assert hasattr(Motion,'escape'),'easter animation is missing'
    events=((80,0),(1200,1))
    sim,frames,writes=observed_scenario(events=events,events2=events,frames=190,wrap=True)
    assert any(f[4].get('iris_offsets') for f in frames),'joint hold had no animation'
    assert frames[-1][4].get('iris_offsets') is None,'easter did not finish in the main loop'
    assert not writes and sim.saved is None and sim.pwms[0].values==[0,32767]
    assert all(39<=b['at']-a['at']<=41 for a,b in zip(sim.frames,sim.frames[1:]))
    # Every normal single-button action can interrupt the clip.
    for left,right,want in (
        (events+((2000,0),(2160,1)),events,(1,0,1,0)),
        (events,events+((2000,0),(2160,1)),(0,0,1,1)),
        (events+((2000,0),(2800,1)),events,(0,0,2,0)),
    ):
        sim,frames,writes=observed_scenario(events=left,events2=right,frames=170)
        assert writes==[want],(writes,want)
        assert all(f[4].get('iris_offsets') is None for f in frames if f[0]>=3000)
    # Starting the egg inside demo first restores the user's selected character.
    settings=dict(v=2,style=2,mood=2,brightness=2,pupil_kind=4)
    sim,frames,writes=observed_scenario(settings=settings,
        events=((10000,0),(11200,1)),
        events2=((80,0),(1200,1),(10000,0),(11200,1)),frames=430)
    eggs=[f for f in frames if f[4].get('iris_offsets') is not None]
    assert eggs and all(f[1:4]==(2,2,4) for f in eggs)
    assert frames[-1][1:4]==(2,2,4) and not writes


def check_show_cache_invalidation():
    class ControlledMotion(t.main.Motion):
        def __init__(self,*args):
            super().__init__(*args);self.count=0
        def step(self,*args):
            self.count+=1
            self.iris_offsets=(128,128,128) if 10<=self.count<30 else None
            self.caption='WHERE IS MY EYE?' if 20<=self.count<30 else ''
            return (0,0,0,11)
    with patch.object(t.main,'Motion',ControlledMotion):
        sim=t.scenario(frames=40)
    assert len(sim.transfers)==4,'cache misses offset/text changes or resends identical frames'
    assert len({f['data'] for f in sim.frames})==3


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='append')
    parser.add_argument('--output',type=Path,default=R/'validation/firmware-shows-check.json')
    args=parser.parse_args()
    checks={k.removeprefix('check_'):v for k,v in tuple(globals().items()) if k.startswith('check_')}
    results=[]
    for name in args.check or checks:
        try:
            checks[name]();result={'check':name,'status':'PASS'}
        except (AssertionError,AttributeError,TypeError,ValueError) as error:
            result={'check':name,'status':'FAIL','reason':str(error)}
        results.append(result);print(json.dumps(result),flush=True)
    report={'status':'PASS' if all(r['status']=='PASS' for r in results) else 'FAIL',
            'checks':results,'device_measured':False,
            'firmware_sha256':{p.relative_to(R).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                               for p in sorted((R/'firmware').glob('*.py'))}}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2)+'\n')
    raise SystemExit(report['status']!='PASS')
