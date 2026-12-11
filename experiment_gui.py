
from __future__ import annotations

import argparse
import math
from pathlib import Path

from project_io import load_events
from unified_experiment import RULES, UnifiedDetector, extended_events, make_predictor, metrics
from fraud_detection.rules import AMOUNT_THRESHOLD

MODE_NAMES = {
    "amount": "Порог суммы",
    "structural": "Структурный",
    "temporal": "Временной",
}
DISPLAY_TO_MODE = {v: k for k, v in MODE_NAMES.items()}


def analyze_all(events: list[dict], window: float = 60.0) -> dict[str, dict]:

    if not math.isfinite(window) or window <= 0:
        raise ValueError("Окно должно быть положительным числом")

    results: dict[str, dict] = {}
    for mode in MODE_NAMES:
        predictor = make_predictor(mode, window)
        predicted = set()
        for event in events:
            predicted.update(predictor(event))
        results[mode] = metrics(events, predicted)
    return results


def first_signal_ids(events: list[dict], mode: str, window: float) -> tuple[list[int], str | None]:

    if mode == "amount":
        for event in events:
            if event["amount"] >= AMOUNT_THRESHOLD:
                return [event["id"]], "amount"
        return [], None

    detector = UnifiedDetector(window, ordered=(mode != "structural"), enabled=RULES)
    for event in events:
        found = detector.push_structures(event)
        for rule in RULES:
            matches = found.get(rule) or set()
            if matches:
                ids = sorted(next(iter(matches)))[:10]
                return ids, rule
    return [], None


def analyze(events: list[dict], window: float = 60.0):

    report = analyze_all(events, window)
    ids, rule = first_signal_ids(events, "temporal", window)
    return report, ids, rule



def draw_graph(ax, edges: list[dict]) -> None:

    from matplotlib.patches import FancyArrowPatch

    ax.clear()
    ax.set_title("Первое срабатывание (до 10 переводов)", fontsize=16, pad=12)

    if not edges:
        ax.text(
            0.5, 0.5,
            "Нет графового сигнала",
            ha="center",
            va="center",
            transform=ax.transAxes,
            fontsize=12,
        )
        ax.axis("off")
        return

    nodes = sorted({n for e in edges for n in (e["src"], e["dst"])})


    incident = {node: 0 for node in nodes}
    out_degree = {node: 0 for node in nodes}

    for edge in edges:
        incident[edge["src"]] += 1
        incident[edge["dst"]] += 1
        out_degree[edge["src"]] += 1

    hub = max(nodes, key=lambda n: (incident[n], out_degree[n]))
    others = [n for n in nodes if n != hub]

    if len(nodes) == 1:
        pos = {nodes[0]: (0.0, 0.0)}
    elif len(nodes) == 2:
        pos = {
            hub: (0.55, 0.0),
            others[0]: (-0.55, 0.0),
        }
    elif len(nodes) == 3:
        pos = {
            hub: (0.60, 0.0),
            others[0]: (-0.50, 0.45),
            others[1]: (-0.50, -0.45),
        }
    elif len(nodes) == 4:
        pos = {
            hub: (0.62, 0.0),
            others[0]: (-0.72, 0.0),
            others[1]: (0.00, 0.72),
            others[2]: (0.00, -0.72),
        }
    else:
        pos = {hub: (0.6, 0.0)}
        count = len(others)
        for i, node in enumerate(others):
            angle = 2 * math.pi * i / max(count, 1)
            pos[node] = (-0.15 + 0.75 * math.cos(angle), 0.85 * math.sin(angle))

    for edge in edges:
        x1, y1 = pos[edge["src"]]
        x2, y2 = pos[edge["dst"]]
        arrow = FancyArrowPatch(
            (x1, y1),
            (x2, y2),
            arrowstyle="->",
            mutation_scale=14,
            linewidth=1.8,
            color="#496b84",
            shrinkA=22,
            shrinkB=22,
        )
        ax.add_patch(arrow)

    for node, (x, y) in pos.items():
        ax.text(
            x,
            y,
            str(node),
            ha="center",
            va="center",
            fontsize=12,
            bbox=dict(
                boxstyle="round,pad=0.25",
                fc="#f5f7fa",
                ec="#5f7f99",
                lw=1.4,
            ),
            zorder=4,
        )

    ax.set_xlim(-1.15, 1.15)
    ax.set_ylim(-1.0, 1.0)
    ax.set_aspect("equal")
    ax.axis("off")


