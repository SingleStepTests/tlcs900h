#!/usr/bin/env python3

import argparse
import json
from pathlib import Path


STATE_ARRAYS = ("xwa", "xbc", "xde", "xhl", "dmas", "dmad", "dmam")
MAGIC = b"T9SSTB1\0"


class Reader:
    def __init__(self, data):
        self.data = data
        self.offset = 0

    def take(self, size):
        if self.offset + size > len(self.data):
            raise EOFError("unexpected end of file")
        out = self.data[self.offset:self.offset + size]
        self.offset += size
        return out

    def u32(self):
        return int.from_bytes(self.take(4), "little")

    def u64(self):
        return int.from_bytes(self.take(8), "little")

    def string(self):
        size = self.u32()
        return self.take(size).decode("utf-8")

    def bytes(self):
        size = self.u32()
        return list(self.take(size))


def flag_byte(state, suffix=""):
    return (
        state[f"c{suffix}"]
        | (state[f"n{suffix}"] << 1)
        | (state[f"v{suffix}"] << 2)
        | (state[f"h{suffix}"] << 4)
        | (state[f"z{suffix}"] << 6)
        | (state[f"s{suffix}"] << 7)
    )


def status_word(state):
    return state["f"] | (state["rfp"] << 8) | (1 << 11) | (state["iff"] << 12) | (1 << 15)


def read_state(reader):
    state = {}
    for name in ("xwa", "xbc", "xde", "xhl"):
        state[name] = [reader.u32() for _ in range(4)]

    for name in ("xix", "xiy", "xiz", "xsp", "pc"):
        state[name] = reader.u32()

    for name in ("dmas", "dmad", "dmam"):
        state[name] = [reader.u32() for _ in range(4)]

    state["intnest"] = reader.u32()

    for name in ("cf", "nf", "vf", "hf", "zf", "sf", "ca", "na", "va", "ha", "za", "sa"):
        state[name] = reader.u32()

    for name in ("rfp", "iff", "halt", "op", "pic"):
        state[name] = reader.u32()

    piq_size = reader.u32()
    piq = [reader.u32() for _ in range(4)]
    state["piq"] = piq[:piq_size]

    state["mar"] = reader.u32()
    state["mdr"] = reader.u32()

    state["f"] = flag_byte(state, "f")
    state["fp"] = flag_byte(state, "a")
    state["sr"] = status_word(state)
    return state


def read_ram(reader):
    return [[reader.u32(), reader.u32()] for _ in range(reader.u32())]


def cycle_flags(action):
    if action == 1:
        return "r-m-"
    if action == 2:
        return "-wm-"
    return "----"


def read_cycles(reader):
    cycles = []
    for _ in range(reader.u32()):
        clock = reader.u64()
        action = reader.u32()
        size = reader.u32()
        address = reader.u32()
        data = reader.u32()
        opcode = reader.u32()
        source = "opcode" if opcode else "memory"
        cycles.append([clock, address, data, cycle_flags(action), size, source])
    return cycles


def read_tests(path):
    reader = Reader(path.read_bytes())
    magic = reader.take(8)
    if magic != MAGIC:
        raise ValueError(f"{path}: bad magic {magic!r}")

    version = reader.u32()
    if version != 1:
        raise ValueError(f"{path}: unsupported version {version}")

    count = reader.u32()
    family = reader.string()
    tests = []

    for _ in range(count):
        name = reader.string()
        opcode = reader.bytes()
        initial = read_state(reader)
        final = read_state(reader)
        initial["ram"] = read_ram(reader)
        final["ram"] = read_ram(reader)
        cycles = read_cycles(reader)
        tests.append({
            "name": name,
            "family": family,
            "opcode": opcode,
            "initial": initial,
            "final": final,
            "cycles": cycles,
        })

    if reader.offset != len(reader.data):
        raise ValueError(f"{path}: trailing {len(reader.data) - reader.offset} bytes")
    return tests


def convert(path, output=None):
    tests = read_tests(path)
    output = output or path.with_suffix(".json")
    output.write_text(json.dumps(tests, indent=2) + "\n")
    return output


def iter_inputs(paths):
    for path in paths:
        path = Path(path)
        if path.is_dir():
            yield from sorted(path.glob("*.bin"))
        else:
            yield path


def main():
    parser = argparse.ArgumentParser(description="Convert TLCS900H SST .bin files to JSON.")
    parser.add_argument("inputs", nargs="+", help=".bin files or directories containing .bin files")
    parser.add_argument("-o", "--output", help="output JSON path; only valid with one input file")
    args = parser.parse_args()

    inputs = list(iter_inputs(args.inputs))
    if args.output and len(inputs) != 1:
        parser.error("--output can only be used with one input file")

    for path in inputs:
        output = Path(args.output) if args.output else None
        written = convert(path, output)
        print(f"wrote {written}")


if __name__ == "__main__":
    main()
