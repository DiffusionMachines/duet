"""Logical endpoints and message handling. Python reference, not additional RTL."""
from collections import deque
from dataclasses import dataclass
from engine import Bank, assemble, decode
import programs as fw
from electrical import TINY_TAPEOUT, bind

# Each entry describes a particular role and version, not an entire standard.
OPS = {
    'uart': ('send','recv'),
    'packet_uart': ('send_message','recv_message','send_to_addr'),
    'i2c_controller': ('send_to_addr','recv_from_addr'),
    'spi_controller': ('transfer',),
}
SIGNALS = {'uart':('rx','tx'), 'packet_uart':('rx','tx'),
           'i2c_controller':('scl','sda'), 'spi_controller':('sck','mosi','miso','cs')}

DRIVE = {
    'uart': {'rx':'input', 'tx':'push_pull'},
    'i2c_controller': {'scl':'open_drain', 'sda':'open_drain'},
    'spi_controller': {'sck':'push_pull', 'mosi':'push_pull',
                       'miso':'input', 'cs':'push_pull'},
}
DRIVE['packet_uart']=DRIVE['uart']

def require(profile, operation):
    if operation not in OPS[profile]:
        raise NotImplementedError(f'{profile} does not support {operation}')

def pins_for(profile, pins):
    """Use global UIO numbers. Duplex UART uses RX on A and TX on B."""
    names=SIGNALS[profile]
    if set(names)!=set(pins):
        raise ValueError('missing or extra pin')
    where=tuple(pins[n] for n in names)
    if len(set(where))!=len(where) or any(type(p)!=int or p not in range(8) for p in where):
        raise ValueError('duplicate or invalid UIO')
    if profile in ('uart','packet_uart'):
        if where[0]>=4 or where[1]<4:
            raise ValueError('RX belongs to A and TX to B')
    elif len({p//4 for p in where})!=1:
        raise ValueError('one bus must fit in one bank')
    return where

def remap(code, local):
    """Rewrite operands once on load. Keep loop targets and cycle counts intact."""
    def mask(x):
        return sum(((x>>i)&1) << p for i,p in enumerate(local))
    result=[]
    for word in code:
        op,*a=decode(word)
        if op in ('SET','Z'):
            a=[mask(x) for x in a]
        elif op in ('OUT','IN','WAIT','IF'):
            a[0]=local[a[0]]
        elif op=='PARK' and a[0]<2:
            a[1]=local[a[1]]
        result.append((op,*a))
    return assemble(result)

class Controller:
    """A queue of one-byte controller transactions. tick() uses global UIO masks."""
    def __init__(self, profile, pins, *, mode=0, khz=400, target=TINY_TAPEOUT, levels=None):
        if profile not in ('i2c_controller','spi_controller'):
            raise ValueError(profile)
        self.profile=profile
        where=pins_for(profile,pins)
        self.electrical=bind(target,pins,DRIVE[profile],levels)
        self.shift=4*(where[0]//4)
        local=[p%4 for p in where]
        self.od=sum(1<<(p.uio%4) for p in self.electrical if p.mode=='open_drain')
        images=({'transfer':fw.spi(mode)} if profile=='spi_controller' else
                {'send_to_addr':fw.i2c_write(khz),'recv_from_addr':fw.i2c_read(khz)})
        self.images={op:remap(image,local) for op,image in images.items()}
        self.pending,self.done=deque(),deque()
        self.bank=None
        self.held=(0,0)
        self.fault=None

    def submit(self, op, *, addr=None, data=b''):
        require(self.profile,op)
        if not isinstance(data,bytes) or len(data)!=int(op!='recv_from_addr'):
            raise ValueError('single byte only, no payload for a read')
        if op=='transfer':
            if addr is not None:
                raise ValueError('chip select is configured by pin name')
        else:
            if type(addr)!=int or not 8<=addr<=0x77:
                raise ValueError('ordinary seven-bit unicast address required')
            data=bytes([(addr<<1)|int(op=='recv_from_addr')])+data
        if len(self.pending)>=2:
            raise BufferError('command queue full')
        self.pending.append((op,data))

    def tick(self, inputs):
        if self.fault:
            return 0,0
        if self.bank is None and self.pending and len(self.done)<2:
            op,data=self.pending.popleft()
            self.bank=Bank(self.images[op],list(data),od=self.od)
        if self.bank is None:
            return self.held
        b=self.bank
        b.tick((inputs>>self.shift)&15)
        self.held=tuple(x<<self.shift for x in b.pins())
        if b.status is not None:
            self.done.append((b.status,bytes(b.rx)))
            if isinstance(b.status,str):
                self.fault=b.status
            self.bank=None
        return self.held

SYNC=b'\x55\xd5'
MAX_PAYLOAD=8
DEPTH=2

@dataclass(frozen=True)
class Frame:
    addr: int
    payload: bytes
    raw: bytes

def encode(addr, payload, preamble=SYNC):
    if type(addr)!=int or addr not in range(256) or not isinstance(payload,bytes) or len(payload)>MAX_PAYLOAD:
        raise ValueError('one byte address and 0..8 byte payload required')
    body=bytes([addr,len(payload)])+payload
    return preamble+body+bytes([-sum(body)&255])

class Stream:
    """Full duplex UART endpoint. One Python service step per engine tick."""
    def __init__(self, profile, pins, *, local_addr=None, action=None, gap=6300, preamble=SYNC,
                 target=TINY_TAPEOUT, levels=None):
        if profile not in ('uart','packet_uart'):
            raise ValueError(profile)
        r,t=pins_for(profile,pins)
        self.electrical=bind(target,pins,DRIVE[profile],levels)
        self.profile=profile
        self.reader=Bank(fw.uart_stream_rx(r))
        self.writer=Bank(fw.uart_stream_tx(t-4))
        self.tx,self.rx=deque(),deque()
        self.pos=0
        self.partial=bytearray()
        if not isinstance(preamble,bytes) or len(preamble)!=2:
            raise ValueError('two preamble bytes required')
        self.preamble=preamble
        self.gap=gap
        self.age=0
        self.local=local_addr
        self.action=action
        self.state=bytearray(16)
        self.errors={}
        if local_addr is not None and (type(local_addr)!=int or local_addr not in range(256)):
            raise ValueError('invalid local address')
        if profile=='uart' and (local_addr is not None or action is not None):
            raise ValueError('raw stream has no address or message action')

    def error(self,reason):
        self.errors[reason]=min(255,1+self.errors.get(reason,0))

    def queue(self,data):
        if len(self.tx)>=DEPTH:
            raise BufferError('TX full')
        self.tx.append(data)

    def send(self,data):
        require(self.profile,'send')
        if not isinstance(data,bytes) or not 1<=len(data)<=MAX_PAYLOAD:
            raise ValueError('1..8 bytes per write')
        self.queue(data)

    def recv(self):
        require(self.profile,'recv')
        return self.rx.popleft() if self.rx else None

    def send_message(self,addr,payload):
        require(self.profile,'send_message')
        self.queue(encode(addr,payload,self.preamble))

    def send_to_addr(self,addr,payload):
        require(self.profile,'send_to_addr')
        self.send_message(addr,payload)

    def recv_message(self):
        require(self.profile,'recv_message')
        return self.rx.popleft() if self.rx else None

    def accept(self,byte):
        if self.profile=='uart':
            if len(self.rx)<DEPTH*MAX_PAYLOAD:
                self.rx.append(byte)
            else:
                self.error('overflow')
            return
        self.age=0
        buf=self.partial
        if len(buf)<2 and byte!=self.preamble[len(buf)]:
            buf[:]=self.preamble[:1] if byte==self.preamble[0] else b''
            return
        buf.append(byte)
        if len(buf)<4:
            return
        if buf[3]>MAX_PAYLOAD:
            self.error('length')
            buf.clear()
        elif len(buf)==5+buf[3]:
            raw=bytes(buf)
            buf.clear()
            if sum(raw[2:])&255:
                self.error('checksum')
            elif self.local is not None and raw[2]!=self.local:
                self.error('address')
            else:
                msg=Frame(raw[2],raw[4:-1],raw)
                if self.action:
                    if len(self.tx)>=DEPTH:
                        self.error('busy')
                        return
                    # Reserve reply space before applying a state change.
                    answer=self.action(msg,self.state)
                    if answer is not None:
                        self.send_message(*answer)
                elif len(self.rx)<DEPTH:
                    self.rx.append(msg)
                else:
                    self.error('overflow')

    def tick(self,inputs):
        if self.partial:
            self.age+=1
            if self.age>=self.gap:
                self.partial.clear()
                self.error('gap')
        self.reader.tick(inputs&15)
        if self.reader.status is not None:
            self.error('framing')
            self.partial.clear()
            self.reader=Bank(self.reader.code)
        if self.reader.rx:
            self.accept(self.reader.rx.pop(0))
        if self.tx and len(self.writer.tx)<32:
            self.writer.tx.append(self.tx[0][self.pos])
            self.pos+=1
            if self.pos==len(self.tx[0]):
                self.tx.popleft()
                self.pos=0
        self.writer.tick((inputs>>4)&15)
        if self.writer.status is not None:
            raise RuntimeError(self.writer.status)
        return tuple(v<<4 for v in self.writer.pins())

def registers(msg,state):
    """Example installed action. Payload R,index or W,index,value. Reply to peer 1."""
    p=msg.payload
    if len(p) in (2,3) and p[1]<len(state):
        if p[:1]==b'W' and len(p)==3:
            state[p[1]]=p[2]
            return 1,b'K'
        if p[:1]==b'R' and len(p)==2:
            return 1,bytes([state[p[1]]])
    return 1,b'?'
