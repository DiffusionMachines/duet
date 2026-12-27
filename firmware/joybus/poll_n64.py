"""Duet at 48 MHz, Bank A pin 0. Print one host SPI word per line."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from duet import image, word, assemble

def program():
    # One instruction tick = 1/24 microsecond. Open-drain SET high releases.
    low, release = ('SET',1,0), ('SET',1,1)
    code = [
        ('WAIT',0,1), ('COUNT',7),
        'zero:', low, ('DELAY',71), release, ('DELAY',22), ('NEXT','zero'),
        low, ('DELAY',23), release, ('DELAY',71),  # final bit of poll 0x01
        low, ('DELAY',23), release,                # host stop
        ('WAIT',0,1)]
    for i in range(4):
        label = f'byte{i}'
        code += [('COUNT',8), label+':', ('WAIT',0,0), ('DELAY',47),
                 ('IN',0,0), ('WAIT',0,1), ('NEXT',label), ('PUSH',)]
    # Require a final low pulse and return to idle, without validating its width.
    return assemble(code + [('WAIT',0,0), ('WAIT',0,1), ('END',0)])

def setup():
    return [word(0), word(0, bank=1), word(2,1), word(3,480)] + image(program())

if __name__=='__main__':
    for x in setup()+[word(5,1)]:
        print(f'{x:08X}')
