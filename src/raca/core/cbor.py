"""Minimal deterministic CBOR (RFC 8949) encoder and decoder.

Only the subset needed by the RCU is supported: unsigned and negative
integers, byte strings, text strings, arrays, maps with integer or text
keys, booleans, null, and IEEE-754 double floats. Encoding follows the
core deterministic rules of RFC 8949 Section 4.2.1: shortest integer
arguments, definite lengths, and map keys sorted by their encoded bytes.
Floats are always encoded as float64 so that values round-trip exactly,
which keeps simulation results bit-identical with and without the wire
layer.
"""
from __future__ import annotations

import struct
from typing import Any, Tuple

__all__ = ["dumps", "loads", "CBORDecodeError"]

_MT_UINT, _MT_NINT, _MT_BYTES, _MT_TEXT, _MT_ARRAY, _MT_MAP, _MT_SIMPLE = 0, 1, 2, 3, 4, 5, 7


class CBORDecodeError(ValueError):
    """Raised when input is not well-formed CBOR in the supported subset."""


def _head(major: int, arg: int) -> bytes:
    if arg < 24:
        return bytes([(major << 5) | arg])
    if arg < 0x100:
        return bytes([(major << 5) | 24, arg])
    if arg < 0x10000:
        return bytes([(major << 5) | 25]) + struct.pack(">H", arg)
    if arg < 0x100000000:
        return bytes([(major << 5) | 26]) + struct.pack(">I", arg)
    if arg < 0x10000000000000000:
        return bytes([(major << 5) | 27]) + struct.pack(">Q", arg)
    raise OverflowError("integer too large for CBOR")


def dumps(obj: Any) -> bytes:
    """Encode ``obj`` deterministically."""
    out = bytearray()
    _enc(obj, out)
    return bytes(out)


def _enc(obj: Any, out: bytearray) -> None:
    if obj is None:
        out.append(0xF6)
    elif obj is True:
        out.append(0xF5)
    elif obj is False:
        out.append(0xF4)
    elif isinstance(obj, int):
        if obj >= 0:
            out += _head(_MT_UINT, obj)
        else:
            out += _head(_MT_NINT, -1 - obj)
    elif isinstance(obj, float):
        out.append(0xFB)
        out += struct.pack(">d", obj)
    elif isinstance(obj, (bytes, bytearray)):
        out += _head(_MT_BYTES, len(obj))
        out += obj
    elif isinstance(obj, str):
        b = obj.encode("utf-8")
        out += _head(_MT_TEXT, len(b))
        out += b
    elif isinstance(obj, (list, tuple)):
        out += _head(_MT_ARRAY, len(obj))
        for item in obj:
            _enc(item, out)
    elif isinstance(obj, dict):
        items = []
        for k, v in obj.items():
            if not isinstance(k, (int, str)) or isinstance(k, bool):
                raise TypeError(f"unsupported map key type: {type(k).__name__}")
            items.append((dumps(k), v))
        items.sort(key=lambda kv: kv[0])
        for i in range(1, len(items)):
            if items[i][0] == items[i - 1][0]:
                raise ValueError("duplicate map key")
        out += _head(_MT_MAP, len(items))
        for kb, v in items:
            out += kb
            _enc(v, out)
    else:
        raise TypeError(f"cannot CBOR-encode {type(obj).__name__}")


def loads(data: bytes) -> Any:
    """Decode a single CBOR item; trailing bytes are an error."""
    try:
        obj, pos = _dec(memoryview(data), 0)
    except (IndexError, struct.error) as exc:
        raise CBORDecodeError("truncated CBOR input") from exc
    if pos != len(data):
        raise CBORDecodeError(f"{len(data) - pos} trailing bytes")
    return obj


def _arg(mv: memoryview, pos: int, info: int) -> Tuple[int, int]:
    if info < 24:
        return info, pos
    if info == 24:
        return mv[pos], pos + 1
    if info == 25:
        return struct.unpack_from(">H", mv, pos)[0], pos + 2
    if info == 26:
        return struct.unpack_from(">I", mv, pos)[0], pos + 4
    if info == 27:
        return struct.unpack_from(">Q", mv, pos)[0], pos + 8
    raise CBORDecodeError("indefinite lengths and reserved values are not supported")


def _dec(mv: memoryview, pos: int) -> Tuple[Any, int]:
    ib = mv[pos]
    pos += 1
    major, info = ib >> 5, ib & 0x1F
    if major == _MT_SIMPLE:
        if info == 20:
            return False, pos
        if info == 21:
            return True, pos
        if info == 22:
            return None, pos
        if info == 27:
            return struct.unpack_from(">d", mv, pos)[0], pos + 8
        raise CBORDecodeError(f"unsupported simple/float value {info}")
    arg, pos = _arg(mv, pos, info)
    if major == _MT_UINT:
        return arg, pos
    if major == _MT_NINT:
        return -1 - arg, pos
    if major == _MT_BYTES:
        end = pos + arg
        if end > len(mv):
            raise CBORDecodeError("truncated byte string")
        return bytes(mv[pos:end]), end
    if major == _MT_TEXT:
        end = pos + arg
        if end > len(mv):
            raise CBORDecodeError("truncated text string")
        return bytes(mv[pos:end]).decode("utf-8"), end
    if major == _MT_ARRAY:
        items = []
        for _ in range(arg):
            item, pos = _dec(mv, pos)
            items.append(item)
        return items, pos
    if major == _MT_MAP:
        result = {}
        for _ in range(arg):
            k, pos = _dec(mv, pos)
            if k in result:
                raise CBORDecodeError("duplicate map key")
            v, pos = _dec(mv, pos)
            result[k] = v
        return result, pos
    raise CBORDecodeError(f"unsupported major type {major}")
