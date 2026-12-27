"""Nine source commands. Compile to existing Duet 16-bit words and 32-bit SPI loads."""
from pathlib import Path
import argparse, re, sys
from duet_timing import Timing
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from duet import assemble04, image, word

def pin(s):
    if not re.fullmatch('P[0-3]',s):
        raise ValueError('Use a bank-local pin P0 through P3')
    return int(s[1])

def compile_page(source, *, clock=None, baud=None, exact=False, report=None):
    timing = Timing(clock, baud, exact, report)
    code=[]
    loop=None
    level={'LOW':0, 'HIGH':1}
    for line,t in enumerate(source.splitlines(),1):
        t=t.partition('#')[0].strip().upper().replace('Μ', 'U')
        if not t: continue
        p=t.split()
        try:
            if p[0].startswith('.'):
                if code:
                    raise ValueError('place timing directives before labels and instructions')
                timing.directive(p[0], t[len(p[0]):].strip())
            elif re.fullmatch('[A-Z][A-Z_0-9]*:',t):
                code.append(t)
            elif p[0]=='SET' and len(p)==3:
                if p[1].startswith('P'):
                    mask=1<<pin(p[1])
                    code.append(('Z',mask) if p[2]=='Z' else ('SET',mask,level[p[2]]*mask))
                else:
                    mask=int(p[1],0)
                    code.append(('Z',mask) if p[2]=='Z' else ('SET',mask,int(p[2],0)))
            elif p[0] in ('IN','OUT') and len(p) in (3,4):
                op=p[0]
                if len(p)==4:
                    if op!='IN' or p[3]!='SAVED': raise ValueError('IN only accepts SAVED')
                    op='CAP'
                code.append((op,pin(p[1]),{'LSB':1,'MSB':0}[p[2]]))
            elif t in ('PULL','PUSH'):
                code.append((t,))
            elif p[0]=='WAIT' and len(p)==2 and p[1] in ('TX_DATA','RX_SPACE'):
                code.append(('PARK',2 if p[1]=='TX_DATA' else 3,0))
            elif p[0]=='WAIT' and len(p)==3 and p[1].startswith('P'):
                n=pin(p[1])
                if p[2] in ('RISE','FALL'):
                    code.append(('EDGE',n,int(p[2]=='RISE')))
                elif p[2] in ('HIGH','LOW'):
                    code.append(('PARK',level[p[2]],n))
                else:
                    code.append(('WAIT',n,{'HIGH_BOUNDED':1,'LOW_BOUNDED':0}[p[2]]))
            elif p[0]=='WAIT':
                code.extend(timing.delay(t[4:].strip(), line))
            elif p[0]=='REPEAT' and len(p)==3 and p[2]=='{':
                if loop is not None: raise ValueError('Only one hardware counter')
                loop=f'_L{line}'
                code.extend([('COUNT',int(p[1],0)),loop+':'])
            elif t=='}' and loop is not None:
                if code[-1]==loop+':': raise ValueError('Empty repeat')
                code.append(('NEXT',loop))
                loop=None
            elif p[0]=='JMP' and len(p)==2:
                code.append(('JUMP',p[1]))
            elif p[0]=='JMP' and len(p)==5 and p[2]=='IF':
                code.append(('IF',pin(p[3]),level[p[4]],p[1]))
            elif p[0]=='END' and len(p)<=2:
                code.append(('END',int(p[1],0) if len(p)==2 else 0))
            else:
                raise ValueError('Unknown syntax')
        except (ValueError,KeyError) as exc:
            raise ValueError(f'Line {line} {t} ({exc})') from exc
    if loop is not None: raise ValueError('Missing closing brace')
    try:
        return assemble04(code)
    except KeyError as exc:
        raise ValueError(f'Unknown label {exc}') from exc

def uart_relay(**options):
    a,b=(compile_page(Path(__file__).with_name(f'{bank}.duet').read_text(), **options) for bank in ['rx','tx'])
    # Start from reset. Both banks are cleared before selecting the shared route.
    return [word(0),word(0,bank=1),*image(a),*image(b,bank=1),word(8,1),word(5,3)]

def main(argv=None, prog=None):
    parser = argparse.ArgumentParser(prog=prog, description=__doc__)
    parser.add_argument('source', nargs='?', type=Path, help='one .duet page, default is the two-bank UART relay')
    parser.add_argument('--clock', help='physical clock, e.g. 48MHz (overrides .clock)')
    parser.add_argument('--baud', help='bit rate (overrides .baud)')
    parser.add_argument('--exact', action='store_true', help='reject timing that requires rounding')
    parser.add_argument('--bank', choices=['A','B'], type=str.upper, help='load one source into A (default) or B')
    parser.add_argument('--flash', action='store_true', help='emit a binary SPI NOR image instead of host words')
    args = parser.parse_args(argv)
    if args.bank and not args.source:
        parser.error('--bank needs a single source file')
    def report(message):
        print(f'warning: {message}', file=sys.stderr)
    options = dict(clock=args.clock, baud=args.baud, exact=args.exact, report=report)
    try:
        if args.source:
            bank = int(args.bank == 'B')
            page = compile_page(args.source.read_text(), **options)
            words = [word(0, bank=bank), *image(page, bank), word(5, 1 << bank)]
        else:
            words = uart_relay(**options)
        if args.flash:
            from boot_image import pack
            sys.stdout.buffer.write(pack(words))
        else:
            for x in words:
                print(f'{x:08X}')
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
