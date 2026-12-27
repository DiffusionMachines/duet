"""SPI command encoder and engine instruction helpers."""
from engine import assemble

def word(op, payload=0, bank=0, index=0):
    if op not in range(10) or bank not in (0,1) or not 0<=index<64 or not 0<=payload<65536:
        raise ValueError('invalid command')
    return (op<<28) | (bank<<27) | (index<<21) | payload

def image(words, bank=0, page=0):
    if not 1<=len(words)<=64 or page not in (0,1):
        raise ValueError('invalid code page')
    return [word(9 if page else 1,x,bank,i) for i,x in enumerate(words)]

def assemble04(program):
    """Keep labels tied to one word per instruction. Edge source must match MODE."""
    source=[]
    special={}
    n=0
    for item in program:
        if not isinstance(item,str):
            if item[0] in ('CAP','EDGE'):
                special[n]=8
                item=('IN' if item[0]=='CAP' else 'WAIT',*item[1:])
            n+=1
        source.append(item)
    return [w|special.get(i,0) for i,w in enumerate(assemble(source))]

def spi_target():
    # P0=SCK, P1=MOSI, P2=MISO and P3=CS_n. One byte per selection.
    return assemble04([('PULL',),('COUNT',8),'loop:',('OUT',2,0),
        ('EDGE',0,1),('CAP',1,0),('EDGE',0,0),('NEXT','loop'),
        ('PUSH',),('Z',4),('END',0)])
