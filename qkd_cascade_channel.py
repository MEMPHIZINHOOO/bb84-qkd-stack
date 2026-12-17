
import json
import threading
import hashlib
import copy

from cascade.shuffle import Shuffle
from cascade.key import Key
from cascade.algorithm import get_algorithm, CASCADE_ORIGINAL
from cascade.stats import Stats
from qkd_channel import (
    MSG_CASCADE_START, MSG_CASCADE_PARITY_REQ, MSG_CASCADE_PARITY_RESP,
    MSG_CASCADE_END, MSG_PA_START, MSG_PA_ALGO, MSG_PA_END,
)

class TcpCascadeChannel:

    def __init__(self, qkd_channel):
        self._ch = qkd_channel
        self._parity_event = threading.Event()
        self._parity_result = None
        self._parity_lock = threading.Lock()


    def start_reconciliation(self):
        self._ch.send(MSG_CASCADE_START, b'start')

    def end_reconciliation(self):
        self._ch.send(MSG_CASCADE_END, b'end')

    def ask_parities(self, blocks):
        requests = []
        for block in blocks:
            requests.append({
                's': block.get_shuffle().get_identifier(),
                'b': block.get_start_index(),
                'e': block.get_end_index(),
            })
        payload = json.dumps(requests).encode()
        with self._parity_lock:
            self._parity_event.clear()
            self._ch.send(MSG_CASCADE_PARITY_REQ, payload)
            if not self._parity_event.wait(timeout=60.0):
                raise TimeoutError('Timeout a aguardar paridades de Alice')
            result = self._parity_result
            self._parity_result = None
        return result

    def handle_parity_response(self, data):
        self._parity_result = json.loads(data.decode())
        self._parity_event.set()


    def start_privacy_amplification(self):
        self._ch.send(MSG_PA_START, b'pa_start')

    def run_privacy_amplification(self, algo):
        payload = json.dumps({'algo': algo}).encode()
        self._ch.send(MSG_PA_ALGO, payload)

    def end_privacy_amplification(self):
        self._ch.send(MSG_PA_END, b'pa_end')

    def ask_bit(self, index):
        return 0

class AliceCascadeServer:

    def __init__(self, qkd_channel, log_fn=None):
        self._ch = qkd_channel
        self._log = log_fn or (lambda msg: None)
        self._alice_key = None
        self._reconciled_key_str = None
        self._pa_algo = None
        self._secret_key_bits = None
        self._cascade_active = False
        self._register_handlers()

    def _register_handlers(self):
        self._ch.register_handler(MSG_CASCADE_START, self._on_cascade_start)
        self._ch.register_handler(MSG_CASCADE_PARITY_REQ, self._on_parity_req)
        self._ch.register_handler(MSG_CASCADE_END, self._on_cascade_end)
        self._ch.register_handler(MSG_PA_START, self._on_pa_start)
        self._ch.register_handler(MSG_PA_ALGO, self._on_pa_algo)
        self._ch.register_handler(MSG_PA_END, self._on_pa_end)

    def set_alice_key(self, key_obj):
        self._alice_key = copy.deepcopy(key_obj)
        self._reconciled_key_str = str(key_obj)
        self._secret_key_bits = None

    def get_secret_key_bits(self):
        return self._secret_key_bits

    def get_reconciled_key_bits(self):
        return self._reconciled_key_str


    def _on_cascade_start(self, canal, msg_type, data):
        self._cascade_active = True
        self._log('[Alice Cascade] Inicio de reconciliacao recebido.')

    def _on_parity_req(self, canal, msg_type, data):
        if self._alice_key is None:
            self._log('[Alice Cascade] ERRO: chave de Alice nao definida!')
            return
        try:
            requests = json.loads(data.decode())
            parities = []
            for req in requests:
                shuffle = Shuffle.create_shuffle_from_identifier(req['s'])
                parity = shuffle.calculate_parity(self._alice_key, req['b'], req['e'])
                parities.append(parity)
            payload = json.dumps(parities).encode()
            self._ch.send(MSG_CASCADE_PARITY_RESP, payload)
        except Exception as e:
            self._log(f'[Alice Cascade] Erro ao calcular paridades: {e}')

    def _on_cascade_end(self, canal, msg_type, data):
        self._cascade_active = False
        self._log('[Alice Cascade] Fim de reconciliacao.')

    def _on_pa_start(self, canal, msg_type, data):
        self._log('[Alice PA] Inicio de Privacy Amplification.')

    def _on_pa_algo(self, canal, msg_type, data):
        try:
            obj = json.loads(data.decode())
            algo = obj['algo']
            self._pa_algo = algo
            self._secret_key_bits = apply_privacy_amplification(
                self._reconciled_key_str, algo
            )
            self._log(
                f'[Alice PA] Hash {algo} aplicado. '
                f'Chave final: {len(self._secret_key_bits)} bits.'
            )
        except Exception as e:
            self._log(f'[Alice PA] Erro: {e}')

    def _on_pa_end(self, canal, msg_type, data):
        self._log('[Alice PA] Fim de Privacy Amplification.')

_PA_ALGORITHMS = ['sha256', 'sha3_256', 'blake2s', 'sha512', 'sha3_512']


def apply_privacy_amplification(key_str, algo='sha256'):
    key_bytes = key_str.encode('ascii')
    if algo == 'blake2s':
        h = hashlib.blake2s(key_bytes, digest_size=32)
    elif algo == 'blake2b':
        h = hashlib.blake2b(key_bytes, digest_size=32)
    else:
        h = hashlib.new(algo, key_bytes)
    digest = h.digest()[:32]
    bits = bin(int.from_bytes(digest, 'big'))[2:].zfill(len(digest) * 8)
    return bits


def choose_pa_algorithm():
    import random
    return random.choice(_PA_ALGORITHMS)

def run_cascade_bob(bob_key_obj, estimated_ber, tcp_cascade_channel, log_fn=None):
    import math
    import time
    from cascade.algorithm import Algorithm, _MIN_BER
    from cascade.stats import Stats

    log = log_fn or (lambda msg: None)

    def _block_size(ber, key_size, iteration):
        ber = max(ber, _MIN_BER)
        if iteration == 1:
            return math.ceil(0.73 / ber)
        return 2 * _block_size(ber, key_size, iteration - 1)

    algorithm = Algorithm(
        name=f'Cascade_run_{id(bob_key_obj)}',
        cascade_iterations=4,
        block_size_function=_block_size,
    )
    stats = Stats()

    try:
        log(f'[Bob Cascade] Inicio. Chave: {bob_key_obj.get_size()} bits, '
            f'BER estimado: {estimated_ber*100:.2f}%')
        tcp_cascade_channel.start_reconciliation()

        t0 = time.perf_counter()
        reconciled = algorithm.run(
            bob_key_obj,
            estimated_ber,
            tcp_cascade_channel,
            stats=stats
        )
        elapsed = time.perf_counter() - t0
        stats.elapsed_real_time = elapsed

        tcp_cascade_channel.end_reconciliation()
        log(f'[Bob Cascade] Concluido em {elapsed:.3f}s. '
            f'Mensagens parity: {stats.ask_parity_messages}')
        return reconciled, stats
    except Exception as e:
        log(f'[Bob Cascade] ERRO: {e}')
        try:
            tcp_cascade_channel.end_reconciliation()
        except Exception:
            pass
        raise
