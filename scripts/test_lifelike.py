#!/usr/bin/env python3
"""Personality-r3: identity, manual transitions, projection and rare stories."""
import argparse
import hashlib
import json
import math
import random
from pathlib import Path
from unittest.mock import patch
import test_firmware as t
from eye import Motion

R=Path(__file__).resolve().parents[1]


def check_identity_temperament():
    assert hasattr(Motion,'temperament'),'persistent temperament is missing'
    profiles=[];traces=[]
    for n in range(5):
        uid=('santry-board-%d'%n).encode()
        random.seed(27);a=Motion(uid)
        first=[a.step(40,0,0) for _ in range(500)]
        random.seed(27);b=Motion(uid)
        second=[b.step(40,0,0) for _ in range(500)]
        assert first==second and a.traits==b.traits,'reboot changes the temperament'
        assert all(.65<=v<=1.55 for v in a.traits)
        profiles.append(a.traits);traces.append(first)
    assert len(set(profiles))==5
    assert all(traces[0]!=x for x in traces[1:]),'different boards move identically'
    for kind in range(len(t.PUPIL_NAMES)):
        for mood in range(4):
            motion=Motion(b'worst-case-test');motion.attend()
            poses=[motion.step(200,mood,kind) for _ in range(100)]
            assert all(-25<=x<=25 and -5<=y<=5 and 0<=b<=1 and 8<=p<=14 for x,y,b,p in poses)


def check_transition_closure_and_retarget():
    assert hasattr(t.main,'Transition'),'manual transitions are missing'
    eye=t.Eye();transition=t.main.Transition(eye)
    transition.request(eye,(0,0,1,1))
    last=(eye.style,eye.pupil_kind);closed=0
    for i in range(40):
        if i==2:transition.request(eye,(1,0,1,2))
        if i==8:transition.request(eye,(2,0,1,3))
        blink=transition.step(40,eye)
        current=(eye.style,eye.pupil_kind)
        if current!=last:
            assert blink==closed==1,'manual image changed before a closed frame'
        last=current;closed=blink
    assert (eye.style,eye.pupil_kind)==(2,3) and not transition.switching
    for dt in (110,200,2000):
        transition.request(eye,(0,0,1,0));previous=0
        old=eye.pupil_kind
        for _ in range(12):
            blink=transition.step(dt,eye)
            if eye.pupil_kind!=old:assert previous==blink==1
            old=eye.pupil_kind;previous=blink
        assert not transition.switching


def check_mood_morph():
    assert hasattr(t.main,'Transition'),'manual mood morph is missing'
    eye=t.Eye();transition=t.main.Transition(eye)
    for target in (2,3,1,0):
        old=eye.mood
        transition.request(eye,(0,target,1,0))
        images=[];mixes=[]
        for _ in range(15):
            transition.step(40,eye)
            mix=transition.mood_mix
            if mix is not None:
                assert abs(sum(mix)-1)<1e-6 and min(mix)>=0
                mixes.append(mix)
            images.append(bytes(eye.render(mood_mix=mix)))
        assert len(set(images))>=4,'mood jumps immediately'
        assert mixes and mixes[0][old]>.7 and transition.mood_mix is None
        assert eye.mood==target and images[-1]==bytes(eye.render())
    transition.request(eye,(0,2,1,0));transition.step(120,eye)
    before=transition.mood_mix
    transition.request(eye,(0,3,1,0))
    assert transition.mood_mix==before,'rapid mood change discards the visible blend'
    assert not any(eye.render(blink=1,mood_mix=before))


def check_main_selection_and_identity():
    assert hasattr(t.main,'Transition'),'manual transitions are missing'
    frames=[];ids=[]
    render=t.Eye.render;motion=t.main.Motion
    class Observed(motion):
        def __init__(self,identity=None):
            ids.append(identity);super().__init__(identity)
    def observe(self,*args,**kwargs):
        frames.append((self.style,self.mood,self.pupil_kind,args,kwargs))
        return render(self,*args,**kwargs)
    with patch.object(t.main,'unique_id',return_value=b'santry-device'),patch.object(t.main,'Motion',Observed),patch.object(t.Eye,'render',observe):
        sim=t.scenario(events2=((80,0),(200,1),(280,0),(400,1),(480,0),(600,1)),frames=130,wrap=True)
    assert ids and all(v==b'santry-device' for v in ids)
    assert json.loads(sim.saved)['pupil_kind']==3,'rapid clicks were counted from the displayed old character'
    for a,b in zip(frames,frames[1:]):
        if (a[0],a[2])!=(b[0],b[2]):assert a[3][2]==b[3][2]==1
    assert frames[-1][2]==3 and sim.pwms[0].values==[0,32767]


