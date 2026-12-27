"""Load-time pin binding. No analog simulation or physical adapter control."""
from dataclasses import dataclass
from typing import Optional

@dataclass(frozen=True)
class Level:
    """Connector-side nominal domain and optional driver setting in mA."""
    voltage_mv: int = 3300
    drive_ma: Optional[int] = None

@dataclass(frozen=True)
class Pin:
    signal: str
    uio: int
    mode: str
    level: Level

@dataclass(frozen=True)
class Target:
    name: str
    # Each entry lists one supported domain and its push-pull and sink settings.
    options: tuple
    # Group numbers indexed by global UIO. Equal groups share one supply.
    groups: tuple

# Empty drive lists mean the driver is fixed, with no selectable current code.
TINY_TAPEOUT = Target('TT IHP demo', ((3300, (), ()),), (0,)*8)
# Illustrative capabilities for design exploration only. No part selected.
MODEL_ADAPTER = Target('model only', ((1800, (2,4), (2,)),
                                      (3300, (2,4,8), (2,4))), (0,)*4+(1,)*4)

def bind(target, pins, modes, levels=None):
    """Resolve named requests after pin assignment. Missing requests use 3.3 V."""
    levels = {} if levels is None else levels
    if set(levels)-set(pins) or set(pins)!=set(modes):
        raise ValueError('unknown or missing signal')
    result=[]
    for signal, uio in sorted(pins.items(), key=lambda pair: pair[1]):
        setting=levels.get(signal, Level())
        if not isinstance(setting,Level):
            raise TypeError('expected Level(voltage_mv, drive_ma)')
        result.append(Pin(signal,uio,modes[signal],setting))
    return validate(target,tuple(result))

def validate(target, *bindings):
    """Merge endpoint bindings and check for conflicts before releasing reset."""
    rails,claimed={},set()
    result=[]
    for binding in bindings:
        for pin in binding:
            i,mode=pin.uio,pin.mode
            if type(i)!=int or not 0<=i<8 or i in claimed:
                raise ValueError('invalid or conflicting UIO')
            if mode not in ('input','push_pull','open_drain'):
                raise ValueError('unknown drive mode')
            mv,ma=pin.level.voltage_mv,pin.level.drive_ma
            if type(mv)!=int or mv<=0:
                raise ValueError('expected positive integer millivolts')
            caps=next((row for row in target.options if row[0]==mv),None)
            if caps is None:
                raise ValueError(f'{target.name} does not support {mv} mV')
            if ma is not None:
                if mode=='input':
                    raise ValueError('input has no driver setting')
                allowed=caps[1 if mode=='push_pull' else 2]
                if type(ma)!=int or ma<=0 or ma not in allowed:
                    raise ValueError(f'{pin.signal}: unsupported {mode} drive at {mv} mV')
            group=target.groups[i]
            if rails.setdefault(group,mv)!=mv:
                raise ValueError('conflicting voltage requests on a shared supply')
            claimed.add(i)
            result.append(pin)
    return tuple(result)