def build_metrics_text(report: dict[str, dict]) -> str:

    rows = []
    for mode in ("amount", "structural", "temporal"):
        m = report[mode]
        rows.append(
            f"{MODE_NAMES[mode]}: TP {m['tp']}, FP {m['fp']}, FN {m['fn']}   |   "
            f"Precision {m['precision']:.4f}, Recall {m['recall']:.4f}, F1 {m['f1']:.4f}"
        )
    rows.append("При нулевом знаменателе программа выводит 0.")
    return "\n".join(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="GUI для эксперимента с графовыми правилами")
    parser.add_argument("--csv", type=Path, default=Path("unified_results/events.csv"))
    parser.add_argument("--window", type=float, default=60.0)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    if args.csv and Path(args.csv).exists():
        events = load_events(args.csv)
        initial_path = str(args.csv).replace("\\", "/")
    else:
        events = extended_events(42)
        initial_path = "unified_results/events.csv"

    if args.check:
        report = analyze_all(events, args.window)
        for mode in ("amount", "structural", "temporal"):
            m = report[mode]
            print(f"{MODE_NAMES[mode]}: TP={m['tp']} FP={m['fp']} FN={m['fn']} F1={m['f1']:.4f}")
        return

    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        from matplotlib.figure import Figure
    except (ImportError, RuntimeError) as exc:
        raise SystemExit(f"Графический интерфейс недоступен: {exc}") from exc

    root = tk.Tk()
    root.title("Эксперимент по обнаружению мошеннических схем")
    root.geometry("1180x620")
    root.minsize(1020, 560)

    path_var = tk.StringVar(value=initial_path)
    window_var = tk.StringVar(value=str(int(args.window) if args.window.is_integer() else args.window))
    mode_var = tk.StringVar(value="Временной")
    metrics_var = tk.StringVar(value="")

    state = {"events": events}


    top = ttk.Frame(root, padding=(10, 8, 10, 0))
    top.pack(fill="x")

    path_entry = ttk.Entry(top, textvariable=path_var, width=42)
    path_entry.pack(side="left", padx=(0, 8))

    def choose_csv() -> None:
        path = filedialog.askopenfilename(
            filetypes=[("CSV", "*.csv"), ("Все файлы", "*.*")]
        )
        if not path:
            return
        try:
            loaded_events = load_events(path)
        except Exception as exc:
            messagebox.showerror("Ошибка CSV", str(exc))
            return

        state["events"] = loaded_events
        path_var.set(path.replace("\\", "/"))
        render()

    ttk.Button(top, text="Выбрать CSV", command=choose_csv).pack(side="left", padx=(0, 10))

    ttk.Label(top, text="Окно, с").pack(side="left", padx=(0, 4))
    ttk.Entry(top, textvariable=window_var, width=6).pack(side="left", padx=(0, 8))

    mode_box = ttk.Combobox(
        top,
        textvariable=mode_var,
        values=["Порог суммы", "Структурный", "Временной"],
        width=16,
        state="readonly",
    )
    mode_box.pack(side="left", padx=(0, 8))


    info = ttk.Label(
        root,
        textvariable=metrics_var,
        justify="center",
        anchor="center",
        padding=(12, 8, 12, 0)
    )
    info.pack(fill="x")


    fig = Figure(figsize=(10.4, 5.2), dpi=100)
    ax_graph, ax_bars = fig.subplots(1, 2, gridspec_kw={"width_ratios": [1, 1.1]})
    canvas = FigureCanvasTkAgg(fig, master=root)
    canvas.get_tk_widget().pack(fill="both", expand=True, padx=8, pady=8)

    def render() -> None:
        try:
            window = float(window_var.get().replace(",", "."))
            if not math.isfinite(window) or window <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Ошибка", "Окно должно быть положительным числом")
            return

        try:
            report = analyze_all(state["events"], window)
            selected_mode = DISPLAY_TO_MODE[mode_var.get()]
            ids, _ = first_signal_ids(state["events"], selected_mode, window)
        except Exception as exc:
            messagebox.showerror("Ошибка", str(exc))
            return

        lookup = {event["id"]: event for event in state["events"]}
        draw_graph(ax_graph, [lookup[i] for i in ids if i in lookup])

        ax_bars.clear()
        ax_bars.set_title("Качество по переводам", fontsize=16, pad=12)

        modes = ["amount", "structural", "temporal"]
        xs = list(range(len(modes)))
        width = 0.22

        labels = ["Precision", "Recall", "F1"]
        keys = ["precision", "recall", "f1"]

        for offset, key in enumerate(keys):
            ax_bars.bar(
                [x + (offset - 1) * width for x in xs],
                [report[mode][key] for mode in modes],
                width=width,
                label=labels[offset],
            )

        ax_bars.set_xticks(xs, [MODE_NAMES[m] for m in modes])
        ax_bars.set_ylim(0, 1.15)
        ax_bars.legend(
            loc="upper right",
            ncol=3,
            frameon=True,
            fontsize=10
        )

        metrics_var.set(build_metrics_text(report))
        fig.tight_layout()
        canvas.draw_idle()

    def open_neo4j_graph() -> None:
        popup = tk.Toplevel(root)
        popup.title("Просмотр переводов из Neo4j")
        popup.geometry("860x660")

        head = ttk.Frame(popup, padding=10)
        head.pack(fill="x")

        ttk.Label(head, text="ID через запятую:").pack(side="left")
        ids_var = tk.StringVar()
        ttk.Entry(head, textvariable=ids_var, width=30).pack(side="left", padx=6)

        ttk.Label(head, text="run_id:").pack(side="left", padx=(10, 2))
        run_var = tk.StringVar()
        ttk.Entry(head, textvariable=run_var, width=20).pack(side="left", padx=6)

        graph = Figure(figsize=(7, 4), dpi=100)
        ax = graph.add_subplot(111)
        graph_canvas = FigureCanvasTkAgg(graph, master=popup)
        graph_canvas.get_tk_widget().pack(fill="both", expand=True, padx=8, pady=8)

        details = tk.Text(popup, height=8, font=("Consolas", 10))
        details.pack(fill="x", padx=10, pady=(0, 10))
        details.configure(state="disabled")

        try:
            current_window = float(window_var.get().replace(",", "."))
            current_mode = DISPLAY_TO_MODE[mode_var.get()]
            default_ids, _ = first_signal_ids(state["events"], current_mode, current_window)
            ids_var.set(",".join(str(x) for x in default_ids[:10]))
        except Exception:
            pass

        def refresh() -> None:
            try:
                from neo4j_graph_viewer import fetch_transfers

                ids = [int(x.strip()) for x in ids_var.get().split(",") if x.strip()]
                rows = fetch_transfers(
                    ids,
                    float(window_var.get().replace(",", ".")),
                    run_var.get().strip() or None,
                )

                draw_graph(ax, rows)
                graph.tight_layout()
                graph_canvas.draw_idle()

                details.configure(state="normal")
                details.delete("1.0", "end")

                if rows:
                    for row in rows:
                        details.insert(
                            "end",
                            f"{row['id']:>6}  {row['src']:>10} -> {row['dst']:<10}  "
                            f"t={row['t']:g}  amount={row['amount']:g}\n"
                        )
                else:
                    details.insert("end", "Переводы не найдены")

                details.configure(state="disabled")

            except Exception as exc:
                messagebox.showerror("Ошибка Neo4j", str(exc), parent=popup)

        ttk.Button(head, text="Показать граф", command=refresh).pack(side="left", padx=(10, 0))

    ttk.Button(top, text="Рассчитать", command=render).pack(side="left", padx=(0, 8))
    ttk.Button(top, text="Граф из Neo4j", command=open_neo4j_graph).pack(side="left")

    render()
    root.mainloop()


if __name__ == "__main__":
    main()
