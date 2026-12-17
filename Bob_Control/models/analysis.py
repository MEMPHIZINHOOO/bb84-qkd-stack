import numpy as np

import time  as t

from scipy.linalg  import sqrtm
from scipy.signal  import find_peaks
from Bob_Control.models.key_analysis import events_into_key
from Bob_Control.models.state  import data_buffer, buffer_lock, stop_event, latest_result, selected_row
from Bob_Control.models.config import (
    N_POINTS, ANALYSIS_INTERVAL,
    RF_CHANNEL, D1_CHANNEL, D2_CHANNEL,
    HARDWARE_CHANNEL_DELAY,
    INTRINSIC_LOSS, DETECTOR_EFF, ATTENUATION_COEFF,
    TARGET_BOB_DETECTIONS,
)
from Bob_Control.models.QState_TimeAnalysis import split_processing, event_processing

IDEAL_TOMOGRAPHY = np.array( [[1, 0, 0.5, 0.5], 

                              [0, 1, 0.5, 0.5],

                              [0.5, 0.5, 1, 0], 

                              [0.5, 0.5, 0, 1]])

TOMO_SIZE         = 4

tomography_matrix = np.zeros((TOMO_SIZE, TOMO_SIZE))

current_row       = 0


def _channel_verify(data_dict, rf_chan, hd_chan, va_chan):
    if rf_chan not in data_dict:
        raise ValueError(f"Reference channel {rf_chan} not found in data")
    if hd_chan not in data_dict:
        raise ValueError(f"Horizontal/Diagonal detector channel {hd_chan} not found in data")
    if va_chan not in data_dict:
        raise ValueError(f"Vertical/Anti-Diagonal detector channel {va_chan} not found in data")

def _den_fidelity(rho_ideal, rho_exp):


    rho_ideal = rho_ideal/np.trace(rho_ideal)

    rho_exp   = rho_exp/np.trace(rho_exp)


    sqrt_rho_ideal = sqrtm(rho_ideal)


    inner_product = sqrt_rho_ideal @ rho_exp @ sqrt_rho_ideal


    sqrt_inner_product = sqrtm(inner_product)


    trace_value = np.trace(sqrt_inner_product)


    fidelity = (trace_value ** 2).real 

    return fidelity

def mpn_estimation(event_list):

    N = len(event_list)

    non_zero_events = event_list[np.sum(event_list[:,0:4], axis=1) > 0]

    d1_events       = non_zero_events[:,0:2]

    d1_mpn          = np.sum(d1_events, axis=1)

    d1_mpn          = len(d1_mpn[d1_mpn > 0])

    d2_events       = non_zero_events[:,2:4]

    d2_mpn          = np.sum(d2_events, axis=1)

    d2_mpn          = len(d2_mpn[d2_mpn > 0])

    A         = 0

    B         = 0

    n_nonzero = len(non_zero_events)

    if n_nonzero > 0:

        pd1 = d1_mpn/len(non_zero_events)

        if pd1 > 0: A = (-1/pd1)*np.log(1-d1_mpn/N)

        pd2 = d2_mpn/len(non_zero_events)

        if pd2 > 0: B = (-1/pd2)*np.log(1-d2_mpn/N)

    return 0.5*( A + B )

def qkd_qber_estimation(tomography, prob_zbob, qval = 0.5):

    Pfail_Z = qval*tomography[0,1] + (1-qval)*tomography[1,0]

    Pfail_X = qval*tomography[2,3] + (1-qval)*tomography[3,2]

    return prob_zbob*Pfail_Z + (1-prob_zbob)*Pfail_X

def qkd_skr_estimation(tomography, prob_zbob, qval = 0.5):

    skr = 0

    return skr

def _den_fidelity(rho_ideal, rho_exp):


    rho_ideal = rho_ideal/np.trace(rho_ideal)

    rho_exp   = rho_exp/np.trace(rho_exp)


    sqrt_rho_ideal = sqrtm(rho_ideal)


    inner_product = sqrt_rho_ideal @ rho_exp @ sqrt_rho_ideal


    sqrt_inner_product = sqrtm(inner_product)


    trace_value = np.trace(sqrt_inner_product)


    fidelity = (trace_value ** 2).real 

    return fidelity

