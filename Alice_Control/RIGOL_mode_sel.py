import pyvisa
import os

from models.RIGOL_config  import align_signals, reset_awg, set_ch_voltage, apply_skew, enable_sync, set_square_waveform, desable_ch, configure_sequence_channel, set_ch_rate
from models.SW_TimeTagger import sync_measure

VISA_ADDRESS = 'USB0::0x1AB1::0x0647::DG5A274700154::INSTR'
PROJ_NAME    = "BRISA_3S1D_keys"

RATE         = 100_000
PULSE_V      = 6.6

POL_MAP      = {'h': 0.0, 'v': 4.0, 'd': 2.0, 'a': 6.0}
DEC_MAP      = {'x': 0.0, 's': 10.0}
EXIT_CMD     = "q"
ACQ_CMD      = "acq"
OFF_CMD      = "off"
ON_CMD       = "on"
KEY_CMD      = "key"
CAL_CMD      = "cal"
FREQ_CMD     = "freq "

chan         = [1, 2, 3]
v            = [0.5, 0.5, 0.5]
time         = 10

n_sets       = 10


proj_dir = os.path.abspath(os.path.join(os.getcwd(), "./data/{}".format(PROJ_NAME)))
os.makedirs(proj_dir, exist_ok=True)
tbin_dir = os.path.join(proj_dir, "timebins")
os.makedirs(tbin_dir, exist_ok=True)

rm = pyvisa.ResourceManager()
awg = rm.open_resource(VISA_ADDRESS)
awg.timeout = 20000

print("Resetting instrument...")
reset_awg(awg)


print("Setting initial voltages")

set_ch_voltage(awg, 1, 0, PULSE_V)
set_ch_voltage(awg, 2, 0, POL_MAP['v'])
set_ch_voltage(awg, 3, 0, DEC_MAP['s'])

apply_skew(awg, 2, 90)

set_square_waveform(awg, 1, RATE)
set_square_waveform(awg, 2, RATE)
set_square_waveform(awg, 3, RATE)


enable_sync(awg, [1, 2, 3])

print("System ready")
print("Commands:")
print("h d v a  -> CH2 levels")
print("s x      -> CH3 levels")
print("on       -> enable outputs")
print("off      -> disable outputs")
print("acq      -> acquire data")
print("key      -> set key mode")
print("cal      -> set calibration mode")
print("freq <f> -> set frequency to <f> Hz")
print("q        -> exit")


while True:

    cmd = input("> ").lower().strip()

    if cmd == EXIT_CMD:
        print("Exiting...")
        break

    elif cmd in POL_MAP:
        vlt = POL_MAP[cmd]
        print(f"Setting CH2 level {cmd}: {vlt}V")
        set_ch_voltage(awg, 2, 0, vlt)
    
    elif cmd in DEC_MAP:
        vlt = DEC_MAP[cmd]
        print(f"Setting CH3 level {cmd}: {vlt}V")
        set_ch_voltage(awg, 3, 0, vlt)

    elif FREQ_CMD in cmd:
        freq = int(cmd.split()[1])
        print(f"Setting frequency: {freq} Hz")
        set_ch_rate(awg, 1, freq)
        set_ch_rate(awg, 2, freq)
        set_ch_rate(awg, 3, freq)

    elif cmd == ACQ_CMD:
        print("Acquiring data...")
        n_events  = sync_measure(chan, v, os.path.join(tbin_dir, f"{PROJ_NAME}_{time}_tb"), time)
        print(f"Acquisition complete. {n_events} events recorded.")

    elif cmd == ON_CMD:
        print("Turning off channels...")
        enable_sync(awg, [1, 2, 3])

    elif cmd == OFF_CMD:
        print("Turning off channels...")
        desable_ch(awg, chan)

    elif cmd == CAL_CMD:
        print("Setting calibration mode...")
        reset_awg(awg)
        
        set_ch_voltage(awg, 1, 0, PULSE_V)
        set_ch_voltage(awg, 2, 0, POL_MAP['v'])
        set_ch_voltage(awg, 3, 0, DEC_MAP['s'])

        apply_skew(awg, 2, 90)

        set_square_waveform(awg, 1, RATE)
        set_square_waveform(awg, 2, RATE)
        set_square_waveform(awg, 3, RATE)

        enable_sync(awg, [1, 2, 3])
        
        print("Calibration mode set")

    elif cmd == KEY_CMD:
        print("Setting key mode...")
        reset_awg(awg)
        
        pulse_files = []
        pol_files   = []
        dec_files   = []
        for id in range(0, n_sets + 1):
            pulse_files.append(f"INT:\\{PROJ_NAME}_pulse_{id:04d}.arb")
            pol_files.append(f"INT:\\{PROJ_NAME}_pol_{id:04d}.arb")
            dec_files.append(f"INT:\\{PROJ_NAME}_dec_{id:04d}.arb")

        print("Configuring pulse channel...")
        configure_sequence_channel(awg, 1, pulse_files, (0.0, PULSE_V))
        print("Configuring polarization channel...")
        configure_sequence_channel(awg, 2, pol_files,   (0.0, POL_MAP['a']))
        print("Configuring decoy channel...")
        configure_sequence_channel(awg, 3, dec_files,   (0.0, DEC_MAP['s']))

        print("Enabling synchronization...")
        enable_sync(awg, [1, 2, 3])
        
        print("Key mode set")

    else:
        print("Invalid command")
        continue
        

    align_signals(awg)

print("Done")
awg.close()