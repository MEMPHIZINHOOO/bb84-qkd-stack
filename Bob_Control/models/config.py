import os

QKD_MODE            = 'mock'

CHANNELS            = [1, 2, 3]
TRESHOLD            = [0.5, 0.25, 0.25]
N_POINTS            = 100_000
ANALYSIS_INTERVAL   = 0.05
GUI_UPDATE_INTERVAL = 100

MOCK_DATA_DIR       = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MOCK_TTBIN_FILES    = [
    os.path.join(MOCK_DATA_DIR, 'BRISA_3S1D_REC_SPAD.ttbin'),
    os.path.join(MOCK_DATA_DIR, 'BRISA_3S1D_REC_SPAD.1.ttbin'),
]
MOCK_FILES_AVAILABLE = all(os.path.exists(f) for f in MOCK_TTBIN_FILES)

RF_CHANNEL          = 1
D1_CHANNEL          = 2
D2_CHANNEL          = 3

CHANNEL_DELAY       = 278.377e-9
HARDWARE_CHANNEL_DELAY = 14.4264e-6
INTRINSIC_LOSS      = 2
DETECTOR_EFF        = 10
ATTENUATION_COEFF   = 0.01

IDEAL_TOMOGRAPHY   = [[1, 0, 0.5, 0.5], 
                      [0, 1, 0.5, 0.5], 
                      [0.5, 0.5, 1, 0], 
                      [0.5, 0.5, 0, 1]]

SNSPD_EFF           = 70
SPAD_EFF            = 10
MIN_SIFTED_BITS     = 50

FINAL_KEY_BITS              = 256
TARGET_SIFTED_BITS          = 700
EXPECTED_BASE_MATCH_RATIO   = 0.50
TARGET_BOB_DETECTIONS       = int(TARGET_SIFTED_BITS / EXPECTED_BASE_MATCH_RATIO)
ALICE_ROUND_BITS            = 20_000
MIN_SIFTED_BITS             = TARGET_SIFTED_BITS
