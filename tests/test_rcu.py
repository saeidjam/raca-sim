import pytest

from raca.core import cbor
from raca.core.credentials import derive_key
from raca.core.rcu import RCU, IntegrityError, StructureError, decode_rcu, encode_rcu, size_breakdown
from raca.core.realities import RealityType, Use

KEY = derive_key(b"test", 1)


def keys(src):
    return KEY if src == 1 else None


def sample(**kw):
    base = dict(src=1, seq=7, rtype=RealityType.OBSERVATION, t_acq=1000, value=95.0,
                rate=0.04, confidence=0.98)
    base.update(kw)
    return RCU(**base)


def test_roundtrip_all_fields():
    r = sample(dst=9, flags=3, validity_ms=50.0, horizon_ms=200.0, sync_age_ms=15.0,
               evidence_ref=b"\x01" * 8, use=Use.ACTUATION, risk=2)
    assert decode_rcu(encode_rcu(r, KEY), keys) == r


def test_optional_fields_omitted():
    small = encode_rcu(RCU(src=1, seq=1, rtype=RealityType.OBSERVATION, t_acq=1, value=1.0), KEY)
    big = encode_rcu(sample(validity_ms=50.0, evidence_ref=bytes(8), use=Use.ACTUATION), KEY)
    assert len(small) < len(big)


def test_tampered_value_detected():
    data = bytearray(encode_rcu(sample(), KEY))
    i = data.index(cbor.dumps(95.0))
    data[i + 3] ^= 0x01
    with pytest.raises(IntegrityError):
        decode_rcu(bytes(data), keys)


def test_relabeling_without_key_detected():
    honest = encode_rcu(sample(rtype=RealityType.PREDICTION), KEY)
    outer = cbor.loads(honest)
    body = cbor.loads(outer[2])
    body[1][1] = int(RealityType.OBSERVATION)          # on-path relabel
    outer[2] = cbor.dumps(body)
    with pytest.raises(IntegrityError):
        decode_rcu(cbor.dumps(outer), keys)


def test_wrong_key_and_unknown_source():
    data = encode_rcu(sample(), derive_key(b"other", 1))
    with pytest.raises(IntegrityError):
        decode_rcu(data, keys)
    with pytest.raises(IntegrityError):
        decode_rcu(encode_rcu(sample(src=2), KEY), keys)


@pytest.mark.parametrize("bad", [b"", b"\x80", cbor.dumps([1, 2, 3]), cbor.dumps("x")])
def test_structure_errors(bad):
    with pytest.raises(StructureError):
        decode_rcu(bad, keys)


def test_unknown_reality_type_is_structure_error():
    r = sample()
    body = r.body()
    body[1][1] = 99
    payload = cbor.dumps(body)
    from raca.core.rcu import _PROTECTED, _mac
    data = cbor.dumps([_PROTECTED, {}, payload, _mac(KEY, payload)])
    with pytest.raises(StructureError):
        decode_rcu(data, keys)


def test_evidence_ref_must_be_64_bit():
    with pytest.raises(ValueError):
        encode_rcu(sample(evidence_ref=b"short"), KEY)


def test_size_breakdown_adds_up():
    sizes = size_breakdown(sample(), KEY)
    parts = sum(v for k, v in sizes.items() if k != "total")
    assert parts == sizes["total"] == len(encode_rcu(sample(), KEY))
    assert sizes["tag"] == 32
