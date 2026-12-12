"""model/examples_model.py: the reference models used by the RTL regression."""
import pytest

import examples_model as M


def test_clog2_matches_verilog():
    assert [M.clog2(n) for n in (1, 2, 3, 4, 5, 8, 9, 64, 65)] == [0, 1, 2, 2, 3, 3, 4, 6, 7]
    with pytest.raises(ValueError):
        M.clog2(0)


def test_to_signed():
    assert M.to_signed(0xFF, 8) == -1
    assert M.to_signed(0x80, 8) == -128
    assert M.to_signed(0x7F, 8) == 127
    assert M.to_signed(1, 1) == -1
    assert M.to_signed(0x1FF, 8) == -1            # upper bits are ignored


def test_mult_pipe():
    assert M.mult_pipe(3, 5, 4, 4, False) == 15
    assert M.mult_pipe(15, 15, 4, 4, False) == 225
    assert M.mult_pipe(0xF, 0xF, 4, 4, True) == 1                     # -1 * -1
    assert M.mult_pipe(0x8, 0x8, 4, 4, True) == 64                    # -8 * -8
    assert M.mult_pipe(0x8, 0x7, 4, 4, True) == (-56) & 0xFF
    assert M.mult_pipe(1, 1, 1, 1, True) == 1                         # -1 * -1 in 2 bits
    assert M.mult_pipe(1, 1, 1, 1, False) == 1
    assert M.mult_pack(0x5, 0x3, 4, 4) == 0x53
    assert M.mult_pack(0x1F, 0x3, 4, 2) == 0x3F                       # operands are masked
    assert M.mult_latency(3) == 4


def test_adder_tree():
    assert M.adder_tree([1, 2, 3], 4, False) == 6
    assert M.adder_tree([15, 15, 15, 15], 4, False) == 60             # 6-bit result
    assert M.adder_tree([0xF, 0xF, 0xF], 4, True) == (-3) & 0x3F
    assert M.adder_tree([0x8] * 5, 4, True) == (-40) & 0x7F
    assert M.adder_pack([1, 2, 3], 4) == 0x321
    assert M.adder_latency(8) == 4 and M.adder_latency(5) == 4 and M.adder_latency(2) == 2


def test_fifo():
    assert M.sync_fifo([3, 1, 2]) == [3, 1, 2]
    assert M.fifo_capacity(16) == 18
    assert M.FIFO_LATENCY == 3
