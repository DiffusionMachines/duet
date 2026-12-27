"""Convert saved pin-level tests into FPGA inputs and separate host-only expected outputs."""
import sys, subprocess, collections,json
from pathlib import Path
root=Path(__file__).resolve().parents[1]
def get(path):
 p=subprocess.Popen(['fst2vcd','-f',str(path)],stdout=subprocess.PIPE,text=True)
 state=collections.defaultdict(int); labels={}
 high=False;seen=False; raw=False
 for l in p.stdout:
    if l.startswith('$var'):
        _,_,_,symbol,n,*_=l.split();labels[symbol]=n
    if l.startswith('#'):
        if high:
            yield levels, state['uo_out']|(state['uio_out']<<8)|(state['uio_oe']<<16)
        high=False
        # Values already established by previous time step, before the active edge.
        levels=((state['ui_in']&112)<<10)|(state['ui_in']&15)<<8|state['uio_in']|state['ena']<<13|state['rst_n']<<12
    elif l[0]=='b':
        b,key=l[1:].split();state[labels[key]]=int(b.replace('x','0').replace('z','0'),2)
    elif l[0] in '01':
        key=labels[l[1:].strip()]
        state[key]=int(l[0])
        if key=='clk' and l[0]=='1' and seen:high=True
        if key=='clk':seen=True
 if high: yield levels,state['uo_out']|(state['uio_out']<<8)|(state['uio_oe']<<16)
 if p.wait():raise RuntimeError(path)
def emit(out,name,vin,vout,n):
 assert len(vin)<=32768 and len(vout)<=32768,(name,len(vin),len(vout))
 vin[-1]|=1<<31
 with (out/(name+'.stim')).open('w') as w:w.writelines('%08x\n'%d for d in vin)
 with (out/(name+'.expect')).open('w') as w:w.writelines('%d %06x\n'%p for p in vout)
 print(name,n,len(vin),len(vout),flush=True)
 return [name,n,len(vin),len(vout)]
def pack(out,name,src):
 vin=[];vout=[];n=0;prev=None;result=[]
 # OE and drive are combinationally forced to zero when the next sampled
 # vector asserts reset or disable. The FPGA recorder sees this at the
 # end of the current cycle, after it has presented the next input.
 stream=iter(get(root/src))
 cur=next(stream)
 while cur:
    i,o=cur
    cur=next(stream,None)
    if cur and cur[0]&0x3000!=0x3000:o&=255
    if n and i&0x3000!=0x3000 and prev&0x3000!=0x3000 and len(vin)>14000:
        result.append(emit(out,name+str(len(result)),vin,vout,n))
        vin=[];vout=[];n=0
    if not vin or i!=prev or vin[-1]>>17>=16383:vin.append(i)
    else:vin[-1]+=1<<17
    if not vout or o!=vout[-1][1]:vout.append((n,o))
    n+=1;prev=i
 result.append(emit(out,name+str(len(result)),vin,vout,n))
 return result

if __name__ == '__main__':
 dest = root/'fpga/vectors'
 items = pack(dest,'boot','run/rtl/test_boot/tb.fst')
 index = dest/'index.txt'
 rows = [s for s in index.read_text().splitlines() if not s.startswith('boot')]
 rows.extend(' '.join(map(str,it)) for it in items)
 index.write_text('\n'.join(rows)+'\n')
