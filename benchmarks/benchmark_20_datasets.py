"""Benchmark every dashboard option against 20 uploaded datasets.

Usage:
    python benchmarks/benchmark_20_datasets.py [--sizes 1000 5000 20000 50000] [--json out.json]

For each per-file row count N it:
  1. Generates 20 CSV datasets (mixed numeric/categorical columns, missing values,
     duplicate rows, and a shared "id" join key) encoded exactly like dcc.Upload.
  2. Calls every callback the UI exposes, measuring cold (first) and warm
     (repeat) wall time plus tracemalloc peak memory.
  3. Fits log(time) vs log(N) to report the empirical growth exponent, so
     slope ~1 means O(N), ~2 means O(N^2).
"""
import argparse
import base64
import gc
import json
import math
import os
import sys
import time
import tracemalloc

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("AUTH_ENABLED", "false")

import app as appmod  # noqa: E402

NUM_FILES = 20


class _FakeCtx:
    def __init__(self, prop_id, value=1):
        self.triggered = [{"prop_id": prop_id, "value": value}]


def make_dataset(n_rows, seed):
    rng = np.random.default_rng(seed)
    unique = max(1, int(n_rows * 0.97))
    ids = np.arange(unique)
    ids = np.concatenate([ids, rng.choice(ids, n_rows - unique)])
    rng.shuffle(ids)
    base = rng.normal(50, 15, n_rows)
    df = pd.DataFrame({
        "id": ids,
        "age": rng.integers(18, 80, n_rows),
        "salary": (base * 1000 + rng.normal(0, 4000, n_rows)).round(2),
        "experience": (base / 3 + rng.normal(0, 1, n_rows)).round(2),
        "score": rng.uniform(0, 100, n_rows).round(3),
        "rating": rng.integers(1, 6, n_rows),
        "constant": 1,
        "city": rng.choice(["Delhi", "Mumbai", "Pune", "Chennai", "Kolkata", "Hyderabad", "Bengaluru", "Jaipur", "Surat"], n_rows),
        "dept": rng.choice(["HR", "Eng", "Sales", "Ops", "Finance"], n_rows),
        "status": rng.choice(["active", "inactive", "pending"], n_rows),
        "date": pd.to_datetime("2024-01-01") + pd.to_timedelta(rng.integers(0, 700, n_rows), unit="D"),
        f"extra_{seed}": rng.normal(0, 1, n_rows),
    })
    for col in ("salary", "city", "score"):
        mask = rng.random(n_rows) < 0.04
        df.loc[mask, col] = np.nan
    dup_count = max(1, n_rows // 50)
    df.iloc[-dup_count:] = df.iloc[:dup_count].values
    return df


def to_upload_content(df):
    raw = df.to_csv(index=False).encode("utf-8")
    return "data:text/csv;base64," + base64.b64encode(raw).decode("ascii")


def build_operations(contents, filenames, token):
    """Return (name, callable) pairs covering every option in the dashboard."""
    m = appmod

    def dashboard(chart, x, y, fcol=None, fop=None, fval=None):
        def run():
            m.callback_context = _FakeCtx("chart-type-dropdown.value")
            return m.update_dashboard(token, 0, x, y, chart, fcol, fop, fval, filenames)
        return run

    def preview():
        m.callback_context = _FakeCtx('{"index":0,"type":"preview-btn"}.n_clicks')
        return m.show_selected_preview([1], token, filenames)

    return [
        ("store_data (upload)", lambda: m.store_data(contents)),
        ("file cards", lambda: m.show_file_cards(token, filenames)),
        ("merge column options", lambda: m.update_merge_columns(token)),
        ("kpi cards", lambda: m.update_kpis(0, token)),
        ("recommendations", lambda: m.recommendations(0, token)),
        ("dataset insights", lambda: m.dataset_insights(0, token)),
        ("quality score", lambda: m.dataset_score(0, token)),
        ("quality report", lambda: m.quality_report(0, token)),
        ("dataset overview", lambda: m.dataset_overview(0, token)),
        ("missing values chart", lambda: m.missing_values_chart(0, token)),
        ("outlier report (IQR)", lambda: m.outlier_report(0, token)),
        ("strong correlations", lambda: m.strong_correlations(0, token)),
        ("top correlations", lambda: m.top_correlations(0, token)),
        ("correlation heatmap", lambda: m.generate_heatmap(1, token, 0)),
        ("chart: histogram", dashboard("histogram", "salary", None)),
        ("chart: pie", dashboard("pie", "city", None)),
        ("chart: scatter", dashboard("scatter", "salary", "experience")),
        ("chart: box", dashboard("box", "dept", "salary")),
        ("chart: bar", dashboard("bar", "city", "salary")),
        ("chart: line", dashboard("line", "date", "salary")),
        ("filter: numeric gt", dashboard("histogram", "salary", None, "age", "gt", "40")),
        ("filter: contains", dashboard("histogram", "salary", None, "city", "contains", "pu")),
        ("filter: isnull", dashboard("histogram", "salary", None, "salary", "isnull", None)),
        ("preview rows", preview),
        ("data types", lambda: m.show_datatypes(1, token, 0)),
        ("duplicate rows", lambda: m.show_duplicates(1, token, 0)),
        ("compare 20 files", lambda: m.compare_files(1, token, filenames)),
        ("common columns", lambda: m.common_columns(1, token)),
        ("merge 20 files (inner)", lambda: m.merge_files(1, token, "id")),
        ("download merged", lambda: m.download_merged_file(1, token, "id")),
        ("download comparison", lambda: m.download_comparison(1, token, filenames)),
        ("download filtered", lambda: m.download_filtered(1, token, 0, "age", "gt", "40", None)),
        ("download report", lambda: m.download_analysis_report(1, "full", ["summary", "missing", "correlation", "outliers"], token, 0)),
    ]


def reset_caches():
    m = appmod
    with m._CACHE_LOCK:
        m._DF_CACHE.clear()
        m._STATS_CACHE.clear()
        m._CORR_CACHE.clear()
        if hasattr(m, '_MERGE_CACHE'):
            m._MERGE_CACHE.clear()
        if hasattr(m, '_MERGED_CSV_CACHE'):
            m._MERGED_CSV_CACHE.clear()
        m._DF_CACHE_BYTES = 0
    for attr in ("_HASH_MEMO",):
        memo = getattr(m, attr, None)
        if memo is not None:
            memo.clear()


def measure(fn):
    gc.collect()
    tracemalloc.start()
    t0 = time.perf_counter()
    error = None
    try:
        fn()
    except Exception as exc:  # report, keep benchmarking
        error = f"{type(exc).__name__}: {exc}"
    elapsed = time.perf_counter() - t0
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return elapsed, peak, error


def time_only(fn, repeats=3):
    best = math.inf
    for _ in range(repeats):
        t0 = time.perf_counter()
        try:
            fn()
        except Exception:
            pass
        best = min(best, time.perf_counter() - t0)
    return best


def run_size(n_rows):
    frames = [make_dataset(n_rows, seed) for seed in range(NUM_FILES)]
    contents = [to_upload_content(df) for df in frames]
    filenames = [f"dataset_{i + 1:02d}.csv" for i in range(NUM_FILES)]
    payload_mb = sum(len(c) for c in contents) / 1e6
    del frames

    reset_caches()
    token = appmod.store_data(contents)
    reset_caches()

    results = {}
    ops = build_operations(contents, filenames, token)
    # Cold: first operation pays the parse; everything after hits the cache.
    for name, fn in ops:
        cold, peak, err = measure(fn)
        warm = time_only(fn)
        results[name] = {"cold_s": cold, "warm_s": warm, "peak_mb": peak / 1e6, "error": err}

    reset_caches()
    full_parse_s = time_only(lambda: (reset_caches(), appmod.parse_multiple(contents)), repeats=1)
    hash_s = time_only(lambda: appmod._hash_contents(contents))
    return {"rows_per_file": n_rows, "payload_mb": payload_mb, "parse_s": full_parse_s, "hash_s": hash_s, "ops": results}


def slope(xs, ys):
    pts = [(math.log(x), math.log(y)) for x, y in zip(xs, ys) if y > 0]
    if len(pts) < 2:
        return float("nan")
    mx = sum(p[0] for p in pts) / len(pts)
    my = sum(p[1] for p in pts) / len(pts)
    num = sum((p[0] - mx) * (p[1] - my) for p in pts)
    den = sum((p[0] - mx) ** 2 for p in pts)
    return num / den if den else float("nan")


def complexity_label(k):
    if math.isnan(k):
        return "n/a"
    if k < 0.3:
        return "O(1)"
    if k < 1.25:
        return "O(N)"
    if k < 1.6:
        return "O(N log N)"
    return f"O(N^{k:.1f})"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", nargs="+", type=int, default=[1000, 5000, 20000, 50000])
    parser.add_argument("--json", default=None)
    args = parser.parse_args()

    runs = []
    for n in args.sizes:
        print(f"\n=== {NUM_FILES} files x {n:,} rows ===", flush=True)
        r = run_size(n)
        runs.append(r)
        print(f"payload {r['payload_mb']:.1f} MB | parse {r['parse_s']*1000:.0f} ms | hash {r['hash_s']*1000:.1f} ms")
        for name, v in r["ops"].items():
            flag = f"  ERROR {v['error']}" if v["error"] else ""
            print(f"  {name:<26} cold {v['cold_s']*1000:9.1f} ms  warm {v['warm_s']*1000:9.1f} ms  peak {v['peak_mb']:8.1f} MB{flag}")

    sizes = [r["rows_per_file"] for r in runs]
    print("\n=== Empirical growth (warm time vs rows per file) ===")
    summary = {}
    for name in runs[0]["ops"]:
        warm = [r["ops"][name]["warm_s"] for r in runs]
        mem = [max(r["ops"][name]["peak_mb"], 1e-6) for r in runs]
        k_t, k_m = slope(sizes, warm), slope(sizes, mem)
        summary[name] = {"time_exp": k_t, "time": complexity_label(k_t), "space_exp": k_m, "space": complexity_label(k_m)}
        print(f"  {name:<26} time ~{complexity_label(k_t):<10} (k={k_t:4.2f})  space ~{complexity_label(k_m):<10} (k={k_m:4.2f})")

    if args.json:
        with open(args.json, "w") as fh:
            json.dump({"runs": runs, "summary": summary}, fh, indent=2)


if __name__ == "__main__":
    main()
