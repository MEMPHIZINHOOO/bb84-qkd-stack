import os
import numpy as np
from tqdm import tqdm

import matplotlib.pyplot as plt

from models.SW_TimeTagger       import aquisition_loader, sync_measure
from models.key_database        import load_db
from models.QState_TimeAnalysis import timebin_delay_correction, event_processing, split_processing
from models.key_analysis        import events_into_key, key_outcome_statistics


PROJECT_NAME       = "ch5.6km"
DETECTORS_NAME     = "SNSPD"

CHAN               = [1, 2, 3]
VOLTAGES           = [0.5, 0.25, 0.25]
ACQ_TIME           = 300
N_SAMPLES          = 1e7

KEY_FOLDER         = 'BRISA_3S1D_keys'
N_SETS             = 20
DELAY              = 28.5558e-6

file_name  = f'{PROJECT_NAME}_{DETECTORS_NAME}'
proj_dir   = os.path.abspath(os.path.join(os.getcwd(), "./data/{}"))
os.makedirs(proj_dir.format(file_name), exist_ok=True)
tbin_dir = os.path.join(proj_dir.format(file_name), "timebins")
os.makedirs(tbin_dir, exist_ok=True)
key_dir  = os.path.join(proj_dir.format(KEY_FOLDER), f"{KEY_FOLDER}_keys.db")


file_path  = os.path.join(tbin_dir.format(file_name), file_name + "_key")

print('Acquiring Data ...')

print('Load Data ...')
ch_data, ts_data = aquisition_loader(file_path, number_of_samples=N_SAMPLES)

print('Analysing Data ...')
key_db      = load_db(key_dir)
key_db      = key_db[1:N_SETS+1]

orig_key    = ''
orig_bases  = ''
orig_decoys = ''
for entry in key_db:
    orig_key    += entry['key']
    orig_bases  += entry['base']
    orig_decoys += entry['decoy']

segments, time   = split_processing(ch_data, ts_data, ch_delay=DELAY, rf_chan=CHAN[0], hd_chan=CHAN[1], va_chan=CHAN[2], high_rate=100e3)

ch_data = []
ts_data = []
for seg in segments:
    ch_data.extend(seg['channels'])
    ts_data.extend(seg['timestamps'])

data       = event_processing(ch_data, ts_data, rf_chan=CHAN[0], hd_chan=CHAN[1], va_chan=CHAN[2])
event_list = data['events']

key_size = len(orig_key)
proc_key = []
last_idx = 0
for i in tqdm(range(len(segments))):
    events = event_list[i*key_size:(i+1)*key_size]
    proc_bits  = events_into_key(events, orig_key, orig_bases, orig_decoys, last_idx=last_idx)
    last_idx   = proc_bits[-1]['idx']
    proc_key.extend(proc_bits)

stats         = key_outcome_statistics(proc_key, protocol = '4S')
qkd_stats     = key_outcome_statistics(proc_key)

print('\nOverall Statistics - {}: '.format(PROJECT_NAME))
print( f"  > Acquisition Time       : {time:.2f} s")
print( f"  > Total Number of Events : {stats['Raw key length']} bits")
print( f"  > Repetition Rate        : {int(stats['Raw key length']/time)} Hz")
print( f"  > Base Match             : {stats['key_stats']['n_base_match']} bits (Macth probability = {100*stats['key_stats']['n_base_match']/stats['Signal stats']['sing']:.2f} %)")
print( f"  > Error bits             : {stats['key_stats']['nz_err'] + stats['key_stats']['nx_err']} bits")
print( f'  \n__ Signal Stats __')
print( f"     > Signal Probability  : {100*stats['Signal stats']['n_signal']/stats['Raw key length']:.2f} % (N = {stats['Signal stats']['n_signal']})")
print( f"     > MPN                 : {- np.log(stats['Signal stats']['no_det']/stats['Signal stats']['n_signal']):.3f} photons per pulse")
print( f'  \n__ Decoy Stats __')
print( f"     > Decoy Probability   : {100*stats['Decoy stats']['n_decoy']/stats['Raw key length']:.2f} % (N = {stats['Decoy stats']['n_decoy']})")
print( f"     > MPN                 : {- np.log(stats['Decoy stats']['no_det']/stats['Decoy stats']['n_decoy']):.3f} photons per pulse")
print( f'  \n__ QKD Stats __')
print( f"     > Raw Key Length      : {qkd_stats['Raw key length']}")
print( f"     > Sifted Key Length   : {qkd_stats['key_stats']['nz_corr'] + qkd_stats['key_stats']['nz_err']} ({100*(qkd_stats['key_stats']['nz_corr'] + qkd_stats['key_stats']['nz_err']) / qkd_stats['Raw key length']:.2f} % of Raw Key)")
print( f"     > Secret Key Rate     : {(qkd_stats['key_stats']['nz_corr'] + qkd_stats['key_stats']['nz_err']) / time:.2f} Hz")
print( f"     > QBER_Z              : {100* qkd_stats['key_stats']['nz_err'] / (qkd_stats['key_stats']['nz_corr'] + qkd_stats['key_stats']['nz_err']):.3f} %")
print( f"     > QBER_X              : {100* qkd_stats['key_stats']['nx_err'] / (qkd_stats['key_stats']['nx_corr'] + qkd_stats['key_stats']['nx_err']):.3f} %")
print( f"     > Alice Z Probability : {100*qkd_stats['Alice_Zprob']:.3f} %")
print( f"     > Bob Z Probability   : {100*qkd_stats['Bob_Zprob']:.3f} %")
print( f"     > mu0 Probability     : {100*qkd_stats['Signal stats']['n_signal']/qkd_stats['Raw key length']:.3f} %")
print( f"     > mu0                 : {- np.log(qkd_stats['Signal stats']['no_det']/qkd_stats['Signal stats']['n_signal']):.3f}")
print( f"     > mu1                 : {- np.log(qkd_stats['Decoy stats']['no_det']/qkd_stats['Decoy stats']['n_decoy']):.3f}")

print('  \n__ Tomography __')
tomography = {'H':np.zeros(4), 'V':np.zeros(4), 'D':np.zeros(4), 'A':np.zeros(4)}
for bit in proc_key:

    if bit['orig_decoy'] == '1' and bit['type'] == 'single_detection':
        if bit['orig_base'] == '0' and bit['orig_key'] == '0':
            key = 'H'
        if bit['orig_base'] == '0' and bit['orig_key'] == '1':
            key = 'V'
        if bit['orig_base'] == '1' and bit['orig_key'] == '0':
            key = 'D'
        if bit['orig_base'] == '1' and bit['orig_key'] == '1':
            key = 'A'
            
        if bit['value'] == '0' and bit['base']  == '0':
            tomography[key][0] += 1
        elif bit['value'] == '1' and bit['base']  == '0':
            tomography[key][1] += 1
        elif bit['value'] == '0' and bit['base']  == '1':
            tomography[key][2] += 1
        elif bit['value'] == '1' and bit['base']  == '1':
            tomography[key][3] += 1

for key in tomography.keys():
    tomography[key][:2] = 100* tomography[key][:2]/np.sum(tomography[key][:2])
    tomography[key][2:4] = 100* tomography[key][2:4]/np.sum(tomography[key][2:4])
    print(f' {key} : {tomography[key]}')

print('')
            

