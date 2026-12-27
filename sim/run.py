"""One command for every test in the project.

    python run.py alu          run one test
    python run.py list         show every test
    python run.py first --wave save the signals so GTKWave can show them
"""

import argparse
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path

from model import Model, immediate

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
BUILD = HERE / "build"
PROGRAMS = HERE / "programs"
GCC = "riscv64-unknown-elf-"
SPIKE_BASE = 0x80000000
OPTIONS = argparse.Namespace(wave=False)


class TestFailed(Exception):
    pass


# ---------- building programs and hardware ----------

def shell(cmd, what):
    result = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if result.returncode:
        # Icarus prints these about always_comb even when nothing is wrong.
        errors = "".join(line for line in result.stderr.splitlines(True)
                         if "sorry: constant selects" not in line)
        raise TestFailed(f"{what} failed:\n{result.stdout}{errors}")
    return result.stdout


def assemble(name, text=None, base=0, defines=()):
    """Turn assembly into bytes. Returns (bytes, {address: instruction text})."""
    BUILD.mkdir(exist_ok=True)
    source = PROGRAMS / f"{name}.S"
    if text is not None:
        source = BUILD / f"{name}.S"
        macros = "gpu.inc" if (PROGRAMS / "gpu.inc").exists() else None
        head = f'#include "{macros}"\n' if macros else ""
        source.write_text(head + text + "\n")
    if not source.exists():
        raise TestFailed(f"sim/programs/{name}.S does not exist yet")
    elf, binary = BUILD / f"{name}.elf", BUILD / f"{name}.bin"
    shell([GCC + "gcc", "-march=rv32i", "-mabi=ilp32", "-nostdlib", "-static",
           "-Wl,--no-relax", "-Wl,-N", f"-Wl,-Ttext={base:#x}",
           f"-Wl,--entry={base:#x}",
           f"-I{PROGRAMS}", *[f"-D{d}" for d in defines], source, "-o", elf],
          f"assembling {name}")
    shell([GCC + "objcopy", "-O", "binary", elf, binary], "objcopy")
    listing = shell([GCC + "objdump", "-d", "-M", "no-aliases,numeric", elf],
                    "objdump")
    names = {}
    for line in listing.splitlines():
        found = re.match(r"\s*([0-9a-f]+):\t([0-9a-f]+)\s+(.*)", line)
        if found:
            names[int(found[1], 16)] = found[3].split("#")[0].strip().replace("\t", " ")
    return binary.read_bytes(), names


def write_words(path, data):
    data = data + bytes(-len(data) % 4)
    words = [data[i:i + 4][::-1].hex() for i in range(0, len(data), 4)]
    path.write_text("\n".join(words) + "\n")


def compile_verilog(top, defines):
    BUILD.mkdir(exist_ok=True)
    sources = sorted(p for p in SRC.glob("*.sv") if p.name != "project.sv")
    out = BUILD / (top + "".join(f"_{k}{v}" for k, v in defines.items()))
    shell(["iverilog", "-g2012", "-o", out, "-s", top, f"-I{SRC}",
           *[f"-D{k}={v}" for k, v in defines.items()],
           HERE / f"{top}.sv", *sources], "compiling your SystemVerilog")
    return out


def simulate(binary, *plusargs):
    extra = []
    if OPTIONS.wave:
        extra = [f"+vcd={BUILD / 'wave.vcd'}"]
    return shell(["vvp", "-n", binary, *plusargs, *extra], "simulation")


# ---------- comparing the core with the model ----------

def run_core(data, count, lanes=1, gpu=False, nregs=32, base=0, slow=0, seed=1):
    defines = {"NREGS": nregs, "RESET_PC": f"32'h{base:x}"}
    if gpu:
        defines.update(GPU=1, LANES=lanes)
    write_words(BUILD / "program.hex", data)
    text = simulate(compile_verilog("tb_core", defines),
                    f"+hex={BUILD / 'program.hex'}", f"+want={count}",
                    f"+slow={slow}", f"+seed={seed}")
    events, cycles = [], None
    for line in text.splitlines():
        part = line.split()
        if not part:
            continue
        if part[0] == "I":
            mask = part[2][::-1]
            words = [part[4][i:i + 8] for i in range(0, len(part[4]), 8)][::-1]
            events.append(("instr", part[1], mask, part[3], words))
        elif part[0] == "S":
            events.append(("store", part[1], part[2], part[3]))
        elif part[0] in "ET":
            events.append((part[0],))
        elif part[0] == "C":
            cycles = int(part[1])
    return events, cycles


