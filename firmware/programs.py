"""These functions assemble firmware only. One tick = two clocks = 1/24 MHz."""
from engine import assemble

def uart_tx(period=208):
    return assemble([
        ('SET',1,1), ('PULL',), ('COUNT',8), ('SET',1,0), ('DELAY',period-1),
        'bits:', ('OUT',0,1), ('DELAY',period-2), ('NEXT','bits'),
        ('SET',1,1), ('DELAY',period-1), ('END',0)])

def uart_rx(period=208):
    return assemble([
        'idle:', ('WAIT',0,1), ('WAIT',0,0), ('DELAY',period//2-1),
        ('IF',0,1,'idle'), ('COUNT',8), ('DELAY',period-2),
        'bits:', ('IN',0,1), ('DELAY',period-2), ('NEXT','bits'),
        ('IF',0,0,'bad'), ('PUSH',), ('END',0), 'bad:', ('END',1)])

def spi(mode):
    # P0=SCK P1=MOSI P2=MISO P3=CS#. MSB first, 12 ticks per half cycle.
    if mode not in range(4):
        raise ValueError(mode)
    idle = mode >> 1
    lead, trail = ('SET',1,1-idle), ('SET',1,idle)
    seq = [('SET',11,8|idle), ('PULL',), ('COUNT',8), ('SET',8,0)]
    if mode & 1:
        seq += [('DELAY',11),'bit:',lead,('OUT',1,0),('DELAY',10),
                trail,('DELAY',1),('IN',2,0),('DELAY',8),('NEXT','bit')]
    else:
        seq += [('DELAY',1),'bit:',('OUT',1,0),('DELAY',9),lead,
                ('DELAY',1),('IN',2,0),('DELAY',9),trail,('NEXT','bit')]
    return assemble(seq + [('DELAY',10),('SET',8,8),('PUSH',),('END',0)])

def i2c_read(khz=400):
    # P0=SCL P1=SDA. Require OD=0b0011. TX holds (7-bit address << 1) | 1.
    low, high = {400:(34,26),100:(124,116)}[khz]
    def fall():
        return [('SET',1,0),('DELAY',7)]
    def rise():
        return [('DELAY',low-9),('SET',1,1),('WAIT',0,1)]
    # Each cell starts with SCL falling. Allow 8 ticks before changing SDA.
    # Keep SDA released for the read data and the controller's final NACK.
    released = [('SET',1,0),('DELAY',low-1),('SET',1,1),('WAIT',0,1)]
    return assemble([
        ('SET',3,3),('PULL',),('COUNT',8),('WAIT',0,1),('WAIT',1,1),
        ('DELAY',low),('SET',2,0),('DELAY',high-1),
        'addr:',*fall(),('OUT',1,0),*rise(),('DELAY',high-3),('NEXT','addr'),
        *fall(),('SET',2,2),*rise(),('DELAY',high//2-2),('IF',1,1,'nack'),
        ('COUNT',8),('DELAY',high-high//2-2),
        'data:',*released,('DELAY',high//2-2),('IN',1,0),
        ('DELAY',high-high//2-2),('NEXT','data'),
        *released,('DELAY',high-3),('PUSH',),
        'stop:',*fall(),('SET',2,0),*rise(),('DELAY',high-2),('SET',2,2),
        ('DELAY',low),('END',0),
        'nack:',('DELAY',high-high//2-1),*fall(),('SET',2,0),*rise(),
        ('DELAY',high-2),('SET',2,2),('DELAY',low),('END',1)])

def jtag_shift():
    # Start already in Shift-DR. P0=TCK P1=TDI P2=TDO P3=TMS.
    pulse = [('OUT',1,1),('DELAY',8),('SET',1,1),('DELAY',1),
             ('IN',2,1),('DELAY',9),('SET',1,0)]
    return assemble([('SET',11,0),('PULL',),('COUNT',7),'bit:',*pulse,
                     ('NEXT','bit'),('SET',8,8),*pulse,('PUSH',),('END',0)])

def ps2_rx():
    # Device to host. Push data and parity separately. Host checks odd parity.
    sample = [('WAIT',0,1),('WAIT',0,0),('IN',1,1)]
    return assemble([('WAIT',0,1),('WAIT',0,0),('IF',1,1,'bad'),('COUNT',8),
                     'bit:', *sample,('NEXT','bit'),('PUSH',),*sample,('PUSH',),
                     ('WAIT',0,1),('WAIT',0,0),('IF',1,0,'bad'),('END',0),
                     'bad:',('END',1)])

def uart_stream_tx(pin, period=208):
    """Idle high until there is data. No host rearm between characters."""
    m=1<<pin
    return assemble([('SET',m,m),'ready:',('PARK',2,0),('PULL',),('COUNT',8),
                     ('SET',m,0),('DELAY',period-1),'bit:',('OUT',pin,1),
                     ('DELAY',period-2),('NEXT','bit'),('SET',m,m),
                     ('DELAY',period-1),('JUMP','ready')])

def uart_stream_rx(pin, period=208):
    return assemble(['idle:',('PARK',1,pin),('PARK',0,pin),('DELAY',period//2-1),
                     ('IF',pin,1,'idle'),('COUNT',8),('DELAY',period-2),
                     'bit:',('IN',pin,1),('DELAY',period-2),('NEXT','bit'),
                     ('IF',pin,0,'bad'),('PUSH',),('JUMP','idle'),'bad:',('END',1)])

def i2c_write(khz=400):
    """Single data byte following the address. ACK checked after each byte."""
    low, high = {400:(34,26),100:(124,116)}[khz]
    def octet(label):
        return [('PULL',),('COUNT',8),label+':',('SET',1,0),('DELAY',7),
                ('OUT',1,0),('DELAY',low-9),('SET',1,1),('WAIT',0,1),
                ('DELAY',high-3),('NEXT',label),('SET',1,0),('DELAY',7),
                ('SET',2,2),('DELAY',low-9),('SET',1,1),('WAIT',0,1),
                ('DELAY',high//2-2),('IF',1,1,'fail')]
    def stop(code):
        return [('DELAY',high-high//2-1),('SET',1,0),('DELAY',7),('SET',2,0),
                ('DELAY',low-9),('SET',1,1),('WAIT',0,1),('DELAY',high-2),
                ('SET',2,2),('DELAY',low),('END',code)]
    return assemble([('WAIT',0,1),('WAIT',1,1),('DELAY',low),
                     ('SET',2,0),('DELAY',high-3),*octet('address'),
                     ('DELAY',high-high//2-3),*octet('data'),*stop(0),'fail:',*stop(1)])

def onewire():
    """P0 open-drain. Reset, presence, write one byte and read one byte, LSB first.
    At 24 MHz issue rate, use 70 us slots. OUT releases a one after 6 us,
    leaves a zero low for 60 us. Sample read slots at 14 us.
    """
    return assemble([
        ('SET',1,1), ('WAIT',0,1), ('SET',1,0),
        ('DELAY',3840), ('DELAY',3840), ('DELAY',3839),
        ('SET',1,1), ('DELAY',1679), ('IF',0,1,'absent'),
        ('DELAY',3280), ('DELAY',3280), ('DELAY',3280), ('WAIT',0,1),
        ('PULL',), ('COUNT',8),
        'write:', ('SET',1,0), ('DELAY',143), ('OUT',0,1), ('DELAY',1295),
        ('SET',1,1), ('DELAY',238), ('NEXT','write'),
        ('COUNT',8), 'read:', ('SET',1,0), ('DELAY',143), ('SET',1,1),
        ('DELAY',191), ('IN',0,1), ('DELAY',1342), ('NEXT','read'),
        ('PUSH',), ('END',0), 'absent:', ('END',1)])
