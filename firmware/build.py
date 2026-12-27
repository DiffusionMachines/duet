"""Emit one 32-bit mode-0 SPI command per line, raw binary, or a bootable NOR image."""
import argparse
import sys
import programs as fw
from duet import image, word, spi_target


def boot(name):
    frames = [word(0), word(0, bank=1)]
    if name=='relay':
        frames += image(fw.uart_stream_rx(0,24))
        frames += image(fw.uart_stream_tx(0,24), 1)
        return frames + [word(8,1), word(5,3)]
    if name == 'i2c':
        frames += [word(2,3)] + image(fw.i2c_read()) + image(fw.i2c_write(),page=1)
        return frames + [word(4,0x55),word(5,1)]
    if name == 'onewire':
        frames += [word(2,1)] + image(fw.onewire())
        return frames + [word(4,0x33),word(5,1)]
    if name == 'target':
        frames += [word(2,0x3c0)] + image(spi_target())
        return frames + [word(4,0x9b),word(5,1)]
    if name.startswith('spi'):
        return frames + image(fw.spi(int(name[-1]))) + [word(4,0x53),word(5,1)]
    raise ValueError(name)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('demo', choices=['relay','i2c','target','onewire',
                                         'spi0','spi1','spi2','spi3'])
    fmt=parser.add_mutually_exclusive_group()
    fmt.add_argument('--binary',action='store_true',help='raw host words, big endian')
    fmt.add_argument('--flash',action='store_true',help='boot image for flash address 0')
    args=parser.parse_args()
    words=boot(args.demo)
    if args.flash:
        from boot_image import pack
        sys.stdout.buffer.write(pack(words))
    elif args.binary:
        sys.stdout.buffer.write(b''.join(w.to_bytes(4,'big') for w in words))
    else:
        for frame in words:
            print(f'{frame:08x}')
