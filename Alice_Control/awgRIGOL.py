try:
    from .models.RIGOL_config import configure_sequence_channel, enable_sync, reset_awg, apply_skew
except ImportError:
    from models.RIGOL_config import configure_sequence_channel, enable_sync, reset_awg, apply_skew
import pyvisa

VISA_ADDRESS = 'USB0::0x1AB1::0x0647::DG5A274700154::INSTR'
PROJ_NAME    = "BRISA_3S1D"
n_sets       = 10 
POL_MAP      = {'h': 0.0, 'v': 4.0, 'd': 2.0, 'a': 6.0}
DEC_MAP      = {'x': 0.0, 's': 10.0}
pulse_v = 6.6


def awg_RIGOL():
        
    rm = pyvisa.ResourceManager()
    awg = rm.open_resource(VISA_ADDRESS)
    awg.timeout = 20000
    reset_awg(awg)
        
    pulse_files = []
    pol_files   = []
    dec_files   = []
    for id in range(0, n_sets + 1):
        pulse_files.append(f"INT:\\{PROJ_NAME}_pulse_{id:04d}.arb")
        pol_files.append(f"INT:\\{PROJ_NAME}_pol_{id:04d}.arb")
        dec_files.append(f"INT:\\{PROJ_NAME}_dec_{id:04d}.arb")

    print("Configuring pulse channel...")
    configure_sequence_channel(awg, 1, pulse_files, (0.0, pulse_v))
    print("Configuring polarization channel...")
    configure_sequence_channel(awg, 2, pol_files,   (0.0, POL_MAP['a']))
    print("Configuring decoy channel...")
    configure_sequence_channel(awg, 3, dec_files,   (0.0, DEC_MAP['s']))

    print("Enabling synchronization...")
    apply_skew(awg, 2, 90)
    enable_sync(awg, [1, 2, 3])

    awg.close()

    
