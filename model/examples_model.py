"""Bit-exact reference models for the three example designs in examples/.

Each function mirrors one RTL module and works on plain Python integers, so it
has no width limit. scripts/run_tests.py compares every simulated output word
against these functions.

    mult_pipe   product of two AW- and BW-bit operands, signed or unsigned
    adder_tree  sum of N W-bit operands, signed or unsigned
    sync_fifo   the output stream equals the input stream
"""
from __future__ import annotations


def clog2(n: int) -> int:
    """Smallest k with 2**k >= n (Verilog $clog2 for n >= 1)."""
    if n < 1:
        raise ValueError("clog2 needs n >= 1")
    return (n - 1).bit_length()


def to_signed(x: int, width: int) -> int:
    """Read the low `width` bits of x as a two's-complement number."""
    x &= (1 << width) - 1
    return x - (1 << width) if x >> (width - 1) else x


def mult_pipe(a: int, b: int, aw: int, bw: int, signed: bool) -> int:
    """m_tdata of mult_pipe for operands a (AW bits) and b (BW bits)."""
    mask = (1 << (aw + bw)) - 1
    if signed:
        return (to_signed(a, aw) * to_signed(b, bw)) & mask
    return ((a & ((1 << aw) - 1)) * (b & ((1 << bw) - 1))) & mask


def mult_pack(a: int, b: int, aw: int, bw: int) -> int:
    """s_tdata word of mult_pipe: {a, b}."""
    return ((a & ((1 << aw) - 1)) << bw) | (b & ((1 << bw) - 1))


def mult_latency(stages: int) -> int:
    """Clock edges from the input transfer to m_tvalid, with no back-pressure."""
    return stages + 1


def adder_tree(values, w: int, signed: bool) -> int:
    """m_tdata of adder_tree: the sum of len(values) W-bit operands."""
    n = len(values)
    mask = (1 << (w + clog2(n))) - 1
    if signed:
        return sum(to_signed(v, w) for v in values) & mask
    return sum(v & ((1 << w) - 1) for v in values) & mask


def adder_pack(values, w: int) -> int:
    """s_tdata word of adder_tree: operand i in bits [i*W +: W]."""
    word = 0
    for i, v in enumerate(values):
        word |= (v & ((1 << w) - 1)) << (i * w)
    return word


def adder_latency(n: int) -> int:
    """Clock edges from the input transfer to m_tvalid, with no back-pressure."""
    return clog2(n) + 1


def sync_fifo(words):
    """m_tdata sequence of sync_fifo: the input words, in order."""
    return list(words)


FIFO_LATENCY = 3          # fall-through: write, RAM read, output register


def fifo_capacity(depth: int) -> int:
    """Words the FIFO accepts with the output stalled: the RAM plus two read stages."""
    return depth + 2
