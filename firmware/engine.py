"""Reference ISA and tick model for one four-pin bank. Standard Python 3.9+."""
from dataclasses import dataclass, field

# Operand widths, most significant operand first. Operands packed against bit 0.
OPS = {
    'END': (8,), 'SET': (4,4), 'Z': (4,), 'OUT': (2,1), 'IN': (2,1),
    'PULL': (), 'PUSH': (), 'COUNT': (8,), 'NEXT': (6,), 'IF': (2,1,6),
    'WAIT': (2,1), 'DELAY': (12,), 'JUMP': (6,), 'PARK': (2,2)
}

def assemble(source):
    """Labels are strings ending with ':'. Each tuple becomes a 16-bit word."""
    labels, code = {}, []
    for item in source:
        if isinstance(item, str):
            if not item.endswith(':') or item[:-1] in labels:
                raise ValueError(item)
            labels[item[:-1]] = len(code)
        else:
            code.append(item)
    if not 1 <= len(code) <= 64:
        raise ValueError('image must contain 1..64 words')
    words = []
    for op, *args in code:
        if len(args) != len(OPS[op]):
            raise ValueError(op)
        data = 0
        for arg, width in zip(args, OPS[op]):
            x = labels[arg] if isinstance(arg, str) else arg
            if not 0 <= x < 1 << width:
                raise ValueError((op, x))
            data = (data << width) | x
        if op in ('DELAY','COUNT') and data == 0:
            raise ValueError('zero length')
        if op in ('NEXT','IF','JUMP') and data & 63 >= len(code):
            raise ValueError('branch out of image')
        words.append((list(OPS).index(op) << 12) | data)
    return words

def decode(word):
    if not 0 <= word <= 65535 or word >> 12 >= len(OPS):
        raise ValueError('opcode')
    op = list(OPS)[word >> 12]
    data = word & 4095
    args = []
    for w in reversed(OPS[op]):
        args.insert(0, data & ((1 << w) - 1))
        data >>= w
    if data or (op in ('COUNT','DELAY') and not args[0]):
        raise ValueError('operand')
    return (op, *args)

@dataclass
class Bank:
    code: list
    tx: list = field(default_factory=list)
    od: int = 0
    timeout: int = 60000
    rx: list = field(default_factory=list, init=False)
    pc: int = 0
    delay: int = 0
    waited: int = 0
    count: int = 0
    value: int = 0
    enable: int = 0
    sr_out: int = 0
    sr_in: int = 0
    status: object = None

    def __post_init__(self):
        if not (1 <= len(self.code) <= 64 and 0 <= self.od < 16 and
                0 < self.timeout <= 65535 and len(self.tx) <= 32 and
                all(0 <= v < 256 for v in self.tx)):
            raise ValueError('invalid bank configuration')
        self.tx = list(self.tx)

    def pins(self):
        # Physical output enable and data. Open drain is enforced after decoding.
        oe = self.enable & ~(self.value & self.od)
        return oe, self.value & oe

    def fault(self, reason):
        self.status, self.enable = reason, 0

    def tick(self, sense):
        """One issue slot. sense is the already synchronized four-bit sample."""
        if self.status is not None:
            return
        if self.delay:
            self.delay -= 1
            return
        if self.pc >= len(self.code):
            return self.fault('pc')
        try:
            op, *a = decode(self.code[self.pc])
        except ValueError:
            return self.fault('illegal')
        self.pc += 1
        if op == 'END':
            self.status = a[0]  # Preserve the idle levels chosen by the program.
        elif op == 'SET':
            mask, v = a
            self.enable |= mask
            self.value = (self.value & ~mask) | (v & mask)
        elif op == 'Z':
            self.enable &= ~a[0]
        elif op == 'OUT':
            p, lsb = a
            bit = (self.sr_out & 1) if lsb else (self.sr_out >> 7)
            self.sr_out = self.sr_out >> 1 if lsb else (self.sr_out << 1) & 255
            self.enable |= 1 << p
            self.value = (self.value & ~(1 << p)) | (bit << p)
        elif op == 'IN':
            p, lsb = a
            bit = (sense >> p) & 1
            self.sr_in = ((self.sr_in >> 1) | (bit << 7)) if lsb else ((self.sr_in << 1) | bit) & 255
        elif op == 'PULL':
            if not self.tx:
                return self.fault('tx_empty')
            self.sr_out = self.tx.pop(0)
        elif op == 'PUSH':
            if len(self.rx) == 32:
                return self.fault('rx_full')
            self.rx.append(self.sr_in)
            self.sr_in = 0
        elif op == 'COUNT':
            self.count = a[0]
        elif op == 'NEXT':
            if not self.count:
                return self.fault('counter')
            self.count -= 1
            if self.count:
                self.pc = a[0]
        elif op == 'IF':
            if (sense >> a[0]) & 1 == a[1]:
                self.pc = a[2]
        elif op == 'WAIT':
            if (sense >> a[0]) & 1 != a[1]:
                self.pc -= 1
                self.waited += 1
                if self.waited >= self.timeout:
                    self.fault('timeout')
            else:
                self.waited = 0
        elif op == 'DELAY':
            self.delay = a[0] - 1
        elif op == 'PARK':
            # Safe idle only. 0/1 wait for pin level, 2 for TX data, 3 for RX space.
            kind, pin = a
            ready = ((sense >> pin) & 1) == kind if kind < 2 else (
                bool(self.tx) if kind == 2 else len(self.rx) < 32)
            if not ready:
                self.pc -= 1
        elif op == 'JUMP':
            self.pc = a[0]
