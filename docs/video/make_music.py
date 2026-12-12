"""Original ambient track, synthesised from scratch (no samples): soft pads + light arpeggio.
Free of any third-party copyright because every sample is computed here."""
import numpy as np, wave, sys
SR = 44100
dur = float(sys.argv[2]) if len(sys.argv) > 2 else 170.0
bpm = 84; beat = 60 / bpm
t = np.arange(int(SR * dur)) / SR
def note(m): return 440 * 2 ** ((m - 69) / 12)
# chord progression (Am9 - Fmaj7 - Cadd9 - G6), 4 bars of 4 beats each
prog = [[57, 60, 64, 67, 71], [53, 57, 60, 64, 69], [48, 55, 60, 62, 64], [55, 59, 62, 64, 67]]
bar = 4 * beat
out = np.zeros_like(t)
# pads
for i in range(int(dur / bar) + 1):
    ch = prog[i % 4]
    s, e = int(i * bar * SR), int(min(dur, (i + 1) * bar + 1.5) * SR)
    if s >= len(t): break
    tt = t[s:e] - i * bar
    env = np.minimum(1, tt / 1.2) * np.exp(-np.maximum(0, tt - bar) / 0.8)
    for m in ch:
        f = note(m)
        w = (np.sin(2 * np.pi * f * tt) + 0.35 * np.sin(2 * np.pi * f * 2.003 * tt) + 0.2 * np.sin(2 * np.pi * f * 0.997 * tt))
        out[s:e] += 0.045 * env * w
# arpeggio (eighth notes), soft bell
step = beat / 2
rng = np.random.default_rng(3)
for k in range(int(dur / step)):
    i = int(k * step / bar)
    ch = prog[i % 4]
    if k % 8 in (3, 7) and rng.random() < 0.5: continue
    m = ch[[0, 2, 4, 3, 1, 2, 4, 2][k % 8]] + 12
    s = int(k * step * SR); e = min(len(t), s + int(1.6 * SR))
    tt = t[s:e] - k * step
    env = np.exp(-tt / 0.45) * np.minimum(1, tt / 0.01)
    f = note(m)
    out[s:e] += 0.05 * env * (np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(2 * np.pi * 3 * f * tt) * np.exp(-tt / 0.15))
# soft bass on beat 1
for i in range(int(dur / bar) + 1):
    s = int(i * bar * SR); e = min(len(t), s + int(bar * SR))
    if s >= len(t): break
    tt = t[s:e] - i * bar
    f = note(prog[i % 4][0] - 12)
    out[s:e] += 0.07 * np.exp(-tt / 1.5) * np.minimum(1, tt / 0.03) * np.sin(2 * np.pi * f * tt)
# simple stereo delay/reverb feel
d = int(0.32 * SR)
L = out.copy(); R = out.copy()
L[d:] += 0.35 * out[:-d]; R[int(d * 1.5):] += 0.3 * out[:-int(d * 1.5)]
# fades
fade = np.minimum(1, t / 3) * np.minimum(1, (dur - t) / 4)
st = np.stack([L * fade, R * fade], 1)
st /= np.abs(st).max() / 0.6
with wave.open(sys.argv[1], "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((st * 32767).astype(np.int16).tobytes())
print("ok", dur)