def channel_delay_estimation(ch_data, ts_data, rf_channel=1,

                     coarse_bins=512, fine_bins=4000, window=3):

    ch_data = np.asarray(ch_data)

    ts_data = np.asarray(ts_data)

    idx0 = np.argmax(ch_data == rf_channel)

    ch = ch_data[idx0:]

    ts = ts_data[idx0:]

    last_rf_time = np.where(ch == rf_channel, ts, np.nan)

    last_rf_time = np.maximum.accumulate(

        np.nan_to_num(last_rf_time, nan=-np.inf)

    )

    mask = ch != rf_channel

    deltas = ts[mask] - last_rf_time[mask]

    if deltas.size == 0:

        return None, deltas

    counts, bins = np.histogram(deltas, bins=coarse_bins)

    peaks, _ = find_peaks(counts, distance=5)

    if len(peaks) == 0:

        return None, deltas

    i = peaks[np.argmax(counts[peaks])]

    left = max(0, i - window)

    right = min(len(bins) - 1, i + window + 1)

    low = bins[left]

    high = bins[right]

    local_mask = (deltas >= low) & (deltas <= high)

    local_deltas = deltas[local_mask]

    if local_deltas.size < 10:

        return None, deltas

    counts_fine, bins_fine = np.histogram(local_deltas, bins=fine_bins)

    j = np.argmax(counts_fine)

    if 0 < j < len(counts_fine) - 1:

        y0, y1, y2 = counts_fine[j-1], counts_fine[j], counts_fine[j+1]

        denom = (y0 - 2*y1 + y2)

        if denom != 0:

            offset = 0.5 * (y0 - y2) / denom

        else:

            offset = 0.0

    else:

        offset = 0.0

    bin_width = bins_fine[1] - bins_fine[0]

    peak = bins_fine[j] + offset * bin_width

    return peak, deltas


def channel_delay_correction(ch_data, ts_data, delay, rf_channel=1):
    ch_data = np.asarray(ch_data)
    ts_data = np.asarray(ts_data)

    mask = ch_data != rf_channel
    ts_data = ts_data.copy()
    ts_data[mask] -= delay - 50e-9
    idx = np.argsort(ts_data)
    return ch_data[idx], ts_data[idx]


def timebin_2D_peaks(ch_data, stmp_data, rf_chan, D1_channel, D2_channel):
    _channel_verify(np.unique(ch_data), rf_chan, D1_channel, D2_channel)
    ch_deltas = {channel: [] for channel in ['RF', 'HD', 'VA']}
    ch_peaks  = {channel: None for channel in ['HD', 'VA']}
    histograms = {channel: None for channel in ['RF', 'HD', 'VA', 'bins']}
    histograms['bins'] = np.arange(0, 100e-9, 1e-10)
    data_size = len(ch_data)


    index=0

    while index < data_size and ch_data[index] != rf_chan: index += 1
    time = stmp_data[index]
    for i in range(index + 1, data_size):
        if ch_data[i] == rf_chan:

            ch_deltas['RF'].append((stmp_data[i]-time))

            time    = stmp_data[i]

        elif ch_data[i] == D1_channel:

            delta = stmp_data[i] - time

            ch_deltas['HD'].append(delta)

        elif ch_data[i] == D2_channel:

            delta = stmp_data[i] - time

            ch_deltas['VA'].append(delta)

    for key in ch_peaks.keys():

        counts, bins    = np.histogram(ch_deltas[key], bins=histograms['bins'])

        peaks, _        = find_peaks(counts, distance = 100)

        indices         = np.argsort(counts[peaks])[-2:][::-1]

        ch_peaks[key]   = np.sort(bins[peaks[indices]])

        histograms[key] = counts

    return ch_peaks['HD'], ch_peaks['VA'], histograms


