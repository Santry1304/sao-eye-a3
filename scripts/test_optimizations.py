#!/usr/bin/env python3
"""Behaviour checks for A3 optimizations; desktop results are not device FPS."""
from pathlib import Path
from unittest.mock import patch
import hashlib
import json
import os
import tempfile
import io
import importlib
from contextlib import redirect_stdout

import test_firmware as t
import eye as artwork

R = Path(__file__).resolve().parents[1]
METRICS = []


def check_idle_and_labels():
    # Removing the change detector must increase transfers without changing
    # the held image, button timing, label expiry or settings writes.
    with patch.object(t.main.Motion, 'step', return_value=(0, 0, 0, 11)):
        idle = t.scenario(frames=100)
        assert len(idle.transfers) == 1, 'unchanged eye was sent more than once'
        assert len({f['data'] for f in idle.frames}) == 1
        assert idle.saved is None
        changed = t.scenario(events2=((80, 0), (200, 1)), frames=100)
        assert 3<len(changed.transfers)<len(changed.frames), 'transition was skipped or idle images were resent'
        # The row-wise LCD model records a transfer at its last row, within
        # the 40 ms animation tick that requested it.
        transfer_ticks = [frame['at'] // 40 * 40 for frame in changed.transfers]
        assert transfer_ticks[:2] == [0, 240] and transfer_ticks[-1] == 1240
        assert changed.frames[31]['data'] != changed.frames[30]['data'], 'label stuck on screen'
        assert json.loads(changed.saved)['pupil_kind'] == 1, 'skipped frames blocked persistence'


def check_visual_baseline():
    # The reference hashes were captured from the original committed A3,
    # before modifying production code, with the same desktop rasterizer.
    cases = json.loads((R/'validation/firmware-visual-baseline.json').read_text())['cases']
    eye = t.Eye()
    for case in cases:
        eye.set_pupil_kind(case['kind'])
        eye.set_style(case['style'])
        eye.set_mood(case['mood'])
        actual = hashlib.sha256(eye.render(*case['pose'])).hexdigest()
        assert actual == case['sha256'], str(case)


def check_cached_textures():
    source = R/'firmware/eye-textures-v1.bin'
    assert source.is_file(), 'precomputed texture pack is missing'
    previous = Path.cwd()
    os.chdir(source.parent)
    try:
        # Generation functions call sin/atan2 for every pixel; forbid these
        # while loading valid assets to catch accidental procedural fallback.
        with patch.object(artwork.math, 'sin', side_effect=AssertionError('texture recalculated')):
            check_visual_baseline()
            eye = t.Eye()
            added = []
            with patch.object(t.Eye, 'draw_hal_lens', side_effect=AssertionError('HAL texture recalculated')):
                eye.set_pupil_kind(t.HAL9000)
                for style in range(3):
                    eye.set_style(style)
                    added.append(hashlib.sha256(eye.base_bytes).digest())
            assert len(set(added)) == 3
    finally:
        os.chdir(previous)


def check_bad_texture_fallback():
    pack = (R/'firmware/eye-textures-v1.bin').read_bytes()
    expected = json.loads((R/'validation/firmware-visual-baseline.json').read_text())['cases'][0]['sha256']
    bad_digest = bytearray(pack)
    bad_digest[8+32+200] ^= 255
    bad_iris = bytearray(pack)
    bad_iris[8+3*(25600+32)+32+200] ^= 255
    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        os.chdir(directory)
        try:
            for data in (None, b'wrongfmt'+pack[8:], pack[:300], bad_digest, bad_iris):
                if data is not None:
                    Path('eye-textures-v1.bin').write_bytes(data)
                eye = t.Eye()
                assert hashlib.sha256(eye.render()).hexdigest() == expected, 'damaged texture used'
            (Path('eye-textures-v1.bin')).unlink()
            eye = t.Eye()
            eye.set_pupil_kind(t.HAL9000)
            new_hal = bytes(eye.render())
            legacy = bytearray(b'SAOEYE2\n'+pack[8:])
            offset = 8+3*(25600+32)+6*(8192+32)
            old_hal = b'\xff'*25600
            legacy[offset:offset+32+25600] = hashlib.sha256(old_hal).digest()+old_hal
            Path('eye-textures-v1.bin').write_bytes(legacy)
            eye = t.Eye()
            eye.set_pupil_kind(t.HAL9000)
            assert bytes(eye.render()) == new_hal, 'HAL drew a cached legacy bezel'
        finally:
            os.chdir(previous)


def check_loop_equivalence():
    # Compare the held LCD image to the same animation using full writes for
    # every selected frame. Keep the old JSON intact as a source of inputs.
    fixture = json.loads((R/'validation/firmware-loop-baseline.json').read_text())
    events=((80,0),(240,1),(800,0),(960,1),(1440,0),(1600,1))
    cases=fixture['scenarios']+[
        {'name':'joint_attention_wrap','args':{'events':events,'events2':events,'frames':180,'wrap':True}},
        {'name':'attention_then_character','args':{'events':((80,0),(240,1)),
             'events2':((80,0),(240,1),(600,0),(760,1)),'frames':140}},
        {'name':'demo_change_and_exit','args':{'events2':((80,0),(1200,1),(10000,0),(10160,1)),
             'frames':300,'wrap':True}},
        {'name':'alien_easter','args':{'settings':{'v':2,'style':2,'mood':2,'brightness':0,'pupil_kind':3},
             'events':((80,0),(1200,1)),'events2':((80,0),(1200,1)),'frames':200}},
        {'name':'manual_mood_morph','args':{'events':((80,0),(200,1),(360,0),(480,1)),'frames':140}},
        {'name':'rapid_character_changes','args':{'events2':((80,0),(200,1),(280,0),(400,1),(480,0),(600,1)),
             'frames':150,'wrap':True}},
    ]
    cases += [{'name':'rare_story_'+str(kind),'args':{'settings':{'v':2,'style':kind%3,'mood':0,'brightness':1,'pupil_kind':kind},
               'story_at':800,'frames':150}} for kind in range(1, len(t.PUPIL_NAMES))]
    with tempfile.TemporaryDirectory() as directory:
        destination = Path(directory)
        (destination/'eye-textures-v1.bin').write_bytes((R/'firmware/eye-textures-v1.bin').read_bytes())
        for case in cases:
            (destination/'eye-settings.json').unlink(missing_ok=True)
            sim = t.scenario(directory=directory, **case['args'])
            actual = [[f['at'], hashlib.sha256(f['data']).hexdigest()] for f in sim.frames]
            (destination/'eye-settings.json').unlink(missing_ok=True)
            with patch.object(t.Display, 'show_changed', t.Display.show):
                full=t.scenario(directory=directory, **case['args'])
            expected=[[f['at'],hashlib.sha256(f['data']).hexdigest()] for f in full.frames]
            assert all(len(frame['rows']) == 80 for frame in full.transfers)
            assert actual == expected, 'cache changed the visible timeline: '+case['name']
            assert sim.saved==full.saved and sim.pwms[0].values==full.pwms[0].values
            if 'saved' in case:
                expected_settings = dict(case['saved'])
                expected_pwm = case['pwm']
                if case['name'] == 'controls-and-wrap':
                    # Five SW2 clicks reach HAL. One SW1 hold advances 50% to 75%.
                    expected_settings['pupil_kind'] = t.HAL9000
                    expected_settings['brightness'] = 3
                    expected_pwm = [0, 32767, 49151]
                assert json.loads(sim.saved) == expected_settings
                assert sim.pwms[0].values == expected_pwm
            assert len(sim.transfers) <= len(sim.frames)
            rows_sent = sum(len(frame['rows']) for frame in sim.transfers)
            assert rows_sent <= len(full.transfers) * 80
            METRICS.append({'scenario': case['name'], 'ticks': len(sim.frames),
                            'transfers': len(sim.transfers),
                            'full_row_payload_bytes': len(full.transfers)*25600,
                            'changed_row_payload_bytes': rows_sent*320})


def check_device_probe():
    assert (R/'firmware/benchmark.py').is_file(), 'device timing probe is missing'
    probe = importlib.import_module('benchmark')
    t.hw = t.Hardware()
    output = io.StringIO()
    rendered_inputs=[]
    render=probe.Eye.render
    def observe_render(self,*args,**kwargs):
        result=render(self,*args,**kwargs)
        rendered_inputs.append(kwargs)
        return result
    with patch.object(t.desktop_time, 'ticks_us', lambda: t.hw.now_us % t.TICKS_PERIOD, create=True), \
         patch.object(probe.gc, 'mem_free', return_value=100000, create=True), \
         patch.object(probe.Eye,'render',observe_render), \
         redirect_stdout(output):
        probe.run(frames=3)
    records = [json.loads(line) for line in output.getvalue().splitlines() if line.startswith('{')]
    assert len(records) == 25, 'probe did not cover all six characters and four moods'
    assert records[0]['cpu_hz'] == 72_000_000
    assert t.hw.pwms[0].cpu_hz == 72_000_000 and t.hw.pwms[0].frequency == 1000
    assert t.hw.spis[0].peripheral_hz == 48_000_000
    assert t.hw.spis[0].config['baudrate'] == 12_000_000
    assert all(r['frames'] == 3 and r['spi_us_mean'] > 17000 for r in records[1:])
    assert len(t.hw.transfers) == 72
    assert any(item.get('expression') for item in rendered_inputs), 'probe omitted temporary expressions'
    assert any(item.get('alien') for item in rendered_inputs), 'probe omitted independent irises'
    assert all(item.get('depth')==1 for item in rendered_inputs),'probe does not measure projection'
    assert all(r['motion_us_mean']>=0 for r in records[1:]), 'probe does not measure motion cost'
    assert t.hw.pwms[0].values[-1] == 0, 'probe left backlight on'
    assert not t.hw.pwms[0].active
    assert t.hw.pin_events[-1][:3] == (7, (t.Pin.OUT,), 0)
    for scene in ('projection','story'):
        t.hw=t.Hardware();rendered_inputs.clear();output=io.StringIO()
        with patch.object(t.desktop_time,'ticks_us',lambda:t.hw.now_us%t.TICKS_PERIOD,create=True), \
             patch.object(probe.gc,'mem_free',return_value=100000,create=True), \
             patch.object(probe.Eye,'render',observe_render),redirect_stdout(output):
            probe.run(frames=3,scene=scene)
        records=[json.loads(line) for line in output.getvalue().splitlines() if line.startswith('{')]
        assert len(records)==25 and len(t.hw.transfers)==72
        assert all(r['scene']==scene for r in records[1:])
        if scene=='story':assert any(item.get('prop') for item in rendered_inputs)
        assert not t.hw.pwms[0].active and t.hw.pwms[0].values[-1]==0
    # A dip between collections must survive later recovery in the report.
    free=[100000];frame=[0];output=io.StringIO();t.hw=t.Hardware()
    def memory_render(self,*args,**kwargs):
        result=render(self,*args,**kwargs)
        free[0]=(90000,42000,88000)[frame[0]%3];frame[0]+=1
        return result
    with patch.object(t.desktop_time,'ticks_us',lambda:t.hw.now_us%t.TICKS_PERIOD,create=True), \
         patch.object(probe.gc,'mem_free',lambda:free[0],create=True), \
         patch.object(probe.gc,'collect',lambda:free.__setitem__(0,100000)), \
         patch.object(probe.Eye,'render',memory_render),redirect_stdout(output):
        probe.run(frames=3,scene='story')
    records=[json.loads(line) for line in output.getvalue().splitlines() if line.startswith('{')]
    assert all(r.get('mem_free_min_sampled')==42000 and r['mem_free_after_gc']==100000
               for r in records[1:]),'probe misses a temporary low-memory frame'
    # An interrupted run must also turn off the backlight.
    with patch.object(probe.time, 'ticks_us', side_effect=KeyboardInterrupt, create=True):
        try:
            probe.run(frames=3)
        except KeyboardInterrupt:
            pass
        else:
            raise AssertionError('probe swallowed interruption')
    assert t.hw.pwms[-1].values[-1] == 0
    assert not t.hw.pwms[-1].active


if __name__ == '__main__':
    results = []
    for check in (check_idle_and_labels, check_visual_baseline, check_cached_textures,
                  check_bad_texture_fallback, check_loop_equivalence, check_device_probe):
        try:
            check()
            result = {'check': check.__name__, 'status': 'PASS'}
        except AssertionError as error:
            result = {'check': check.__name__, 'status': 'FAIL', 'reason': str(error)}
        results.append(result)
        print(json.dumps(result))
    report = {'status': 'PASS' if all(x['status']=='PASS' for x in results) else 'FAIL',
              'checks': results, 'device_timing_measured': False, 'simulation': METRICS}
    (R/'validation/firmware-optimization-check.json').write_text(json.dumps(report, indent=2)+'\n')
    raise SystemExit(report['status'] != 'PASS')
