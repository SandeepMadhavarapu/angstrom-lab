"""The ESP32 driver, exercised against a fake device that speaks the protocol."""

from collections import deque

import numpy as np
import pytest

from angstrom_lab.instruments import ESP32Rod, ProtocolError, parse_sample


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        self.now += 0.05
        return self.now


class FakeDevice:
    """Acknowledges commands and streams a sine-wave rod after START."""

    def __init__(self, reject=None, inject_noise=True, stop_after=None):
        self.out = deque()
        self.written = []
        self.rate = 10.0
        self.period = 60.0
        self.reject = reject
        self.inject_noise = inject_noise
        self.stop_after = stop_after

    def write_line(self, line):
        self.written.append(line)
        if self.reject and line.startswith(self.reject):
            self.out.append("ERR out of range")
            return
        if line.startswith("RATE"):
            self.rate = float(line.split()[1])
        elif line.startswith("PERIOD"):
            self.period = float(line.split()[1])
        self.out.append(f"OK {line}")
        if line == "START":
            self._stream()

    def _stream(self):
        n = int(self.period * 6 * self.rate) + 5
        f = 1 / self.period
        for i in range(n if self.stop_after is None else self.stop_after):
            t = i / self.rate
            t1 = 22.0 + 2.0 * np.sin(2 * np.pi * f * t)
            t2 = 22.0 + 1.0 * np.sin(2 * np.pi * f * t - 0.7)
            heater = int((t % self.period) < self.period / 2)
            self.out.append(f"D,{int(round(t * 1000))},{t1:.4f},{t2:.4f},{heater}")
            if self.inject_noise and i == 10:
                self.out.append("D,garbled")              # corrupt line
                self.out.append(self.out[-2])             # repeated sample

    def read_line(self, timeout):
        return self.out.popleft() if self.out else None


def test_parse_sample():
    assert parse_sample("D,1500,23.5,22.1,1") == (1.5, 23.5, 22.1, 1)
    for bad in ["X,1,2,3,0", "D,1,2,3", "D,a,2,3,0", "D,1,2,3,7"]:
        with pytest.raises(ProtocolError):
            parse_sample(bad)


def test_acquire_returns_clean_trace_and_counts_bad_lines():
    dev = FakeDevice()
    rod = ESP32Rod(dev, x1=0.02, x2=0.06, clock=FakeClock())
    trace = rod.acquire(heater_period=60, n_cycles=6, sample_rate=10)
    assert len(trace.t) >= 6 * 60 * 10 - 1
    assert trace.meta["dropped_lines"] == 2
    assert trace.temp1[0] == pytest.approx(0.0)     # reported above ambient
    assert dev.written[:3] == ["RATE 10", "PERIOD 60", "START"]
    assert dev.written[-1] == "STOP"


def test_device_rejection_is_raised():
    rod = ESP32Rod(FakeDevice(reject="PERIOD"), 0.02, 0.06, clock=FakeClock())
    with pytest.raises(ProtocolError, match="rejected"):
        rod.acquire(60, 6, 10)


def test_stalled_stream_raises_and_still_stops_heater():
    dev = FakeDevice(stop_after=50)
    rod = ESP32Rod(dev, 0.02, 0.06, clock=FakeClock())
    with pytest.raises(ProtocolError, match="stopped streaming"):
        rod.acquire(60, 6, 10)
    assert dev.written[-1] == "STOP"
