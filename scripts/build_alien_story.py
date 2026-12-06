#!/usr/bin/env python3
"""Pack editable story poses into the firmware's single bytes constant."""
import ast
import json
from pathlib import Path
import struct

R=Path(__file__).resolve().parents[1]
poses=json.loads((R/'scripts/alien_story.json').read_text())
lines=['ALIEN_STORY=(\n'];previous=-1;size=0
for ms,ease,actors in poses:
    assert type(ms) is int and previous<ms<=65535
    assert ease in (0,1,2) and len(actors)==3
    assert all(len(actor)==6 and all(type(v) is int for v in actor) for actor in actors)
    block=struct.pack('<HB18b',ms,ease,*(v for actor in actors for v in actor))
    lines.append('    '+repr(block)+'  # '+str(ms)+' ms\n')
    previous=ms;size+=len(block)
assert poses[0][0]==0 and len(poses)>1
lines.append(')\n')
path=R/'firmware/eye.py';source=path.read_text();source_lines=source.splitlines(keepends=True)
node=next(n for n in ast.parse(source).body if isinstance(n,ast.Assign)
          and any(isinstance(t,ast.Name) and t.id=='ALIEN_STORY' for t in n.targets))
path.write_text(''.join(source_lines[:node.lineno-1]+lines+source_lines[node.end_lineno:]))
print('Packed',len(poses),'poses into',size,'bytes')
