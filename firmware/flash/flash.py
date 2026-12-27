"""Host routines. Supply an async exchange(u32) returning the response low 16 bits."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from duet import image, word
from engine import assemble

# Bank A mode 0. Page 0 clocks one byte, leaving CS low, SCK low.
# Page 1 ends a frame (and provides the initial idle state).
SHIFT = assemble([
    ('PULL',), ('COUNT',8), ('SET',11,0), ('DELAY',1),
    'bit:', ('OUT',1,0), ('DELAY',9), ('SET',1,1), ('DELAY',1),
    ('IN',2,0), ('DELAY',9), ('SET',1,0), ('NEXT','bit'),
    ('DELAY',10), ('PUSH',), ('END',0)])
IDLE = assemble([('SET',11,8), ('END',0)])

class Flash:
    def __init__(self, exchange):
        self.x = exchange

    async def install(self):
        for cmd in [word(0), *image(SHIFT), *image(IDLE,page=1)]:
            await self.x(cmd)
        await self.run(1)

    async def run(self,page):
        await self.x(word(5,1|(page<<8)))
        for _ in range(32):
            status=await self.x(word(6))
            if status&0x2000:
                raise IOError(f'engine fault {status:04x}')
            if status&0x4000 and not status&0x8000:
                if ((status>>8)&1)!=page or status&255:
                    raise IOError(f'unexpected completion {status:04x}')
                return
        raise TimeoutError('Duet')

    async def frame(self,tx):
        rx=bytearray()
        for b in tx:
            status=await self.x(word(4,b))
            if status&0xb000 != 0x1000:
                raise IOError(f'cannot queue {status:04x}')
            await self.run(0)
            r=await self.x(word(7))
            if not r&0x8000:
                raise IOError('empty response')
            rx.append(r&255)
        await self.run(1)
        return bytes(rx)

    async def ready(self):
        for _ in range(100):
            s=(await self.frame(b'\x05\x00'))[1]
            if not s&1:
                return s
        raise TimeoutError('flash busy')

    async def read(self,addr,n):
        return (await self.frame(b'\x03'+addr.to_bytes(3,'big')+bytes(n)))[4:]

    async def program_blank(self,addr,data):
        if not data or addr<0 or addr+len(data)>2**24 or (addr%256)+len(data)>256:
            raise ValueError('one page only')
        await self.ready()
        if await self.read(addr,len(data))!=b'\xff'*len(data):
            raise ValueError('test region is not blank')
        await self.frame(b'\x06')
        if not (await self.ready())&2:
            raise IOError('write enable failed')
        await self.frame(b'\x02'+addr.to_bytes(3,'big')+data)
        await self.ready()
        if await self.read(addr,len(data))!=data:
            raise IOError('readback mismatch')
