try:
    from Swabian import TimeTagger
except ImportError:
    import TimeTagger
import time

from Bob_Control.models.state import data_buffer, buffer_lock, stop_event
from Bob_Control.models.config import CHANNELS, TRESHOLD, N_POINTS


def _wait_for_buffer_space():
    while not stop_event.is_set():
        with buffer_lock:
            space = N_POINTS - len(data_buffer)
        if space > 0:
            return space
        time.sleep(0.001)
    return 0

def acquisition_loop():
    tagger = TimeTagger.createTimeTagger()

    for i, tresh in enumerate(TRESHOLD):
        tagger.setTriggerLevel(CHANNELS[i], tresh)

    stream = TimeTagger.TimeTagStream(tagger, N_POINTS, CHANNELS)
    stream.start()
    total_events = 0
    next_log = N_POINTS
    print(f"[HARDWARE] TimeTagger live iniciado: channels={CHANNELS}, thresholds={TRESHOLD}")

    try:
        while not stop_event.is_set():
            tags = stream.getData()
            if tags is None or tags.size == 0:
                time.sleep(0.001)
                continue

            ts = tags.getTimestamps()
            ch = tags.getChannels()
            offset = 0
            total = len(ts)
            total_events += total
            if total_events >= next_log:
                print(f"[HARDWARE] TimeTagger eventos recebidos: {total_events}")
                next_log += N_POINTS

            while offset < total and not stop_event.is_set():
                space = _wait_for_buffer_space()
                if space <= 0:
                    break

                end = min(offset + space, total)
                with buffer_lock:
                    data_buffer.extend(zip(ts[offset:end], ch[offset:end]))
                offset = end

    finally:
        stream.stop()
        TimeTagger.freeTimeTagger(tagger)
