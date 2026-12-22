from hashlib import sha256

import pytest

from graphseal.merkle import Tree, trace
from graphseal.models import Invalid


def reference(d):
    if not d:
        return sha256(b"").digest()
    if len(d) == 1:
        return sha256(b"\0" + d[0]).digest()
    k = 1 << ((len(d) - 1).bit_length() - 1)
    return sha256(b"\1" + reference(d[:k]) + reference(d[k:])).digest()


@pytest.mark.parametrize("n", [0, 1, 2, 3, 4, 5, 7, 8, 9, 15, 16, 17, 31, 32, 33, 127])
def test_all_indices(n):
    records = [str(i).encode() for i in range(n)]
    tree = Tree.build(records)
    assert tree.root == reference(records)
    for i, record in enumerate(records):
        path = tree.path(i)
        assert trace(record, i, n, path)[-1] == tree.root
        with pytest.raises(Invalid):
            trace(record, i, n, (*path, bytes(32)))
        if path:
            with pytest.raises(Invalid):
                trace(record, i, n, path[:-1])
    with pytest.raises(Invalid):
        tree.path(n)
    changes = {i: b"x" for i in range(0, n, 3)}
    new, work = tree.replace(changes)
    assert new.root == reference([changes.get(i, r) for i, r in enumerate(records)])
    assert work <= max(0, 2 * n - 1)
    assert tree.root == reference(records)