def number(text):
    try:
        return int(text, 16)
    except ValueError:
        return None  # the signal has x or z in it


def describe(value):
    return "x (never set)" if value is None else f"0x{value:08x}"


def compare(model, events, names, base=0):
    """Walk through both lists and stop at the first difference."""
    def where(pc):
        return f"at pc 0x{pc:x}, `{names.get(pc, '?')}`"

    position = 0
    done = 0
    for want in model.events:
        got = events[position] if position < len(events) else ("T",)
        position += 1
        pc = want[1]
        head = f"instruction {done + 1} {where(pc)}"
        if got[0] == "T":
            raise TestFailed(f"{head}: your core stopped responding here")
        if got[0] == "E":
            raise TestFailed(f"{head}: your core raised error, but this is allowed")
        if want[0] == "store":
            _, _, addr, size, data = want
            if got[0] != "store":
                raise TestFailed(f"{head}: expected a store to 0x{addr:x}, saw none")
            be = ((1 << size) - 1) << (addr & 3)
            data <<= 8 * (addr & 3)
            keep = sum(0xFF << (8 * b) for b in range(4) if be >> b & 1)
            got_addr, got_be = number(got[1]), got[2]
            got_data = number(got[3])
            if got_addr is None or got_addr & ~3 != addr & ~3:
                raise TestFailed(f"{head}: store went to {describe(got_addr)}, "
                                 f"expected 0x{addr & ~3:08x}")
            if got_be != f"{be:04b}":
                raise TestFailed(f"{head}: mem_be was {got_be}, expected {be:04b}")
            if got_data is None or got_data & keep != data:
                raise TestFailed(f"{head}: stored {describe(got_data)}, expected "
                                 f"0x{data:08x} in the bytes marked {be:04b}")
            continue
        _, _, mask, rd, changes = want
        if got[0] == "store":
            raise TestFailed(f"{head}: did a store to 0x{got[1]}, which is wrong")
        got_pc = number(got[1])
        if got_pc != pc:
            raise TestFailed(f"instruction {done + 1}: your core ran pc "
                             f"{describe(got_pc)}, expected {where(pc)[3:]}")
        want_mask = "".join(str(int(m)) for m in mask)
        if got[2] != want_mask:
            raise TestFailed(f"{head}: lanes on were {got[2]}, expected {want_mask} "
                             "(lane 0 is on the left)")
        if any(mask):
            if not got[3].isdigit() or int(got[3]) != rd:
                raise TestFailed(f"{head}: ret_rd was {got[3]}, expected {rd}")
        for lane, value in changes.items():
            if rd and number(got[4][lane]) != value:
                extra = f" in lane {lane}" if len(mask) > 1 else ""
                raise TestFailed(f"{head}: x{rd}{extra} got "
                                 f"{describe(number(got[4][lane]))}, "
                                 f"expected 0x{value:08x}")
        done += 1
    if model.error:
        got = events[position] if position < len(events) else ("T",)
        if got[0] != "E":
            raise TestFailed(f"after {done} instructions, at pc 0x{model.pc:x} "
                             f"`{names.get(model.pc, '?')}`: expected `error` to "
                             "go high, but it did not")
    return done


def check_program(name, text=None, lanes=1, gpu=False, slow=0, seed=1,
                  nregs=32, defines=()):
    data, names = assemble(name, text, defines=defines)
    memory = bytearray(65536)
    memory[:len(data)] = data
    model = Model(memory, lanes=lanes, gpu=gpu)
    model.run(end=len(data))
    count = sum(e[0] == "instr" for e in model.events) + model.error
    events, cycles = run_core(data, count, lanes, gpu, nregs, slow=slow, seed=seed)
    return compare(model, events, names), cycles


# ---------- test programs, one group per part ----------

EDGE_VALUES = [0, 1, 2, 31, 32, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0x12345678]
REG_OPS = "add sub sll slt sltu xor srl sra or and".split()
IMM_OPS = "addi slti sltiu xori ori andi".split()
SHIFT_OPS = "slli srli srai".split()


