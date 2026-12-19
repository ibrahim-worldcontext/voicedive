import numpy as np

from voicefx import RobotVoice


def _tone(n, f=180, rate=24000):
    t = np.arange(n) / rate
    return (np.sin(2 * np.pi * f * t) * 12000).astype(np.int16)


def test_same_length_and_int16():
    fx = RobotVoice()
    x = _tone(4800)
    y = fx.process(x.tobytes())
    assert len(y) == len(x.tobytes())


def test_chunked_equals_whole():
    x = _tone(9600)
    whole = RobotVoice().process(x.tobytes())
    fx = RobotVoice()
    parts = fx.process(x[:3000].tobytes()) + fx.process(x[3000:7001].tobytes()) + fx.process(x[7001:].tobytes())
    a = np.frombuffer(whole, np.int16).astype(int)
    b = np.frombuffer(parts, np.int16).astype(int)
    assert np.abs(a - b).max() <= 1          # no clicks at chunk joins


def test_never_clips():
    x = (np.ones(4800) * 32000).astype(np.int16)
    y = np.frombuffer(RobotVoice().process(x.tobytes()), np.int16)
    assert np.abs(y.astype(int)).max() < 32767


def test_off_is_passthrough():
    x = _tone(2400)
    fx = RobotVoice(amount=0.0)
    assert fx.process(x.tobytes()) == x.tobytes()


def test_actually_changes_the_sound():
    x = _tone(4800)
    y = np.frombuffer(RobotVoice().process(x.tobytes()), np.int16).astype(float)
    assert np.abs(y - x).mean() > 500
