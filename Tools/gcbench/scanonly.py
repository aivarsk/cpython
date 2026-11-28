import gc, statistics, sys, time
live = []
for i in range(400_000):
    live.append([i, str(i), i * 2])
for i in range(300_000):
    live.append({i: str(i)})
class Obj:
    def __init__(self, i):
        self.i = i; self.s = str(i)
for i in range(300_000):
    live.append(Obj(i))
gc.collect(); gc.collect()
times = []
for _ in range(15):
    t0 = time.perf_counter()
    gc.collect(2)
    times.append((time.perf_counter() - t0) * 1000)
times.sort()
print(f"n={len(live)} min={times[0]:.2f} p25={times[3]:.2f} med={statistics.median(times):.2f} max={times[-1]:.2f}")
