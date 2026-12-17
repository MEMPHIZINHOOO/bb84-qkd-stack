#!/usr/bin/env python3

import sys
import os
import numpy as np

if len(sys.argv) > 1:
    ttbin_path = sys.argv[1]
else:
    candidates = [
        'ch0km_SNSPD_key.ttbin',
        'ch0km_SNSPD_key.1.ttbin',
        'data/ch0km_SNSPD_key.ttbin',
        os.path.join(os.path.dirname(__file__), 'ch0km_SNSPD_key.ttbin'),
    ]
    ttbin_path = next((p for p in candidates if os.path.exists(p)), None)
    if ttbin_path is None:
        print("ERRO: Nao encontrei nenhum ficheiro .ttbin.")
        print("Usa:  python3 measure_delay.py caminho/para/ficheiro.ttbin")
        sys.exit(1)

print(f"Ficheiro : {os.path.abspath(ttbin_path)}")
print(f"Tamanho  : {os.path.getsize(ttbin_path) / 1e6:.1f} MB")
print()

try:
    import TimeTagger
    print("TimeTagger importado (biblioteca hardware)")
except ImportError:
    try:
        from Swabian import TimeTagger
        print("TimeTagger importado (Swabian pip)")
    except ImportError:
        print("ERRO: Nao foi possivel importar TimeTagger.")
        print("Instala com:  pip install Swabian-TimeTagger")
        sys.exit(1)

N_EVENTS = 2_000_000
print(f"A ler {N_EVENTS:,} eventos do ficheiro...")

try:
    reader = TimeTagger.FileReader(ttbin_path)
    tags   = reader.getData(N_EVENTS)
except Exception as e:
    print(f"ERRO ao abrir ficheiro: {e}")
    sys.exit(1)

if tags is None or tags.size == 0:
    print("ERRO: Ficheiro vazio ou sem dados.")
    sys.exit(1)

ts = np.array(tags.getTimestamps(), dtype=np.int64)
ch = np.array(tags.getChannels(),   dtype=np.int32)

print(f"Eventos lidos     : {len(ts):,}")
print(f"Duracao do segmento: {(ts[-1]-ts[0])*1e-12:.3f} s")
print()

print("Contagem por canal:")
for c in sorted(np.unique(ch)):
    n = np.sum(ch == c)
    label = {1: 'RF', 2: 'D1 (H/V)', 3: 'D2 (D/A)'}.get(c, f'Canal {c}')
    print(f"  Canal {c} [{label:10s}]: {n:>10,} eventos")
print()

rf_ts = ts[ch == 1]
d1_ts = ts[ch == 2]
d2_ts = ts[ch == 3]

if len(rf_ts) == 0:
    print("AVISO: Nenhum evento no canal RF (1). Verifica os canais.")
    sys.exit(1)

if len(rf_ts) > 100:
    diffs    = np.diff(rf_ts[:10000])
    rf_period_ps = np.median(diffs)
    print(f"Periodo RF estimado: {rf_period_ps:.1f} ps  "
          f"({rf_period_ps*1e-12*1e9:.3f} ns  |  "
          f"{1/(rf_period_ps*1e-12)/1e6:.3f} MHz)")
    print()

def measure_delay(rf, det, label, n_rf=5000, bins=5000):
    if len(det) == 0:
        print(f"  {label}: Sem eventos no detetor.")
        return None

    delays = []
    rf_sub = rf[:n_rf]
    for d in det:
        if d < rf_sub[0]:
            continue
        idx = np.searchsorted(rf_sub, d, side='right') - 1
        if 0 <= idx < len(rf_sub):
            delta = d - rf_sub[idx]
            if 0 < delta < rf_period_ps:
                delays.append(delta)
        if len(delays) >= 200_000:
            break

    if len(delays) < 10:
        print(f"  {label}: Poucos eventos correlaveis ({len(delays)}).")
        return None

    delays = np.array(delays, dtype=np.int64)

    hist, edges = np.histogram(delays, bins=bins)
    peak_bin    = np.argmax(hist)
    peak_val    = edges[peak_bin]
    peak_count  = hist[peak_bin]

    window = rf_period_ps * 0.05
    mask   = (delays > peak_val - window) & (delays < peak_val + window)
    refined = np.median(delays[mask]) if np.sum(mask) > 5 else peak_val

    delay_s  = refined * 1e-12
    delay_ns = refined * 1e-3

    print(f"  {label}:")
    print(f"    Atraso medido    : {refined:.0f} ps  ({delay_ns:.3f} ns  |  {delay_s:.6e} s)")
    print(f"    Contagem no pico : {peak_count:,} eventos")
    print(f"    Total correlados : {len(delays):,}")
    return delay_s

print("=" * 60)
print("ATRASOS RF → DETETOR")
print("=" * 60)
d1_delay = measure_delay(rf_ts, d1_ts, 'RF → D1 (H/V)')
print()
d2_delay = measure_delay(rf_ts, d2_ts, 'RF → D2 (D/A)')
print()

print("=" * 60)
print("RESULTADO — actualiza qkd_config.py com estes valores:")
print("=" * 60)
print()

if d1_delay and d2_delay:
    mean_delay = (d1_delay + d2_delay) / 2
    print(f"CHANNEL_DELAY = {mean_delay:.8e}   # {mean_delay*1e9:.3f} ns  (media D1+D2)")
    print()
    print(f"  D1 : {d1_delay:.8e} s  ({d1_delay*1e9:.3f} ns)")
    print(f"  D2 : {d2_delay:.8e} s  ({d2_delay*1e9:.3f} ns)")
elif d1_delay:
    print(f"CHANNEL_DELAY = {d1_delay:.8e}   # {d1_delay*1e9:.3f} ns  (so D1)")
elif d2_delay:
    print(f"CHANNEL_DELAY = {d2_delay:.8e}   # {d2_delay*1e9:.3f} ns  (so D2)")
else:
    print("Nao foi possivel determinar o atraso automaticamente.")
    print("Verifica se os canais RF(1), D1(2), D2(3) estao corretos.")

print()
print("Ficheiro a editar: Bob_Control/models/qkd_config.py")
print("Linha a alterar  : CHANNEL_DELAY = <valor acima>")
