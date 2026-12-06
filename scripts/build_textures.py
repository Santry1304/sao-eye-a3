#!/usr/bin/env python3
"""Build the optional A3 RGB565 texture pack using the original artwork code."""
from pathlib import Path
import hashlib
from unittest.mock import patch

import test_firmware as model
import eye as artwork

R = Path(__file__).resolve().parents[1]


def build():
    blocks = []
    # Reuse the desktop framebuffer model. Force procedural generation so
    # rebuilding cannot accidentally copy an older installed texture pack.
    with patch.object(artwork, '_load_texture', return_value=False):
        eye = model.Eye()
        for kind in (0, 3, 4):
            eye.set_pupil_kind(kind)
            blocks.append(bytes(eye.base_bytes))
        for kind in (0, 3):
            eye.set_pupil_kind(kind)
            for style in range(3):
                eye.set_style(style)
                blocks.append(bytes(eye.iris_bytes))
        eye.set_pupil_kind(artwork.HAL9000)
        for style in range(3):
            eye.set_style(style)
            blocks.append(bytes(eye.base_bytes))
    return b'SAOEYE3\n'+b''.join(hashlib.sha256(b).digest()+b for b in blocks)


if __name__ == '__main__':
    path = R/'firmware/eye-textures-v1.bin'
    path.write_bytes(build())
    print(path.name, path.stat().st_size, 'bytes', hashlib.sha256(path.read_bytes()).hexdigest())
