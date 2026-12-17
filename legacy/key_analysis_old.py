import numpy as np


def events_into_key(event_list, last_idx=0):

    processed_bits = []
    
    for i, event in enumerate(event_list):

        bit = { 'idx'       : i + 1 + last_idx,
                'type'      : None, 
                'value'     : None,
                'base'      : None, 
                }

        n_photons = np.sum(event[:4])
        
        if n_photons == 0:
            bit['type']  = 'no_detection'

        elif n_photons > 1:
            bit['type']  = 'multi_detection'

        else:
            bit['type']  = 'single_detection'
            
            if event[0] == 1:
                bit['value'] = '0'
                bit['base']  = '0'

            elif event[1] == 1:
                bit['value'] = '0'
                bit['base']  = '1'

            elif event[2] == 1:
                bit['value'] = '1'
                bit['base']  = '0'

            elif event[3] == 1:
                bit['value'] = '1'
                bit['base']  = '1'

        processed_bits.append(bit)

    return processed_bits

def key_outcome_statistics(proc_key, protocol = '3S1D'):

    decoy_stats ={ 'n_decoy' : 0,
                   'no_det'  : 0,
                   'sing'    : 0,
                   'multi'   : 0 }
    
    signal_stats ={ 'n_signal' : 0,
                    'no_det'   : 0,
                    'sing'     : 0,
                    'multi'    : 0 }
    
    key_stats  = {  'nz_corr'          : 0,
                    'nz_err'           : 0,
                    'nx_corr'          : 0,
                    'nx_err'           : 0,
                    'n_base_match'     : 0,
                    'n_base_mismatch'  : 0   }

    key_len, alice_nz, bob_nz        = 0, 0, 0
    for bit in proc_key:
        if protocol == '3S1D' and bit['orig_base'] == '1' and bit['orig_key'] == '1':
            continue

        key_len += 1
        
        if bit['orig_base'] == '0':
            alice_nz += 1

        if bit['orig_decoy'] == '0':
            decoy_stats['n_decoy'] += 1
            if bit['type'] == 'single_detection':
                decoy_stats['sing'] += 1
            elif bit['type'] == 'no_detection':
                decoy_stats['no_det'] += 1
            elif bit['type'] == 'multi_detection':
                decoy_stats['multi'] += 1

        elif bit['orig_decoy'] == '1':
            signal_stats['n_signal'] += 1
            if bit['type'] == 'single_detection':
                signal_stats['sing'] += 1

                if bit['base'] == '0':
                    bob_nz += 1
                
                if bit['base'] == bit['orig_base']:
                    key_stats['n_base_match'] += 1
                    if bit['orig_base'] == '0':
                        if bit['value'] == bit['orig_key']:
                            key_stats['nz_corr'] += 1
                        else:
                            key_stats['nz_err'] += 1
                    else:
                        if bit['value'] == bit['orig_key']:
                            key_stats['nx_corr'] += 1
                        else:
                            key_stats['nx_err'] += 1
                else:
                    key_stats['n_base_mismatch'] += 1   
          
            elif bit['type'] == 'no_detection':
                signal_stats['no_det'] += 1
            elif bit['type'] == 'multi_detection':
                signal_stats['multi'] += 1

    stats = { 'Raw key length'    : key_len,
              'Decoy stats'       : decoy_stats,
              'Signal stats'      : signal_stats,
              'key_stats'         : key_stats,
              'Alice_Zprob'       : alice_nz / key_len,
              'Bob_Zprob'         : bob_nz / signal_stats['sing']    }
    
    return stats
