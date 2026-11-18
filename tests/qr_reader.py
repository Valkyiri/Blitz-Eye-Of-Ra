"""A small QR code reader for the T6 tests, written apart from the encoder (``segno``), so that a guide's QR
code is checked by a second implementation of ISO/IEC 18004 and not by the library that made it.

It reads a module matrix as the API returns it (rows of ``0`` and ``1``, no quiet zone), versions 1 to 10,
any error correction level, byte mode only: the format information (with its BCH check), the mask, the data
and error correction codewords in their zigzag order, the de-interleaving of the blocks, a Reed-Solomon check
of every block (all syndromes zero: no error correction is attempted, a clean code needs none), and the
byte-mode segment with its terminator and padding. Anything else raises ``ValueError``.
"""

from __future__ import annotations

from typing import Final

# (error correction codewords per block, [(blocks, data codewords per block), ...]) per version and level
_BLOCKS: Final[dict[tuple[int, str], tuple[int, list[tuple[int, int]]]]] = {
    (1, "L"): (7, [(1, 19)]),
    (1, "M"): (10, [(1, 16)]),
    (1, "Q"): (13, [(1, 13)]),
    (1, "H"): (17, [(1, 9)]),
    (2, "L"): (10, [(1, 34)]),
    (2, "M"): (16, [(1, 28)]),
    (2, "Q"): (22, [(1, 22)]),
    (2, "H"): (28, [(1, 16)]),
    (3, "L"): (15, [(1, 55)]),
    (3, "M"): (26, [(1, 44)]),
    (3, "Q"): (18, [(2, 17)]),
    (3, "H"): (22, [(2, 13)]),
    (4, "L"): (20, [(1, 80)]),
    (4, "M"): (18, [(2, 32)]),
    (4, "Q"): (26, [(2, 24)]),
    (4, "H"): (16, [(4, 9)]),
    (5, "L"): (26, [(1, 108)]),
    (5, "M"): (24, [(2, 43)]),
    (5, "Q"): (18, [(2, 15), (2, 16)]),
    (5, "H"): (22, [(2, 11), (2, 12)]),
    (6, "L"): (18, [(2, 68)]),
    (6, "M"): (16, [(4, 27)]),
    (6, "Q"): (24, [(4, 19)]),
    (6, "H"): (28, [(4, 15)]),
    (7, "L"): (20, [(2, 78)]),
    (7, "M"): (18, [(4, 31)]),
    (7, "Q"): (18, [(2, 14), (4, 15)]),
    (7, "H"): (26, [(4, 13), (1, 14)]),
    (8, "L"): (24, [(2, 97)]),
    (8, "M"): (22, [(2, 38), (2, 39)]),
    (8, "Q"): (22, [(4, 18), (2, 19)]),
    (8, "H"): (26, [(4, 14), (2, 15)]),
    (9, "L"): (30, [(2, 116)]),
    (9, "M"): (22, [(3, 36), (2, 37)]),
    (9, "Q"): (20, [(4, 16), (4, 17)]),
    (9, "H"): (24, [(4, 12), (4, 13)]),
    (10, "L"): (18, [(2, 68), (2, 69)]),
    (10, "M"): (26, [(4, 43), (1, 44)]),
    (10, "Q"): (24, [(6, 19), (2, 20)]),
    (10, "H"): (28, [(6, 15), (2, 16)]),
}
_ALIGNMENT: Final = {
    1: [],
    2: [6, 18],
    3: [6, 22],
    4: [6, 26],
    5: [6, 30],
    6: [6, 34],
    7: [6, 22, 38],
    8: [6, 24, 42],
    9: [6, 26, 46],
    10: [6, 28, 50],
}
_LEVEL_BITS: Final = {"L": 1, "M": 0, "Q": 3, "H": 2}
_FORMAT_MASK: Final = 0x5412


def _format_word(level: str, mask: int) -> int:
    data = (_LEVEL_BITS[level] << 3) | mask
    remainder = data
    for _ in range(10):
        remainder = (remainder << 1) ^ ((remainder >> 9) * 0x537)
    return ((data << 10) | remainder) ^ _FORMAT_MASK


