"""Test the public command-line formats and the exact NOR images used in simulation."""
import sys, subprocess, unittest, struct
from pathlib import Path
from binascii import crc_hqx
root=Path(__file__).resolve().parents[1]
fw=root/'firmware'
sys.path.insert(0,str(fw))
from boot_image import pack, unpack

def cli(*args):
    return subprocess.check_output([sys.executable,'-B',str(fw/'build.py'),*args])

class Images(unittest.TestCase):
    def test_both_formats(self):
        for demo in ['spi0','spi1','spi2','spi3','onewire','i2c','target','relay']:
            with self.subTest(demo=demo):
                words=[int(w,16) for w in cli(demo).splitlines()]
                image=cli(demo,'--flash')
                self.assertEqual(unpack(image),words)
                self.assertEqual(cli(demo,'--binary'),image[4:-2])

    def test_supplied_images(self):
        self.assertEqual(crc_hqx(b'123456789',65535),0x29b1)
        for stem in ['bringup','relay']:
            f=root/'examples'/stem
            data=f.with_suffix('.bin').read_bytes()
            words=[int(w,16) for w in f.with_suffix('.hex').read_text().splitlines()]
            self.assertEqual(unpack(data),words)
            self.assertEqual(pack(words),data)
            for i in range(len(data)*8):
                corrupt=bytearray(data)
                corrupt[i//8]^=1<<(i%8)
                with self.assertRaises(ValueError): unpack(corrupt)
            for n in range(len(data)):
                with self.assertRaises(ValueError): unpack(data[:n])
            with self.assertRaises(ValueError): unpack(data+b'\xff')

    def test_limits(self):
        page,start=0x10000000,0x50000001
        for n in [2,510]:
            commands=[0]*(n-2)+[page,start]
            self.assertEqual(unpack(pack(commands)),commands)
        for words in ([],[start],[0]*509+[page,start],[page,0],[start,page,start],
                      [0x60000000,page,start],[page,0x50000003],[page|1<<16,start],
                      [page|1<<21,start],[0x80000001,0x48000001,page,start],
                      [0x40000001]*33+[page,start],[0x20000400,page,start],
                      [0x80000002,page,start],[0x40000100,page,start],[page,page,start]):
            with self.assertRaises(ValueError): pack(words)
            raw=struct.pack('>HH'+'I'*len(words),0xd606,len(words),*words)
            with self.assertRaises(ValueError): unpack(raw+struct.pack('>H',crc_hqx(raw,65535)))

if __name__=='__main__':
    unittest.main(verbosity=2)
