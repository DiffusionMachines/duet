"""FT232H connected to Duet's dedicated host SPI, with a separate test NOR on A."""
import argparse
import asyncio
from flash import Flash

PATTERN = b'DUET'+bytes.fromhex('00 ff 55 aa')
ADDRESS = 0x100

async def check(chip,write=False):
    await chip.install()
    await chip.ready()
    ident=(await chip.frame(b'\x9f\0\0\0'))[1:]
    print('JEDEC ID',ident.hex(' '))
    if ident not in (bytes.fromhex('ef4018'),bytes.fromhex('ef7018')):
        raise IOError('unexpected flash ID')
    if write:
        await chip.program_blank(ADDRESS,PATTERN)
    data=await chip.read(ADDRESS,len(PATTERN))
    print('000100',data.hex(' '),'MATCH' if data==PATTERN else 'different from test pattern')
    if write and data!=PATTERN:
        raise IOError('verification failed')
    return data

def main():
    arg=argparse.ArgumentParser(description=__doc__)
    arg.add_argument('--url',default='ftdi://ftdi:232h/1')
    arg.add_argument('--program-blank',action='store_true',
                     help='write eight bytes at 0x100 on a dedicated disposable test flash')
    opt=arg.parse_args()
    from pyftdi.spi import SpiController
    spi=SpiController()
    spi.configure(opt.url)
    try:
        port=spi.get_port(cs=0,freq=1e6,mode=0)
        async def exchange(x):
            data=port.exchange(x.to_bytes(4,'big'),duplex=True)
            if len(data)!=4: raise IOError('short host SPI response')
            return int.from_bytes(data[2:],'big')
        asyncio.run(check(Flash(exchange),opt.program_blank))
    finally:
        spi.terminate()

if __name__=='__main__':
    main()
