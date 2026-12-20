import math

import pytest

from raca.core import cbor


@pytest.mark.parametrize("value", [
    0, 1, 23, 24, 255, 256, 65535, 65536, 2**32, 2**63, -1, -24, -25, -2**40,
    0.0, -0.0, 1.5, 95.04, 1e-300, float("inf"),
    b"", b"\x00\x01", "", "Ω reality", [], [1, [2, [3]]], {}, {1: 2, "a": [b"x"]},
    True, False, None,
])
def test_roundtrip(value):
    assert cbor.loads(cbor.dumps(value)) == value


def test_nan_roundtrip():
    assert math.isnan(cbor.loads(cbor.dumps(float("nan"))))


def test_float_is_exact_float64():
    x = 0.1 + 0.2
    data = cbor.dumps(x)
    assert data[0] == 0xFB and len(data) == 9
    assert cbor.loads(data) == x


def test_known_encodings_rfc8949_appendix_a():
    assert cbor.dumps(0) == bytes.fromhex("00")
    assert cbor.dumps(23) == bytes.fromhex("17")
    assert cbor.dumps(24) == bytes.fromhex("1818")
    assert cbor.dumps(1000) == bytes.fromhex("1903e8")
    assert cbor.dumps(-1000) == bytes.fromhex("3903e7")
    assert cbor.dumps("IETF") == bytes.fromhex("6449455446")
    assert cbor.dumps([1, [2, 3], [4, 5]]) == bytes.fromhex("8301820203820405")
    assert cbor.dumps(1.1) == bytes.fromhex("fb3ff199999999999a")


def test_map_keys_are_sorted_deterministically():
    assert cbor.dumps({10: 0, 1: 0, -1: 0}) == cbor.dumps({-1: 0, 10: 0, 1: 0})
    # bytewise order of encoded keys: 1 (0x01) < 10 (0x0a) < -1 (0x20)
    assert cbor.dumps({10: 0, 1: 0, -1: 0}) == bytes.fromhex("a301000a002000")


@pytest.mark.parametrize("bad", [b"", b"\x18", b"\x82\x01", b"\x5f", b"\x01\x02", b"\xf8\x20"])
def test_malformed_input_raises(bad):
    with pytest.raises(cbor.CBORDecodeError):
        cbor.loads(bad)


def test_duplicate_keys_rejected_on_decode():
    with pytest.raises(cbor.CBORDecodeError):
        cbor.loads(bytes.fromhex("a201000100"))


def test_unsupported_types():
    with pytest.raises(TypeError):
        cbor.dumps({1.5: 0})
    with pytest.raises(TypeError):
        cbor.dumps(object())
