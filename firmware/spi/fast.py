"""Duet SPI mode 0, single-byte controller. Each launch takes one arbitrary TX byte."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from duet import image,word
from engine import assemble

def programs(mhz):
    if mhz==6:
        # SCK A0, MOSI A1, MISO A2, active-low select A3.
        bit=[('OUT',1,0), ('SET',1,1), ('IN',2,0), ('SET',1,0)]
        a=[('SET',11,8), ('PULL',), ('SET',8,0)] + bit*8
        a+=[('PUSH',), ('SET',8,8), ('END',0)]
        return [assemble(a)]
    if mhz==12:
        # A0 SCK, A3 select, B0 MOSI, B1 MISO. Both start on the same GO.
        a=[('SET',9,8), ('SET',8,0), ('DELAY',2)]
        a+=[('SET',1,1), ('SET',1,0)]*8
        a+=[('DELAY',1), ('SET',8,8), ('END',0)]
        # Update MOSI on falling edges. The two input flops delay MISO
        # by one instruction tick. Each IN sees the level immediately
        # before the previous falling edge. Discard the leading sample
        # by shifting a ninth time after clock 8 while CS is still low.
        b=[('PULL',), ('DELAY',2)]+[('OUT',0,0), ('IN',1,0)]*8
        b+=[('DELAY',1), ('IN',1,0), ('PUSH',), ('END',0)]
        return [assemble(a),assemble(b)]
    raise ValueError(mhz)

def setup(mhz):
    ps=programs(mhz)
    return [word(0,bank=b) for b in range(len(ps))]+[
        x for b,p in enumerate(ps) for x in image(p,b)]

def start(mhz,tx):
    bank=int(mhz==12)
    return [word(4,tx,bank), word(5,3 if bank else 1)]

if __name__=='__main__':
    for mhz in (6,12):
        words=setup(mhz)+start(mhz,0x53)
        Path(__file__).with_name(f'spi{mhz}MHz.txt').write_text(''.join(f'{w:08X}\n' for w in words))
