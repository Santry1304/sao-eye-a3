#!/usr/bin/env python3
"""Personality-r1: real control/motion/render integration on the desktop model."""
import argparse
import hashlib
import json
import math
import random
from pathlib import Path
from unittest.mock import patch

import test_firmware as t
from eye import Motion, ALIEN_CENTERS

R = Path(__file__).resolve().parents[1]


def check_joint_clicks():
    # A chord must consume both constituent clicks/holds, even with staggered
    # edges, switch bounce or the wrapping MicroPython clock.
    assert hasattr(t.main, 'Buttons'), 'joint-button arbitration is missing'
    cases = [
        (((80,0),(240,1)), ((80,0),(240,1)), [(None,None,'attention')]),
        (((80,0),(240,1)), ((160,0),(320,1)), [(None,None,'attention')]),
        (((160,0),(320,1)), ((80,0),(240,1)), [(None,None,'attention')]),
        (((80,0),(200,1)), ((160,0),(280,1)), [(None,None,'attention')]),
        (((160,0),(280,1)), ((80,0),(200,1)), [(None,None,'attention')]),
        (((80,0),(280,1)), ((240,0),(400,1)), [(None,None,'attention')]),
        (((240,0),(400,1)), ((80,0),(280,1)), [(None,None,'attention')]),
        (((80,0),(200,1)), ((200,0),(320,1)),
         [(None,'single',None),('single',None,None)]),
        (((80,0),(1200,1)), ((120,0),(1280,1)), [(None,None,'easter')]),
        (((80,0),(760,1)), ((80,0),(760,1)), [(None,None,'attention')]),
        (((80,0),(800,1)), ((80,0),(800,1)), [(None,None,'easter')]),
        (((80,0),(120,1)), ((80,0),(120,1)), []),
        (((80,0),(240,1),(600,0),(760,1)), ((120,0),(320,1)),
         [(None,None,'attention'),('single',None,None)]),
        (((80,0),(1200,1)), ((500,0),(650,1)),
         [(None,'single',None),('long',None,None)]),
    ]
    for offset in (0, t.TICKS_PERIOD-180):
        for left,right,want in cases:
            buttons=t.main.Buttons(1,1,offset)
            got=[]
            for ms in range(0,1800,40):
                raw=[]
                for events in (left,right):
                    value=1
                    for at,state in events:
                        if ms>=at:value=state
                    raw.append(value)
                result=buttons.poll(*raw,(offset+ms)%t.TICKS_PERIOD)
                if any(result):got.append(result)
            assert got==want,(left,right,got,want)
            assert buttons.idle()
        buttons=t.main.Buttons(0,0,offset)
        assert all(not any(buttons.poll(1,1,(offset+ms)%t.TICKS_PERIOD))
                   for ms in range(0,1000,40)), 'boot hold leaked into a reaction'


def check_character_motion():
    assert hasattr(Motion,'attend'), 'character-aware motion is missing'
    traces=[]
    for kind in range(len(t.PUPIL_NAMES)):
        random.seed(29)
        motion=Motion()
        frames=[motion.step(40,0,kind) for _ in range(600)]
        traces.append(tuple((round(x),round(y),round(b,2),round(p)) for x,y,b,p in frames))
        assert all(-25<=x<=25 and -5<=y<=5 and 0<=b<=1 and 8<=p<=14 for x,y,b,p in frames)
        if kind==t.HAL9000:
            assert all(x==y==b==0 for x,y,b,_ in frames), 'HAL lens must stay fixed'
            assert any(p>11 for _,_,_,p in frames), 'HAL needs a brief idle pulse'
        else:
            assert any(f[2]==1 for f in frames), 'character stopped blinking'
        if kind==2:
            assert max(f[3] for f in frames)-min(f[3] for f in frames)>=4, 'robot never hunts for focus'
        if kind==4:
            changes=[b[0]-a[0] for a,b in zip(frames,frames[1:]) if abs(b[0]-a[0])>.1]
            assert any(dx>0 for dx in changes) and any(dx<-4 for dx in changes), 'reading never returns to the start'
    assert len(set(traces))==6, 'characters share the same motion'


def check_attention_memory_and_recovery():
    assert hasattr(Motion,'attend'), 'attention reaction is missing'
    for kind in range(len(t.PUPIL_NAMES)):
        for mood in range(4):
            random.seed(4);motion=Motion();motion.step(40,mood,kind)
            assert motion.attend()==1
            first=[motion.step(40,mood,kind) for _ in range(15)]
            assert any(abs(f[0])<1 for f in first), 'attention does not face the viewer'
            assert motion.attend()==2
            for _ in range(5):motion.step(40,mood,kind)
            assert motion.attend()==3 and motion.attend()==3, 'annoyance is not bounded'
            angry=[]
            for _ in range(65):
                pose=motion.step(40,mood,kind)
                angry.append((pose,motion.expression))
            if kind==t.HAL9000:
                assert all(pose[:3]==(0,0,0) for pose,_ in angry)
                assert any(pose[3]>11 for pose,_ in angry)
            else:
                assert any(pose[2]==1 for pose,expression in angry), 'persistent poking does not close the eye'
                assert any(expression and expression[0]==3 and expression[1]>.5 for pose,expression in angry)
            for _ in range(400):motion.step(40,mood,kind)
            assert motion.attend()==1, 'irritation did not decay during quiet time'
            for _ in range(100):motion.step(40,mood,kind)
            assert motion.expression is None, 'reaction left an expression stuck on screen'
            assert motion.mood==mood, 'reaction changed the selected mood'