def timebin_filter(ch_data, stmp_data, rf_chan, hd_chan, va_chan, hd_means, va_means, dt_filter=10e-9):

    data_size = len(ch_data)

    index  = 0

    while index < data_size and ch_data[index] != rf_chan: index += 1

    time     = stmp_data[index]

    event_ls = []

    event    = np.zeros(6)

    D1_size = len( hd_means )

    D2_size = len( va_means )

    for i in range(index+1, data_size):

        if ch_data[i] == rf_chan:

            time = stmp_data[i]

            event_ls.append(event)

            event   = np.zeros(6)

        elif ch_data[i] == hd_chan:

            dt = stmp_data[i] - time

            if D1_size > 0 and np.abs(dt-hd_means[0]) <= dt_filter:

                event[0] += 1

            elif D1_size > 1 and np.abs(dt-hd_means[1]) <= dt_filter:

                event[1] += 1 

            else:

                event[4] += 1

        elif ch_data[i] == va_chan:

            dt = stmp_data[i] - time

            if D2_size > 0 and np.abs(dt-va_means[0]) <= dt_filter:

                event[2] += 1

            elif D2_size > 1 and np.abs(dt-va_means[1]) <= dt_filter:

                event[3] += 1 

            else:

                event[5] += 1

    return np.array(event_ls)

def outcome_statistics(event_list, dt, delay, d1_peaks, d2_peaks):

    n_events = len(event_list)

    stats = {}

    stats['delay'] = delay

    stats['mpn']  = mpn_estimation(event_list)

    intr_eff      = 10**(-INTRINSIC_LOSS/10)

    det_eff       = 10 / 100

    att           = stats['mpn'] / (intr_eff * det_eff)


    stats['ch_length'] = 0

    stats['loss']      = 10*np.log10(att)

    stats['D1_timebins']   = d1_peaks

    stats['D1_count_rate'] = len(event_list[ np.sum(event_list[:,0:2], axis=1) > 0 ]) / dt

    noise_ev  = event_list[ event_list[:,4] > 0 ]

    apulse_ev = noise_ev[ np.sum(noise_ev[:,0:2], axis=1) > 0 ]

    detect_ev = event_list[ np.sum(event_list[:,0:2], axis=1) > 0 ]

    stats['D1_apulse_prob'] = len(apulse_ev) / len(detect_ev)

    stats['D1_dark_count']  = len(noise_ev[ np.sum(noise_ev[:,0:2], axis=1) == 0 ]) / dt

    stats['D2_timebins']   = d2_peaks

    stats['D2_count_rate'] = len(event_list[ np.sum(event_list[:,2:4], axis=1) > 0 ]) / dt

    noise_ev  = event_list[ event_list[:,5] > 0 ]

    apulse_ev = noise_ev[ np.sum(noise_ev[:,2:4], axis=1) > 0 ]

    detect_ev = event_list[ np.sum(event_list[:,2:4], axis=1) > 0 ]

    stats['D2_apulse_prob'] = len(apulse_ev) / len(detect_ev)

    stats['D2_dark_count']  = len(noise_ev[ np.sum(noise_ev[:,2:4], axis=1) == 0 ]) / dt

    stats['noise_rate'] = len(event_list[ np.sum(event_list[:,4:6], axis=1) > 0 ]) / dt

    stats['count_rate'] = len(event_list[ np.sum(event_list[:,0:4], axis=1) > 0 ]) / dt

    stats['SNR']        = 10*np.log10(stats['count_rate'] / stats['noise_rate'])

    stats['repetition_rate'] = n_events / dt

    detect_counts      = np.sum(event_list[:,0:4], axis=0)

    z_counts           = detect_counts[0] + detect_counts[2]

    x_counts           = detect_counts[1] + detect_counts[3]

    stats['bob_zprob']         = z_counts / (z_counts + x_counts) if z_counts + x_counts > 0 else 0

    row                        = selected_row["value"]

    tomography_row             = np.array([

                                detect_counts[0]/z_counts if z_counts > 0 else 0,

                                detect_counts[2]/z_counts if z_counts > 0 else 0,

                                detect_counts[1]/x_counts if x_counts > 0 else 0,

                                detect_counts[3]/x_counts if x_counts > 0 else 0 ])

    tomography_matrix[row, :] = tomography_row

    stats['tomography'] = tomography_matrix.copy()

    stats['PER Z'] = 10*np.log10(tomography_row[0] / tomography_row[1])

    stats['PER X'] = 10*np.log10(tomography_row[2] / tomography_row[3])

    stats['fidelity'] = _den_fidelity(IDEAL_TOMOGRAPHY, tomography_matrix)

    stats['QBER']     = 100*qkd_qber_estimation(tomography_matrix, stats['bob_zprob'])

    return stats

