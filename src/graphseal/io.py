"""Strict bounded JSON input and atomic publication on the local filesystem."""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any, NoReturn

from .models import MAX_FILE, MAX_RECORDS, MAX_TEXT, SAFE, Document, Invalid, require, text


def read_bytes(path: Path, limit: int = MAX_FILE) -> bytes:
    require(path.stat().st_size <= limit, "file too large")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, "file too large")
    return data


def _unique(pairs: list[tuple[str, Any]]) -> Document:
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON property")
    return obj


def _bad_number(_: str) -> NoReturn:
    raise Invalid("only safe integer JSON numbers allowed")


def _integer(value: str) -> int:
    require(len(value) <= 17 and value != "-0" and abs(int(value)) <= SAFE, "unsafe integer")
    return int(value)


def _bounds(data: str) -> None:
    quoted = False
    start = 0
    levels: list[int] = []
    for token in re.finditer(r'\\.|["\[\]{},]', data):
        ch = token[0]
        if ch == '"':
            if quoted:
                require(token.start() - start <= 6 * MAX_TEXT, "JSON text too long")
            start = token.end()
            quoted = not quoted
        elif not quoted:
            if ch in ("[", "{"):
                levels.append(1)
                require(len(levels) <= 32, "JSON nesting limit exceeded")
            elif ch in ("]", "}") and levels:
                levels.pop()
            elif ch == "," and levels:
                levels[-1] += 1
                require(levels[-1] <= MAX_RECORDS, "JSON collection too large")


def loads(data: bytes) -> Any:
    require(len(data) <= MAX_FILE, "file too large")
    try:
        raw = data.decode("utf-8")
        _bounds(raw)
        return json.loads(
            raw,
            object_pairs_hook=_unique,
            parse_constant=_bad_number,
            parse_float=_bad_number,
            parse_int=_integer,
        )
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise Invalid("malformed UTF-8 JSON") from exc


def read_json(path: Path, limit: int = MAX_FILE) -> Any:
    return loads(read_bytes(path, limit))


def fields(value: Any, names: str, where: str) -> Document:
    require(type(value) is dict and value.keys() == set(names.split()), f"{where}: wrong fields")
    return value


def array(value: Any, bound: int = MAX_RECORDS) -> list[Any]:
    require(type(value) is list and len(value) <= bound, "expected bounded array")
    return value


def uint(value: Any, minimum: int = 0) -> int:
    require(type(value) is int and minimum <= value <= SAFE, "invalid unsigned safe integer")
    return value


def hex_bytes(value: Any, size: int = 32) -> bytes:
    require(
        type(value) is str
        and len(value) == 2 * size
        and re.fullmatch("[0-9a-f]+", value) is not None,
        f"expected {size} bytes of lowercase hex",
    )
    return bytes.fromhex(value)


def _jcs_domain(obj: Any) -> None:
    if type(obj) is dict:
        for key, value in obj.items():
            require(type(key) is str and key.isascii(), "expected ASCII schema names")
            _jcs_domain(value)
    elif type(obj) is list:
        for item in obj:
            _jcs_domain(item)
    elif type(obj) is str:
        text(obj)
    elif type(obj) is int:
        require(abs(obj) <= SAFE, "unsafe integer")
    else:
        require(obj is None or type(obj) is bool, "outside v1 JCS domain")


def jcs(obj: Any) -> bytes:
    """RFC 8785 for v1's restricted domain. No JSON floats or non-ASCII keys."""
    _jcs_domain(obj)
    return json.dumps(
        obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def publish(path: Path, data: bytes, *, replace: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        if replace:
            os.replace(temp, path)
        else:
            os.link(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def write_json(path: Path, value: Any, *, replace: bool = False) -> None:
    publish(path, jcs(value) + b"\n", replace=replace)
