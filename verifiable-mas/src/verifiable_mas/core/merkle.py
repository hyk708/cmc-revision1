import hashlib
import re


def _valid_hash(digest: str) -> bool:
    return re.fullmatch(r"[a-f0-9]{64}", digest) is not None


def leaf_hash(leaf: bytes) -> str:
    return hashlib.sha256(b"\x00" + leaf).hexdigest()


def _join(left: str, right: str) -> str:
    return hashlib.sha256(b"\x01" + bytes.fromhex(left) + bytes.fromhex(right)).hexdigest()


def _split(size: int) -> int:
    return 1 << ((size - 1).bit_length() - 1)


def tree_root(leaves: tuple[bytes, ...]) -> str:
    if not leaves:
        return hashlib.sha256(b"").hexdigest()
    if len(leaves) == 1:
        return leaf_hash(leaves[0])
    split = _split(len(leaves))
    return _join(tree_root(leaves[:split]), tree_root(leaves[split:]))


def inclusion_proof(leaves: tuple[bytes, ...], index: int) -> tuple[str, ...]:
    if not 0 <= index < len(leaves):
        msg = "leaf_index_out_of_range"
        raise ValueError(msg)
    if len(leaves) == 1:
        return ()
    split = _split(len(leaves))
    if index < split:
        return (*inclusion_proof(leaves[:split], index), tree_root(leaves[split:]))
    return (*inclusion_proof(leaves[split:], index - split), tree_root(leaves[:split]))


def verify_inclusion(
    leaf: bytes,
    index: int,
    size: int,
    proof: tuple[str, ...],
    root: str,
) -> bool:
    if not all(_valid_hash(digest) for digest in (root, *proof)):
        return False
    if not 0 <= index < size:
        return False
    cursor = iter(proof)

    def reconstruct(position: int, count: int) -> str:
        if count == 1:
            return leaf_hash(leaf)
        split = _split(count)
        if position < split:
            left = reconstruct(position, split)
            return _join(left, next(cursor))
        right = reconstruct(position - split, count - split)
        return _join(next(cursor), right)

    try:
        calculated = reconstruct(index, size)
        return calculated == root and next(cursor, None) is None
    except (ValueError, StopIteration):
        return False


def consistency_proof(leaves: tuple[bytes, ...], old_size: int) -> tuple[str, ...]:
    if not 0 <= old_size <= len(leaves):
        msg = "prefix_size_out_of_range"
        raise ValueError(msg)
    if old_size == 0:
        return ()

    def subproof(part: tuple[bytes, ...], prefix: int, complete: bool) -> tuple[str, ...]:
        if prefix == len(part):
            return () if complete else (tree_root(part),)
        split = _split(len(part))
        if prefix <= split:
            return (*subproof(part[:split], prefix, complete), tree_root(part[split:]))
        return (*subproof(part[split:], prefix - split, complete=False), tree_root(part[:split]))

    return subproof(leaves, old_size, complete=True)


def verify_consistency(
    old_size: int,
    new_size: int,
    old_root: str,
    new_root: str,
    proof: tuple[str, ...],
) -> bool:
    if not 0 <= old_size <= new_size or not all(
        _valid_hash(digest) for digest in (old_root, new_root, *proof)
    ):
        return False
    if old_size == 0:
        return old_root == tree_root(()) and not proof and (new_size > 0 or new_root == old_root)
    if old_size == new_size:
        return old_root == new_root and not proof
    first, last = old_size - 1, new_size - 1
    while first & 1:
        first >>= 1
        last >>= 1
    cursor = iter(proof)
    try:
        old_acc = new_acc = old_root if first == 0 else next(cursor)
        for sibling in cursor:
            if last == 0:
                return False
            if first & 1 or first == last:
                old_acc = _join(sibling, old_acc)
                new_acc = _join(sibling, new_acc)
                while first and not first & 1:
                    first >>= 1
                    last >>= 1
            else:
                new_acc = _join(new_acc, sibling)
            first >>= 1
            last >>= 1
    except (ValueError, StopIteration):
        return False
    return last == 0 and old_acc == old_root and new_acc == new_root
