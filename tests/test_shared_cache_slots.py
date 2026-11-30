"""approx_size counts the fields of slotted objects, not just their container."""

from dataclasses import dataclass

from maplestats_mcp.shared.cache import approx_size


@dataclass(slots=True)
class _Row:
    title: str
    amount: int


@dataclass
class _Plain:
    title: str
    amount: int


class _Holder:
    __slots__ = ("rows",)

    def __init__(self, rows: list[_Row]) -> None:
        self.rows = rows


def test_slotted_rows_count_their_text():
    slotted = [_Row("x" * 1_000 + str(i), i) for i in range(500)]
    plain = [_Plain("x" * 1_000 + str(i), i) for i in range(500)]
    assert approx_size(slotted) > 500 * 1_000
    # Within a factor of two of the same data held in ordinary objects.
    assert approx_size(slotted) * 2 > approx_size(plain)


def test_a_slotted_holder_is_walked():
    holder = _Holder([_Row("y" * 2_000, 1)])
    assert approx_size(holder) > 2_000


def test_a_long_list_of_rows_is_sized_by_sampling_not_undercounted():
    rows = [_Row(f"title {i} " + "z" * 600, i) for i in range(30_000)]
    real = 30_000 * (600 + 49 + 8)  # each title string alone is about this big
    # Before sampling, the walk stopped at 50,000 objects and counted the 25,000
    # rows still on its stack as single objects: about a sixth of the real size.
    assert approx_size(rows) > real
    assert approx_size(rows) < 3 * real


def test_sampling_reads_sets_and_tuples_too():
    titles = tuple("w" * 500 + str(i) for i in range(5_000))
    assert approx_size(titles) > 5_000 * 500
    assert approx_size(set(titles)) > 5_000 * 500
