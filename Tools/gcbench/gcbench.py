"""gen2 fused-pass benchmark: patched vs baseline CPython.

Run identically under both binaries:
    ../cpython/python gcbench.py          (patched)
    ../cpython-baseline/python gcbench.py (baseline)

The headline number is "gen2 scan-only": a full collection over a large
live heap with no garbage, i.e. the cache-service case where the pause is
pure walking. The fused pass eliminates the update_refs walk there.
"""
import gc
import statistics
import sys
import time

N_LIST = 400_000
N_DICT = 300_000
N_INST = 300_000
REPEAT = 9


class Obj:
    def __init__(self, i):
        self.i = i
        self.s = str(i)


def build_heap():
    live = []
    for i in range(N_LIST):
        live.append([i, str(i), i * 2])
    for i in range(N_DICT):
        live.append({i: str(i)})
    for i in range(N_INST):
        live.append(Obj(i))
    return live


def make_cycles(n):
    for _ in range(n):
        a = {}
        a['self'] = a
        b = []
        b.append(b)


def timeit(fn, repeat=REPEAT):
    times = []
    for _ in range(repeat):
        t0 = time.perf_counter()
        fn()
        times.append((time.perf_counter() - t0) * 1000)
    return min(times), statistics.median(times)


def report(label, mn, med):
    print(f"{label:34} min={mn:9.3f} ms  median={med:9.3f} ms", flush=True)


print(f"python: {sys.version.split()[0]}", flush=True)
live = build_heap()
gc.collect()
gc.collect()  # promote everything to gen2
print(f"tracked objects: {len(gc.get_objects()):,}", flush=True)

# 1. gen2 scan-only: full walk, ~nothing reclaimed (cache-service case)
mn, med = timeit(lambda: gc.collect(2))
report("gen2 scan-only", mn, med)

# 2. gen2 with fresh cyclic garbage each round
def gen2_with_garbage():
    make_cycles(50_000)
    gc.collect(2)

mn, med = timeit(gen2_with_garbage, 5)
report("gen2 with 50k fresh cycles", mn, med)

# 3. gen0 / gen1 no-regression (these keep the old code path)
def gen0():
    tmp = [[i] for i in range(600)]  # noqa: F841
    gc.collect(0)

mn, med = timeit(gen0, 200)
report("gen0 (600 fresh objects)", mn, med)


def gen1():
    tmp = [[i] for i in range(5_000)]  # noqa: F841
    gc.collect(1)

mn, med = timeit(gen1, 50)
report("gen1 (5k fresh objects)", mn, med)

# 4. frozen heap: frozen objects must be skipped (PERMANENT bit path)
gc.freeze()
refs = [[live[i]] for i in range(0, len(live), 100)]  # new objs -> frozen
mn, med = timeit(lambda: gc.collect(2))
report("gen2, heap frozen + live refs", mn, med)
del refs

# 5. frozen heap scan-only again (empty collected set)
mn, med = timeit(lambda: gc.collect(2))
report("gen2 scan-only, heap frozen", mn, med)
gc.unfreeze()

# sanity: collection still works after unfreeze
make_cycles(1_000)
n = gc.collect()
print(f"post-unfreeze collected: {n}", flush=True)
print(f"live intact: {len(live) == N_LIST + N_DICT + N_INST}", flush=True)
