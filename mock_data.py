import os
import time
import glob
from Swabian import TimeTagger

from Bob_Control.models.state import data_buffer, buffer_lock, stop_event

DATA_DIR = os.path.join(os.path.dirname(__file__), 'data')


def _find_ttbin_files():
    return sorted(glob.glob(os.path.join(DATA_DIR, 'ch0km*.ttbin')))


def mock_acquisition_realtime(speed=1.0):
    files = _find_ttbin_files()

    if not files:
        raise RuntimeError('Nenhum ficheiro ch0km*.ttbin encontrado em ./data')

    while not stop_event.is_set():
        for ttbin_path in files:
            reader = TimeTagger.FileReader(ttbin_path)

            while not stop_event.is_set():
                data = reader.getData(1000000)

                if data is None or data.getTimestamps().size == 0:
                    break

                ts = data.getTimestamps()
                ch = data.getChannels()

                if len(ts) > 1:
                    dt = (ts[-1] - ts[0]) * 1e-12
                    time.sleep(dt / speed)

                with buffer_lock:
                    data_buffer.extend(zip(ts, ch))
