#!/usr/bin/env python3
"""Check a PPA config list against the RTL before any tool runs.

    python scripts/check_configs.py                       # ppa/files.txt, ppa/configs.txt
    python scripts/check_configs.py --files examples/sync_fifo/files.txt \\
        --configs examples/sync_fifo/configs.txt

For every line of the config list (NAME TOP CLK_NS PARAMS) it checks that

  - the line has four fields and CLK_NS is a positive number,
  - the name is unique and safe as a folder name,
  - every file of the file list exists,
  - TOP is a module defined in one of the files,
  - TOP has a port named clk (the flows create the clock on it),
  - every parameter in PARAMS is a parameter of TOP.

A typing error in a parameter name is otherwise found only after the vendor
tool has started. The check reads the Verilog text with regular expressions:
it handles module headers written in the usual ANSI or non-ANSI style, not
macros or generated code. Exits 1 if anything is wrong.

Only the standard library is used.
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
NAME_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.+-]*$")
IDENT = r"[A-Za-z_][A-Za-z0-9_$]*"


def read_list(path):
    lines = []
    for line in pathlib.Path(path).read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            lines.append(line)
    return lines


def strip_comments(text):
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    return re.sub(r"//[^\n]*", " ", text)


def modules(text):
    """{module name: {"params": set, "ports": set}} for the Verilog source text."""
    out = {}
    text = strip_comments(text)
    for m in re.finditer(rf"\bmodule\s+({IDENT})(.*?)\bendmodule\b", text, flags=re.S):
        name, rest = m.group(1), m.group(2)
        header, _, body = rest.partition(";")
        groups = paren_groups(header)
        has_param_list = header.lstrip().startswith("#")
        param_list = groups[0] if has_param_list and groups else ""
        port_list = groups[1 if has_param_list else 0] if len(groups) > has_param_list else ""

        params = set()
        # Header: #(parameter A = 1, B = 2, localparam C = 3, parameter D = 4)
        keyword = "parameter"
        for item in split_top(param_list):
            item = item.strip()
            km = re.match(r"^(parameter|localparam)\b", item)
            if km:
                keyword = km.group(1)
            pm = re.match(rf"^(?:.*?\s)?({IDENT})\s*=", item, flags=re.S)
            if pm and keyword == "parameter":
                params.add(pm.group(1))
        # Body: parameter A = 1, B = 2;
        for d in re.finditer(r"\bparameter\b([^;]*);", body):
            for item in split_top(d.group(1)):
                pm = re.match(rf"^(?:.*?\s)?({IDENT})\s*=", item.strip(), flags=re.S)
                if pm:
                    params.add(pm.group(1))

        ports = set()
        # ANSI header: the last identifier of each port declaration.
        for item in split_top(port_list):
            pm = re.search(rf"({IDENT})\s*(?:\[[^\]]*\]\s*)*$", item.strip())
            if pm:
                ports.add(pm.group(1))
        # Non-ANSI style: input/output/inout declarations in the body.
        for d in re.finditer(r"\b(?:input|output|inout)\b([^;]*);", body):
            for item in split_top(d.group(1)):
                pm = re.search(rf"({IDENT})\s*$", item.strip())
                if pm:
                    ports.add(pm.group(1))
        out[name] = {"params": params, "ports": ports}
    return out


def paren_groups(text):
    """Contents of the top-level (...) groups of a module header, in order."""
    groups, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        if ch == "(":
            if depth == 0:
                start = i + 1
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                groups.append(text[start:i])
    return groups


def split_top(text):
    """Split at commas that are not inside (), [] or {}."""
    items, depth, cur = [], 0, []
    for ch in text:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            items.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    items.append("".join(cur))
    return items


def check(root, files_txt, configs_txt):
    """List of problems found (empty when the config list is consistent)."""
    problems = []
    mods = {}
    for rel in read_list(files_txt):
        path = pathlib.Path(root) / rel
        if not path.is_file():
            problems.append(f"{files_txt}: {rel} does not exist")
            continue
        mods.update(modules(path.read_text(encoding="utf-8", errors="replace")))
    seen = set()
    entries = read_list(configs_txt)
    if not entries:
        problems.append(f"{configs_txt}: no configurations")
    for line in entries:
        parts = line.split()
        if len(parts) != 4:
            problems.append(f"{line!r}: {len(parts)} fields, expected NAME TOP CLK_NS PARAMS")
            continue
        name, top, clk, params = parts
        if not NAME_RE.match(name):
            problems.append(f"{name}: the name must be usable as a folder name")
        if name in seen:
            problems.append(f"{name}: name used twice")
        seen.add(name)
        try:
            if float(clk) <= 0:
                raise ValueError
        except ValueError:
            problems.append(f"{name}: CLK_NS {clk!r} is not a positive number")
        if top not in mods:
            problems.append(f"{name}: top module {top} is not defined in the listed files")
            continue
        if "clk" not in mods[top]["ports"]:
            problems.append(f"{name}: top module {top} has no port named clk")
        if params != "-":
            for item in params.split(","):
                if "=" not in item:
                    problems.append(f"{name}: parameter {item!r} is not NAME=VALUE")
                    continue
                key, value = item.split("=", 1)
                if key not in mods[top]["params"]:
                    problems.append(f"{name}: {top} has no parameter {key}")
                if value == "":
                    problems.append(f"{name}: parameter {key} has no value")
    return problems


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Check a PPA config list against the RTL.")
    ap.add_argument("--root", default=str(ROOT), help="repository root of the RTL paths")
    ap.add_argument("--files", help="file list (default <root>/ppa/files.txt)")
    ap.add_argument("--configs", help="config list (default <root>/ppa/configs.txt)")
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root)
    files_txt = a.files or root / "ppa" / "files.txt"
    configs_txt = a.configs or root / "ppa" / "configs.txt"
    try:
        problems = check(root, files_txt, configs_txt)
    except OSError as e:
        print(f"check_configs: {e}", file=sys.stderr)
        return 2
    for p in problems:
        print(f"check_configs: {p}", file=sys.stderr)
    if not problems:
        print(f"check_configs: {configs_txt} is consistent with {files_txt}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
