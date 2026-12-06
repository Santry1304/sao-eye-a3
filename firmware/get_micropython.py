#!/usr/bin/env python3
"""Run on desktop Python 3, not on the board. Download pinned official firmware."""
from pathlib import Path
from urllib.request import urlopen
import hashlib
URL='https://micropython.org/resources/firmware/WAVESHARE_RP2040_ZERO-20260824-v1.29.0.uf2'
SHA256='c5cf8e2d5bc7c208389de2be37c4de625465e1d87fe800a69d5804e13d880b08'
if __name__=='__main__':
    data=urlopen(URL,timeout=60).read()
    if hashlib.sha256(data).hexdigest()!=SHA256:raise RuntimeError('SHA256 mismatch: do not flash')
    dest=Path(__file__).resolve().parent/URL.rsplit('/',1)[-1]
    dest.write_bytes(data);print('Verified:',dest.name,len(data),'bytes')
