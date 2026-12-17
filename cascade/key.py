import copy
import random


class Key:
    """
    Representa uma chave binaria usada pelo algoritmo Cascade.
    """

    _random = random.Random()

    ERROR_METHOD_BERNOULLI = 'bernoulli'
    ERROR_METHOD_EXACT = 'exact'

    def __init__(self, key=None):
        self._size = 0
        self._bits = {}
        if key is not None:
            self._size = len(key)
            for i in range(self._size):
                self._bits[i] = int(key[i])

    @staticmethod
    def create_random_key(size):
        key = Key()
        key._size = size
        for i in range(size):
            key._bits[i] = Key._random.randint(0, 1)
        return key

    @staticmethod
    def set_random_seed(seed):
        Key._random = random.Random(seed)

    def __repr__(self):
        return 'Key: ' + self.__str__()

    def __str__(self):
        return ''.join(str(self._bits[i]) for i in range(self._size))

    def get_size(self):
        return self._size

    def get_bit(self, index):
        return self._bits[index]

    def set_bit(self, index, value):
        self._bits[index] = value

    def flip_bit(self, index):
        self._bits[index] = 1 - self._bits[index]

    def copy(self, error_rate=0.0, error_method=None):
        new_key = Key()
        new_key._size = self._size
        new_key._bits = copy.deepcopy(self._bits)
        if error_method == self.ERROR_METHOD_EXACT and error_rate > 0:
            count = round(error_rate * self._size)
            to_flip = Key._random.sample(list(self._bits.keys()), count)
            for idx in to_flip:
                new_key._bits[idx] = 1 - new_key._bits[idx]
        elif error_method == self.ERROR_METHOD_BERNOULLI and error_rate > 0:
            for idx in self._bits:
                if Key._random.random() <= error_rate:
                    new_key._bits[idx] = 1 - new_key._bits[idx]
        return new_key

    def difference(self, other_key):
        diff = 0
        for i in range(self._size):
            if self._bits[i] != other_key._bits[i]:
                diff += 1
        return diff

    def to_bytes(self, n_bytes):
        """Converter os primeiros n_bytes*8 bits para bytes."""
        bits_needed = n_bytes * 8
        bits_str = str(self)
        if len(bits_str) < bits_needed:
            reps = (bits_needed + len(bits_str) - 1) // len(bits_str)
            bits_str = (bits_str * reps)[:bits_needed]
        else:
            bits_str = bits_str[:bits_needed]
        return int(bits_str, 2).to_bytes(n_bytes, byteorder='big')
