
import threading
from collections   import deque
from Bob_Control.models.config import N_POINTS

stop_event = threading.Event()

data_buffer=deque(maxlen=N_POINTS)
buffer_lock = threading.Lock()

latest_result = {"value": None}

selected_row = {"value": 0}

current_round_data = {
    "raw_a": None,
    "bases_a": None,
    "decoy": None,
    "valid_indices": [],
    "sifted_key": "",
    "bases_b": "",
}
round_data_lock = threading.Lock()
