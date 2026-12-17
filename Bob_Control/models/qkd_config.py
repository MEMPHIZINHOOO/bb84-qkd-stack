
import os

QKD_MODE = 'mock'

MOCK_DATA_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOCK_TTBIN_FILES = [
    os.path.join(MOCK_DATA_DIR, '../ch0km_SNSPD_key.ttbin'),
    os.path.join(MOCK_DATA_DIR, '../ch0km_SNSPD_key.1.ttbin'),
]

MOCK_FILES_AVAILABLE = all(os.path.exists(f) for f in MOCK_TTBIN_FILES)

HARDWARE_CHANNELS = [1, 2, 3]
HARDWARE_THRESHOLDS = [0.5, 0.25, 0.25]
HARDWARE_DELAY = 28.5558e-6

N_POINTS = 100_000
ANALYSIS_INTERVAL = 0.05
GUI_UPDATE_INTERVAL = 100

RF_CHANNEL = 1
D1_CHANNEL = 2
D2_CHANNEL = 3

CHANNEL_DELAY = 35.61574e-6
INTRINSIC_LOSS = 2
DETECTOR_EFF = 10
ATTENUATION_COEFF = 0.01

MIN_SIFTED_BITS = 50

if QKD_MODE == 'mock' and not MOCK_FILES_AVAILABLE:
    import warnings
    warnings.warn(
        f"MODO MOCK SELECIONADO MAS FICHEIROS NÃO ENCONTRADOS:\n"
        f"{MOCK_TTBIN_FILES}\n"
        f"Considere usar QKD_MODE='hardware' ou verificar os caminhos."
    )
