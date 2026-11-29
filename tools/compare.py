"""Compare two renders. python tools/compare.py a.wav b.wav

Prints the level of the difference relative to the signal: below -90 dB is identical for any
listener (24-bit rounding sits near -140 dB); -20 to -40 dB means the same sounds with
different noise grain.
"""
import sys

import numpy as np
import soundfile as sf


def rms_db(x):
    return 20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-12)


def compare(a_path, b_path):
    a, sra = sf.read(a_path, always_2d=True)
    b, srb = sf.read(b_path, always_2d=True)
    assert sra == srb, (sra, srb)
    n = min(len(a), len(b))
    a, b = a[:n], b[:n]
    d = a - b
    return dict(
        length_s=(len(a) / sra, len(b) / srb),
        level_db=(round(rms_db(a), 2), round(rms_db(b), 2)),
        diff_vs_signal_db=round(rms_db(d) - rms_db(a), 1),
        max_abs_diff=float(np.abs(d).max()),
        correlation=round(float(np.corrcoef(a.ravel(), b.ravel())[0, 1]), 5),
    )


if __name__ == '__main__':
    for k, v in compare(sys.argv[1], sys.argv[2]).items():
        print(f'{k:>18}: {v}')
