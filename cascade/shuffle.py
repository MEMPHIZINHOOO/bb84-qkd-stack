import random


class Shuffle:
    """
    Permutacao dos bits de uma chave usada pelo Cascade.
    """

    _shuffle_seed_rng = random.Random()

    SHUFFLE_KEEP_SAME = 0
    SHUFFLE_RANDOM = 1

    _MAX_KEY_SIZE = 1_000_000_000
    _MAX_ALGORITHM = 100
    _MAX_SHUFFLE_SEED = 1_000_000_000_000

    def __init__(self, size, algorithm, shuffle_seed=None):
        self._size = size
        self._shuffle_index_to_key_index = {i: i for i in range(size)}
        if algorithm == self.SHUFFLE_RANDOM:
            if shuffle_seed is None:
                shuffle_seed = Shuffle._shuffle_seed_rng.randint(
                    1, Shuffle._MAX_SHUFFLE_SEED - 1
                )
            rng = random.Random(shuffle_seed)
            keys = list(self._shuffle_index_to_key_index.keys())
            values = list(self._shuffle_index_to_key_index.values())
            rng.shuffle(values)
            self._shuffle_index_to_key_index = dict(zip(keys, values))
        else:
            shuffle_seed = 0
        self._identifier = Shuffle._encode_identifier(size, algorithm, shuffle_seed)

    @staticmethod
    def create_shuffle_from_identifier(identifier):
        size, algorithm, shuffle_seed = Shuffle._decode_identifier(identifier)
        return Shuffle(size, algorithm, shuffle_seed)

    @staticmethod
    def _encode_identifier(size, algorithm, shuffle_seed):
        ident = shuffle_seed
        ident *= Shuffle._MAX_ALGORITHM
        ident += algorithm
        ident *= Shuffle._MAX_KEY_SIZE
        ident += size
        return ident

    @staticmethod
    def _decode_identifier(identifier):
        size = identifier % Shuffle._MAX_KEY_SIZE
        identifier //= Shuffle._MAX_KEY_SIZE
        algorithm = identifier % Shuffle._MAX_ALGORITHM
        identifier //= Shuffle._MAX_ALGORITHM
        shuffle_seed = identifier
        return size, algorithm, shuffle_seed

    @staticmethod
    def set_random_seed(seed):
        Shuffle._shuffle_seed_rng = random.Random(seed)

    def get_size(self):
        return self._size

    def get_identifier(self):
        return self._identifier

    def get_key_index(self, shuffle_index):
        return self._shuffle_index_to_key_index[shuffle_index]

    def get_bit(self, key, shuffle_index):
        return key.get_bit(self._shuffle_index_to_key_index[shuffle_index])

    def set_bit(self, key, shuffle_index, value):
        key.set_bit(self._shuffle_index_to_key_index[shuffle_index], value)

    def flip_bit(self, key, shuffle_index):
        key.flip_bit(self._shuffle_index_to_key_index[shuffle_index])

    def calculate_parity(self, key, start_index, end_index):
        parity = 0
        for si in range(start_index, end_index):
            ki = self._shuffle_index_to_key_index[si]
            if key.get_bit(ki):
                parity = 1 - parity
        return parity
