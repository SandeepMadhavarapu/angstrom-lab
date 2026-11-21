"""Driver for the ESP32 rig in firmware/esp32_angstrom/esp32_angstrom.ino.

Wire protocol (115200 baud, newline-terminated ASCII):

    host -> device   RATE <hz>        set the sample rate
    host -> device   PERIOD <s>       set the heater square-wave period
    host -> device   START            start heating and streaming
    host -> device   STOP             stop heating and streaming
    device -> host   D,<ms>,<t1>,<t2>,<heater>   one sample (temperatures in C)
    device -> host   OK <echo>        command acknowledged
    device -> host   ERR <reason>     command rejected

The transport is injected, so tests drive this class with a fake port and the
hardware is only needed for real runs.
"""

from __future__ import annotations

import time
from typing import Callable, Protocol

import numpy as np

from .base import Trace


class LineTransport(Protocol):
    def write_line(self, line: str) -> None: ...
    def read_line(self, timeout: float) -> str | None: ...


class SerialTransport:
    """pyserial-backed transport. Install with: pip install angstrom-lab[hardware]"""

    def __init__(self, port: str, baud: int = 115200):
        import serial  # imported lazily so the package works without pyserial

        self._port = serial.Serial(port, baud, timeout=0.1)

    def write_line(self, line: str) -> None:
        self._port.write((line + "\n").encode("ascii"))

    def read_line(self, timeout: float) -> str | None:
        self._port.timeout = timeout
        raw = self._port.readline()
        return raw.decode("ascii", errors="replace").strip() or None

    def close(self) -> None:
        self._port.close()


class ProtocolError(RuntimeError):
    pass


def parse_sample(line: str) -> tuple[float, float, float, int]:
    """Parse 'D,<ms>,<t1>,<t2>,<heater>' into (seconds, t1, t2, heater)."""
    parts = line.split(",")
    if len(parts) != 5 or parts[0] != "D":
        raise ProtocolError(f"not a data line: {line!r}")
    try:
        ms, t1, t2, heater = int(parts[1]), float(parts[2]), float(parts[3]), int(parts[4])
    except ValueError as exc:
        raise ProtocolError(f"bad number in {line!r}") from exc
    if heater not in (0, 1):
        raise ProtocolError(f"heater state must be 0 or 1 in {line!r}")
    return ms / 1000.0, t1, t2, heater


class ESP32Rod:
    """Implements the Instrument protocol on real hardware."""

    name = "esp32-rod"

    def __init__(self, transport: LineTransport, x1: float, x2: float,
                 clock: Callable[[], float] = time.monotonic):
        self.transport = transport
        self.x1, self.x2 = x1, x2
        self._clock = clock

    def describe(self) -> dict:
        return {"instrument": self.name, "x1": self.x1, "x2": self.x2}

    def _command(self, line: str, timeout: float = 2.0) -> None:
        self.transport.write_line(line)
        deadline = self._clock() + timeout
        while self._clock() < deadline:
            reply = self.transport.read_line(timeout=0.2)
            if reply is None or reply.startswith("D,"):
                continue
            if reply == f"OK {line}":
                return
            if reply.startswith("ERR"):
                raise ProtocolError(f"device rejected {line!r}: {reply}")
        raise ProtocolError(f"no acknowledgement for {line!r}")

    def acquire(self, heater_period: float, n_cycles: int,
                sample_rate: float) -> Trace:
        expected = int(round(heater_period * n_cycles * sample_rate))
        self._command(f"RATE {sample_rate:g}")
        self._command(f"PERIOD {heater_period:g}")
        self._command("START")
        rows: list[tuple[float, float, float, int]] = []
        dropped = 0
        stall_limit = 10.0 / sample_rate + 2.0
        last_sample = self._clock()
        try:
            while len(rows) < expected:
                line = self.transport.read_line(timeout=1.0)
                if line is None:
                    if self._clock() - last_sample > stall_limit:
                        raise ProtocolError(f"device stopped streaming after {len(rows)} samples")
                    continue
                if not line.startswith("D,"):
                    continue
                try:
                    rows.append(parse_sample(line))
                except ProtocolError:
                    dropped += 1
                    continue
                last_sample = self._clock()
        finally:
            self.transport.write_line("STOP")
        data = np.array(rows)
        t = data[:, 0] - data[0, 0]
        keep = np.concatenate([[True], np.diff(t) > 0])  # drop repeated timestamps
        if (~keep).any():
            dropped += int((~keep).sum())
        ambient1, ambient2 = data[0, 1], data[0, 2]
        return Trace(t=t[keep], temp1=data[keep, 1] - ambient1,
                     temp2=data[keep, 2] - ambient2, heater_period=heater_period,
                     sample_rate=sample_rate,
                     meta={**self.describe(), "dropped_lines": dropped})
