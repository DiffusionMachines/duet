"""Compile engine pages first, then encode the host commands that load them."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict

from ..commands import A, B, Command, image, word
from ..isa import remap

PINS_PER_BANK = 4
Page = list[int]


@dataclass(frozen=True)
class Engine:
    """One bank, with an optional second page and optional pin configuration."""

    primary: Page
    alternate: Page | None = None
    open_drain: int | None = None
    timeout: int | None = None

    def load(self, bank: int, pins: tuple[int, ...] | None = None) -> list[int]:
        if pins is not None and (
            len(set(pins)) != len(pins)
            or any(type(p) is not int or p not in range(PINS_PER_BANK) for p in pins)
        ):
            raise ValueError("use distinct local pins 0..3")
        commands = []
        if self.open_drain is not None:
            mask = self.open_drain
            if pins is not None:
                mask = sum(1 << pin for i, pin in enumerate(pins) if mask & (1 << i))
            commands.append(word(Command.MODE, mask, bank))
        if self.timeout is not None:
            commands.append(word(Command.TIMEOUT, self.timeout, bank))
        for slot, page in enumerate((self.primary, self.alternate)):
            if page is not None:
                code = page if pins is None else remap(page, pins)
                commands.extend(image(code, bank, slot))
        return commands


class Protocol(BaseModel, ABC):
    """Validated settings for a protocol. Loading never starts an engine."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    @abstractmethod
    def engines(self) -> tuple[Engine] | tuple[Engine, Engine]:
        """Programs in bank order, A followed by optional B."""

    def setup(self) -> list[int]:
        engines = self.engines()
        commands = [word(Command.CLEAR, bank=A)]
        if len(engines) == 2:
            commands.append(word(Command.CLEAR, bank=B))
        for bank, engine in enumerate(engines):
            commands.extend(engine.load(bank))
        return commands