def _masked(mask: int, x: int, y: int) -> bool:
    return [
        (x + y) % 2 == 0,
        y % 2 == 0,
        x % 3 == 0,
        (x + y) % 3 == 0,
        (x // 3 + y // 2) % 2 == 0,
        x * y % 2 + x * y % 3 == 0,
        (x * y % 2 + x * y % 3) % 2 == 0,
        ((x + y) % 2 + x * y % 3) % 2 == 0,
    ][mask]


def _function_modules(version: int) -> set[tuple[int, int]]:
    """(x, y) of every module that is not data: finders with their separators and the format areas, timing
    patterns, alignment patterns, version information."""
    size = 17 + 4 * version
    taken: set[tuple[int, int]] = set()
    for y in range(9):
        for x in range(9):
            taken.add((x, y))
        for x in range(size - 8, size):
            taken.add((x, y))
    for y in range(size - 8, size):
        for x in range(9):
            taken.add((x, y))
    for i in range(size):
        taken.add((6, i))
        taken.add((i, 6))
    centres = _ALIGNMENT[version]
    last = len(centres) - 1
    for i, cy in enumerate(centres):
        for j, cx in enumerate(centres):
            if (i, j) in {(0, 0), (0, last), (last, 0)}:
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    taken.add((cx + dx, cy + dy))
    if version >= 7:
        for i in range(6):
            for j in range(3):
                taken.add((size - 11 + j, i))
                taken.add((i, size - 11 + j))
    return taken


def _gf_tables() -> tuple[list[int], list[int]]:
    exp = [0] * 512
    log = [0] * 256
    value = 1
    for power in range(255):
        exp[power] = value
        log[value] = power
        value <<= 1
        if value & 0x100:
            value ^= 0x11D
    for power in range(255, 512):
        exp[power] = exp[power - 255]
    return exp, log


_EXP, _LOG = _gf_tables()


def _syndromes_zero(codewords: list[int], ec: int) -> bool:
    for root in range(ec):
        value = 0
        for word in codewords:
            value = (_EXP[_LOG[value] + root] if value else 0) ^ word
        if value:
            return False
    return True


def read(modules: list[str]) -> str:
    """The text a QR code holds. Raises ``ValueError`` for anything this reader does not accept."""
    size = len(modules)
    version = (size - 17) // 4
    if size < 21 or (size - 17) % 4 or version > 10 or any(len(row) != size for row in modules):
        raise ValueError("not a QR matrix of version 1 to 10")
    if any(set(row) - {"0", "1"} for row in modules):
        raise ValueError("modules are 0 or 1")

    def dark(x: int, y: int) -> int:
        return 1 if modules[y][x] == "1" else 0

    # the first copy of the format information, around the top-left finder
    positions = [(8, i) for i in range(6)] + [(8, 7), (8, 8), (7, 8)] + [(14 - i, 8) for i in range(9, 15)]
    word = sum(dark(x, y) << i for i, (x, y) in enumerate(positions))
    second = [(size - 1 - i, 8) for i in range(8)] + [(8, size - 15 + i) for i in range(8, 15)]
    word_two = sum(dark(x, y) << i for i, (x, y) in enumerate(second))
    found = [(lvl, m) for lvl in _LEVEL_BITS for m in range(8) if _format_word(lvl, m) == word]
    if len(found) != 1 or word_two != word or dark(8, size - 8) != 1:
        raise ValueError("the format information is not valid")
    level, mask = found[0]
    # timing patterns alternate, starting dark
    if any(dark(i, 6) != (i + 1) % 2 or dark(6, i) != (i + 1) % 2 for i in range(8, size - 8)):
        raise ValueError("the timing patterns are not valid")
    # finder patterns (dark rings at distance 0, 1 and 3 from the centre) and their light separators
    for left, top in ((0, 0), (size - 7, 0), (0, size - 7)):
        for y in range(-1, 8):
            for x in range(-1, 8):
                if not (0 <= left + x < size and 0 <= top + y < size):
                    continue
                ring = max(abs(x - 3), abs(y - 3))
                if dark(left + x, top + y) != (1 if ring in {0, 1, 3} else 0):
                    raise ValueError("a finder pattern or its separator is not valid")
    # alignment patterns (dark centre and outer ring)
    centres = _ALIGNMENT[version]
    last = len(centres) - 1
    for i, cy in enumerate(centres):
        for j, cx in enumerate(centres):
            if (i, j) in {(0, 0), (0, last), (last, 0)}:
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    if dark(cx + dx, cy + dy) != (0 if max(abs(dx), abs(dy)) == 1 else 1):
                        raise ValueError("an alignment pattern is not valid")

    function = _function_modules(version)
    bits: list[int] = []
    right = size - 1
    while right >= 1:
        if right == 6:
            right = 5
        for vert in range(size):
            for j in range(2):
                x = right - j
                upward = ((right + 1) & 2) == 0
                y = size - 1 - vert if upward else vert
                if (x, y) not in function:
                    bits.append(dark(x, y) ^ int(_masked(mask, x, y)))
        right -= 2
    ec, groups = _BLOCKS[(version, level)]
    sizes = [data for count, data in groups for _ in range(count)]
    total = sum(sizes) + ec * len(sizes)
    if len(bits) < total * 8:
        raise ValueError("too few modules for the codewords")
    words = [int("".join(map(str, bits[i * 8 : i * 8 + 8])), 2) for i in range(total)]
    blocks: list[list[int]] = [[] for _ in sizes]
    index = 0
    for i in range(max(sizes)):
        for b, data_size in enumerate(sizes):
            if i < data_size:
                blocks[b].append(words[index])
                index += 1
    for _ in range(ec):
        for block in blocks:
            block.append(words[index])
            index += 1
    data: list[int] = []
    for block, data_size in zip(blocks, sizes, strict=True):
        if not _syndromes_zero(block, ec):
            raise ValueError("a block fails its Reed-Solomon check")
        data.extend(block[:data_size])

    stream = "".join(f"{word:08b}" for word in data)
    if stream[:4] != "0100":
        raise ValueError("only byte mode is read")
    count_bits = 8 if version <= 9 else 16
    length = int(stream[4 : 4 + count_bits], 2)
    start = 4 + count_bits
    payload = bytes(int(stream[start + 8 * i : start + 8 * i + 8], 2) for i in range(length))
    rest = stream[start + 8 * length :]
    zeros = 4 + (-(start + 8 * length + 4)) % 8
    if rest[:zeros].strip("0"):
        raise ValueError("the data does not end with a terminator and zero bits")
    padded = rest[zeros:]
    # segno 1.6.6 pads with 8 - (length % 8) zero bits, so a terminator that already ends on a codeword
    # boundary is followed by one whole zero codeword; a reader ignores what follows the terminator, and this
    # one accepts that codeword and nothing else
    if zeros == 4 and padded.startswith("00000000"):
        padded = padded[8:]
    pads = [int(padded[i : i + 8], 2) for i in range(0, len(padded), 8)]
    if any(pad != (0xEC, 0x11)[i % 2] for i, pad in enumerate(pads)):
        raise ValueError("the padding is not valid")
    return payload.decode("utf-8")
