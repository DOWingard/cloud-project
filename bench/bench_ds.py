'''Offline benchmark of in-memory stores for the Q1/Q2 workload.

One "query" = append the readings that arrived in the last minute, evict anything older than 30 days,
then average over the past hour, week and month. Windows start on a minute boundary for every store,
so all stores must return identical averages (checked against the naive store).

Usage: bench_ds.py <scratch dir>   (reads house_b_moisture.npz, writes ds_results.json)
'''
import bisect, ctypes, gc, json, os, sys, time, tracemalloc
from itertools import islice
import numpy as np
from sortedcontainers import SortedList

if os.name == 'nt':  # below normal priority on Windows, so the benchmark doesn't take over the machine
    ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
DAY = 86400
SPANS = [3600, 7 * DAY, 30 * DAY]
Q = 40  # queries per round
ROUNDS = 3


def floor_min(t):
    return t // 60 * 60


class Naive:
    '''What the server does today: a flat list, scanned once per window.'''
    name = 'naive list (today)'
    def __init__(self, ts, vs): self.rows = list(zip(ts, vs))
    def append(self, ts, vs): self.rows.extend(zip(ts, vs))
    def evict(self, cutoff): self.rows = [r for r in self.rows if r[0] >= cutoff]
    def window(self, start):
        s = c = 0
        for t, v in self.rows:
            if t >= start:
                s += v; c += 1
        return s, c


class SortedArray:
    '''Sorted lists + binary search for the window start, then sum the slice: O(log n + k).'''
    name = 'sorted array + bisect'
    def __init__(self, ts, vs): self.ts, self.vs = list(ts), list(vs)
    def append(self, ts, vs): self.ts.extend(ts); self.vs.extend(vs)
    def evict(self, cutoff):
        j = bisect.bisect_left(self.ts, cutoff); del self.ts[:j]; del self.vs[:j]
    def window(self, start):
        i = bisect.bisect_left(self.ts, start)
        return sum(self.vs[i:]), len(self.ts) - i


class RingPrefix:
    '''Ring buffer (numpy) of timestamps + running prefix sums: append O(1), evict O(log n), window O(log n).'''
    name = 'ring buffer + prefix sums'
    def __init__(self, ts, vs):
        cap = 1 << max(10, int(len(ts) * 1.5).bit_length())
        self.mask = cap - 1
        self.t = np.zeros(cap, np.int64); self.p = np.zeros(cap, np.float64)
        n = len(ts)
        self.t[:n] = ts
        pre = np.concatenate(([0.0], np.cumsum(vs)))
        self.p[:n] = pre[:-1]; self.total = float(pre[-1])
        self.head, self.size = 0, n
    def _t(self, i): return self.t[(self.head + i) & self.mask]
    def _search(self, x):  # first logical index with t >= x
        lo, hi = 0, self.size
        while lo < hi:
            mid = (lo + hi) >> 1
            if self._t(mid) < x: lo = mid + 1
            else: hi = mid
        return lo
    def append(self, ts, vs):
        for t, v in zip(ts, vs):
            k = (self.head + self.size) & self.mask
            self.t[k] = t; self.p[k] = self.total; self.total += v; self.size += 1
    def evict(self, cutoff):
        j = self._search(cutoff); self.head = (self.head + j) & self.mask; self.size -= j
    def window(self, start):
        i = self._search(start)
        if i == self.size: return 0.0, 0
        return self.total - float(self.p[(self.head + i) & self.mask]), self.size - i


