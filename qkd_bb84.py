import random


def estimate_qber_from_sample(alice_bits, bob_bits, sample_ratio=0.1, seed=None):
    if len(alice_bits) != len(bob_bits):
        raise ValueError('Bitstrings com tamanhos diferentes')

    n = len(alice_bits)

    if n == 0:
        return 1.0, '', []

    rnd = random.Random(seed)

    sample_size = max(1, int(n * sample_ratio))
    sample_idx = sorted(rnd.sample(range(n), min(sample_size, n)))

    errors = sum(1 for i in sample_idx if alice_bits[i] != bob_bits[i])
    qber = errors / len(sample_idx)

    sample_set = set(sample_idx)
    remaining_bits = ''.join(
        alice_bits[i] for i in range(n)
        if i not in sample_set
    )

    return qber, remaining_bits, sample_idx
