import numpy as np
import math

from scipy.linalg  import sqrtm
from scipy.signal  import find_peaks

from .config        import IDEAL_TOMOGRAPHY, INTRINSIC_LOSS, SNSPD_EFF, SPAD_EFF

DETECTOR_EFF = SNSPD_EFF

def _channel_verify(data_dict, rf_chan, hd_chan, va_chan):

    if rf_chan not in data_dict:
        raise ValueError(f"Reference channel {rf_chan} not found in data")
    if hd_chan not in data_dict:
        raise ValueError(f"Horizontal/Diagonal detector channel {hd_chan} not found in data")
    if va_chan not in data_dict:
        raise ValueError(f"Vertical/Anti-Diagonal detector channel {va_chan} not found in data")

def poisson_fit(x, mu):
    return (mu**x / math.factorial(int(x))) * np.exp(-mu)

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

def den_fidelity(rho_exp, rho_ideal=IDEAL_TOMOGRAPHY):
    rho_ideal = rho_ideal/np.trace(rho_ideal)
    rho_exp   = rho_exp/np.trace(rho_exp)
    sqrt_rho_ideal = sqrtm(rho_ideal)
    inner_product = sqrt_rho_ideal @ rho_exp @ sqrt_rho_ideal
    sqrt_inner_product = sqrtm(inner_product)
    trace_value = np.trace(sqrt_inner_product)
    fidelity = (trace_value ** 2).real 
    return fidelity

def timebin_delay_correction(ch_data, ts_data, delay, rf_channel=1):

    ch_data = np.asarray(ch_data)
    ts_data = np.asarray(ts_data)

    mask = ch_data != rf_channel
    ts_data = ts_data.copy()
    ts_data[mask] -= delay - 50e-9

    idx = np.argsort(ts_data)

    return ch_data[idx], ts_data[idx]
    
def detect_high_rate_segments(timestamps, high_rate=None):
    ts = np.asarray(timestamps, dtype=float)
    intervals = np.diff(ts)

    if high_rate is not None:
        threshold = 1.5 / high_rate
    else:
        log_iv = np.log(intervals)
        lo, hi = log_iv.min(), log_iv.max()
        mid = (lo + hi) / 2
        for _ in range(100):
            c1 = log_iv[log_iv <= mid].mean()
            c2 = log_iv[log_iv > mid].mean()
            new_mid = (c1 + c2) / 2
            if abs(new_mid - mid) < 1e-9:
                break
            mid = new_mid
        threshold = np.exp(mid)

    is_high = intervals < threshold

    starts = np.where(~is_high[:-1] &  is_high[1:])[0] + 1
    ends   = np.where( is_high[:-1] & ~is_high[1:])[0]

    if is_high[0]:
        starts = np.concatenate([[0], starts])
    if is_high[-1]:
        ends = np.concatenate([ends, [len(ts) - 1]])

    return starts, ends

def split_into_segments(indices, source_timestamps, **timestamped_arrays):
    source_timestamps = np.asarray(source_timestamps)
    arrays = {k: np.asarray(v) for k, v in timestamped_arrays.items()}

    segments   = []
    total_time = 0
    for start, end in indices:
        t_start    = source_timestamps[start]
        t_end      = source_timestamps[end]
        total_time += (t_end - t_start)
        
        seg = {'start_time': t_start, 'end_time': t_end}
        seg['timestamps_src'] = source_timestamps[start:end+1]
        for key, ts in arrays.items():
            seg[key] = ts[np.searchsorted(ts, t_start):np.searchsorted(ts, t_end, side='right')]
        segments.append(seg)
    
    return segments, total_time

def split_processing(ch_data, ts_data, ch_delay, rf_chan, hd_chan, va_chan, high_rate=None):

    ch_data, ts_data = timebin_delay_correction(ch_data, ts_data, delay=ch_delay, rf_channel=rf_chan)

    rf_mask  = ch_data == rf_chan
    d1_mask  = ch_data == hd_chan
    d2_mask  = ch_data == va_chan

    rf_indices  = np.where(rf_mask)[0]
    d1_indices  = np.where(d1_mask)[0]
    d2_indices  = np.where(d2_mask)[0]

    rf_times  = ts_data[rf_indices]
    d1_times  = ts_data[d1_indices]
    d2_times  = ts_data[d2_indices]

    starts, ends   = detect_high_rate_segments(rf_times, high_rate=high_rate)
    segments, time = split_into_segments(list(zip(starts, ends)), 
                                         source_timestamps = rf_times,
                                         d1_timestamps = d1_times,
                                         d2_timestamps = d2_times )
    
    merged_segments = []
    for seg in segments[1:-1]:
        tagged = (
            [(t, rf_chan) for t in seg['timestamps_src']] +
            [(t, hd_chan) for t in seg['d1_timestamps']] +
            [(t, va_chan) for t in seg['d2_timestamps']]
        )

        tagged_sorted = sorted(tagged, key=lambda x: x[0])

        merged_timestamps = np.array([t for t, _ in tagged_sorted])
        merged_channels   = np.array([label for _, label in tagged_sorted])
        merged_segments.append({
            'start_time': seg['start_time'],
            'end_time'  : seg['end_time'],
            'timestamps': merged_timestamps,
            'channels'  : merged_channels
        })

    return merged_segments, time

def timebin_2D_peaks(ch_data, stmp_data, rf_chan, hd_chan, va_chan):

    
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

        elif ch_data[i] == hd_chan:
            delta = stmp_data[i] - time
            ch_deltas['HD'].append(delta)

        elif ch_data[i] == va_chan:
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

def event_processing(ch_data, ts_data, ch_delay = None, rf_chan = 1, hd_chan = 2, va_chan = 3):
    if ch_delay is not None:
        ch_data, ts_data = timebin_delay_correction(ch_data, ts_data, delay=ch_delay, rf_channel=rf_chan)
    hd_peaks, va_peaks, ch_deltas = timebin_2D_peaks(ch_data, ts_data, rf_chan=rf_chan, hd_chan=hd_chan, va_chan=va_chan)
    events = timebin_filter(ch_data, ts_data, rf_chan=rf_chan, hd_chan=hd_chan, va_chan=va_chan, hd_means=hd_peaks, va_means=va_peaks)
    data = { "time"     : ts_data[-1] - ts_data[0],
             "hd_peaks" : hd_peaks,
             "va_peaks" : va_peaks,
             "ch_deltas": ch_deltas,
             "events"   : events 
             }
    return data

def outcome_statistics(event_list, dt, delay, d1_peaks, d2_peaks):
    n_events = len(event_list)
    stats = {}

    stats['delay'] = delay

    stats['mpn']  = mpn_estimation(event_list)
    intr_eff      = 10**(-INTRINSIC_LOSS/10)
    det_eff       = DETECTOR_EFF / 100
    att           = stats['mpn'] / (intr_eff * det_eff)
    stats['loss'] = 10*np.log10(att)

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
    tomography_row             = np.array([
                                detect_counts[0]/z_counts if z_counts > 0 else 0,
                                detect_counts[2]/z_counts if z_counts > 0 else 0,
                                detect_counts[1]/x_counts if x_counts > 0 else 0,
                                detect_counts[3]/x_counts if x_counts > 0 else 0 ])

    stats['tomography row'] = tomography_row

    stats['PER Z'] = 10*np.log10(tomography_row[0] / tomography_row[1])
    stats['PER X'] = 10*np.log10(tomography_row[2] / tomography_row[3])

    return stats
