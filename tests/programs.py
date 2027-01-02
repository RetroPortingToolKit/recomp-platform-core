"""Small made-up PE and ELF files, with only what a loader reads."""
import struct


def pe(*needed, dll=False, machine=0x8664, subsystem=3):
    names, rows = b"", b""
    base, at = 0x1000, 20 * (len(needed) + 1)
    for name in needed:
        rows += struct.pack("<5I", 0, 0, 0, base + at + len(names), base)
        names += name.encode() + b"\0"
    section = rows + bytes(20) + names
    wide = machine != 0x14C
    optional = bytearray(240 if wide else 224)
    struct.pack_into("<H", optional, 0, 0x20B if wide else 0x10B)
    struct.pack_into("<H", optional, 68, subsystem)
    directory = 112 if wide else 96
    struct.pack_into("<I", optional, directory - 4, 16)
    struct.pack_into("<II", optional, directory + 8, base if needed else 0, len(section))
    coff = b"PE\0\0" + struct.pack("<HHIIIHH", machine, 1, 0, 0, 0, len(optional), 0x2022 if dll else 0x22)
    row = b".rdata\0\0" + struct.pack("<IIII", len(section), base, len(section), 0x400) + bytes(16)
    head = b"MZ" + bytes(58) + struct.pack("<I", 64) + coff + bytes(optional) + row
    return head.ljust(0x400, b"\0") + section


def elf(*needed, soname=None, runpath=None, rpath=None, versions=None, main=False, machine=62, system=0):
    strings = bytearray(b"\0")

    def text(value):
        strings.extend(value.encode() + b"\0")
        return len(strings) - len(value.encode()) - 1
    tags = [(1, text(name)) for name in needed]
    tags += [(tag, text(value)) for tag, value in ((14, soname), (29, runpath), (15, rpath)) if value]
    table = b""
    for index, (library, names) in enumerate((versions or {}).items()):
        last = index == len(versions) - 1
        table += struct.pack("<HHIII", 1, len(names), text(library), 16, 0 if last else 16 + 16 * len(names))
        for i, name in enumerate(names):
            table += struct.pack("<IHHII", 0, 0, 2, text(name), 0 if i == len(names) - 1 else 16)
    interpreter = text("/lib64/ld-linux-x86-64.so.2")
    headers = 4 if main else 3
    start = 64 + 56 * headers
    dynamic = start + len(strings) + len(table)
    tags += [(5, start)] + ([(0x6FFFFFFE, start + len(strings))] if table else []) + [(0, 0)]
    data = b"".join(struct.pack("<qQ", *tag) for tag in tags)
    size = dynamic + len(data)
    rows = [(1, 5, 0, 0, 0, size, size, 4096), (2, 6, dynamic, dynamic, dynamic, len(data), len(data), 8),
            (4, 4, 0, 0, 0, 0, 0, 4)]
    if main:
        rows.append((3, 4, start + interpreter, start + interpreter, 0, 28, 28, 1))
    ident = b"\x7fELF\x02\x01\x01" + bytes([system]) + bytes(8)
    head = ident + struct.pack("<HHIQQQIHHHHHH", 3, machine, 1, 0, 64, 0, 0, 64, 56, headers, 0, 0, 0)
    return head + b"".join(struct.pack("<IIQQQQQQ", *row) for row in rows) + bytes(strings) + table + data
