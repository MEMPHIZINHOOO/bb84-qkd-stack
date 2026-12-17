

def alice_sift_synchronized(raw_a, bases_a, decoy, valid_indices):
    if raw_a is None or bases_a is None or decoy is None:
        raise ValueError('raw_a, bases_a e decoy tem de estar definidos')

    limit = min(len(raw_a), len(bases_a), len(decoy))
    idx = [int(i) for i in valid_indices]
    invalid = [i for i in idx if not 0 <= i < limit]
    if invalid:
        raise ValueError(
            f'{len(invalid)} indices Bob fora da ronda Alice '
            f'(limite: 0..{limit - 1})'
        )
    return {
        'raw_a_sifted': ''.join(raw_a[i] for i in idx),
        'bases_a_sifted': ''.join(bases_a[i] for i in idx),
        'decoy_sifted': ''.join(decoy[i] for i in idx),
    }
