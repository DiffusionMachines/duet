"""Recover TXD timing, host status and bus captures from replay files."""
from pathlib import Path
from bisect import bisect_right
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from can_duet import parse

def decode(stim, capture, cases):
    rows=[s.split() for s in Path(capture).read_text().splitlines()]
    times=[int(t) for t,_ in rows]
    obs=[int(v,16) for _,v in rows]
    assert all(not v & 0xfefe00 for v in obs)
    def value(t):
        return obs[bisect_right(times,t)-1]
    old=0x4ff
    t=count=msg=reply=0
    statuses=[]
    buffers=[]
    raw=''
    for line in Path(stim).read_text().splitlines():
        v=int(line,16)
        if v & 0x400:
            if count:
                assert count==32
                if msg>>27==12: statuses.append(reply&0xe0ff)
                elif msg>>27==13: assert reply&0xe0ff==0x4000
                elif msg>>27==15:
                    if reply&0x8000: raw+=f'{reply&255:08b}'
                    else:
                        assert len(raw)==136
                        buffers.append(raw)
                        raw=''
            msg=reply=count=0
        elif v&0x100 and not old&0x100:
            count+=1
            msg=msg*2+((v>>9)&1)
            reply=reply*2+(value(t+4)&1)
        t+=1+((v>>15)&65535)
        old=v
    assert not raw
    assert statuses==[0x4003,0x4000,0x4001,0x4002]*len(cases),statuses
    starts=[t for j,t in enumerate(times) if j and obs[j]&0x10100==0x10000 and obs[j-1]&0x10100==0x10100]
    for rate,identifier,data in cases:
        period=48_000_000//rate
        for mode in ('ok','noack','loss'):
            bits=buffers.pop(0)
            assert parse(bits)==(identifier&(identifier-1) if mode=='loss' else identifier,data,mode!='noack')
            start=starts[0]
            # Validate the raw high/low periods on TXD using every cycle.
            # A losing transmitter must stay recessive after withdrawal.
            tx=''
            for i in range(136):
                t=start+i*period
                pin=(value(t)>>8)&1
                assert all(value(c)&0x10100==0x10000+pin*256 for c in range(t,t+period))
                tx+=str(pin)
            if mode=='loss':
                diff=next(j for j in range(len(tx)) if tx[j]!=bits[j])
                assert diff<=12 and tx[diff:]=='1'*(136-diff) and bits[diff]=='0'
            else:
                assert parse(tx)==(identifier,data,False)
                assert sum(a!=b for a,b in zip(tx,bits))==(mode=='ok')
                if mode=='ok':reference=tx
                else:assert tx==reference
            if mode=='loss':assert tx[:diff+1]==reference[:diff+1]
            starts=[x for x in starts if x>=start+136*period]
        if rate==1000000:
            assert parse(buffers.pop(0))==(0x401,bytes(8),True)
            for error in ('crc','stuff'):
                try:parse(buffers.pop(0))
                except ValueError as e:assert str(e)==error
                else:raise AssertionError(error)
        print(f'PASS CAN {rate} bit/s TXD timing, ACK, missing ACK, busy and withdrawal, bus capture decoded')
    assert not buffers and not starts

if __name__=='__main__':
    if not __debug__:raise SystemExit('Enable assertions')
    cases=[(1000000,0x321,b'DUET\x00\xff\x55\xaa'),(500000,0x120,b''),(125000,0x555,b'\xaa\xbb')]
    decode(sys.argv[1],sys.argv[2],cases[:1] if Path(sys.argv[1]).stem=='can0' else cases[1:])
