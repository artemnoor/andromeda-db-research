"""Plot measured client latency by workload and prototype."""
import json
from pathlib import Path
from statistics import median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

HERE = Path(__file__).resolve().parent
result = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
extra = json.loads((HERE / "supplement.json").read_text(encoding="utf-8"))
assert len(result["loads"]) == 27 and len(extra["prepared_load"]["repeats"]) == 6
profiles = ["S15", "S16a", "S16b"]
labels = ["2 300 × 20/с", "23 000 × 20/с", "2 300 × 100/с"]
operations = [("card", "Карточка"), ("search", "Поиск"), ("compare", "Сравнение")]
styles = [("control", "Контрольная", "#196582", "o"), ("incremental", "Инкрементальная", "#418844", "s"),
          ("intake", "E5 с пересчётом", "#AE4929", "^")]
fig, axes = plt.subplots(1, 3, figsize=(12.6, 4.7), sharey=True)
fig.patch.set_facecolor("#FFFFFF")
for panel, (operation, title) in zip(axes, operations):
    panel.set_title(title, fontsize=11, loc="left")
    panel.set_yscale("log")
    panel.set_ylim(1, 7800)
    panel.set_xticks(range(len(labels)), labels, fontsize=8)
    panel.grid(axis="y", alpha=.28)
    panel.spines[["top", "right"]].set_visible(False)
    for position, (variant, _, color, glyph) in enumerate(styles):
        for x, profile in enumerate(profiles):
            trials = [r[operation]["p95"] for r in result["loads"] if r["profile"] == profile and r["variant"] == variant]
            center = x + (position - 1.5) * .17
            measure = median(trials)
            panel.errorbar(center, measure, [[measure - min(trials)], [max(trials) - measure]],
                           fmt=glyph, color=color, capsize=3, markersize=6)
    for x, rate in ((0, 20), (2, 100)):
        values = [r[operation]["p95"] for r in extra["prepared_load"]["repeats"] if r["rate"] == rate]
        center = median(values)
        panel.errorbar(x + .255, center, [[center - min(values)], [max(values) - center]],
                       fmt="D", color="#6B4496", capsize=3, markersize=5)
axes[0].set_ylabel("Клиентский p95, мс · логарифмическая шкала", fontsize=9)
fig.suptitle("Как способ поиска влияет на задержку всех операций", fontsize=16, y=.96, x=.06, ha="left")
fig.text(.06, .87, "Точка — медиана p95, усики — разброс трёх запусков. Тайм-аут — 5 000 мс.", fontsize=9, color="#425975")
fig.legend(handles=[Line2D([0], [0], color=color, marker=glyph, linestyle="", label=label)
                    for _, label, color, glyph in styles + [("ready", "E5 с готовыми векторами", "#6B4496", "D")]],
           loc="lower center", ncol=4, frameon=False, bbox_to_anchor=(.5, .025))
fig.subplots_adjust(left=.085, right=.985, bottom=.22, top=.78, wspace=.16)
fig.savefig(HERE / "latency.png", dpi=170)
