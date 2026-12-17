import math
import heapq
import copy

from cascade.stats import Stats
from cascade.shuffle import Shuffle
from cascade.block import Block

_ALGORITHMS = {}


class Algorithm:
    """
    Implementacao do algoritmo Cascade para correccao de erros em QKD.
    Bob executa este algoritmo, trocando paridades com Alice via canal classico.
    """

    def __init__(self, name, cascade_iterations, block_size_function,
                 biconf_iterations=0, biconf_error_free_streak=False,
                 biconf_correct_complement=False, biconf_cascade=False,
                 sub_block_reuse=False, block_parity_inference=False):
        self.name = name
        self.cascade_iterations = cascade_iterations
        self.block_size_function = block_size_function
        self.biconf_iterations = biconf_iterations
        self.biconf_error_free_streak = biconf_error_free_streak
        self.biconf_correct_complement = biconf_correct_complement
        self.biconf_cascade = biconf_cascade
        self.sub_block_reuse = sub_block_reuse
        self.block_parity_inference = block_parity_inference
        _ALGORITHMS[name] = self
        self.stats = Stats()
        self._classical_channel = None
        self._reconciled_key = None
        self._key_index_to_blocks = {}
        self._pending_try_correct = []
        self._pending_ask_correct_parity = []

    def run(self, key, estimated_ber, classical_channel, stats=None):
        self._reconciled_key = copy.deepcopy(key)
        self._classical_channel = classical_channel
        self._key_index_to_blocks = {}
        self._pending_try_correct = []
        self._pending_ask_correct_parity = []
        if stats is not None:
            self.stats = stats
        for iteration in range(1, self.cascade_iterations + 1):
            self._one_normal_cascade_iteration(iteration, estimated_ber,
                                               key.get_size())
        return self._reconciled_key

    def _one_normal_cascade_iteration(self, iteration_nr, estimated_ber, key_size):
        self.stats.normal_iterations += 1
        block_size = self.block_size_function(estimated_ber, key_size, iteration_nr)
        if iteration_nr == 1:
            shuffle = Shuffle(key_size, Shuffle.SHUFFLE_KEEP_SAME)
        else:
            shuffle = Shuffle(key_size, Shuffle.SHUFFLE_RANDOM)
        blocks = Block.create_covering_blocks(self._reconciled_key, shuffle, block_size)
        for block in blocks:
            self._register_block_key_indexes(block)
            self._schedule_try_correct(block, False)
        self._service_all_pending()

    def _register_block_key_indexes(self, block):
        for si in range(block.get_start_index(), block.get_end_index()):
            ki = block.get_key_index(si)
            if ki not in self._key_index_to_blocks:
                self._key_index_to_blocks[ki] = []
            self._key_index_to_blocks[ki].append(block)

    def _schedule_try_correct(self, block, correct_right_sibling):
        entry = (-block.get_size(), id(block), block, correct_right_sibling)
        heapq.heappush(self._pending_try_correct, entry)

    def _schedule_ask_correct_parity(self, block, correct_right_sibling):
        self._pending_ask_correct_parity.append((block, correct_right_sibling))

    def _service_all_pending(self):
        while self._pending_try_correct or self._pending_ask_correct_parity:
            while self._pending_try_correct:
                _, _, block, correct_right = heapq.heappop(self._pending_try_correct)
                self._try_correct(block, correct_right, cascade=True)
            if self._pending_ask_correct_parity:
                self._service_pending_ask_correct_parity()

    def _service_pending_ask_correct_parity(self):
        if not self._pending_ask_correct_parity:
            return
        ask_blocks = [entry[0] for entry in self._pending_ask_correct_parity]
        self.stats.ask_parity_messages += 1
        self.stats.ask_parity_blocks += len(ask_blocks)
        for b in ask_blocks:
            self.stats.ask_parity_bits += self._bits_in_block_ask_parity(b)
            self.stats.reply_parity_bits += 1
        correct_parities = self._classical_channel.ask_parities(ask_blocks)
        for parity, (block, correct_right) in zip(
            correct_parities, self._pending_ask_correct_parity
        ):
            block.set_correct_parity(parity)
            self._schedule_try_correct(block, correct_right)
        self._pending_ask_correct_parity = []

    def _try_correct(self, block, correct_right_sibling, cascade):
        if not self._correct_parity_known_or_inferred(block):
            self._schedule_ask_correct_parity(block, correct_right_sibling)
            return 0
        if block.get_error_parity() == Block.ERRORS_EVEN:
            if correct_right_sibling:
                return self._try_correct_right_sibling(block, cascade)
            return 0
        if block.get_size() == 1:
            self._flip_key_bit(block, cascade)
            return 1
        left = block.get_left_sub_block()
        if left is None:
            left = block.create_left_sub_block()
            self._register_block_key_indexes(left)
        return self._try_correct(left, True, cascade)

    def _correct_parity_known_or_inferred(self, block):
        if block.get_correct_parity() is not None:
            return True
        parent = block.get_parent_block()
        if parent is None:
            return False
        if parent.get_left_sub_block() == block:
            sibling = parent.get_right_sub_block()
        else:
            sibling = parent.get_left_sub_block()
        if sibling is None:
            return False
        correct_parent = parent.get_correct_parity()
        correct_sibling = sibling.get_correct_parity()
        if correct_parent is None or correct_sibling is None:
            return False
        if correct_parent == 1:
            block.set_correct_parity(1 - correct_sibling)
        else:
            block.set_correct_parity(correct_sibling)
        self.stats.infer_parity_blocks += 1
        return True

    def _try_correct_right_sibling(self, block, cascade):
        parent = block.get_parent_block()
        right = parent.get_right_sub_block()
        if right is None:
            right = parent.create_right_sub_block()
            self._register_block_key_indexes(right)
        return self._try_correct(right, False, cascade)

    def _flip_key_bit(self, block, cascade):
        si = block.get_start_index()
        block.flip_bit(si)
        ki = block.get_key_index(si)
        for affected in self._get_blocks_with_key_index(ki):
            affected.flip_parity()
            if cascade and affected.get_error_parity() != Block.ERRORS_EVEN:
                if self.sub_block_reuse or affected.is_top_block():
                    self._schedule_try_correct(affected, False)

    def _get_blocks_with_key_index(self, key_index):
        return self._key_index_to_blocks.get(key_index, [])

    @staticmethod
    def _bits_in_int(v):
        bits = 1
        while v > 1:
            bits += 1
            v //= 2
        return bits

    @staticmethod
    def _bits_in_block_ask_parity(block):
        return (Algorithm._bits_in_int(block.get_shuffle().get_identifier()) +
                Algorithm._bits_in_int(block.get_start_index()) +
                Algorithm._bits_in_int(block.get_end_index()))


# ---- Algoritmos pre-definidos ----

_MIN_BER = 0.00001


def _original_block_size(ber, key_size, iteration):
    ber = max(ber, _MIN_BER)
    if iteration == 1:
        return math.ceil(0.73 / ber)
    return 2 * _original_block_size(ber, key_size, iteration - 1)


CASCADE_ORIGINAL = Algorithm(
    name='Cascade_Original',
    cascade_iterations=4,
    block_size_function=_original_block_size,
)


def get_algorithm(name='Cascade_Original'):
    return _ALGORITHMS.get(name, CASCADE_ORIGINAL)