def extract_sifted_key_and_bases(proc_key):


    sifted_key = ''
    bases_b = ''
    valid_indices = []

    for i, bit in enumerate(proc_key):
        if (bit['orig_decoy'] == '1' and
            bit['type'] == 'single_detection' and
            bit['base'] == bit['orig_base']):

            sifted_key += bit['value']
            bases_b += bit['base']
            valid_indices.append(i)

    return {
        'sifted_key': sifted_key,
        'bases_b': bases_b,
        'valid_indices': valid_indices,
        'n_sifted': len(sifted_key)
    }

def _extract_single_detection_bits(proc_bits):

    sifted_key = ''
    bases_b = ''
    valid_indices = []

    for bit in proc_bits:
        if bit['type'] == 'single_detection':
            sifted_key += bit['value']
            bases_b += bit['base']
            valid_indices.append(bit['idx'])

    return sifted_key, bases_b, valid_indices


def analyze_data(raw_st_data, raw_ch_data, high_rate=100e3):

    channel_delay = HARDWARE_CHANNEL_DELAY
    
    segments, total_time = split_processing(
        ch_data=raw_ch_data,
        ts_data=raw_st_data,
        ch_delay=channel_delay,
        rf_chan=RF_CHANNEL,
        hd_chan=D1_CHANNEL,
        va_chan=D2_CHANNEL,
        high_rate=high_rate
    )

    proc_key = []
    sifted_key = ''
    bases_b = ''
    valid_indices = []
    histograms = []
    segments_processed = []
    seg_verif = []

    for seg_no, seg in enumerate(segments):
        data = event_processing(
            ch_data=seg['channels'],
            ts_data=seg['timestamps'],
            ch_delay=None,
            rf_chan=RF_CHANNEL,
            hd_chan=D1_CHANNEL,
            va_chan=D2_CHANNEL
        )

        events = data.get('events', [])
        histogram = {
            'hd_peaks': data.get('hd_peaks'),
            'va_peaks': data.get('va_peaks'),
            'ch_deltas': data.get('ch_deltas'),
        }
        histograms.append(histogram)

        
        proc_bits = events_into_key(events, last_idx=0)
        seg_sifted_key, seg_bases_b, seg_valid_indices = _extract_single_detection_bits(proc_bits)

        seg_ts = seg.get('timestamps', [])
        seg_time = float(seg_ts[-1] - seg_ts[0]) if len(seg_ts) > 1 else 0.0

        seg_result = {
            'segment': seg_no,
            'time': seg_time,
            'histograms': histogram,
            'stats': None,
            'proc_key': proc_bits,
            'sifted_key': seg_sifted_key,
            'bases_b': seg_bases_b,
            'valid_indices': seg_valid_indices,
            'n_sifted': len(seg_sifted_key),
            'symbol_count': len(proc_bits),
        }
        segments_processed.append(seg_result)

        if seg_sifted_key != '': seg_verif.append(seg_no)
        proc_key.extend(proc_bits)
        sifted_key += seg_sifted_key
        bases_b += seg_bases_b
        valid_indices.extend(seg_valid_indices)

    return {
        'time': total_time,
        'histograms': histograms,
        'stats': None,
        'proc_key': proc_key,
        'sifted_key': sifted_key,
        'bases_b': bases_b,
        'valid_indices': valid_indices,
        'segments': segments,
        'segments_processed': segments_processed,
        'seg_verif': seg_verif }


