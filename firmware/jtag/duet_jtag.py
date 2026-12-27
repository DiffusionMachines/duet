"""Four-wire controller for one TAP with a four-bit IR and a 32-clock DR scan."""
from engine import assemble

# A0=TCK, A1=TDI, A2=TDO, A3=TMS. With a 48 MHz core, one tick = 41.67 ns.
# Pulse widths are at least three ticks. Byte boundaries extend the low phase.
def _scan(instruction):
    src = []
    if instruction:
        # From any TAP state, force reset by clocking five TMS ones.
        src.extend([('SET', 11, 8), ('COUNT', 5), 'reset:', ('DELAY', 1),
                    ('SET', 1, 1), ('DELAY', 2), ('SET', 1, 0), ('NEXT', 'reset')])
    # Leave reset for idle and enter Shift-IR, or go from idle to Shift-DR.
    for tms in ('01100' if instruction else '100'):
        src.extend([('SET', 11, int(tms) << 3), ('DELAY', 2),
                    ('SET', 1, 1), ('DELAY', 2)])
    src.append(('SET', 1, 0))
    pulse = [('OUT', 1, 1), ('SET', 1, 1), ('IN', 2, 1),
             ('DELAY', 1), ('SET', 1, 0)]
    width = 4 if instruction else 32
    for offset in range(0, width, 8):
        final = offset + 8 >= width
        label = 'bit' + str(offset)
        count = min(8, width-offset) - int(final)
        src.extend([('PULL',), ('COUNT', count), label+':', *pulse, ('NEXT', label)])
        if final:
            # Assert TMS while TCK is low before the last bit, then enter Exit1.
            src.extend([('SET', 8, 8), *pulse])
        src.append(('PUSH',))
    # TMS is still high. Enter Update, then Run-Test/Idle. Leave TCK low.
    src.extend([('DELAY', 1), ('SET', 1, 1), ('DELAY', 2), ('SET', 11, 0),
                ('DELAY', 2), ('SET', 1, 1), ('DELAY', 2), ('SET', 1, 0), ('END', 0)])
    return assemble(src)

def jtag_pages():
    """Page 0 resets and exchanges one IR nibble. Page 1 exchanges four DR bytes."""
    return _scan(True), _scan(False)