def arithmetic_text():
    lines = ["lui x5, 0xfffff", "lui x6, 1", "auipc x7, 0", "auipc x8, 0x12345",
             "addi x0, x0, 5", "add x9, x0, x0"]
    for a in EDGE_VALUES:
        for b in (1, 33, 0x80000000, 0xFFFFFFFF, 0x0F0F1234):
            lines += [f"li x5, {a}", f"li x6, {b}"]
            lines += [f"{op} x7, x5, x6" for op in REG_OPS]
        for imm in (0, 1, -1, 2047, -2048):
            lines += [f"{op} x7, x5, {imm}" for op in IMM_OPS]
        for amount in (0, 1, 31):
            lines += [f"{op} x7, x5, {amount}" for op in SHIFT_OPS]
    return "\n".join(lines)


def memory_text():
    lines = ["la x5, data", "li x6, 0x81a2c3f4", "li x7, 0x7e6d5c4b"]
    for reg in ("x6", "x7"):
        lines += [f"sw {reg}, 0(x5)", "lw x8, 0(x5)"]
        for offset in range(4):
            lines += [f"lb x8, {offset}(x5)", f"lbu x9, {offset}(x5)"]
        for offset in (0, 2):
            lines += [f"lh x8, {offset}(x5)", f"lhu x9, {offset}(x5)"]
    for offset in range(4):
        lines += [f"sb x6, {offset}(x5)", "lw x8, 0(x5)"]
    for offset in (0, 2):
        lines += [f"sh x7, {offset}(x5)", "lw x8, 0(x5)"]
    lines += ["addi x5, x5, 8", "sw x6, -4(x5)", "lw x8, -4(x5)"]
    return "\n".join(lines + ["stop: j stop", ".balign 4", "data: .space 64"])


def branch_text():
    lines, label = ["li x7, 0"], 0
    pairs = [(0, 0), (1, 2), (2, 1), (0xFFFFFFFF, 1), (1, 0xFFFFFFFF),
             (0x80000000, 0x7FFFFFFF)]
    for a, b in pairs:
        lines += [f"li x5, {a}", f"li x6, {b}"]
        for op in "beq bne blt bge bltu bgeu".split():
            lines += [f"{op} x5, x6, t{label}", "addi x7, x7, 1", f"t{label}:"]
            label += 1
    lines += ["li x8, 4", "again: addi x8, x8, -1", "bne x8, x0, again",
              "jal x1, sub", "addi x9, x9, 1", "j over", "sub: addi x9, x0, 7",
              "jalr x0, 0(x1)", "over: la x10, last", "jalr x11, 1(x10)",
              "addi x9, x0, 0", "last: addi x12, x0, 3"]
    return "\n".join(lines + ["stop: j stop"])


def random_text(seed, length=150, gpu=False):
    """A program nobody would write by hand. Branches only jump forward."""
    rng = random.Random(seed)
    regs = [f"x{i}" for i in range(16 if not gpu else 13) if i != 5]
    pick = lambda: rng.choice(regs)
    lines = ["la x5, data", "addi x5, x5, 1024"]
    for r in regs[1:]:
        lines.append(f"li {r}, {rng.choice(EDGE_VALUES + [rng.getrandbits(32)])}")
    if gpu:
        lines += ["lane_id x1", "lane_id x2", "slli x2, x2, 4", "add x5, x5, x2"]
    label, block = 0, 0
    for _ in range(length):
        kind = rng.random()
        if kind < 0.45:
            lines.append(f"{rng.choice(REG_OPS)} {pick()}, {pick()}, {pick()}")
        elif kind < 0.62:
            lines.append(f"{rng.choice(IMM_OPS)} {pick()}, {pick()}, "
                         f"{rng.randint(-2048, 2047)}")
        elif kind < 0.70:
            lines.append(f"{rng.choice(SHIFT_OPS)} {pick()}, {pick()}, "
                         f"{rng.randint(0, 31)}")
        elif kind < 0.74:
            lines.append(f"{rng.choice(['lui', 'auipc'])} {pick()}, "
                         f"{rng.getrandbits(20)}")
        elif kind < 0.90:
            size, load, store = rng.choice(
                [(1, "lb", "sb"), (1, "lbu", "sb"), (2, "lh", "sh"),
                 (2, "lhu", "sh"), (4, "lw", "sw")])
            offset = rng.randrange(-1024, 960, size)
            lines.append(f"{rng.choice([load, store])} {pick()}, {offset}(x5)")
        elif gpu:
            if block == 0:
                lines.append(f"split {pick()}")
                block = rng.randint(2, 12)
            else:
                lines.append("else_")
        else:
            name = f"r{label}"
            label += 1
            if rng.random() < 0.2:
                lines.append(f"jal {pick()}, {name}")
            else:
                op = rng.choice("beq bne blt bge bltu bgeu".split())
                lines.append(f"{op} {pick()}, {pick()}, {name}")
            for _ in range(rng.randint(1, 3)):
                lines.append(f"addi {pick()}, {pick()}, {rng.randint(-9, 9)}")
            lines.append(f"{name}:")
        if block:
            block -= 1
            if block == 0:
                lines.append("rejoin")
    if block:
        lines.append("rejoin")
    ending = "done" if gpu else "stop: j stop"
    return "\n".join(lines + [ending, ".balign 4", "data: .space 2048"])


