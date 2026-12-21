"""Sparse read-only byte positions for constant-profile AAC-LC ADTS with one unit per frame."""
from array import array


class AdtsIndex:
    RATES = (96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000, 7350)
    STRIDE = 128  # At most one byte position per 131,072 samples.
    SAMPLES = 1024

    def __init__(self):
        self.offsets = array("Q")
        self.tail = b""
        self.rate = self.frames = self.position = 0

    def feed(self, data):
        # Fall back to normal decoding for other containers and unrecognized headers.
        if self.tail is None:
            return
        buf = self.tail + data
        at = 0
        while at + 7 <= len(buf):
            index = (buf[at + 2] >> 2) & 15
            size = ((buf[at + 3] & 3) << 11) | (buf[at + 4] << 3) | (buf[at + 5] >> 5)
            if (buf[at] != 255 or buf[at + 1] not in (0xf1, 0xf9) or buf[at + 2] >> 6 != 1
                    or buf[at + 6] & 3 or index >= len(self.RATES) or size <= 7
                    or self.rate not in (0, self.RATES[index])):
                self.tail = None
                return
            if at + size > len(buf):
                break
            self.rate = self.RATES[index]
            if self.frames % self.STRIDE == 0:
                self.offsets.append(self.position + at)
            self.frames += 1
            at += size
        self.position += at
        self.tail = buf[at:]

    def seek(self, start_ms):
        """Return a byte offset with at least one second of preroll and remaining trim in µs."""
        if self.tail != b"" or not self.frames:
            return 0, start_ms * 1000
        samples = self.STRIDE * self.SAMPLES
        index = min(len(self.offsets) - 1, max(0, start_ms - 1000) * self.rate // (1000 * samples))
        elapsed = round(index * samples * 1_000_000 / self.rate)
        return self.offsets[index], start_ms * 1000 - elapsed