def analysis_loop():

    from Bob_Control.models.state import current_round_data, round_data_lock
    from Alice_Control.models.key_database import load_db

    raw_db = sorted(
        load_db(file_path='BRISA_3S1D_keys.db'),
        key=lambda entry: entry['id'],
    )
    raw_key = ''.join(entry['key'] for entry in raw_db if entry['key'])
    raw_basis = ''.join(entry['base'] for entry in raw_db if entry['base'])
    raw_decoy = ''.join(entry['decoy'] for entry in raw_db if entry['decoy'])

    last_run = 0.0
    accumulated = {
        'sifted_key': [],
        'bases_b': [],
        'valid_indices': [],
        'segments': 0,
        'qber_errors': 0,
        'qber_compared': 0,
    }

    while not stop_event.is_set():

        now = t.time()
        

        if now - last_run < ANALYSIS_INTERVAL:
            t.sleep(0.005)
            continue
        with buffer_lock:
            if len(data_buffer) < N_POINTS:
                last_run = now
                continue

            snapshot = list(data_buffer)
            data_buffer.clear()

        stmp_data, ch_data = zip(*snapshot)
        stmp_data = np.array(stmp_data) * 1e-12
        ch_data = np.array(ch_data)

        try:
            result = analyze_data(stmp_data, ch_data)
        except Exception as _e:
            import traceback
            print(f'[ANALYSIS] ERRO em analyze_data: {_e}')
            traceback.print_exc()
            last_run = now
            continue

        latest_result['value'] = result
        segments = result.get('segments_processed', [])
        for seg in segments:
            local_indices = seg['valid_indices']
            segment_key = seg['sifted_key']
            segment_bases = seg['bases_b']

            if not (
                len(local_indices) == len(segment_key) == len(segment_bases)
            ):
                print(
                    f'[ANALYSIS] segmento={seg["segment"]} ignorado: '
                    'tamanhos inconsistentes'
                )
                continue

            accumulated['sifted_key'].extend(segment_key)
            accumulated['bases_b'].extend(segment_bases)
            accumulated['valid_indices'].extend(local_indices)
            accumulated['segments'] += 1

            for index, bob_bit, bob_base in zip(
                local_indices, segment_key, segment_bases
            ):
                if not 0 <= index < len(raw_key):
                    continue
                if raw_decoy[index] != '1':
                    continue
                if bob_base != raw_basis[index]:
                    continue
                accumulated['qber_compared'] += 1
                if bob_bit != raw_key[index]:
                    accumulated['qber_errors'] += 1

            total = len(accumulated['sifted_key'])
            qber_compared = accumulated['qber_compared']
            qber_errors = accumulated['qber_errors']
            qber = qber_errors / qber_compared if qber_compared else None
            print(
                f'[ANALYSIS] segmento={seg["segment"]} '
                f'detecoes={len(segment_key)} | '
                f'bits_acumulados={total}/{TARGET_BOB_DETECTIONS} | '
                f'QBER_bloco='
                f'{100*qber:.2f}% ({qber_errors}/{qber_compared})'
                if qber is not None else
                f'[ANALYSIS] segmento={seg["segment"]} '
                f'detecoes={len(segment_key)} | '
                f'bits_acumulados={total}/{TARGET_BOB_DETECTIONS} | '
                'QBER_bloco=sem bits comparaveis'
            )

            if total >= TARGET_BOB_DETECTIONS:
                ready = {
                    'sifted_key': accumulated['sifted_key'],
                    'bases_b': accumulated['bases_b'],
                    'valid_indices': accumulated['valid_indices'],
                    'n_sifted': total,
                    'segments': accumulated['segments'],
                    'qber_estimate': qber,
                    'qber_errors': qber_errors,
                    'qber_compared': qber_compared,
                }
                with round_data_lock:
                    queue = current_round_data.setdefault('analysis_queue', [])
                    queue.append(ready)
                    current_round_data['valid_indices'] = ready['valid_indices']
                    current_round_data['sifted_key'] = ready['sifted_key']
                    current_round_data['bases_b'] = ready['bases_b']

                print(
                    f'[ANALYSIS] bloco pronto: {ready["n_sifted"]} '
                    f'detecoes em {ready["segments"]} segmentos.'
                )
                accumulated = {
                    'sifted_key': [],
                    'bases_b': [],
                    'valid_indices': [],
                    'segments': 0,
                    'qber_errors': 0,
                    'qber_compared': 0,
                }

        last_run = now
