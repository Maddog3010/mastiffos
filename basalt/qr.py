"""QR-Code-Erzeuger (Byte-Modus, Fehlerkorrektur M, Version 1 bis 40). Nur Standardbibliothek.

Gibt eine Matrix aus Wahrheitswerten zurück. Gezeichnet wird in der Oberfläche; so braucht es
weder Bilddateien noch Fremdpakete. Der Aufbau folgt ISO/IEC 18004.
"""
ECC_PER_BLOCK = [-1, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26, 26, 28, 28, 28, 28,
                 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28]
NUM_BLOCKS = [-1, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16, 17, 17, 18, 20, 21, 23, 25, 26, 28,
              29, 31, 33, 35, 37, 38, 40, 43, 45, 47, 49]
MASKS = (lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0, lambda x, y: (x + y) % 3 == 0,
         lambda x, y: (x // 3 + y // 2) % 2 == 0, lambda x, y: x * y % 2 + x * y % 3 == 0,
         lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0, lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0)
FORMAT_M = 0                       # Kennung der Fehlerkorrektur M in den Formatbits


def _raw_modules(version):
    result = (16 * version + 128) * version + 64
    if version >= 2:
        count = version // 7 + 2
        result -= (25 * count - 10) * count - 55
        if version >= 7:
            result -= 36
    return result


def _data_capacity(version):
    return _raw_modules(version) // 8 - ECC_PER_BLOCK[version] * NUM_BLOCKS[version]


def _gf_multiply(x, y):
    z = 0
    for i in range(7, -1, -1):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def _generator(degree):
    result = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(degree):
            result[j] = _gf_multiply(result[j], root)
            if j + 1 < degree:
                result[j] ^= result[j + 1]
        root = _gf_multiply(root, 2)
    return result


def _remainder(data, generator):
    result = [0] * len(generator)
    for byte in data:
        factor = byte ^ result.pop(0)
        result.append(0)
        for i, coefficient in enumerate(generator):
            result[i] ^= _gf_multiply(coefficient, factor)
    return result


def _alignment(version):
    if version == 1:
        return []
    count = version // 7 + 2
    step = 26 if version == 32 else (version * 4 + count * 2 + 1) // (count * 2 - 2) * 2
    size = version * 4 + 17
    return list(reversed([size - 7 - i * step for i in range(count - 1)] + [6]))


class _Grid:
    def __init__(self, version):
        self.version = version
        self.size = version * 4 + 17
        self.cells = [[False] * self.size for _ in range(self.size)]
        self.function = [[False] * self.size for _ in range(self.size)]
        self._patterns()

    def set(self, x, y, dark, function=True):
        self.cells[y][x] = dark
        if function:
            self.function[y][x] = True

    def _patterns(self):
        for i in range(self.size):
            self.set(6, i, i % 2 == 0)
            self.set(i, 6, i % 2 == 0)
        for cx, cy in ((3, 3), (self.size - 4, 3), (3, self.size - 4)):
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    x, y = cx + dx, cy + dy
                    if 0 <= x < self.size and 0 <= y < self.size:
                        self.set(x, y, max(abs(dx), abs(dy)) not in (2, 4))
        positions = _alignment(self.version)
        for i, cx in enumerate(positions):
            for j, cy in enumerate(positions):
                if (i == 0 and j == 0) or (i == 0 and j == len(positions) - 1) or (i == len(positions) - 1 and j == 0):
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        self.set(cx + dx, cy + dy, max(abs(dx), abs(dy)) != 1)
        self.format(0)
        if self.version >= 7:
            remainder = self.version
            for _ in range(12):
                remainder = (remainder << 1) ^ ((remainder >> 11) * 0x1F25)
            bits = self.version << 12 | remainder
            for i in range(18):
                dark = (bits >> i) & 1 == 1
                a, b = self.size - 11 + i % 3, i // 3
                self.set(a, b, dark)
                self.set(b, a, dark)

    def format(self, mask):
        data = FORMAT_M << 3 | mask
        remainder = data
        for _ in range(10):
            remainder = (remainder << 1) ^ ((remainder >> 9) * 0x537)
        bits = (data << 10 | remainder) ^ 0x5412
        bit = lambda i: (bits >> i) & 1 == 1
        for i in range(0, 6):
            self.set(8, i, bit(i))
        self.set(8, 7, bit(6))
        self.set(8, 8, bit(7))
        self.set(7, 8, bit(8))
        for i in range(9, 15):
            self.set(14 - i, 8, bit(i))
        for i in range(0, 8):
            self.set(self.size - 1 - i, 8, bit(i))
        for i in range(8, 15):
            self.set(8, self.size - 15 + i, bit(i))
        self.set(8, self.size - 8, True)

    def place(self, codewords):
        bits = [(byte >> (7 - i)) & 1 for byte in codewords for i in range(8)]
        index = 0
        for right in range(self.size - 1, 0, -2):
            if right <= 6:
                right -= 1
            for vertical in range(self.size):
                for j in range(2):
                    x = right - j
                    upward = (right + 1) & 2 == 0
                    y = self.size - 1 - vertical if upward else vertical
                    if not self.function[y][x] and index < len(bits):
                        self.cells[y][x] = bits[index] == 1
                        index += 1

    def apply(self, mask):
        rule = MASKS[mask]
        for y in range(self.size):
            for x in range(self.size):
                if not self.function[y][x] and rule(x, y):
                    self.cells[y][x] = not self.cells[y][x]

    def penalty(self):
        size, cells, total = self.size, self.cells, 0
        for lines in (cells, [list(col) for col in zip(*cells)]):
            for row in lines:
                run, color = 1, row[0]
                for value in row[1:]:
                    if value == color:
                        run += 1
                        continue
                    total += run - 2 if run >= 5 else 0
                    run, color = 1, value
                total += run - 2 if run >= 5 else 0
        for y in range(size - 1):
            for x in range(size - 1):
                if cells[y][x] == cells[y][x + 1] == cells[y + 1][x] == cells[y + 1][x + 1]:
                    total += 3
        pattern = [True, False, True, True, True, False, True, False, False, False, False]
        for lines in (cells, [list(col) for col in zip(*cells)]):
            for row in lines:
                for i in range(size - 10):
                    window = row[i:i + 11]
                    if window == pattern or window == pattern[::-1]:
                        total += 40
        area = size * size
        dark = sum(sum(row) for row in cells)
        total += ((abs(dark * 20 - area * 10) + area - 1) // area - 1) * 10
        return total


def encode(text):
    """Text -> Matrix (Liste von Zeilen aus True/False), ohne weißen Rand."""
    data = text.encode("utf-8")
    version = next((v for v in range(1, 41) if _data_capacity(v) * 8 >= 4 + (8 if v < 10 else 16) + len(data) * 8), None)
    if version is None:
        raise ValueError("Der Text ist für einen QR-Code zu lang.")
    bits = [0, 1, 0, 0]
    count_bits = 8 if version < 10 else 16
    bits += [(len(data) >> i) & 1 for i in range(count_bits - 1, -1, -1)]
    for byte in data:
        bits += [(byte >> i) & 1 for i in range(7, -1, -1)]
    capacity = _data_capacity(version) * 8
    bits += [0] * min(4, capacity - len(bits))
    bits += [0] * (-len(bits) % 8)
    pad = 0xEC
    while len(bits) < capacity:
        bits += [(pad >> i) & 1 for i in range(7, -1, -1)]
        pad ^= 0xEC ^ 0x11
    words = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    blocks, ecc_length = NUM_BLOCKS[version], ECC_PER_BLOCK[version]
    raw_words = _raw_modules(version) // 8
    short_blocks = blocks - raw_words % blocks
    short_length = raw_words // blocks
    generator = _generator(ecc_length)
    pieces, start = [], 0
    for i in range(blocks):
        length = short_length - ecc_length + (0 if i < short_blocks else 1)
        chunk = words[start:start + length]
        start += length
        pieces.append((chunk, _remainder(chunk, generator)))
    final = []
    for i in range(len(pieces[-1][0])):
        for chunk, _ in pieces:
            if i < len(chunk):
                final.append(chunk[i])
    for i in range(ecc_length):
        for _, ecc in pieces:
            final.append(ecc[i])
    best = None
    for mask in range(8):
        grid = _Grid(version)
        grid.place(final)
        grid.apply(mask)
        grid.format(mask)
        score = grid.penalty()
        if best is None or score < best[0]:
            best = (score, grid)
    return best[1].cells