ERROR_TEXTS = {
    "branch": "lane_id x5\nbeq x5, x0, a\naddi x6, x0, 1\na: done",
    "jalr": "lane_id x5\nslli x5, x5, 2\nla x6, a\nadd x5, x5, x6\n"
            "jalr x0, 0(x5)\na: nop\nnop\nnop\nnop\ndone",
    "nested split": "addi x5, x0, 1\nsplit x5\nsplit x5\nrejoin\ndone",
}


# ---------- the tests ----------

def cocotb_test(top, module):
    def run():
        from cocotb_tools.runner import get_runner
        runner = get_runner("icarus")
        folder = BUILD / module
        source = SRC / f"{top}.sv"
        if not source.exists():
            raise TestFailed(f"src/{top}.sv does not exist yet")
        if not (HERE / f"{module}.py").exists():
            raise TestFailed(f"sim/{module}.py does not exist yet")
        shell(["iverilog", "-g2012", "-t", "null", source], "compiling your SystemVerilog")
        runner.build(sources=[source], hdl_toplevel=top, build_dir=folder,
                     always=True, timescale=("1ns", "1ps"))
        results = runner.test(hdl_toplevel=top, test_module=module,
                              build_dir=folder, test_dir=HERE)
        from cocotb_tools.runner import get_results
        total, failed = get_results(results)
        if failed or not total:
            raise TestFailed(f"{failed} of {total} checks failed, see above")
        return f"{total} checks"
    return run


def program_test(name, text=None, **options):
    def run():
        total = 0
        for slow in (0, 1):
            count, _ = check_program(name, text() if callable(text) else text,
                                     slow=slow, **options)
            total += count
        return f"{total} instructions, with fast and slow memory"
    return run


