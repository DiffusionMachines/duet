"""8N1 Duet UART loader. Print one 32-bit host SPI transaction per line."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from duet import image,word
from engine import assemble

TICK_HZ=24_000_000

def period(baud):
    if not 1200<=baud<=6_000_000:
        raise ValueError('choose 1200 to 6000000 baud for this profile')
    p=round(TICK_HZ/baud)
    if abs(TICK_HZ/p/baud-1)>0.01:
        raise ValueError(f'nearest tick count gives {TICK_HZ/p:.2f} baud, over 1% error')
    return p

def delay(n):
    assert n>=0
    return [('DELAY',min(4095,n-i)) for i in range(0,n,4095)]

def rx(p):
    # Verify high on entry. A valid stop already proves high for the next frame.
    # Reserve three ticks between the stop sample and the next PARK low.
    phase=min(p//2,p-3)
    return assemble([('PARK',1,0),'ready:',('PARK',0,0),*delay(phase-1),
        ('IF',0,1,'ready'),('COUNT',8),*delay(p-2),
        'data:',('IN',0,1),*delay(p-2),('NEXT','data'),
        ('IF',0,0,'bad'),('PUSH',),('JUMP','ready'),'bad:',('END',1)])

def tx(p):
    # Include the restart instructions in stop time. At p=4, unroll to save COUNT.
    code=[('SET',1,1),'ready:',('PARK',2,0),('PULL',)]
    if p==4:
        code+=[('SET',1,0),*delay(3)]+[('OUT',0,1),*delay(3)]*8
    else:
        code+=[('COUNT',8),('SET',1,0),*delay(p-1),'data:',
               ('OUT',0,1),*delay(p-2),('NEXT','data')]
    return assemble([*code,('SET',1,1),*delay(max(p-5,0)),('JUMP','ready')])

def boot(baud,mode='relay'):
    p=period(baud)
    return [word(0),word(0,bank=1),*image(rx(p)),*image(tx(p),bank=1),
            word(8,{'host':0,'relay':1}[mode]),word(5,3)]

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baud',type=int)
    parser.add_argument('--mode',choices=['host','relay' ],default='relay')
    cfg=parser.parse_args()
    print(f'{TICK_HZ/period(cfg.baud):.4f} baud',file=sys.stderr)
    for cmd in boot(cfg.baud,cfg.mode):
        print(f'{cmd:08X}')
