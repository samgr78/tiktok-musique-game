"""Morceau de démo généré (intro calme → montée → drop), pour tester sans fichier audio."""
import numpy as np

from .track import SR

BPM = 126
DROP_AT = 44.0
LENGTH = 75.0


def _hz(n):
    return 440 * 2 ** ((n - 69) / 12)


def _env(n, a, d):
    t = np.arange(n) / SR
    return np.clip(t / max(a, 1e-4), 0, 1) * np.exp(-t / d)


def _saw(f, t):
    return 2 * ((f * t) % 1) - 1


def _lp(x, k):
    return np.convolve(x, np.ones(k) / k, mode="same") if k > 1 else x


def render() -> np.ndarray:
    beat = 60 / BPM
    n = int(LENGTH * SR)
    out = np.zeros(n)
    rng = np.random.default_rng(1)
    chords = [(57, 60, 64), (53, 57, 60), (48, 52, 55), (55, 59, 62)]   # Am F C G

    def add(sig, t0, gain=1.0):
        i = int(t0 * SR)
        if i >= n:
            return
        seg = sig[: n - i] * gain
        out[i:i + len(seg)] += seg

    bar = 4 * beat
    t = 0.0
    k = 0
    while t < LENGTH:
        chord = chords[k % 4]
        nb = int(bar * SR)
        tt = np.arange(nb) / SR
        # nappe : présente partout, plus brillante pendant la montée
        pad = sum(np.sin(2 * np.pi * _hz(c) * tt) + 0.3 * _saw(_hz(c) * 1.003, tt) for c in chord)
        bright = 0 if t < 28 else min(1, (t - 28) / (DROP_AT - 28))
        pad = _lp(pad, int(40 - 30 * bright) if t < DROP_AT else 6)
        pad *= np.minimum(1, tt / 0.2) * 0.06
        add(pad, t)
        # arpège (intro et drop)
        for s in range(16):
            note = chord[s % 3] + 12 * (1 + (s // 3) % 2)
            ta = np.arange(int(beat / 4 * SR)) / SR
            arp = np.sin(2 * np.pi * _hz(note) * ta) * _env(len(ta), 0.002, 0.08)
            add(arp, t + s * beat / 4, 0.10 if t < DROP_AT else 0.16)
        for q in range(4):
            tb = t + q * beat
            if tb >= LENGTH:
                break
            # kick : discret dans la montée, plein au drop
            tk = np.arange(int(0.3 * SR)) / SR
            kick = np.sin(2 * np.pi * np.cumsum(120 * np.exp(-tk / 0.035) + 45) / SR) * _env(len(tk), 0.001, 0.14)
            if 28 <= tb < DROP_AT:
                add(kick, tb, 0.25 + 0.35 * (tb - 28) / (DROP_AT - 28))
            elif tb >= DROP_AT:
                add(kick, tb, 0.9)
                # basse « sidechain » sur les contretemps
                tbs = np.arange(int(beat / 2 * SR)) / SR
                bass = _lp(_saw(_hz(chord[0] - 24), tbs), 10) * np.sin(np.pi * tbs / (beat / 2)) * 0.35
                add(bass, tb + beat / 2)
                th = np.arange(int(0.05 * SR)) / SR
                hat = np.diff(rng.uniform(-1, 1, len(th) + 1)) * _env(len(th), 0.0005, 0.015)
                add(hat, tb + beat / 2, 0.18)
        t += bar
        k += 1

    # montée : roulement de caisse claire qui accélère + souffle montant
    t = 32.0
    while t < DROP_AT - 0.05:
        prog = (t - 32) / (DROP_AT - 32)
        step = beat / (2 if prog < 0.4 else 4 if prog < 0.75 else 8)
        ts = np.arange(int(0.12 * SR)) / SR
        snare = (rng.uniform(-1, 1, len(ts)) * 0.6 + np.sin(2 * np.pi * 190 * ts)) * _env(len(ts), 0.001, 0.05)
        add(snare, t, 0.12 + 0.3 * prog)
        t += step
    tr = np.arange(int((DROP_AT - 30) * SR)) / SR
    riser = _lp(rng.uniform(-1, 1, len(tr)), 6) * (tr / tr[-1]) ** 2 * 0.25
    add(riser, 30.0)
    # impact au drop
    ti = np.arange(int(2 * SR)) / SR
    impact = (np.sin(2 * np.pi * np.cumsum(80 * np.exp(-ti / 0.1) + 35) / SR) * _env(len(ti), 0.001, 0.6)
              + np.diff(rng.uniform(-1, 1, len(ti) + 1)) * _env(len(ti), 0.001, 0.4) * 0.3)
    add(impact, DROP_AT, 0.9)

    out = np.tanh(out * 1.4) / np.tanh(1.4)
    out /= np.max(np.abs(out)) / 0.9
    return np.stack([out, out], axis=1).astype(np.float32)
