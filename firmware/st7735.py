"""160x80 ST7735S driver calibrated for the assembled SAO Eye A3 LCD.

This display shears a full-window RAMWR stream. Addressing each row separately
produced a straight border; keeping CS asserted made transfer fast enough for
the target animation interval. Original glue code: MIT.
"""
from machine import SPI, Pin
from time import sleep_ms
from display_config import X_OFFSET, Y_OFFSET, MADCTL, INVERT

WIDTH, HEIGHT = 160, 80
ROW_BYTES = WIDTH * 2
FRAME_BYTES = ROW_BYTES * HEIGHT

class Display:
    def __init__(self, x_offset=X_OFFSET, y_offset=Y_OFFSET, madctl=MADCTL, invert=INVERT):
        # ST7735S RAM is 132x162; MV swaps axes for this landscape renderer.
        if (type(x_offset) is not int or not 0 <= x_offset <= 2 or
                type(y_offset) is not int or not 0 <= y_offset <= 52 or
                madctl not in (0x60,0x68,0xA0,0xA8) or type(invert) is not bool):
            raise ValueError('Invalid 160x80 landscape LCD profile')
        self.x_offset, self.y_offset = x_offset, y_offset
        self._column_address = bytes((0, x_offset, 0, x_offset + WIDTH - 1))
        self._row_addresses = tuple(bytes((0, y, 0, y))
                                    for y in range(y_offset, y_offset + HEIGHT))
        self._previous_frame = None
        self._previous_valid = False
        self._can_track_rows = True
        self.spi = SPI(0, baudrate=12_000_000, polarity=0, phase=0,
                       sck=Pin(2), mosi=Pin(3), miso=Pin(0))
        print(self.spi)  # MicroPython reports the selected SPI configuration in REPL.
        self.cs = Pin(4, Pin.OUT, value=1)
        self.dc = Pin(5, Pin.OUT, value=0)
        self.rst = Pin(6, Pin.OUT, value=1)
        sleep_ms(20)
        self.rst.value(0)
        sleep_ms(20)
        self.rst.value(1)
        sleep_ms(120)
        self.command(0x11)
        sleep_ms(120)
        settings = (
            (0x21 if invert else 0x20, b''),
            (0xB1, b'\x05\x3a\x3a'), (0xB2, b'\x05\x3a\x3a'),
            (0xB3, b'\x05\x3a\x3a\x05\x3a\x3a'), (0xB4, b'\x03'),
            (0xC0, b'\x62\x02\x04'), (0xC1, b'\xc0'),
            (0xC2, b'\x0d\x00'), (0xC3, b'\x8d\x6a'),
            (0xC4, b'\x8d\xee'), (0xC5, b'\x0e'),
            (0xE0, b'\x10\x0e\x02\x03\x0e\x07\x02\x07\x0a\x12\x27\x37\x00\x0d\x0e\x10'),
            (0xE1, b'\x10\x0e\x03\x03\x0f\x06\x02\x08\x0a\x13\x26\x36\x00\x0d\x0e\x10'),
            (0x3A, b'\x05'), (0x36, bytes((madctl,))),
        )
        for cmd, data in settings:
            self.command(cmd, data)
        self.command(0x29)
        sleep_ms(20)

    def command(self, command, data=b''):
        self.cs.value(0)
        try:
            self.dc.value(0)
            self.spi.write(bytes((command,)))
            if data:
                self.dc.value(1)
                self.spi.write(data)
        finally:
            self.cs.value(1)

    def show(self, buffer):
        """Send all rows, including in display tests and full-frame benchmarks."""
        if len(buffer) != FRAME_BYTES:
            raise ValueError('Expected one 160x80 RGB565 frame')
        self._previous_valid = False
        self._write_rows(buffer)

    def show_changed(self, buffer):
        """Compare the final composited pixels against the last successful frame."""
        if len(buffer) != FRAME_BYTES:
            raise ValueError('Expected one 160x80 RGB565 frame')
        if self._can_track_rows and self._previous_frame is None:
            # The renderer already exists when this buffer is first allocated.
            try:
                self._previous_frame = bytearray(FRAME_BYTES)
            except MemoryError:
                self._can_track_rows = False
        if self._previous_frame is None:
            self.show(buffer)
            return

        previous = self._previous_frame if self._previous_valid else None
        self._previous_valid = False
        if self._write_rows(buffer, previous):
            self._previous_frame[:] = buffer
        self._previous_valid = True

    def _write_rows(self, buffer, previous=None):
        pixels = memoryview(buffer)
        previous_pixels = memoryview(previous) if previous is not None else None
        sending = False
        try:
            offset = 0
            for address in self._row_addresses:
                end = offset + ROW_BYTES
                row = pixels[offset:end]
                unchanged = previous_pixels is not None and row == previous_pixels[offset:end]
                offset = end
                if unchanged:
                    continue
                if not sending:
                    self.command(0x2A, self._column_address)
                    self.cs.value(0)
                    sending = True
                self.dc.value(0)
                self.spi.write(b'\x2b')
                self.dc.value(1)
                self.spi.write(address)
                self.dc.value(0)
                self.spi.write(b'\x2c')
                self.dc.value(1)
                self.spi.write(row)
        finally:
            if sending:
                self.cs.value(1)
        return sending
