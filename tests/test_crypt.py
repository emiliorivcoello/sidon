# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
import pytest

from sidon import crypt
from sidon.home import SidonError

KEY = bytes(range(32))


def test_seal_and_unseal():
    data = bytes(range(256)) * 3
    sealed = crypt.seal(KEY, data, b"a")
    assert data not in sealed and crypt.unseal(KEY, sealed, b"a") == data
    assert crypt.seal(KEY, data, b"a") != sealed


@pytest.mark.parametrize("change", [lambda s: s[:-1], lambda s: s[:-1] + bytes([s[-1] ^ 1]), lambda s: b"", lambda s: s[:20], lambda s: s + b"x"])
def test_a_changed_file_does_not_open(change):
    with pytest.raises(crypt.WrongSecret):
        crypt.unseal(KEY, change(crypt.seal(KEY, b"text")))


def test_wrong_key_and_wrong_label():
    sealed = crypt.seal(KEY, b"text", b"a")
    for key, label in ((bytes(32), b"a"), (KEY, b"b")):
        with pytest.raises(SidonError) as error:
            crypt.unseal(key, sealed, label)
        assert "text" not in str(error.value)


def test_the_key_needs_both_secrets():
    keys = {crypt.derive(p, c, s, 10) for p in ("2718281830", "2718281831") for c in ("a" * 24, "b" * 24) for s in (b"1" * 16, b"2" * 16)}
    assert len(keys) == 8 and all(len(k) == 32 for k in keys)
    assert crypt.ITERATIONS >= 600_000


def test_a_tag_shows_nothing_and_depends_on_the_key():
    assert crypt.tag(KEY, b"name", b"data") != crypt.tag(bytes(32), b"name", b"data")
    assert crypt.tag(KEY, b"ab", b"c") != crypt.tag(KEY, b"a", b"bc")
    assert len(crypt.tag(KEY, b"x")) == 40