def check_interruption_and_slow_frames():
    assert hasattr(Motion,'attend'), 'attention reaction is missing'
    for dt in (40,110,200):
        for kind in range(len(t.PUPIL_NAMES)):
            motion=Motion();motion.step(dt,0,kind)
            motion.attend();motion.attend();motion.attend()
            frames=[motion.step(dt,0,kind) for _ in range(5000//dt)]
            if kind==t.HAL9000:
                assert any(p[3]>11 for p in frames)
            else:
                assert any(p[2]==1 for p in frames), 'slow frames skip full closure'
            motion.attend()
            motion.step(dt,2,(kind+1)%len(t.PUPIL_NAMES))
            assert motion.expression is None, 'manual character change did not cancel the reaction'


def check_expression_and_alien_render():
    eye=t.Eye()
    plain=bytes(eye.render())
    mid=bytes(eye.render(expression=(3,.5)))
    angry=bytes(eye.render(expression=(3,1)))
    assert len({plain,mid,angry})==3, 'expression does not interpolate'
    eye.set_mood(3)
    assert bytes(eye.render())==angry, 'full temporary expression differs from the selected one'
    for mood in range(4):
        eye.set_mood(mood)
        assert not any(eye.render(blink=1,expression=(3,.75))), 'expression leaks through a closed lid'
        assert eye.mood==mood
    eye.set_mood(0);eye.set_pupil_kind(3)
    motion=Motion();seen=set()
    for _ in range(300):
        pose=motion.step(40,0,3)
        state=motion.alien
        assert state is not None and len(state)==3
        seen.add(state)
        centers=[(x+dx,y+dy) for (x,y),(dx,dy,p) in zip(ALIEN_CENTERS,state)]
        for i in range(3):
            for j in range(i):
                assert math.dist(centers[i],centers[j])>31, 'alien irises overlap'
    assert len(seen)>6 and any(len({v[2] for v in s})>1 for s in seen), 'alien irises are not independent'
    a=bytes(eye.render(alien=((0,0,8),(0,0,8),(0,0,8))))
    b=bytes(eye.render(alien=((2,1,14),(-2,-1,11),(0,0,8))))
    assert a!=b, 'renderer ignored independent irises'
    assert not any(eye.render(blink=1,alien=((2,1,14),(-2,-1,11),(0,0,8))))


def check_main_reaction_no_settings_writes():
    events=((80,0),(240,1),(800,0),(960,1),(1440,0),(1600,1))
    assert hasattr(t.main.Motion,'attend'), 'attention reaction is missing'
    plain=t.scenario(frames=170)
    reacted=t.scenario(events=events,events2=events,frames=170,wrap=True)
    assert reacted.saved is None, 'a temporary reaction wrote persistent settings'
    assert reacted.pwms[0].values==[0,32767], 'joint click changed brightness'
    assert set(t.styles(reacted))=={0}, 'joint click changed colour'
    assert any(a['data']!=b['data'] for a,b in zip(plain.frames,reacted.frames)), 'joint click had no visible effect'
    assert all(39<=b['at']-a['at']<=41 for a,b in zip(reacted.frames,reacted.frames[1:])), 'reaction blocks the main loop'
    for first,second in ((((80,0),(200,1)),((160,0),(280,1))),
                         (((160,0),(280,1)),((80,0),(200,1)))):
        overlap=t.scenario(events=first,events2=second,frames=110,wrap=True)
        assert overlap.saved is None, 'staggered joint click persisted colour/character'
        assert set(t.styles(overlap))=={0}


def check_auxiliary_frame_invalidation():
    # Supply controlled render inputs while exercising the real main loop,
    # renderer and SPI sink: excluding either new field must lose an image.
    class ControlledMotion(t.main.Motion):
        def __init__(self,*args):
            super().__init__(*args);self.count=0
        def step(self,*args):
            self.count+=1
            self.expression=(3,.75) if self.count>=11 else None
            self.alien=((2,1,14),(-2,-1,8),(0,0,11)) if self.count>=21 else None
            return (0,0,0,11)
    with patch.object(t.main,'Motion',ControlledMotion):
        sim=t.scenario(settings={'v':2,'style':0,'mood':0,'brightness':1,'pupil_kind':3},frames=40)
    assert len(sim.transfers)==3, 'expression/iris changes were skipped or unchanged frames were resent'
    assert len({f['data'] for f in sim.frames})==3


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='append')
    parser.add_argument('--output',type=Path,default=R/'validation/firmware-personality-check.json')
    args=parser.parse_args()
    checks={k.removeprefix('check_'):v for k,v in tuple(globals().items()) if k.startswith('check_')}
    results=[]
    for name in args.check or checks:
        try:
            checks[name]()
            result={'check':name,'status':'PASS'}
        except (AssertionError,AttributeError,TypeError,ValueError) as error:
            result={'check':name,'status':'FAIL','reason':str(error)}
        results.append(result);print(json.dumps(result))
    report={'status':'PASS' if all(r['status']=='PASS' for r in results) else 'FAIL',
            'checks':results,'device_measured':False,'method':'actual firmware under desktop hardware/framebuf models',
            'firmware_sha256':{p.relative_to(R).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                               for p in sorted((R/'firmware').glob('*.py'))}}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2)+'\n')
    raise SystemExit(report['status']!='PASS')