def check_projection_and_clipping():
    eye=t.Eye()
    assert hasattr(eye,'blit_iris'),'projected texture path is missing'
    # Compare strided native blits with a simple pixel oracle, including off-screen eggs.
    for kind in (0,3):
        eye.set_pupil_kind(kind)
        for width in (48,53,60,64):
            for cx,cy in ((80,40),(-40,40),(205,40),(0,0),(159,79)):
                eye.fb.fill(1234)
                want=bytearray(eye.buffer)
                left=cx-width//2
                for y in range(64):
                    for x in range(width):
                        dx,dy=left+x,cy-32+y
                        colour=eye.iris.pixel(x*64//width,y)
                        if colour and 0<=dx<160 and 0<=dy<80:
                            pos=(dy*160+dx)*2;want[pos]=colour&255;want[pos+1]=colour>>8
                eye.blit_iris(cx,cy,width)
                assert eye.buffer==want,(kind,width,cx,cy)
    for kind in range(5):
        eye.set_pupil_kind(kind)
        center=bytes(eye.render(depth=1))
        assert center==bytes(eye.render(depth=0)),'front view unexpectedly changed'
        assert bytes(eye.render(24,3,depth=1))!=bytes(eye.render(24,3,depth=0))
        assert not any(eye.render(24,3,blink=1,depth=1))
        assert len(eye.buffer)+len(eye.base_bytes)+len(eye.iris_bytes)==59392
    eye.set_pupil_kind(2);eye.render(25,0,depth=1)
    assert eye.fb.pixel(130,40)==eye.base.pixel(130,40),'robot aperture protrudes past its projected disc'


def check_rare_stories():
    assert hasattr(Motion,'story'),'rare stories are missing'
    # The editable choreography remains the specification for packed endpoints.
    m=Motion();m.step(0,0,3);m.story()
    for ms,ease,actors in json.loads((R/'scripts/alien_story.json').read_text()):
        m.story_ms=ms;m._alien_state(0)
        assert m.alien==tuple(tuple(actor) for actor in actors),('packed pose differs',ms)
    for kind in range(5):
        for mood in range(4):
            m=Motion();m.step(0,mood,kind)
            assert m.story_wait>=60000,'story starts too soon after reset'
            m.story()
            props=[];poses=[];aliens=[]
            for _ in range(140):
                poses.append(m.step(40,mood,kind));props.append(m.prop);aliens.append(m.alien)
            assert m.story_ms is None and m.prop is None,'story never clears its decoration'
            assert m.story_wait>60000,'stories can repeat immediately'
            assert m.character==kind and m.mood==mood
            if kind!=3:assert any(p is not None for p in props),'story has no visible event'
            else:assert len(set(a for a in aliens if a))>4,'alien story has no local iris action'
            assert all(-25<=x<=25 and -5<=y<=5 and 0<=b<=1 and 8<=p<=14 for x,y,b,p in poses)
        m=Motion();m.step(0,0,kind);m.story();m.step(400,0,kind)
        m.attend();assert m.story_ms is None and m.prop is None
        m.story();m.escape();assert m.story_ms is None and m.prop is None
        m.cancel_escape();m.story();m.step(40,1,(kind+1)%len(t.PUPIL_NAMES))
        assert m.story_ms is None and m.prop is None
    # A due story actually starts through step(), and its clock saturates during other scenes.
    m=Motion();m.story_wait=0;m.next_blink=5000;m.step(40,0,0)
    assert m.story_ms is not None
    # Look leads the body; neighbours exchange a glance before two nudges.
    # Motion remains independently testable while rendering must honour its poses.
    m=Motion();m.step(0,0,3);m.story()
    eye=t.Eye();eye.set_pupil_kind(3)
    samples=[]
    for _ in range(140):
        pose=m.step(40,0,3)
        if m.story_ms is None:break
        centers=[(x+a[0],y+a[1]) for (x,y),a in zip(((80,24),(58,52),(102,52)),m.alien)]
        samples.append((m.story_ms,m.alien,centers))
        if 400<m.story_ms<4700 and pose[2]==0:
            eye.render(*pose,expression=m.expression,alien=m.alien,depth=1,prop=m.prop)
            for (x,y),actor in zip(centers,m.alien):
                if len(actor)>3:x+=round(actor[3]*actor[5]/64);y+=actor[4]
                # A specular highlight may cross the exact pupil centre.
                dark=sum(eye.fb.pixel(x+dx,y+dy)==t.rgb(8,8,8) for dx in (-1,0,1) for dy in (-1,0,1))
                assert dark>=2,('renderer lost a moving pupil',m.story_ms,actor,(x,y))
            assert min(math.dist(centers[i],centers[j]) for i in range(3) for j in range(i))>=29,'story irises merge'
    acting=[(ms,s,c) for ms,s,c in samples if len(s[2])==6]
    assert any(abs(s[2][0])<=2 and s[2][3]>=2 for ms,s,_ in acting if ms<700),'the pupil never looks before the iris moves'
    glances=[s for ms,s,_ in acting if 1400<=ms<=1720]
    assert any(s[0][0]<=-4 and s[1][0]>=4 and s[0][3]<0 and s[1][4]<0 for s in glances),'the neighbours only move their pupils when exchanging a glance'
    peek=[s for ms,s,_ in acting if 4100<=ms<=4300]
    assert any(s[2][0]>=8 for s in peek),'the furtive peek only moves the pupil'
    assert any(s[0][0]>=5 and s[1][0]>=5 for s in peek),'the neighbours do not turn their whole irises toward the peek'
    assert all(abs(v)<=2 for _,s,_ in acting for a in s for v in a[3:5]),'pupil travel dominates whole-iris acting'
    away=[s for s in samples if 700<=s[0]<=1120]
    assert away and all(s[1][2][0]>=18 for s in away),'distracted iris never visibly looks aside'
    assert all(abs(v[0])<=2 for s in away for v in s[1][:2]),'the other irises move before noticing'
    contacts=[]
    for actor in (1,0):
        contacts.append(next((ms for ms,_,c in samples if ms>1400 and math.dist(c[actor],c[2])<=32),None))
    assert None not in contacts and contacts[0]<contacts[1],'the two irises never deliver separate nudges'
    recoil=[s[2] for ms,s,_ in acting if ms>=contacts[1]]
    assert min(a[2] for a in recoil)<=3,'the second nudge has no startled pupil'
    assert min(a[5] for a in recoil)<=48 and max(a[5] for a in recoil)>=80,'impact has no squash and stretch'
    assert any(a[0]<=-4 for a in recoil),'return has no overshoot'
    assert not any(eye.render(blink=1,alien=acting[0][1],prop=(3,114,42))),'acting or impact is drawn over closed lids'
    assert m.story_ms is None and all(abs(v)<=2 for a in m.alien for v in a[:2]),'story does not return to normal positions'
    for dt in (160,200,2000):
        m=Motion();m.step(0,0,3);m.story();contacts=[None,None];shock=False
        for _ in range(100):
            m.step(dt,0,3)
            if m.story_ms is None:break
            c=[(x+a[0],y+a[1]) for (x,y),a in zip(((80,24),(58,52),(102,52)),m.alien)]
            shock|=m.alien[2][2]<=3
            for i,actor in enumerate((1,0)):
                if m.story_ms>1400 and contacts[i] is None and math.dist(c[actor],c[2])<=32:
                    contacts[i]=m.story_ms
        assert None not in contacts and contacts[0]<contacts[1],('slow frame skipped a nudge',dt,contacts)
        assert shock and m.story_ms is None,('slow frame skipped the reaction or recovery',dt)


def check_story_overlay_cache_and_cancel():
    assert hasattr(Motion,'story'),'rare stories are missing'
    class EarlyStory(t.main.Motion):
        def __init__(self,*args):
            super().__init__(*args);self.story_wait=0
    with patch.object(t.main,'Motion',EarlyStory):
        sim=t.scenario(events=((1000,0),(1120,1)),frames=150)
    assert json.loads(sim.saved)['style']==1,'story blocked a manual command'
    class Controlled(t.main.Motion):
        def __init__(self,*args):super().__init__(*args);self.count=0
        def step(self,*args):
            self.count+=1
            self.prop=(0,132,32) if self.count>=10 else None
            if self.count>=20:self.prop=(0,128,32)
            if self.count>=30:self.prop=None
            return (0,0,0,11)
    with patch.object(t.main,'Motion',Controlled):sim=t.scenario(frames=40)
    assert len(sim.transfers)==4,'a moving or disappearing story prop is absent from the cache key'
    eye=t.Eye()
    assert not any(eye.render(blink=1,prop=(0,80,40),depth=1)),'prop is drawn over closed lids'


def check_demo_restore_and_queued_attention():
    assert hasattr(t.main,'Transition'),'manual transitions are missing'
    frames=[];levels=[]
    render=t.Eye.render;attend=t.main.Motion.attend
    def observe_render(self,*args,**kwargs):
        frames.append((self.style,self.mood,self.pupil_kind,args[2]))
        return render(self,*args,**kwargs)
    def observe_attention(self):
        level=attend(self);levels.append((self.character,level));return level
    gestures=((10000,0),(10160,1),(10300,0),(10460,1))
    settings=dict(v=2,style=2,mood=1,brightness=0,pupil_kind=4)
    with patch.object(t.Eye,'render',observe_render),patch.object(t.main.Motion,'attend',observe_attention):
        sim=t.scenario(settings=settings,events=gestures,
                       events2=((80,0),(1200,1))+gestures,frames=380,wrap=True)
    assert json.loads(sim.saved)==settings and sim.pwms[0].values==[0,16383]
    assert levels==[(4,1),(4,2)],'joint clicks during restore were lost or used the demo character'
    for a,b in zip(frames,frames[1:]):
        if (a[0],a[2])!=(b[0],b[2]):
            if t.HAL9000 in (a[2],b[2]):
                assert b[3]==0,'a HAL transition used blink frames'
            else:
                assert a[3]==b[3]==1,'demo exit changed an open eye'
    assert frames[-1][:3]==(2,1,4)
    # Interrupt Demo's forced blink while natural Motion stays fully open.
    # The next close must start from the visible .75 lid, not Motion.pose's 0.
    lids=[]
    def observe_lid(self,*args,**kwargs):
        lids.append((t.hw.now_us//1000-t.hw.loop_start,args[2]))
        return render(self,*args,**kwargs)
    with patch.object(t.main.Motion,'step',return_value=(0,0,0,11)),patch.object(t.Eye,'render',observe_lid):
        t.scenario(events2=((80,0),(1200,1),(8720,0),(8880,1)),frames=245)
    before=next(b for ms,b in lids if ms==8880)
    after=next(b for ms,b in lids if ms==8920)
    assert before==.75 and after>=before,'interrupting a demo blink reopens the visible lid'


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='append');parser.add_argument('--output',type=Path,default=R/'validation/firmware-lifelike-check.json')
    args=parser.parse_args();checks={k.removeprefix('check_'):v for k,v in tuple(globals().items()) if k.startswith('check_')};results=[]
    for name in args.check or checks:
        try:checks[name]();result={'check':name,'status':'PASS'}
        except (AssertionError,AttributeError,TypeError,ValueError) as e:result={'check':name,'status':'FAIL','reason':str(e)}
        results.append(result);print(json.dumps(result),flush=True)
    report={'status':'PASS' if all(r['status']=='PASS' for r in results) else 'FAIL','checks':results,'device_measured':False,
            'firmware_sha256':{p.relative_to(R).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((R/'firmware').glob('*.py'))}}
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(report,indent=2)+'\n')
    raise SystemExit(report['status']!='PASS')