def random_test(gpu=False, lanes=1):
    def run():
        programs = OPTIONS.count or 100
        total = 0
        for seed in range(OPTIONS.seed, OPTIONS.seed + programs):
            text = random_text(seed, gpu=gpu)
            try:
                count, _ = check_program("random", text, lanes=lanes, gpu=gpu,
                                         slow=seed % 2, seed=seed,
                                         nregs=(32, 16)[seed % 4 // 2])
            except TestFailed as problem:
                raise TestFailed(f"program {seed}: {problem}\n  Repeat just this "
                                 f"one with --seed {seed} --count 1") from None
            total += count
        return f"{programs} programs, {total} instructions"
    return run


def spike_events(name, count):
    """Run a program on Spike and read its log of what each instruction did."""
    spike = shutil.which("spike") or str(Path.home() / "spike/build/spike")
    if not Path(spike).exists():
        raise TestFailed("Spike is not installed, see session 5 step 1")
    log = BUILD / "spike.log"
    subprocess.run([spike, "--isa=rv32i", f"-m{SPIKE_BASE:#x}:0x10000",
                    "--log-commits", f"--log={log}", f"--instructions={count + 50}",
                    str(BUILD / f"{name}.elf")],
                   capture_output=True, text=True, timeout=60)
    events = []
    for line in log.read_text().splitlines():
        found = re.match(r"core\s+0: 3 0x([0-9a-f]{8}) \(0x[0-9a-f]+\)(.*)", line)
        if not found or int(found[1], 16) < SPIKE_BASE:
            continue
        reg = re.search(r" x(\d+)\s+0x([0-9a-f]+)", found[2])
        store = re.search(r" mem 0x([0-9a-f]+) 0x([0-9a-f]+)", found[2])
        events.append((int(found[1], 16),
                       (int(reg[1]), int(reg[2], 16)) if reg else None,
                       (int(store[1], 16), int(store[2], 16)) if store else None))
    return events[:count]


def spike_test():
    programs = OPTIONS.count or 50
    total = 0
    for seed in range(OPTIONS.seed, OPTIONS.seed + programs):
        data, names = assemble("random", random_text(seed), base=SPIKE_BASE)
        memory = bytearray(65536)
        memory[:len(data)] = data
        model = Model(memory, pc=SPIKE_BASE)
        model.run()
        count = sum(e[0] == "instr" for e in model.events)
        spike = spike_events("random", count)
        if len(spike) != count:
            raise TestFailed(f"program {seed}: Spike ran {len(spike)} of {count}")
        # 1. the Python model against Spike
        store = None
        for event in model.events:
            if event[0] == "store":
                store = (event[2], event[4])
                continue
            pc, reg, mem = spike.pop(0)
            mine = (event[3], event[4][0]) if event[3] else None
            if (pc, reg, mem) != (event[1], mine, store):
                raise TestFailed(f"program {seed}: the Python model and Spike "
                                 f"disagree at 0x{pc:x} `{names.get(pc)}`. "
                                 "Look for a typing slip in model.py.")
            store = None
        # 2. your core against the same list
        events, _ = run_core(data, count, base=SPIKE_BASE, slow=seed % 2, seed=seed)
        try:
            total += compare(model, events, names)
        except TestFailed as problem:
            raise TestFailed(f"program {seed}: {problem}\n  Repeat just this one "
                             f"with --seed {seed} --count 1") from None
    return f"{programs} programs, {total} instructions, all matching Spike"


def errors_test():
    for name, text in ERROR_TEXTS.items():
        for lanes in (2, 4):
            try:
                check_program("error", text, lanes=lanes, gpu=True)
            except TestFailed as problem:
                raise TestFailed(f"{name}, {lanes} lanes: {problem}") from None
    return f"{len(ERROR_TEXTS)} kinds of mistake are caught"


def run_soc(name, words, gpu_lanes=None, defines=(), extra=b"", at=0,
            limit=20000):
    data, _ = assemble(name, defines=defines)
    if len(data) > 4 * words:
        raise TestFailed(f"{name} needs {len(data)} bytes, memory has {4 * words}")
    image = bytearray(4 * words)
    image[:len(data)] = data
    image[at:at + len(extra)] = extra
    (BUILD / "image.hex").write_text("\n".join(f"{b:02x}" for b in image) + "\n")
    settings = {"MEM_WORDS": words}
    if gpu_lanes is not None:
        settings["GPU_LANES"] = gpu_lanes
    text = simulate(compile_verilog("tb_soc", settings),
                    f"+hex={BUILD / 'image.hex'}", f"+dump={BUILD / 'dump.hex'}",
                    f"+limit={limit}")
    found = re.search(r"DONE finished=(.) out=(\S+) cycles=(\d+)", text)
    if not found or found[1] != "1":
        raise TestFailed(f"{name}: `finished` never went high")
    memory = b"".join(
        bytes.fromhex(w)[::-1] if "x" not in w.lower() else b"\0\0\0\0"
        for w in re.sub(r"//.*", "", (BUILD / "dump.hex").read_text()).split())
    return memory, found[2], int(found[3]), len(data)


PIXELS = [0, 10, 20, 30, 60, 90, 120, 150, 180, 200, 210, 214, 215, 216, 240, 255]


def brighten_test(name, gpu_lanes):
    def run():
        want = bytes(min(p + 40, 255) for p in PIXELS)
        notes = []
        for lanes in gpu_lanes:
            memory, out, cycles, size = run_soc(
                name, 64, lanes, defines=[f"LANES={lanes or 1}"])
            got = memory[size - 16:size]
            if got != want:
                raise TestFailed(f"pixels are {list(got)}, expected {list(want)}")
            if number(out) != sum(want) & 255:
                raise TestFailed(f"out_pins is {out}, expected {sum(want) & 255:02x}")
            notes.append(f"{cycles} cycles" + (f" with {lanes} lanes" if lanes else ""))
        return "16 pixels brightened, " + ", ".join(notes)
    return run


def together_test():
    for lanes in (2, 4):
        memory, _, _, size = run_soc("together", 64, lanes)
        words = [int.from_bytes(memory[i:i + 4], "little")
                 for i in range(size - 24, size, 4)]
        want = [24, 0] + [60] * lanes + [0] * (4 - lanes)
        if words != want:
            raise TestFailed(f"{lanes} lanes: CPU count, error flag and lane "
                             f"counts are {words}, expected {want}")
    return "CPU and GPU share memory correctly, and the GPU restarts"


def pins_program(name, lanes):
    """Save a program as bytes for the pin test in the test folder."""
    def run():
        data, _ = assemble(name, defines=[f"LANES={lanes}"])
        path = HERE.parent / "test" / "program.hex"
        path.write_text("\n".join(f"{b:02x}" for b in data) + "\n")
        return f"{len(data)} bytes saved in test/program.hex"
    return run


def edge_test():
    import edge
    return edge.run(run_soc, BUILD, OPTIONS, TestFailed)


TESTS = {
    "alu": ("2", cocotb_test("alu", "test_alu")),
        "extend": ("2", cocotb_test("extend", "test_extend")),
    "regfile": ("3", cocotb_test("regfile", "test_regfile")),
    "first": ("3", program_test("first")),
    "arith": ("3", program_test("arith", arithmetic_text)),
    "memory": ("4", program_test("memory", memory_text)),
    "branches": ("4", program_test("branches", branch_text)),
    "random": ("5", random_test()),
    "spike": ("5", spike_test),
    "loader": ("6", brighten_test("brighten_cpu", [None])),
    "lanes2": ("7", program_test("lanes", lanes=2, gpu=True)),
    "lanes4": ("7", program_test("lanes", lanes=4, gpu=True)),
    "handoff": ("8", brighten_test("brighten_gpu", [2, 4])),
    "together": ("8", together_test),
    "ifelse": ("9", program_test("ifelse", lanes=4, gpu=True)),
    "errors": ("9", errors_test),
    "gpurandom": ("9", random_test(gpu=True, lanes=4)),
    "edge": ("10", edge_test),
}


# These make files for the layout run, so "all" leaves them out.
TOOLS = {
    "pins-cpu": ("6", pins_program("brighten_cpu", 1)),
    "pins-gpu": ("8", pins_program("brighten_gpu", 2)),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("tests", nargs="+", help="test names, or: list, all")
    parser.add_argument("--wave", action="store_true", help="save build/wave.vcd")
    parser.add_argument("--seed", type=int, default=1, help="first random program")
    parser.add_argument("--count", type=int, help="how many random programs")
    parser.add_argument("--photo", help="picture file for the edge test")
    parser.add_argument("--upto", type=int, default=12,
                        help="with all: stop after this session's tests")
    parser.parse_args(namespace=OPTIONS)
    if OPTIONS.tests == ["list"]:
        for name, (session, _) in {**TESTS, **TOOLS}.items():
            print(f"session {session:>2}  {name}")
        return 0
    names = OPTIONS.tests
    if names == ["all"]:
        names = [n for n, (s, _) in TESTS.items() if int(s) <= OPTIONS.upto]
    failed = 0
    for name in names:
        if name not in TESTS and name not in TOOLS:
            print(f"No test called {name}. Try: python run.py list")
            return 1
        try:
            print(f"PASS  {name}: {(TESTS | TOOLS)[name][1]()}")
        except TestFailed as problem:
            print(f"FAIL  {name}: {problem}")
            failed += 1
    if OPTIONS.wave:
        print("Signals saved. Open them with: gtkwave build/wave.vcd")
    if len(names) > 1:
        print(f"{len(names) - failed} of {len(names)} tests passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
