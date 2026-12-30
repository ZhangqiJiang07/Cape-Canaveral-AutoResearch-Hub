"""A small, strict YAML subset (standard library only).

Supported: top-level `key: value` lines, `#` comments, and values that are scalars or *flow* collections
(`[a, b]`, `{k: v, k2: [1, 2]}`), nested to any depth. Quoted strings use JSON-style double quotes or
single quotes. One level of block style is also read, as real project.yaml files use it:

    env:                  →  env: {A: "1", B: x}
      A: "1"
      B: x
    keep:                 →  keep: [a, b]
      - a
      - b

No deeper block nesting, anchors or multi-line strings: write deeper values inline.

Used for every file a person or an agent edits: exps/project.yaml, experiment.yaml, cluster.yaml and the
protocol header.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

__all__ = ["loads", "load", "dumps_value", "dumps", "YamlError"]


class YamlError(ValueError):
    pass


_PLAIN_END = set(",]}")


class _Parser:
    def __init__(self, text: str, where: str):
        self.s, self.i, self.where = text, 0, where

    def err(self, msg):
        raise YamlError(f"{self.where}: {msg} at column {self.i + 1}: {self.s!r}")

    def ws(self):
        while self.i < len(self.s) and self.s[self.i] in " \t":
            self.i += 1

    def value(self, in_flow: bool):
        self.ws()
        if self.i >= len(self.s):
            return None
        c = self.s[self.i]
        if c == "[":
            return self.seq()
        if c == "{":
            return self.map()
        if c == '"':
            try:
                v, end = json.JSONDecoder().raw_decode(self.s, self.i)
            except ValueError:
                self.err("bad double-quoted string")
            self.i = end
            return v
        if c == "'":
            j = self.i + 1
            out = []
            while True:
                k = self.s.find("'", j)
                if k < 0:
                    self.err("unterminated single-quoted string")
                if k + 1 < len(self.s) and self.s[k + 1] == "'":   # '' escapes a quote
                    out.append(self.s[j:k + 1]); j = k + 2; continue
                out.append(self.s[j:k]); self.i = k + 1
                return "".join(out)
        return self.plain(in_flow)

    def plain(self, in_flow: bool, key: bool = False):
        j = self.i
        while self.i < len(self.s):
            c = self.s[self.i]
            if in_flow and c in _PLAIN_END:
                break
            if key and c == ":":
                break
            if c == "#" and (self.i == 0 or self.s[self.i - 1] in " \t"):
                break
            self.i += 1
        return scalar(self.s[j:self.i].strip())

    def seq(self):
        self.i += 1
        out = []
        while True:
            self.ws()
            if self.i >= len(self.s):
                self.err("unterminated [")
            if self.s[self.i] == "]":
                self.i += 1
                return out
            out.append(self.value(True))
            self.ws()
            if self.i < len(self.s) and self.s[self.i] == ",":
                self.i += 1
            elif self.i < len(self.s) and self.s[self.i] == "]":
                continue
            else:
                self.err("expected , or ]")

    def map(self):
        self.i += 1
        out = {}
        while True:
            self.ws()
            if self.i >= len(self.s):
                self.err("unterminated {")
            if self.s[self.i] == "}":
                self.i += 1
                return out
            if self.s[self.i] in "\"'":
                k = self.value(True)
            else:
                k = self.plain(True, key=True)
            self.ws()
            if self.i >= len(self.s) or self.s[self.i] != ":":
                self.err("expected : after key")
            self.i += 1
            out[str(k)] = self.value(True)
            self.ws()
            if self.i < len(self.s) and self.s[self.i] == ",":
                self.i += 1
            elif self.i < len(self.s) and self.s[self.i] == "}":
                continue
            else:
                self.err("expected , or }")


def scalar(v: str):
    if v in ("", "null", "~"):
        return None
    if v in ("true", "false"):
        return v == "true"
    if re.fullmatch(r"-?\d+", v):
        return int(v)
    if re.fullmatch(r"-?\d+\.\d*([eE][-+]?\d+)?|-?\d+[eE][-+]?\d+", v):
        return float(v)
    return v


def _line_value(rest: str, where: str):
    p = _Parser(rest, where)
    v = p.value(False)
    p.ws()
    if p.i < len(p.s) and not p.s[p.i:].lstrip().startswith("#"):
        p.err("unexpected trailing text")
    return v


def _strip_comment(line: str) -> str:
    """Drop a trailing `# comment` that is outside quotes."""
    q = None
    for i, c in enumerate(line):
        if q:
            if c == "\\" and q == '"':
                continue
            if c == q:
                q = None
        elif c in "\"'":
            q = c
        elif c == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i].rstrip()
    return line


def _depth(s: str) -> int:
    """Unclosed [ / { outside quotes."""
    d, q, prev = 0, None, ""
    for c in s:
        if q:
            if c == q and prev != "\\":
                q = None
        elif c in "\"'":
            q = c
        elif c in "[{":
            d += 1
        elif c in "]}":
            d -= 1
        prev = c
    return d


def loads(text: str, where: str = "<yaml>") -> dict:
    out = {}
    block_key = None          # top-level key with an empty value: indented lines below belong to it
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        n, line = i + 1, lines[i]
        i += 1
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        line = _strip_comment(line)
        while _depth(line) > 0 and i < len(lines):   # a flow collection continued on the next lines
            line += " " + _strip_comment(lines[i]).strip()
            i += 1
        if line[0] in " \t-":
            item = line.strip()
            if block_key is None:
                raise YamlError(f"{where}:{n}: indented line without a parent key")
            cur = out[block_key]
            if item.startswith("- ") or item == "-":
                if cur is None:
                    cur = out[block_key] = []
                if not isinstance(cur, list):
                    raise YamlError(f"{where}:{n}: mixed list and mapping under {block_key!r}")
                cur.append(_line_value(item[1:], f"{where}:{n}"))
                continue
            k, sep, rest = item.partition(":")
            if not sep or not k.strip() or not rest.strip():
                raise YamlError(f"{where}:{n}: only one level of block nesting is supported (write deeper values inline)")
            if cur is None:
                cur = out[block_key] = {}
            if not isinstance(cur, dict):
                raise YamlError(f"{where}:{n}: mixed list and mapping under {block_key!r}")
            cur[k.strip().strip('"\'')] = _line_value(rest, f"{where}:{n}")
            continue
        k, sep, rest = line.partition(":")
        if not sep or not k.strip():
            raise YamlError(f"{where}:{n}: expected `key: value`")
        out[k.strip()] = _line_value(rest, f"{where}:{n}")
        block_key = k.strip() if out[k.strip()] is None else None
    return out


def load(path) -> dict:
    return loads(Path(path).read_text(), str(path))


def dumps_value(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, list):
        return "[" + ", ".join(dumps_value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{_key(k)}: {dumps_value(x)}" for k, x in v.items()) + "}"
    s = str(v)
    if re.fullmatch(r"[A-Za-z_./~][A-Za-z0-9_./~@+-]*", s) and scalar(s) == s:
        return s
    return json.dumps(s, ensure_ascii=False)


def _key(k) -> str:
    k = str(k)
    return k if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", k) else json.dumps(k, ensure_ascii=False)


def dumps(d: dict) -> str:
    return "".join(f"{_key(k)}: {dumps_value(v)}\n" for k, v in d.items())
