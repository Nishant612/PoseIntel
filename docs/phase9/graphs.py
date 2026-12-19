"""Run in docs/phase9 after replay. Validate every camera before plotting."""
import csv
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

runs = json.loads(Path("streams.json").read_text())["runs"]
assert [r["count"] for r in runs[:4]] == [1, 2, 4, 8]
rows = []
for r in runs:
    cameras = r["cameras"]
    assert len(cameras) == len(r["sequence_latency_ms"]) == r["count"]
    for c, log in zip(cameras, r["sequence_latency_ms"]):
        seq = [s for s, _ in log]
        assert seq == sorted(set(seq)) and len(seq) == c["processed"] > 0
        assert c["peak_depth"] <= 3 and c["state"] == "ended"
        assert c["sampled"] == sum(c[k] for k in ("processed","expired","discarded","overflow"))
    sampled = sum(c["sampled"] for c in cameras)
    done = sum(c["processed"] for c in cameras)
    rows.append([r["count"], sampled, done, r["aggregate_fps"], 100*(1-done/sampled),
                 *r["p50_p95_p99_ms"], 100*r["cpu_seconds"]/r["seconds"]])
with open("comparison.csv","w",newline="") as f:
    w = csv.writer(f)
    w.writerow("streams sampled completed fps drop_pct p50_ms p95_ms p99_ms cpu_pct".split())
    w.writerows([[round(x,2) for x in row] for row in rows])

ink, teal, orange = "#142e44", "#087c77", "#bb5226"
plt.rcParams.update({"text.color":ink,"axes.labelcolor":ink,"xtick.color":ink,"ytick.color":ink,
                     "axes.spines.top":False,"axes.spines.right":False,"axes.edgecolor":"#b6c6cf"})
def save(fig, name, title, note):
    fig.suptitle(title, x=.065, ha="left", fontsize=17, weight="bold")
    fig.text(.065,.03,note,fontsize=10)
    fig.tight_layout(rect=(.02,.11,.99,.91),w_pad=3)
    fig.savefig(name+".png",dpi=170)
    plt.close(fig)

fig, axes = plt.subplots(1,3,figsize=(12,4.4))
for ax, col, title, color in zip(axes,[3,4,6],["Aggregate FPS","Sampled frames dropped (%)","P95 frame latency (ms)"],[teal,orange,ink]):
    values = [row[col] for row in rows[:4]]
    bars = ax.bar(["1","2","4","8"], values, width=.62,color=color)
    ax.bar_label(bars,fmt="%.2f" if col==3 else "%.1f",padding=4)
    ax.set(title=title,xlabel="Concurrent streams",ylim=(0,max(values)*1.23))
save(fig,"streams","PoseIntel   /   Concurrent CPU replay","One paced clip per stream   •   Every fourth frame sampled   •   Shared model   •   One trial per setting")
with open("resources.csv") as f:
    t, rss, cpu = zip(*[list(map(float,r)) for r in list(csv.reader(f))[1:]])
fig, axes = plt.subplots(2,1,figsize=(12,5.8),sharex=True)
for ax, series, label, color in zip(axes,[rss,cpu],["RSS (MiB)","CPU (%)"],[teal,ink]):
    ax.plot(t,series,color=color,lw=1.5)
    ax.fill_between(t,series,alpha=.1,color=color)
    ax.set(ylabel=label,ylim=(0,max(series)*1.1))
axes[1].set_xlabel("Elapsed seconds")
save(fig,"resources","PoseIntel   /   Replay process","Includes startup, stream sweep and repeated single-camera clips   •   100% CPU represents one logical processor")
print(len(rows), "runs", sum(r[2] for r in rows), "predictions", max(rss), "peak MiB", t[-1], "seconds sampled")

if Path("second.json").exists():
    other = json.loads(Path("second.json").read_text())["runs"]
    assert [r["count"] for r in other] == [1,2,4,8]
    fig, axes = plt.subplots(1,2,figsize=(12,4.7))
    for ax, field, label in zip(axes, [3,4], ["Aggregate FPS","Sampled frames dropped (%)"]):
        for offset, values, color, name in [
            (-.19,[r[field] for r in rows[:4]],ink,"First sweep"),
            (.19,[r["aggregate_fps"] if field==3 else
                  100*(1-sum(c["processed"] for c in r["cameras"])/sum(c["sampled"] for c in r["cameras"]))
                  for r in other],teal,"Repeat")]:
            bars=ax.bar([i+offset for i in range(4)],values,width=.36,color=color,label=name)
            ax.bar_label(bars,fmt="%.1f",padding=3)
        ax.set_xticks(range(4),["1","2","4","8"])
        ax.set(title=label,xlabel="Concurrent streams")
        ax.margins(y=.22)
    save(fig,"repeat","PoseIntel   /   Run-to-run variation","Navy   First sweep       Teal   Repeat      •      Same model and clip, different background workloads")
