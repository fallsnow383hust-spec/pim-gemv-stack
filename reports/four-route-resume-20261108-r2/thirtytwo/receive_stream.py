import io
from pathlib import Path

class ChunkReader(io.RawIOBase):
    def __init__(self,paths):self.paths=iter(paths);self.f=None
    def readable(self):return True
    def readinto(self,b):
        while True:
            if self.f is None:
                try:self.f=Path(next(self.paths)).open('rb')
                except StopIteration:return 0
            n=self.f.readinto(b)
            if n:return n
            self.f.close();self.f=None
    def close(self):
        if self.f:self.f.close()
        super().close()


