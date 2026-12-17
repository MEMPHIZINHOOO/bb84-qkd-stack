
import threading
import time

from Bob_Control.models.acquisition_factory import get_acquisition_loop
from Bob_Control.models.analysis import analysis_loop
from Bob_Control.models.state import (
    data_buffer, buffer_lock, stop_event,
    current_round_data, round_data_lock,
)


class BobWorkflow:
    def __init__(self, log_fn=None):
        self._log = log_fn or (lambda msg: None)
        self._started = False
        self._threads = []
        self._analysis_result = None
        self._alice_sifted = None

    def start_acquisition_and_analysis(self):
        if self._started:
            return

        stop_event.clear()
        with buffer_lock:
            data_buffer.clear()
        with round_data_lock:
            current_round_data.setdefault('analysis_queue', [])
            current_round_data['analysis_queue'].clear()
            current_round_data['valid_indices'] = []
            current_round_data['sifted_key'] = ''
            current_round_data['bases_b'] = ''

        acquisition_loop = get_acquisition_loop()
        self._threads = [
            threading.Thread(target=acquisition_loop, daemon=True),
            threading.Thread(target=analysis_loop, daemon=True),
        ]
        for th in self._threads:
            th.start()

        self._started = True
        self._log('[BobWorkflow] aquisicao + analise por segmentos iniciadas.')

    def set_alice_data(self, raw_a=None, bases_a=None, decoy=None):
        self._analysis_result = None
        self._alice_sifted = None
        with round_data_lock:
            current_round_data['raw_a'] = raw_a
            current_round_data['bases_a'] = bases_a
            current_round_data['decoy'] = decoy

    def wait_for_analysis(self, timeout=60):
        deadline = time.time() + timeout
        while time.time() < deadline and not stop_event.is_set():
            with round_data_lock:
                queue = current_round_data.setdefault('analysis_queue', [])
                if queue:
                    self._analysis_result = queue.pop(0)
                    self._log(
                        '[BobWorkflow] bloco pronto: '
                        f'{len(self._analysis_result.get("sifted_key", ""))} bits, '
                        f'{len(self._analysis_result.get("valid_indices", []))} indices, '
                        f'{self._analysis_result.get("segments", 1)} segmentos.'
                    )
                    return self._analysis_result
            time.sleep(0.05)
        return None

    def receive_alice_sifted_data(self, data):
        self._alice_sifted = data or {}

    def get_cascade_input(self):
        if not self._analysis_result or self._alice_sifted is None:
            return None

        bob_bits = self._analysis_result.get('sifted_key', '')
        bases_b = self._analysis_result.get('bases_b', '')
        valid_indices = self._analysis_result.get('valid_indices', [])
        bases_a = self._alice_sifted.get('bases_a_sifted', '')
        decoy = self._alice_sifted.get('decoy_sifted', '')

        n = min(len(bob_bits), len(bases_b), len(bases_a), len(decoy), len(valid_indices))
        key = []
        kept_bases_b = []
        kept_bases_a = []
        kept_decoy = []
        kept_indices = []

        for i in range(n):
            if decoy[i] == '1' and bases_b[i] == bases_a[i]:
                key.append(bob_bits[i])
                kept_bases_b.append(bases_b[i])
                kept_bases_a.append(bases_a[i])
                kept_decoy.append(decoy[i])
                kept_indices.append(valid_indices[i])

        if not key:
            return None

        return {
            'sifted_key': ''.join(key),
            'bases_b': ''.join(kept_bases_b),
            'bases_a': ''.join(kept_bases_a),
            'valid_indices': kept_indices,
            'decoy_sifted': ''.join(kept_decoy),
        }

    def reset_round(self):
        self._analysis_result = None
        self._alice_sifted = None
        with round_data_lock:
            current_round_data['valid_indices'] = []
            current_round_data['sifted_key'] = ''
            current_round_data['bases_b'] = ''
            current_round_data['raw_a'] = None
            current_round_data['bases_a'] = None
            current_round_data['decoy'] = None

    def stop(self):
        stop_event.set()
        self._started = False