class HashMinute:
    '''Hashmap minute -> (sum, count). Fast append, but a window must visit every minute in it: O(minutes).'''
    name = 'hashmap of minute buckets'
    def __init__(self, ts, vs):
        self.b = {}
        self.append(ts, vs)
    def append(self, ts, vs):
        for t, v in zip(ts, vs):
            m = t // 60
            e = self.b.get(m)
            if e is None: self.b[m] = [v, 1]
            else: e[0] += v; e[1] += 1
    def evict(self, cutoff):
        cm = cutoff // 60
        for m in [m for m in self.b if m < cm]: del self.b[m]
    def window(self, start):
        s = c = 0; g = self.b.get
        for m in range(start // 60, self.now // 60 + 1):
            e = g(m)
            if e: s += e[0]; c += e[1]
        return s, c


class Fenwick:
    '''Binary indexed (Fenwick) tree over a ring of minute buckets: append, evict and window all O(log minutes).'''
    name = 'Fenwick tree (minute buckets)'
    CAP = 1 << 16  # 45 days of minutes, more than the 30-day horizon
    def __init__(self, ts, vs):
        self.fs = [0.0] * (self.CAP + 1); self.fc = [0] * (self.CAP + 1)
        self.bs = [0.0] * self.CAP; self.bc = [0] * self.CAP
        self.lo_min = None
        self.append(ts, vs)
    def _add(self, i, v, c):
        i += 1
        fs, fc, n = self.fs, self.fc, self.CAP
        while i <= n:
            fs[i] += v; fc[i] += c; i += i & -i
    def _pre(self, i):  # sums of buckets [0, i]
        i += 1; s = 0.0; c = 0
        fs, fc = self.fs, self.fc
        while i > 0:
            s += fs[i]; c += fc[i]; i -= i & -i
        return s, c
    def append(self, ts, vs):
        for t, v in zip(ts, vs):
            m = t // 60
            if self.lo_min is None: self.lo_min = m
            k = m & (self.CAP - 1)
            self.bs[k] += v; self.bc[k] += 1; self._add(k, v, 1)
    def evict(self, cutoff):
        cm = cutoff // 60
        while self.lo_min is not None and self.lo_min < cm:
            k = self.lo_min & (self.CAP - 1)
            if self.bc[k]:
                self._add(k, -self.bs[k], -self.bc[k]); self.bs[k] = 0.0; self.bc[k] = 0
            self.lo_min += 1
    def window(self, start):
        a = (start // 60) & (self.CAP - 1); b = (self.now // 60) & (self.CAP - 1)
        sb, cb = self._pre(b)
        if a == 0: return sb, cb
        sa, ca = self._pre(a - 1)
        if a <= b: return sb - sa, cb - ca
        st, ct = self._pre(self.CAP - 1)  # wrapped: [a, end] + [0, b]
        return sb + st - sa, cb + ct - ca


class SortedContainer:
    '''sortedcontainers.SortedList, the usual Python stand-in for a balanced search tree: O(log n) insert, O(log n + k) window.'''
    name = 'SortedList (tree-like)'
    def __init__(self, ts, vs): self.sl = SortedList(zip(ts, range(len(ts)), vs)); self.seq = len(ts)
    def append(self, ts, vs):
        for t, v in zip(ts, vs): self.sl.add((t, self.seq, v)); self.seq += 1
    def evict(self, cutoff):
        j = self.sl.bisect_left((cutoff,)); del self.sl[:j]
    def window(self, start):
        i = self.sl.bisect_left((start,))
        s = 0.0
        for r in islice(self.sl, i, None): s += r[2]
        return s, len(self.sl) - i


STORES = [Naive, SortedArray, RingPrefix, HashMinute, Fenwick, SortedContainer]


def workload(ts, vs, n_build):
    '''splits a sorted stream into the initial month and Q one-minute arrival batches'''
    build_t, build_v = ts[:n_build].tolist(), vs[:n_build].tolist()
    batches, i = [], n_build
    t0 = int(ts[n_build - 1])
    for q in range(Q):
        j = int(np.searchsorted(ts, t0 + 60 * (q + 1), side='right'))
        batches.append((ts[i:j].tolist(), vs[i:j].tolist(), t0 + 60 * (q + 1))); i = j
    return build_t, build_v, batches


def memory(store_cls, build_t, build_v):
    '''bytes held by a freshly built store (traced separately, tracing slows the timed runs)'''
    gc.collect()
    tracemalloc.start()
    bt, bv = build_t.tolist(), build_v.tolist()  # fresh objects made under tracing, so the store is charged for what it keeps
    s = store_cls(bt, bv)
    del bt, bv
    gc.collect()
    mem = tracemalloc.get_traced_memory()[0]
    tracemalloc.stop()
    del s
    return mem


def run(store_cls, build_t, build_v, batches):
    gc.collect()
    t = time.perf_counter(); s = store_cls(build_t, build_v); build = time.perf_counter() - t
    mem = None
    times, answers = [], []
    for bt, bv, now in batches:
        t = time.perf_counter()
        s.now = now
        s.append(bt, bv)
        s.evict(floor_min(now - 30 * DAY))  # same minute boundary as the month window, for every store
        out = []
        for span in SPANS:
            sm, c = s.window(floor_min(now - span))
            out.append(sm / c if c else None)
        times.append(time.perf_counter() - t)
        answers.append(out)
    return build, float(np.median(times)), mem, answers


def synthetic(n, seed=0):
    '''n readings spread over 30 days, plus Q minutes of arrivals at the same rate'''
    rng = np.random.default_rng(seed)
    rate = n / (30 * DAY)
    extra = max(Q, int(rate * 60 * Q * 1.2) + Q)
    t_end = 1796000000
    ts = np.sort(rng.integers(t_end - 30 * DAY, t_end, n)).astype(np.int64)
    tail = np.sort(rng.integers(t_end, t_end + 60 * Q, extra)).astype(np.int64)
    vs = rng.uniform(20, 80, n + extra)
    return np.concatenate([ts, tail]), vs, n


def bench(label, ts, vs, n_build):
    build_t, build_v, batches = workload(ts, vs, n_build)
    res = {}
    ref = None
    for cls in STORES:
        rounds = [run(cls, build_t, build_v, batches) for _ in range(ROUNDS)]
        build = float(np.median([r[0] for r in rounds])); q = float(np.median([r[1] for r in rounds])); mem = memory(cls, ts[:n_build], vs[:n_build])
        answers = rounds[0][3]
        if ref is None: ref = answers
        ok = all((a is None and b is None) or (a is not None and b is not None and abs(a - b) <= 1e-9 * max(1.0, abs(b)))
                 for qa, qb in zip(answers, ref) for a, b in zip(qa, qb))
        res[cls.name] = {'build_ms': build * 1e3, 'query_ms': q * 1e3, 'mem_mb': mem / 1e6, 'matches_naive': ok}
        print(f'{label:>9} {cls.name:32s} build {build * 1e3:9.2f} ms | per query {q * 1e3:9.3f} ms | mem {mem / 1e6:8.2f} MB | same answers {ok}', flush=True)
    return res


if __name__ == '__main__':
    out = sys.argv[1]
    d = np.load(os.path.join(out, 'house_b_moisture.npz'))
    real_ts, real_vs = d['ts'], d['vs']
    n_real_build = int(np.searchsorted(real_ts, real_ts[-1] - 60 * Q, side='right'))
    results = {'real': {'n': n_real_build, 'stores': bench('real', real_ts, real_vs, n_real_build)}, 'synthetic': {}}
    for n in [1_000, 3_000, 10_000, 30_000, 100_000, 300_000, 1_000_000]:
        ts, vs, nb = synthetic(n)
        results['synthetic'][n] = bench(f'n={n}', ts, vs, nb)
        json.dump(results, open(os.path.join(out, 'ds_results.json'), 'w'), indent=1)
    print('done')

