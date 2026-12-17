class Block:
    """
    Bloco contiguous de bits numa chave shuffled, usado pelo Cascade.
    """

    ERRORS_EVEN = 0
    ERRORS_ODD = 1
    ERRORS_UNKNOWN = None

    def __init__(self, key, shuffle, start_index, end_index, parent_block):
        self._key = key
        self._shuffle = shuffle
        self._start_index = start_index
        self._end_index = end_index
        self._parent_block = parent_block
        self._left_sub_block = None
        self._right_sub_block = None
        self._current_parity = shuffle.calculate_parity(key, start_index, end_index)
        self._correct_parity = None

    @staticmethod
    def create_covering_blocks(key, shuffle, block_size):
        blocks = []
        key_size = key.get_size()
        start = 0
        while start < key_size:
            end = min(start + block_size, key_size)
            block = Block(key, shuffle, start, end, None)
            blocks.append(block)
            start = end
        return blocks

    def get_shuffle(self):
        return self._shuffle

    def get_start_index(self):
        return self._start_index

    def get_end_index(self):
        return self._end_index

    def get_size(self):
        return self._end_index - self._start_index

    def get_parent_block(self):
        return self._parent_block

    def get_left_sub_block(self):
        return self._left_sub_block

    def get_right_sub_block(self):
        return self._right_sub_block

    def is_top_block(self):
        return self._parent_block is None

    def get_key_index(self, shuffle_index):
        return self._shuffle.get_key_index(shuffle_index)

    def get_current_parity(self):
        return self._current_parity

    def get_correct_parity(self):
        return self._correct_parity

    def set_correct_parity(self, parity):
        self._correct_parity = parity

    def get_error_parity(self):
        if self._correct_parity is None:
            return self.ERRORS_UNKNOWN
        xor = self._current_parity ^ self._correct_parity
        return self.ERRORS_ODD if xor == 1 else self.ERRORS_EVEN

    def flip_parity(self):
        self._current_parity = 1 - self._current_parity

    def flip_bit(self, shuffle_index):
        self._shuffle.flip_bit(self._key, shuffle_index)
        self._current_parity = 1 - self._current_parity

    def create_left_sub_block(self):
        mid = (self._start_index + self._end_index) // 2
        sub = Block(self._key, self._shuffle, self._start_index, mid, self)
        self._left_sub_block = sub
        return sub

    def create_right_sub_block(self):
        mid = (self._start_index + self._end_index) // 2
        sub = Block(self._key, self._shuffle, mid, self._end_index, self)
        self._right_sub_block = sub
        return sub
