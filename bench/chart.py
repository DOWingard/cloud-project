'''Draws the two benchmark figures from the measured results (static PNGs for slides).'''
import json, os, sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

D = sys.argv[1]; OUT = sys.argv[2]
SURFACE, INK, INK2, GRID = '#fcfcfb', '#0b0b0b', '#52514e', '#e4e3df'
SLOTS = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#008300']
plt.rcParams.update({'font.family': 'Segoe UI', 'font.size': 11, 'text.color': INK, 'axes.labelcolor': INK2,
                     'xtick.color': INK2, 'ytick.color': INK2, 'axes.edgecolor': GRID, 'figure.facecolor': SURFACE,
                     'axes.facecolor': SURFACE, 'savefig.facecolor': SURFACE})

def style(ax):
    ax.grid(True, which='major', color=GRID, linewidth=0.8); ax.set_axisbelow(True)
    for s in ('top', 'right'): ax.spines[s].set_visible(False)
    ax.tick_params(length=0)

# ---- figure 1: where one query's time goes (measured, House B DB, dev PC)
connect = float(np.median([459, 438, 454, 475, 432, 458]))  # connects measured this session (ms)
full_fetch = float(np.median([1669, 1181, 1186]))           # whole payload, month, 130k rows
slim_fetch = float(np.median([444, 501, 440]))              # only the moisture field, 29k rows
incr = float(np.median(json.load(open(os.path.join(D, 'incr_results.json')))['1 min'])) * 1000
ds = json.load(open(os.path.join(D, 'ds_results.json')))['real']['stores']
naive_c = ds['naive list (today)']['query_ms'] + 40         # + the 40 ms payload loop measured in network.fetch's style
ring_c = ds['ring buffer + prefix sums']['query_ms']
rows = [('Today: reconnect, whole payload, naive list', connect, full_fetch, naive_c),
        ('Reconnect, slim fetch', connect, slim_fetch, ring_c),
        ('Warm connection, slim month refetch', 0, slim_fetch, ring_c),
        ('Warm connection, fetch new rows by id,\nring buffer + prefix sums', 0, incr, ring_c)]
fig, ax = plt.subplots(figsize=(11, 5.0))
names = ['Connect to Neon', 'Fetch from DB', 'Compute in memory']
for i, (label, c, f, m) in enumerate(rows):
    y = len(rows) - 1 - i; left = 0
    for j, w in enumerate((c, f, m)):
        if w > 0:
            ax.barh(y, w, left=left, height=0.55, color=SLOTS[j], edgecolor=SURFACE, linewidth=2, label=names[j] if i == 0 else None)
        left += w
    ax.text(left + 18, y, f'{left:,.0f} ms', va='center', color=INK, fontsize=11, fontweight='bold')
ax.set_yticks(range(len(rows))); ax.set_yticklabels([r[0] for r in rows][::-1])
ax.set_xlabel('Milliseconds per query, one house (median of measured runs)'); ax.set_xlim(0, 2050)
ax.set_title('Where a Q1 query spends its time: the network, not the math', loc='left', fontsize=14, fontweight='bold', pad=26)
ax.text(0, 1.04, 'House B Neon DB, measured from a dev PC, Dec 2 2026. Compute is under 1 ms in the last three rows.',
        transform=ax.transAxes, color=INK2, fontsize=10)
style(ax); ax.grid(axis='y', visible=False)
ax.legend(loc='upper center', frameon=False, ncol=3, bbox_to_anchor=(0.45, -0.17))
fig.tight_layout(); fig.savefig(os.path.join(OUT, 'query_time_breakdown.png'), dpi=160); plt.close(fig)

# ---- figure 2: the structures, latency and memory vs n
allres = json.load(open(os.path.join(D, 'ds_results.json')))
syn = allres['synthetic']; ns = sorted(int(n) for n in syn)
stores = list(syn[str(ns[0])].keys())
order = ['naive list (today)', 'sorted array + bisect', 'ring buffer + prefix sums', 'hashmap of minute buckets', 'Fenwick tree (minute buckets)', 'SortedList (tree-like)']
real_n = allres['real']['n']; month_n = int(real_n * 3)
fig, axes = plt.subplots(1, 2, figsize=(13, 5.2))
for ax, key, ylabel, title in [(axes[0], 'query_ms', 'ms per query (log)', 'Per-query latency'),
                               (axes[1], 'mem_mb', 'MB held (log)', 'Memory')]:
    for k, name in enumerate(order):
        ys = [syn[str(n)][name][key] for n in ns]
        ax.plot(ns, ys, color=SLOTS[k], linewidth=2, marker='o', markersize=6, markeredgecolor=SURFACE, markeredgewidth=1.5, label=name)
    ax.set_xscale('log'); ax.set_yscale('log')
    for x, lab, side in [(real_n, f'our data now\n(n={real_n:,}, 10 days)', 'right'), (month_n, f'a full month\n(n~{month_n:,})', 'left')]:
        ax.axvline(x, color=INK2, linewidth=1, linestyle=(0, (4, 3)))
        ax.text(x * (0.93 if side == 'right' else 1.08), 0.97, lab, ha=side, transform=ax.get_xaxis_transform(), va='top', fontsize=9, color=INK2)
    ax.set_xlabel('n readings in the 30-day window (log)'); ax.set_ylabel(ylabel)
    ax.set_title(title, loc='left', fontsize=13, fontweight='bold'); style(ax)
axes[0].legend(loc='upper left', frameon=False, fontsize=9.5, bbox_to_anchor=(0, 0.86))
fig.suptitle('One query = append the last minute, evict >30 days, average hour/week/month. All six give identical answers.',
             x=0.01, ha='left', fontsize=11, color=INK2)
fig.tight_layout(rect=(0, 0, 1, 0.95)); fig.savefig(os.path.join(OUT, 'structures_vs_n.png'), dpi=160); plt.close(fig)
print('ok')

