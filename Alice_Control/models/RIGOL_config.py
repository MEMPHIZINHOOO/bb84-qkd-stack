import random
import numpy as np
from tqdm import tqdm


def set_square_waveform(awg, ch, frequency):

    awg.write(f":SOUR{ch}:FUNC SQU")

    awg.write(f":SOUR{ch}:FREQ {frequency}")

    awg.write(f":SOUR{ch}:PHAS 0")

    awg.query("*OPC?")


def generate_square_waveform(bits, pts_per_bit, duty_cycle=0.5):
    bits_array = np.frombuffer(bits.encode(), dtype=np.uint8) - ord('0')
    levels = np.where(bits_array == 1, 1.0, -1.0).astype(np.float32)

    high_pts = int(pts_per_bit * duty_cycle)

    waveform = np.empty(len(bits_array) * pts_per_bit, dtype=np.float32)

    waveform[0::pts_per_bit]

    waveform = waveform.reshape(len(bits_array), pts_per_bit)
    waveform[:, :high_pts] = levels[:, None]
    waveform[:, high_pts:] = -1.0

    return waveform.reshape(-1)

def generate_pulse_waveform(length, pts_per_bit, duty_cycle=0.5, factor=1.0):
    if factor <= 0:
        high_pts  = 0
        low_pts   = int(pts_per_bit)
        bit_count = int(length)

    else:
        high_pts  = int(factor * pts_per_bit * duty_cycle)
        low_pts   = int(pts_per_bit * factor - high_pts)
        bit_count = int(length // factor)

    bit_template = np.concatenate([
        np.ones(high_pts, dtype=np.float32),
        -np.ones(low_pts, dtype=np.float32)
    ])

    waveform = np.tile(bit_template, bit_count)

    return waveform

def generate_pmod_waveform(key_bits, base_bits, pts_per_bit, edge_pts=3):

    k = np.frombuffer(key_bits.encode(), dtype=np.uint8) - ord('0')
    b = np.frombuffer(base_bits.encode(), dtype=np.uint8) - ord('0')

    pair_code = (k << 1) | b

    lut = np.array([
        -1.0,
        -0.3333,
        0.3333,
        1.0
    ], dtype=np.float32)

    levels = lut[pair_code]

    half_bit = pts_per_bit // 2
    n_bits = len(levels)

    waveform = np.empty(n_bits * pts_per_bit, dtype=np.float32)

    prev_level = -1.0

    idx = 0

    for lvl in levels:

        ramp = np.linspace(prev_level, lvl, edge_pts, dtype=np.float32)

        waveform[idx:idx + edge_pts] = ramp
        idx += edge_pts

        flat_len = half_bit - edge_pts
        waveform[idx:idx + flat_len] = lvl
        idx += flat_len

        waveform[idx:idx + half_bit] = -1.0
        idx += half_bit

        prev_level = -1.0

    return waveform

def generate_set(bit_count, pts_per_bit, id, P_Z=0.5, P_decoy=0.5):
    key = "".join(random.choice("01") for _ in range(bit_count))
    base = "".join('0' if random.random() < P_Z else '1' for _ in range(bit_count))
    decoy = "".join('0' if random.random() < P_decoy else '1' for _ in range(bit_count))

    return {
        "id": id,
        "key": key,
        "base": base,
        "decoy": decoy,
        "pulse": generate_pulse_waveform(bit_count, pts_per_bit),
        "pol": generate_pmod_waveform(key, base, pts_per_bit),
        "dec": generate_square_waveform(decoy, pts_per_bit, 0.5)  
    }

def generate_preamble(bit_count, pts_per_bit, duty_cycle=0.5, factor=10):
    return {
        "id": 0,
        "key": None,
        "base": None,
        "decoy": None,
        "pulse": generate_pulse_waveform(bit_count, pts_per_bit, duty_cycle, factor),
        "pol": generate_pulse_waveform(bit_count, pts_per_bit, factor = 0),
        "dec": generate_pulse_waveform(bit_count, pts_per_bit, factor = 0)  
    }


def upload_waveform(awg, filename, waveform, chunk=2000):

    total = len(waveform)

    if total < 124e6:
        for i in tqdm(range(0, total, chunk), leave=False):
            part = waveform[i:i+chunk]
            part_str = ",".join(map(str, part))

            if i == 0:
                flag = "HEADer"
            elif i + chunk >= total:
                flag = "END"
            else:
                flag = "CONTinue"

            awg.write(f":MMEM:TRAC:ARB:DATA {filename},{flag},{part_str}")
            awg.query("*OPC?")

def upload_wave_segments(awg, sets, filename, key_name):

    filenames = []

    for s in tqdm(sets, leave=False):
        fname = f"INT:\\{filename}_{key_name}_{s['id']:04d}.arb"
        upload_waveform(awg, fname, s[key_name])
        filenames.append(fname)

    return filenames


def set_ch_voltage(awg, ch, low, high):
    awg.write(f":SOUR{ch}:VOLT:LOW {low}")
    awg.write(f":SOUR{ch}:VOLT:HIGH {high}")

def apply_skew(awg, ch, skew_ns):
    awg.write(f":OUTP{ch}:SKEW:TIME {skew_ns}E-9")

def align_signals(awg):
    awg.write(":PHASe:SYNC")

def set_phase(awg, ch, phase_deg):
    awg.write(f":SOUR{ch}:PHAS {phase_deg}")

def set_ch_rate(awg, ch, frequency):
    awg.write(f":SOUR{ch}:FREQ {frequency}")

    awg.query("*OPC?")

def reset_awg(awg):
    awg.write("*RST")
    awg.query("*OPC?")

def reset_channel(awg, channel: int):
    awg.write(f":OUTPut{channel}:STATe OFF")
    awg.write(f":SOURce{channel}:FUNCtion:ADVance:STATe OFF")
    awg.write(f":SOURce{channel}:FUNCtion SINusoid")
    awg.query("*OPC?")

def configure_channel(awg, ch, filename, voltage, sample_rate = 200_000_000):

    awg.write(f":SOUR{ch}:FUNC:ADV ON")
    awg.write(f":SOUR{ch}:FUNC:ADV:ARB ON")
    awg.query("*OPC?")

    awg.write(f":SOUR{ch}:FUNC:ADV:ARB:LOAD {filename}")
    awg.query("*OPC?")

    set_ch_voltage(awg, ch, voltage[0], voltage[1])

    awg.write(f":SOUR{ch}:FUNC:ADV:ARB:SRAT {sample_rate}")

    awg.write(f":SOUR{ch}:PHAS 0")

    awg.query("*OPC?")

def desable_ch(awg, channels: list[int]):
    for ch in channels:
        awg.write(f":OUTPut{ch}:STATe OFF")
    awg.query("*OPC?")

def enable_sync(awg, channels: list[int]):
    for ch in channels:
        awg.write(f":OUTPut{ch}:STATe ON")
    
    awg.query("*OPC?")
    
    align_signals(awg)

def configure_sequence_channel(awg, ch, filenames, voltage, sample_rate=200_000_000):
    awg.write(f":SOUR{ch}:FUNC:ADV:SEQ:CLE")
    
    for _ in filenames:
        awg.write(f":SOUR{ch}:FUNC:ADV:SEQ:ADD")

    awg.write(f":SOUR{ch}:FUNC:ADV ON")
    awg.write(f":SOUR{ch}:FUNC:ADV:SEQ:STAT ON")

    for i, fname in enumerate(filenames, start=1):
        awg.write(f":MMEM:LOAD:DATA {ch},{fname}")
        awg.query("*OPC?")

        awg.write(f":SOUR{ch}:FUNC:ADV:SEQ:ITEM:WAVE {i},{fname}")
        awg.write(f":SOUR{ch}:FUNC:ADV:SEQ:ITEM:COUN {i},1")

        if i < len(filenames):
            awg.write(f":SOUR{ch}:FUNC:ADV:SEQ:ITEM:GOTO {i},NEXT")
        else:
            awg.write(f":SOUR{ch}:FUNC:ADV:SEQ:ITEM:GOTO {i},FIRST")

    awg.write(f":SOUR{ch}:FUNC:ADV:SEQ:SRAT {sample_rate}")
    set_ch_voltage(awg, ch, voltage[0], voltage[1])
    
    awg.write(f":SOUR{ch}:FUNC:ADV:SEQ:APPL")
    awg.query("*OPC?")