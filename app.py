from dash import Dash, html, dcc, Input, Output, State, no_update
import plotly.express as px
import pandas as pd
import io
import os
import logging
import base64#base64 string
import hashlib
import hmac
import html as html_lib
import secrets
import threading
import time
import json
import re
from collections import OrderedDict
from datetime import datetime, timedelta
from flask import session, request, redirect, Response, jsonify, has_request_context
from werkzeug.security import generate_password_hash, check_password_hash
import dash_bootstrap_components as dbc
from dash import dash_table
from dash.dependencies import ALL
from dash import callback_context
from itertools import combinations

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)
app = Dash(
    __name__,
    external_stylesheets=[
        dbc.themes.BOOTSTRAP,
        "https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap",
    ],
    title="Dataset Explorer Dashboard",
)
server = app.server

# ==========================================================================
# Security & Authentication Configuration (Flask session + CSRF + Rate Limit)
# ==========================================================================
_SESSION_TIMEOUT_MIN = int(os.getenv("SESSION_TIMEOUT_MINUTES", "60"))
_SECRET_KEY = os.getenv("APP_SECRET_KEY")
if not _SECRET_KEY:
    _SECRET_KEY = secrets.token_urlsafe(32)
    logger.warning("APP_SECRET_KEY not set; using ephemeral key (sessions reset on restart).")

server.config.update(
    SECRET_KEY=_SECRET_KEY,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE", "false").lower() in ("1", "true", "yes"),
    PERMANENT_SESSION_LIFETIME=timedelta(minutes=_SESSION_TIMEOUT_MIN),
    MAX_CONTENT_LENGTH=int(os.getenv("MAX_UPLOAD_MB", "100")) * 1024 * 1024,
)


def _load_auth_users():
    """Load hashed user credentials from env vars. Never stores plaintext."""
    users = {}
    raw_users_json = os.getenv("APP_USERS", "").strip()
    if raw_users_json:
        try:
            parsed = json.loads(raw_users_json)
            if isinstance(parsed, dict):
                for uname, pw_or_hash in parsed.items():
                    if not isinstance(uname, str) or not isinstance(pw_or_hash, str):
                        continue
                    if pw_or_hash.startswith(("scrypt:", "pbkdf2:")):
                        users[uname.strip()] = pw_or_hash
                    else:
                        users[uname.strip()] = generate_password_hash(pw_or_hash)
        except Exception as exc:
            logger.error("Invalid APP_USERS JSON: %s", exc)

    single_user = os.getenv("APP_USERNAME", "").strip()
    single_hash = os.getenv("APP_PASSWORD_HASH", "").strip()
    single_pw = os.getenv("APP_PASSWORD", "")
    if single_user and single_hash:
        users[single_user] = single_hash
    elif single_user and single_pw:
        users[single_user] = generate_password_hash(single_pw)
    return users


_AUTH_USERS = _load_auth_users()
_AUTH_ENV = os.getenv("AUTH_ENABLED", "").strip().lower()
# Auto-enable authentication whenever credentials are configured; allow explicit toggle.
AUTH_ENABLED = (_AUTH_ENV in ("1", "true", "yes")) if _AUTH_ENV else bool(_AUTH_USERS)
if AUTH_ENABLED and not _AUTH_USERS:
    # Safe fail-closed behavior: do not expose dashboard without credentials
    logger.warning("AUTH_ENABLED=true but no APP_USERS/APP_PASSWORD configured. Login will reject all attempts.")

# Thread-safe IP login rate limiter (5 failed attempts -> 5-minute lockout)
_LOGIN_ATTEMPTS_LOCK = threading.Lock()
_LOGIN_ATTEMPTS = {}
_MAX_LOGIN_ATTEMPTS = 5
_LOCKOUT_SECONDS = 300


def _client_ip():
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    return forwarded or request.remote_addr or "unknown"


def _is_locked_out(ip):
    now = time.monotonic()
    with _LOGIN_ATTEMPTS_LOCK:
        entry = _LOGIN_ATTEMPTS.get(ip)
        if not entry:
            return False, 0
        fails, lock_until = entry
        if lock_until > now:
            return True, int(lock_until - now)
        if lock_until and lock_until <= now:
            del _LOGIN_ATTEMPTS[ip]
        return False, 0


def _record_login_failure(ip):
    now = time.monotonic()
    with _LOGIN_ATTEMPTS_LOCK:
        fails, _ = _LOGIN_ATTEMPTS.get(ip, (0, 0))
        fails += 1
        lock_until = (now + _LOCKOUT_SECONDS) if fails >= _MAX_LOGIN_ATTEMPTS else 0
        _LOGIN_ATTEMPTS[ip] = (fails, lock_until)


def _clear_login_failures(ip):
    with _LOGIN_ATTEMPTS_LOCK:
        _LOGIN_ATTEMPTS.pop(ip, None)


def _get_csrf_token():
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(24)
        session["_csrf_token"] = token
    return token


def _is_safe_next(target):
    return bool(target and target.startswith("/") and not target.startswith("//") and "\\" not in target)


def _render_login_page(error_msg="", next_url="/"):
    safe_next = html_lib.escape(next_url if _is_safe_next(next_url) else "/", quote=True)
    csrf_tok = html_lib.escape(_get_csrf_token(), quote=True)
    err_html = (
        f'<div class="err" role="alert">{html_lib.escape(error_msg)}</div>'
        if error_msg
        else ""
    )
    return Response(
        f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sign In — Dataset Explorer</title>
<style>
  *{{box-sizing:border-box}}
  body{{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px;
        background:radial-gradient(circle at 80% 15%,rgba(59,130,246,.22),transparent 42%),
                   linear-gradient(135deg,#0f172a,#1e293b);
        font-family:"Inter","Segoe UI",system-ui,sans-serif;color:#0f172a}}
  .card{{width:100%;max-width:400px;background:#fff;border-radius:16px;padding:32px;
         box-shadow:0 24px 60px rgba(15,23,42,.38);border:1px solid rgba(255,255,255,.1)}}
  .brand{{display:flex;align-items:center;gap:12px;margin-bottom:20px}}
  .mark{{width:42px;height:42px;border-radius:11px;display:grid;place-items:center;
         background:linear-gradient(135deg,#3b82f6,#2563eb);color:#fff;font-weight:700}}
  h1{{margin:0;font-size:20px;font-weight:700;letter-spacing:-.02em}}
  .sub{{margin:2px 0 0;font-size:13px;color:#64748b}}
  label{{display:block;font-size:12px;font-weight:600;color:#334155;margin:14px 0 6px}}
  input{{width:100%;height:42px;padding:0 12px;border:1px solid #cbd5e1;border-radius:9px;
         font-size:14px;outline:none;transition:border-color .15s,box-shadow .15s}}
  input:focus{{border-color:#2563eb;box-shadow:0 0 0 3px rgba(37,99,235,.18)}}
  button{{width:100%;height:42px;margin-top:20px;border:none;border-radius:9px;
          background:#2563eb;color:#fff;font-size:14px;font-weight:600;cursor:pointer;
          transition:background .15s,transform .15s}}
  button:hover{{background:#1d4ed8;transform:translateY(-1px)}}
  .err{{margin-bottom:12px;padding:10px 12px;border-radius:9px;font-size:13px;
        background:#fef2f2;color:#b91c1c;border:1px solid #fecaca}}
  .foot{{margin-top:16px;font-size:11.5px;color:#94a3b8;text-align:center}}
</style>
</head>
<body>
  <main class="card">
    <div class="brand">
      <div class="mark">DE</div>
      <div><h1>Dataset Explorer</h1><p class="sub">Protected analytics workspace</p></div>
    </div>
    {err_html}
    <form method="POST" action="/login" autocomplete="off">
      <input type="hidden" name="csrf_token" value="{csrf_tok}">
      <input type="hidden" name="next" value="{safe_next}">
      <label for="username">Username</label>
      <input id="username" name="username" type="text" required autofocus autocomplete="username">
      <label for="password">Password</label>
      <input id="password" name="password" type="password" required autocomplete="current-password">
      <button type="submit">Sign In</button>
    </form>
    <p class="foot">Session encrypted · Rate-limited · CSRF protected</p>
  </main>
</body>
</html>""",
        mimetype="text/html",
    )


@server.route("/health", methods=["GET"])
def health_check():
    return jsonify({"status": "ok", "auth_enabled": AUTH_ENABLED}), 200


@server.route("/login", methods=["GET", "POST"])
def login_route():
    if not AUTH_ENABLED:
        return redirect("/")
    next_url = request.values.get("next", "/")
    if not _is_safe_next(next_url):
        next_url = "/"
    if request.method == "GET":
        if session.get("auth_user"):
            return redirect(next_url)
        return _render_login_page(next_url=next_url)

    ip = _client_ip()
    locked, wait_s = _is_locked_out(ip)
    if locked:
        return _render_login_page(
            f"Too many failed attempts. Try again in {max(1, wait_s // 60)} min.",
            next_url=next_url,
        ), 429

    submitted_csrf = request.form.get("csrf_token", "")
    expected_csrf = session.get("_csrf_token", "")
    if not expected_csrf or not hmac.compare_digest(submitted_csrf, expected_csrf):
        return _render_login_page("Invalid or expired session token. Please try again.", next_url=next_url), 403

    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    stored_hash = _AUTH_USERS.get(username)
    if stored_hash and check_password_hash(stored_hash, password):
        _clear_login_failures(ip)
        session.clear()
        session.permanent = True
        session["auth_user"] = username
        session["auth_at"] = datetime.utcnow().isoformat()
        session["_csrf_token"] = secrets.token_urlsafe(24)
        logger.info("Authenticated login for user '%s' from %s", username, ip)
        return redirect(next_url)

    _record_login_failure(ip)
    logger.warning("Failed login attempt for user '%s' from %s", username, ip)
    return _render_login_page("Invalid username or password.", next_url=next_url), 401


@server.route("/logout", methods=["GET", "POST"])
def logout_route():
    owner_id = _get_owner_id()
    user = session.get("auth_user")
    _clear_owner_cache(owner_id)
    session.clear()
    if user:
        logger.info("User '%s' signed out and cache cleared", user)
    return redirect("/login" if AUTH_ENABLED else "/")


@server.before_request
def enforce_authentication():
    if not AUTH_ENABLED:
        return None
    path = request.path or "/"
    if path in ("/login", "/logout", "/health") or path.startswith("/assets/"):
        return None
    if session.get("auth_user"):
        return None
    # Return JSON 401 for Dash API / callback calls instead of HTML redirect
    if path.startswith("/_dash-"):
        return jsonify({"error": "Authentication required"}), 401
    return redirect(f"/login?next={path}")


@server.after_request
def apply_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response

# Shared light-theme DataTable configuration
TABLE_STYLE_TABLE = {
    "borderRadius": "10px",
    "overflowX": "auto",
    "border": "1px solid #e2e8f0",
}
TABLE_STYLE_HEADER = {
    "backgroundColor": "#f8fafc",
    "color": "#334155",
    "fontWeight": "600",
    "fontSize": "12px",
    "textTransform": "uppercase",
    "letterSpacing": "0.04em",
    "border": "none",
    "borderBottom": "1px solid #e2e8f0",
    "padding": "12px 14px",
    "textAlign": "left",
}
TABLE_STYLE_CELL = {
    "backgroundColor": "#ffffff",
    "color": "#0f172a",
    "fontSize": "13px",
    "fontFamily": "'Inter', 'Segoe UI', system-ui, sans-serif",
    "border": "none",
    "borderBottom": "1px solid #f1f5f9",
    "padding": "10px 14px",
    "textAlign": "left",
    "minWidth": "110px",
    "maxWidth": "260px",
    "overflow": "hidden",
    "textOverflow": "ellipsis",
}
TABLE_STYLE_DATA_CONDITIONAL = [
    {"if": {"row_index": "odd"}, "backgroundColor": "#f8fafc"},
    {"if": {"state": "active"}, "backgroundColor": "#eff6ff", "border": "1px solid #bfdbfe"},
]

GRAPH_CONFIG = {
    "displayModeBar": True,
    "displaylogo": False,
    "responsive": True,
    "scrollZoom": False,
    "modeBarButtonsToRemove": ["lasso2d", "select2d"],
}

# Thread-safe O(1) byte-budgeted, TTL-expiring, per-user-isolated LRU cache.
# dcc.Store holds only a tiny ~60-byte token instead of megabytes of JSON.
_CACHE_LOCK = threading.RLock()
_DF_CACHE = OrderedDict()       # (owner_id, content_hash) -> {"dfs": list, "bytes": int, "expires_at": float}
_DF_CACHE_BYTES = 0
_STATS_CACHE = OrderedDict()    # (cache_key, idx) -> stats dict
_CORR_CACHE = OrderedDict()     # (cache_key, idx) -> corr_bundle dict
_MERGE_CACHE = OrderedDict()    # (cache_key, merge_col, how) -> merged DataFrame or error string
_MAX_MERGE_ENTRIES = 4
_MERGED_CSV_CACHE = OrderedDict()  # (cache_key, merge_col) -> serialized download payload
_MAX_MERGED_CSV_ENTRIES = 2
_MAX_CACHE_ENTRIES = 6
_MAX_CACHE_BYTES = int(os.getenv("MAX_CACHE_MB", "256")) * 1024 * 1024
_CACHE_TTL_SECONDS = int(os.getenv("CACHE_TTL_SECONDS", "1800"))
_MAX_STATS_ENTRIES = 40
_MAX_CORR_ENTRIES = 40
_MAX_FILES = 20
_MAX_MERGED_ROWS = int(os.getenv("MAX_MERGED_ROWS", "500000"))
_WEBGL_THRESHOLD = 2000
_MAX_SCATTER_POINTS = 50000
_MAX_HEATMAP_COLS = 20


def _disambiguate_names(filenames):
    """Return unique display names in O(K) time using a dict counter."""
    counts = {}
    unique = []
    for raw in filenames:
        base = raw or "dataset"
        n = counts.get(base, 0) + 1
        counts[base] = n
        unique.append(base if n == 1 else f"{base} ({n})")
    return unique


def _intersect_columns(dfs):
    """Fast O(sum M_i) hash-set intersection starting from the smallest column set."""
    if len(dfs) < 2:
        return []
    col_sets = [set(df.columns) for df in dfs]
    col_sets.sort(key=len)
    common = col_sets[0].intersection(*col_sets[1:])
    return sorted(common)


def _compute_dataset_metrics(frame, name):
    """Single-pass O(N*M) metrics summary for one dataset."""
    rows, cols = frame.shape
    total_cells = rows * cols
    missing = int(frame.isna().sum().sum()) if total_cells else 0
    dups = int(frame.duplicated().sum()) if rows else 0
    missing_pct = round((missing / total_cells) * 100, 2) if total_cells else 0.0
    dup_pct = round((dups / rows) * 100, 2) if rows else 0.0
    mem_mb = round(frame.memory_usage(deep=False).sum() / (1024 * 1024), 2)
    return {
        "Dataset": name,
        "Rows": rows,
        "Columns": cols,
        "Missing Values": missing,
        "Missing %": missing_pct,
        "Duplicate Rows": dups,
        "Duplicate %": dup_pct,
        "Memory (MB)": mem_mb,
    }


def _merge_all_frames(dfs, merge_col, how="inner"):
    """Optimized multi-file hash-join across 2..20 DataFrames:
    - Smallest-first ordering for inner joins to shrink intermediate tables
    - Safe join-key dtype alignment (never mutates cached DataFrames)
    - Row-explosion guard (_MAX_MERGED_ROWS) against Cartesian blowups
    - Unique collision-free column suffixes across all merged files
    """
    if len(dfs) < 2:
        return dfs[0].copy() if dfs else pd.DataFrame()

    # Check if any join keys have mismatched dtype families (e.g., int64 vs object)
    key_dtypes = [str(d[merge_col].dtype) for d in dfs]
    needs_str_align = len(set(key_dtypes)) > 1 and any(
        not pd.api.types.is_numeric_dtype(d[merge_col]) for d in dfs
    )

    ordered = list(dfs)
    if how == "inner":
        ordered.sort(key=len)

    def _prep_key(frame):
        if needs_str_align:
            out = frame.copy()
            out[merge_col] = out[merge_col].astype(str)
            return out
        return frame

    merged = _prep_key(ordered[0])
    seen_cols = set(merged.columns)
    for i, raw_right in enumerate(ordered[1:], start=2):
        right = _prep_key(raw_right)
        # Rename overlapping non-key columns deterministically to avoid Pandas suffix clashes
        rename_map = {}
        for col in right.columns:
            if col != merge_col and col in seen_cols:
                candidate = f"{col}_f{i}"
                counter = i
                while candidate in seen_cols or candidate in right.columns:
                    counter += 1
                    candidate = f"{col}_f{counter}"
                rename_map[col] = candidate
        if rename_map:
            right = right.rename(columns=rename_map)

        # Estimate worst-case explosion when both sides have duplicate keys
        left_dups = merged[merge_col].duplicated().any() if len(merged) else False
        right_dups = right[merge_col].duplicated().any() if len(right) else False
        if left_dups and right_dups:
            left_max = int(merged[merge_col].value_counts().max()) if len(merged) else 0
            right_max = int(right[merge_col].value_counts().max()) if len(right) else 0
            if left_max * right_max > _MAX_MERGED_ROWS:
                raise ValueError(
                    f"Merge aborted to prevent memory explosion (duplicate key cardinality could exceed {_MAX_MERGED_ROWS:,} rows)."
                )

        merged = pd.merge(merged, right, on=merge_col, how=how)
        if len(merged) > _MAX_MERGED_ROWS:
            raise ValueError(
                f"Merged dataset exceeded safety limit of {_MAX_MERGED_ROWS:,} rows."
            )
        seen_cols.update(merged.columns)
    return merged


def _estimate_dfs_bytes(dfs):
    total = 0
    for df in dfs:
        if df is not None and not df.empty:
            total += int(df.memory_usage(deep=False).sum())
    return total


def _get_owner_id():
    """Return a stable, isolated cache namespace for the current user/session.
    Prevents User A from ever reading User B's cached datasets or stats.
    """
    if not has_request_context():
        return "local"
    auth_user = session.get("auth_user")
    if auth_user:
        return f"user:{auth_user}"
    owner = session.get("_owner_id")
    if not owner:
        owner = f"anon:{secrets.token_urlsafe(16)}"
        session["_owner_id"] = owner
    return owner


def _make_cache_key(content_hash):
    return (_get_owner_id(), content_hash)


def _evict_dependents(cache_key):
    """Cascade-evict stats, correlation & merge caches linked to a removed upload set."""
    for target in (_STATS_CACHE, _CORR_CACHE, _MERGE_CACHE):
        stale = [k for k in target if isinstance(k, tuple) and k[0] == cache_key]
        for k in stale:
            target.pop(k, None)


def _sweep_expired_locked(now):
    """Remove all TTL-expired entries (must be called while holding _CACHE_LOCK)."""
    global _DF_CACHE_BYTES
    expired_keys = [k for k, entry in _DF_CACHE.items() if entry["expires_at"] <= now]
    for k in expired_keys:
        entry = _DF_CACHE.pop(k, None)
        if entry is not None:
            _DF_CACHE_BYTES -= entry["bytes"]
            _evict_dependents(k)


def _clear_owner_cache(owner_id):
    """Immediately delete all cached DataFrames, stats & correlations for a user (e.g., on logout)."""
    global _DF_CACHE_BYTES
    if not owner_id:
        return
    with _CACHE_LOCK:
        stale_keys = [k for k in _DF_CACHE if isinstance(k, tuple) and k[0] == owner_id]
        for k in stale_keys:
            entry = _DF_CACHE.pop(k, None)
            if entry is not None:
                _DF_CACHE_BYTES -= entry["bytes"]
            _evict_dependents(k)
        # Defensive sweep in case any dependent entries remain
        for target in (_STATS_CACHE, _CORR_CACHE, _MERGE_CACHE):
            orphan = [k for k in target if isinstance(k, tuple) and isinstance(k[0], tuple) and k[0][0] == owner_id]
            for k in orphan:
                target.pop(k, None)


def _df_cache_get(key):
    now = time.monotonic()
    with _CACHE_LOCK:
        entry = _DF_CACHE.get(key)
        if entry is None:
            return None
        if entry["expires_at"] <= now:
            global _DF_CACHE_BYTES
            _DF_CACHE.pop(key, None)
            _DF_CACHE_BYTES -= entry["bytes"]
            _evict_dependents(key)
            return None
        # Sliding TTL refresh on active access
        entry["expires_at"] = now + _CACHE_TTL_SECONDS
        _DF_CACHE.move_to_end(key)
        return entry["dfs"]


def _df_cache_set(key, dfs):
    global _DF_CACHE_BYTES
    size_bytes = _estimate_dfs_bytes(dfs)
    # Skip caching single upload sets larger than the total budget
    if size_bytes > _MAX_CACHE_BYTES:
        logger.warning(
            "Upload set (%.1f MB) exceeds MAX_CACHE_MB (%.1f MB); serving without caching.",
            size_bytes / (1024 * 1024),
            _MAX_CACHE_BYTES / (1024 * 1024),
        )
        return

    now = time.monotonic()
    with _CACHE_LOCK:
        _sweep_expired_locked(now)
        old = _DF_CACHE.pop(key, None)
        if old is not None:
            _DF_CACHE_BYTES -= old["bytes"]
            _evict_dependents(key)

        _DF_CACHE[key] = {
            "dfs": dfs,
            "bytes": size_bytes,
            "expires_at": now + _CACHE_TTL_SECONDS,
        }
        _DF_CACHE_BYTES += size_bytes
        _DF_CACHE.move_to_end(key)

        while _DF_CACHE and (len(_DF_CACHE) > _MAX_CACHE_ENTRIES or _DF_CACHE_BYTES > _MAX_CACHE_BYTES):
            evicted_key, evicted_entry = _DF_CACHE.popitem(last=False)
            _DF_CACHE_BYTES -= evicted_entry["bytes"]
            _evict_dependents(evicted_key)


def _get_dataset_stats(cache_key, idx, df):
    """Memoize missing counts, duplicates, dtypes, and memory in O(1) on repeat reads."""
    stats_key = (cache_key, idx) if cache_key else None
    if stats_key is not None:
        with _CACHE_LOCK:
            cached = _STATS_CACHE.get(stats_key)
            if cached is not None:
                _STATS_CACHE.move_to_end(stats_key)
                return cached

    rows, cols = df.shape
    total_cells = rows * cols
    missing_by_col = df.isna().sum() if total_cells else pd.Series(dtype=int)
    missing_total = int(missing_by_col.sum()) if total_cells else 0
    dup_total = int(df.duplicated().sum()) if rows else 0
    numeric_cols = df.select_dtypes(include="number").columns
    mem_mb = df.memory_usage(deep=False).sum() / (1024 * 1024)
    missing_pct = round((missing_total / total_cells) * 100, 2) if total_cells else 0.0
    dup_pct = round((dup_total / rows) * 100, 2) if rows else 0.0
    score = max(0, round(100 - missing_pct - dup_pct)) if total_cells else 0

    stats = {
        "rows": rows,
        "cols": cols,
        "total_cells": total_cells,
        "missing_by_col": missing_by_col,
        "missing_total": missing_total,
        "dup_total": dup_total,
        "numeric_cols": numeric_cols,
        "num_count": len(numeric_cols),
        "cat_count": cols - len(numeric_cols),
        "mem_mb": mem_mb,
        "missing_pct": missing_pct,
        "dup_pct": dup_pct,
        "score": score,
    }
    if stats_key is not None:
        with _CACHE_LOCK:
            _STATS_CACHE[stats_key] = stats
            _STATS_CACHE.move_to_end(stats_key)
            while len(_STATS_CACHE) > _MAX_STATS_ENTRIES:
                _STATS_CACHE.popitem(last=False)
    return stats


def _metrics_from_stats(st, name):
    """O(1) comparison row built from memoized per-dataset stats."""
    return {
        "Dataset": name,
        "Rows": st["rows"],
        "Columns": st["cols"],
        "Missing Values": st["missing_total"],
        "Missing %": st["missing_pct"],
        "Duplicate Rows": st["dup_total"],
        "Duplicate %": st["dup_pct"],
        "Memory (MB)": round(st["mem_mb"], 2),
    }


def _comparison_rows(cache_key, dfs, names):
    """Each dataset is scanned at most once per upload set; repeat comparisons are O(K)."""
    return [
        _metrics_from_stats(_get_dataset_stats(cache_key, i, df), name)
        for i, (df, name) in enumerate(zip(dfs, names))
    ]


def _get_merged(cache_key, dfs, merge_col, how="inner"):
    """Memoize the K-way hash join so the preview and the CSV download share one computation.
    Returns (merged_df, error_message). Failed merges are cached too, so a blocked
    many-to-many explosion is not recomputed on every click.
    """
    merge_key = (cache_key, merge_col, how) if cache_key else None
    if merge_key is not None:
        with _CACHE_LOCK:
            cached = _MERGE_CACHE.get(merge_key)
            if cached is not None:
                _MERGE_CACHE.move_to_end(merge_key)
                return (None, cached) if isinstance(cached, str) else (cached, None)
    try:
        result, error = _merge_all_frames(dfs, merge_col, how=how), None
    except Exception as exc:
        result, error = None, str(exc)
    if merge_key is not None:
        with _CACHE_LOCK:
            _MERGE_CACHE[merge_key] = error if error else result
            _MERGE_CACHE.move_to_end(merge_key)
            while len(_MERGE_CACHE) > _MAX_MERGE_ENTRIES:
                _MERGE_CACHE.popitem(last=False)
    return result, error


def _get_corr_bundle(cache_key, idx, df):
    """Compute & memoize correlation matrix + sorted pairs once per dataset.
    - Drops zero-variance / all-NaN columns first (eliminates NaN pairs)
    - Selects top-variance numeric columns up to _MAX_HEATMAP_COLS (never blind first-N)
    - Shared across Strong Correlations, Top Correlations, and Correlation Heatmap
    """
    corr_key = (cache_key, idx) if cache_key else None
    if corr_key is not None:
        with _CACHE_LOCK:
            cached = _CORR_CACHE.get(corr_key)
            if cached is not None:
                _CORR_CACHE.move_to_end(corr_key)
                return cached

    numeric_df = df.select_dtypes(include="number")
    total_numeric = numeric_df.shape[1]
    if total_numeric < 2:
        bundle = {
            "corr": pd.DataFrame(),
            "pairs": [],
            "total_numeric": total_numeric,
            "active_numeric": total_numeric,
            "dropped_constant": 0,
            "capped": False,
        }
    else:
        variances = numeric_df.var(numeric_only=True)
        active_vars = variances[(variances.notna()) & (variances > 0)]
        dropped_constant = total_numeric - len(active_vars)
        capped = len(active_vars) > _MAX_HEATMAP_COLS
        if capped:
            selected_cols = active_vars.sort_values(ascending=False).head(_MAX_HEATMAP_COLS).index
        else:
            selected_cols = active_vars.index

        if len(selected_cols) < 2:
            corr = pd.DataFrame()
            pairs = []
        else:
            corr = numeric_df[selected_cols].corr()
            pairs = [
                (col1, col2, float(corr.loc[col1, col2]))
                for col1, col2 in combinations(corr.columns, 2)
                if pd.notna(corr.loc[col1, col2])
            ]
            pairs.sort(key=lambda x: abs(x[2]), reverse=True)

        bundle = {
            "corr": corr,
            "pairs": pairs,
            "total_numeric": total_numeric,
            "active_numeric": len(active_vars),
            "dropped_constant": dropped_constant,
            "capped": capped,
        }

    if corr_key is not None:
        with _CACHE_LOCK:
            _CORR_CACHE[corr_key] = bundle
            _CORR_CACHE.move_to_end(corr_key)
            while len(_CORR_CACHE) > _MAX_CORR_ENTRIES:
                _CORR_CACHE.popitem(last=False)
    return bundle


def _hash_contents(items):
    """Collision-resistant full-content blake2b digest with length-prefixed framing.
    Blake2b runs at ~1 GB/s in C, catching edits anywhere in a file (not just head/tail).
    """
    h = hashlib.blake2b(digest_size=16)
    h.update(f"count:{len(items)}|".encode("ascii"))
    for item in items:
        raw = item.encode("utf-8", errors="ignore") if isinstance(item, str) else str(item).encode("utf-8", errors="ignore")
        h.update(f"{len(raw)}:".encode("ascii"))
        h.update(raw)
        h.update(b"|")
    return h.hexdigest()

# Colorblind-safe qualitative palette (Okabe-Ito inspired) & semantic hues
OKABE_ITO = [
    "#0072B2",  # Blue
    "#E69F00",  # Amber / Orange
    "#009E73",  # Bluish green
    "#CC79A7",  # Muted magenta
    "#56B4E9",  # Sky blue
    "#D55E00",  # Vermilion
    "#64748B",  # Neutral slate
    "#8B5CF6",  # Muted violet
]
VIZ_MUTED = "#94a3b8"
VIZ_INK = "#1e293b"
VIZ_SUBTLE = "#64748b"
VIZ_GRID = "#e8edf3"
VIZ_AXIS = "#cbd5e1"


def apply_tufte_style(
    fig,
    title=None,
    subtitle=None,
    show_xgrid=False,
    show_ygrid=True,
    zero_y=False,
    show_legend=False,
    margin=None,
):
    """Apply Tufte/Few data-visualization principles: high data-ink ratio,
    subtle reference grids, clean baselines, direct hierarchy, no chartjunk."""
    title_cfg = None
    if title:
        full_title = (
            f"<b>{title}</b><br><span style='font-size:12px;color:{VIZ_SUBTLE};font-weight:400'>{subtitle}</span>"
            if subtitle
            else f"<b>{title}</b>"
        )
        title_cfg = {
            "text": full_title,
            "x": 0.0,
            "xanchor": "left",
            "font": {"size": 15, "color": "#0f172a"},
        }

    fig.update_layout(
        template="plotly_white",
        title=title_cfg,
        showlegend=show_legend,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"family": "Inter, Segoe UI, sans-serif", "color": VIZ_INK, "size": 12},
        margin=margin or {"l": 44, "r": 24, "t": 62 if subtitle else (46 if title else 24), "b": 42},
        hoverlabel={
            "bgcolor": "#0f172a",
            "bordercolor": "#0f172a",
            "font": {"family": "Inter, Segoe UI, sans-serif", "size": 12, "color": "#f8fafc"},
        },
        bargap=0.28,
    )
    fig.update_xaxes(
        showgrid=show_xgrid,
        gridcolor=VIZ_GRID,
        gridwidth=1,
        showline=True,
        linecolor=VIZ_AXIS,
        linewidth=1,
        ticks="",
        zeroline=False,
        tickfont={"color": VIZ_SUBTLE, "size": 11},
        title_font={"color": "#334155", "size": 12},
    )
    fig.update_yaxes(
        showgrid=show_ygrid,
        gridcolor=VIZ_GRID,
        gridwidth=1,
        showline=False,
        ticks="",
        zeroline=zero_y,
        zerolinecolor=VIZ_AXIS,
        zerolinewidth=1,
        rangemode="tozero" if zero_y else "normal",
        tickfont={"color": VIZ_SUBTLE, "size": 11},
        title_font={"color": "#334155", "size": 12},
    )
    return fig


def make_empty_figure(message):
    """Return a clean, themed Plotly placeholder figure with guidance text."""
    return {
        "data": [],
        "layout": {
            "template": "plotly_white",
            "paper_bgcolor": "rgba(0,0,0,0)",
            "plot_bgcolor": "rgba(0,0,0,0)",
            "xaxis": {"visible": False},
            "yaxis": {"visible": False},
            "margin": {"l": 20, "r": 20, "t": 20, "b": 20},
            "height": 340,
            "annotations": [
                {
                    "text": message,
                    "xref": "paper",
                    "yref": "paper",
                    "x": 0.5,
                    "y": 0.5,
                    "showarrow": False,
                    "font": {
                        "family": "Inter, Segoe UI, sans-serif",
                        "size": 14,
                        "color": "#64748b",
                    },
                }
            ],
        },
    }

app.layout = html.Div(
    id="main-container",
    className="app-shell",
    children=[
        dcc.Store(id="stored-data"),
        dcc.Download(id="download-comparison"),
        dcc.Download(id="download-merged"),
        dcc.Download(id="download-report"),
        dcc.Download(id="download-data"),
        dbc.Toast(
            "Your file has been exported successfully.",
            id="download-toast",
            header="Download Complete",
            is_open=False,
            dismissable=True,
            icon="success",
            duration=4000,
            className="sa-toast",
        ),
        html.Div(
            className="app-container",
            children=[
                # Header Banner
                html.Header(
                    className="sa-header",
                    children=[
                        html.Div(
                            className="sa-header-left",
                            children=[
                                html.Div("DE", className="sa-logo-mark"),
                                html.Div(
                                    children=[
                                        html.H1("Dataset Explorer", className="sa-title"),
                                        html.P(
                                            "Upload, explore, compare, merge, and visualize tabular datasets.",
                                            className="sa-subtitle",
                                        ),
                                    ]
                                ),
                            ],
                        ),
                        html.Div(
                            className="sa-header-badges",
                            children=[
                                html.Span("CSV & Excel", className="sa-badge"),
                                html.Span(f"Up to {_MAX_FILES} Datasets", className="sa-badge"),
                                html.Span("Interactive EDA", className="sa-badge sa-badge-accent"),
                                html.A(
                                    "Sign out",
                                    href="/logout",
                                    className="sa-badge sa-logout-link",
                                    style={"display": "inline-flex" if AUTH_ENABLED else "none"},
                                ),
                            ],
                        ),
                    ],
                ),
                # Guided 3-Step Workflow Strip
                html.Nav(
                    className="sa-stepper",
                    **{"aria-label": "Dashboard workflow steps"},
                    children=[
                        html.Div(
                            className="sa-step",
                            children=[
                                html.Span("1", className="sa-step-num"),
                                html.Div(
                                    children=[
                                        html.Div("Upload Data", className="sa-step-title"),
                                        html.Div(f"Add 1–{_MAX_FILES} CSV / Excel files", className="sa-step-desc"),
                                    ]
                                ),
                            ],
                        ),
                        html.Div(className="sa-step-divider"),
                        html.Div(
                            className="sa-step",
                            children=[
                                html.Span("2", className="sa-step-num"),
                                html.Div(
                                    children=[
                                        html.Div("Filter & Visualize", className="sa-step-title"),
                                        html.Div("Pick axes, chart type & filters", className="sa-step-desc"),
                                    ]
                                ),
                            ],
                        ),
                        html.Div(className="sa-step-divider"),
                        html.Div(
                            className="sa-step",
                            children=[
                                html.Span("3", className="sa-step-num"),
                                html.Div(
                                    children=[
                                        html.Div("Analyze & Export", className="sa-step-title"),
                                        html.Div("Compare, merge & download reports", className="sa-step-desc"),
                                    ]
                                ),
                            ],
                        ),
                    ],
                ),
                # Section 1: Data Sources & Upload
                html.Section(
                    className="sa-section",
                    children=[
                        html.Div(
                            className="sa-surface",
                            children=[
                                html.Div(
                                    className="sa-surface-header",
                                    children=[
                                        html.Div(
                                            children=[
                                                html.Span("DATA SOURCES", className="sa-eyebrow"),
                                                html.H2("Upload Datasets", className="sa-section-title"),
                                            ]
                                        ),
                                        html.Span(
                                            f"Hold Ctrl / Cmd to select up to {_MAX_FILES} files together",
                                            className="sa-helper-text",
                                        ),
                                    ],
                                ),
                                dcc.Upload(
                                    id="upload-data",
                                    className="sa-upload-wrapper",
                                    children=html.Div(
                                        className="sa-dropzone",
                                        children=[
                                            html.Div("+", className="sa-dropzone-icon"),
                                            html.Div(
                                                className="sa-dropzone-copy",
                                                children=[
                                                    html.Div(
                                                        [
                                                            "Drag and drop files here, or ",
                                                            html.A(f"browse to select up to {_MAX_FILES} CSV / Excel files"),
                                                        ],
                                                        className="sa-dropzone-title",
                                                    ),
                                                    html.Div(
                                                        "Supports .csv, .xlsx, and .xls files processed locally in memory",
                                                        className="sa-dropzone-meta",
                                                    ),
                                                ],
                                            ),
                                        ],
                                    ),
                                    multiple=True,
                                ),
                                html.Div(id="file-card", className="sa-file-cards"),
                            ],
                        ),
                    ],
                ),
                # Section 2: KPI Summary Row
                html.Div(id="kpi-cards", className="sa-kpi-wrapper"),
                # Section 3: Visualization & Filter Controls
                html.Section(
                    className="sa-section",
                    children=[
                        dbc.Card(
                            id="controls-card",
                            className="sa-surface sa-controls-card",
                            children=[
                                dbc.CardHeader(
                                    id="controls-header",
                                    className="sa-card-header",
                                    children=[
                                        html.Div(
                                            children=[
                                                html.Span("CONFIGURATION", className="sa-eyebrow"),
                                                html.H2("Visualization & Filter Controls", className="sa-section-title"),
                                            ]
                                        ),
                                    ],
                                ),
                                dbc.CardBody(
                                    className="sa-card-body",
                                    children=[
                                        dbc.Row(
                                            className="g-3",
                                            children=[
                                                dbc.Col(
                                                    [
                                                        html.Label("Dataset", htmlFor="file-select", className="sa-label"),
                                                        dcc.Dropdown(
                                                            id="file-select",
                                                            className="dashboard-dropdown",
                                                            placeholder="Select a dataset",
                                                        ),
                                                    ],
                                                    xs=12,
                                                    md=6,
                                                    lg=3,
                                                ),
                                                dbc.Col(
                                                    [
                                                        html.Label("X Axis", htmlFor="x-axis-dropdown", className="sa-label"),
                                                        dcc.Dropdown(
                                                            id="x-axis-dropdown",
                                                            className="dashboard-dropdown",
                                                            placeholder="Select X-axis column",
                                                        ),
                                                    ],
                                                    xs=12,
                                                    md=6,
                                                    lg=3,
                                                ),
                                                dbc.Col(
                                                    [
                                                        html.Label("Y Axis", htmlFor="y-axis-dropdown", className="sa-label"),
                                                        dcc.Dropdown(
                                                            id="y-axis-dropdown",
                                                            className="dashboard-dropdown",
                                                            placeholder="Select Y-axis column",
                                                        ),
                                                    ],
                                                    xs=12,
                                                    md=6,
                                                    lg=3,
                                                ),
                                                dbc.Col(
                                                    [
                                                        html.Label("Chart Type", htmlFor="chart-type-dropdown", className="sa-label"),
                                                        dcc.Dropdown(
                                                            id="chart-type-dropdown",
                                                            className="dashboard-dropdown",
                                                            options=[
                                                                {"label": "Scatter Plot", "value": "scatter"},
                                                                {"label": "Box Plot", "value": "box"},
                                                                {"label": "Bar Chart", "value": "bar"},
                                                                {"label": "Histogram", "value": "histogram"},
                                                                {"label": "Line Chart", "value": "line"},
                                                                {"label": "Pie Chart", "value": "pie"},
                                                            ],
                                                            placeholder="Choose chart type",
                                                        ),
                                                    ],
                                                    xs=12,
                                                    md=6,
                                                    lg=3,
                                                ),
                                            ],
                                        ),
                                        dbc.Row(
                                            className="g-3 mt-1 align-items-end",
                                            children=[
                                                dbc.Col(
                                                    [
                                                        html.Label("Filter Column", htmlFor="filter-column", className="sa-label"),
                                                        dcc.Dropdown(
                                                            id="filter-column",
                                                            className="dashboard-dropdown",
                                                            placeholder="Column (optional)",
                                                        ),
                                                    ],
                                                    xs=12,
                                                    md=4,
                                                    lg=3,
                                                ),
                                                dbc.Col(
                                                    [
                                                        html.Label("Operator", htmlFor="filter-operator", className="sa-label"),
                                                        dcc.Dropdown(
                                                            id="filter-operator",
                                                            className="dashboard-dropdown",
                                                            options=[
                                                                {"label": "Equals (=)", "value": "eq"},
                                                                {"label": "Not equals (!=)", "value": "ne"},
                                                                {"label": "Greater than (>)", "value": "gt"},
                                                                {"label": "Greater or equal (>=)", "value": "ge"},
                                                                {"label": "Less than (<)", "value": "lt"},
                                                                {"label": "Less or equal (<=)", "value": "le"},
                                                                {"label": "Contains", "value": "contains"},
                                                                {"label": "Starts with", "value": "startswith"},
                                                                {"label": "Is empty (null)", "value": "isnull"},
                                                                {"label": "Is not empty", "value": "notnull"},
                                                            ],
                                                            value="eq",
                                                            clearable=False,
                                                        ),
                                                    ],
                                                    xs=12,
                                                    md=4,
                                                    lg=2,
                                                ),
                                                dbc.Col(
                                                    [
                                                        html.Label("Filter Value", htmlFor="filter-value", className="sa-label"),
                                                        dcc.Input(
                                                            id="filter-value",
                                                            type="text",
                                                            className="sa-input",
                                                            placeholder="e.g., HR or 50000",
                                                        ),
                                                    ],
                                                    xs=12,
                                                    md=4,
                                                    lg=4,
                                                ),
                                                dbc.Col(
                                                    [
                                                        html.Button(
                                                            "Generate Correlation Heatmap",
                                                            id="heatmap-btn",
                                                            className="btn sa-btn sa-btn-primary w-100",
                                                        ),
                                                    ],
                                                    xs=12,
                                                    lg=3,
                                                ),
                                            ],
                                        ),
                                        html.Div(
                                            id="checklist-container",
                                            className="sa-columns-bar",
                                            children=[
                                                html.Span("Columns included in CSV export", className="sa-columns-label"),
                                                dcc.Checklist(
                                                    id="column-select",
                                                    options=[],
                                                    value=[],
                                                    inline=True,
                                                    className="sa-chip-checklist",
                                                ),
                                            ],
                                        ),
                                    ],
                                ),
                            ],
                        ),
                    ],
                ),
                # Section 4: Actions Toolbar & Preview
                html.Section(
                    className="sa-section",
                    children=[
                        html.Div(
                            className="dashboard-action-groups",
                            children=[
                                html.Div(
                                    className="dashboard-action-group",
                                    children=[
                                        html.H5("Data Quality", className="dashboard-action-title"),
                                        html.Div(
                                            className="dashboard-action-buttons",
                                            children=[
                                                html.Button(
                                                    "Show Duplicate Rows",
                                                    id="duplicate-btn",
                                                    className="dashboard-action-button dashboard-action-secondary",
                                                )
                                            ],
                                        ),
                                    ],
                                ),
                                html.Div(
                                    className="dashboard-action-group",
                                    children=[
                                        html.H5("Compare Datasets", className="dashboard-action-title"),
                                        html.Div(
                                            className="dashboard-action-buttons",
                                            children=[
                                                html.Button(
                                                    "Compare Files",
                                                    id="compare-btn",
                                                    className="dashboard-action-button dashboard-action-primary",
                                                ),
                                                html.Button(
                                                    "Common Columns",
                                                    id="common-btn",
                                                    className="dashboard-action-button dashboard-action-secondary",
                                                ),
                                                html.Button(
                                                    "Download Comparison",
                                                    id="download-comparison-btn",
                                                    className="dashboard-action-button dashboard-action-secondary",
                                                ),
                                            ],
                                        ),
                                    ],
                                ),
                                html.Div(
                                    className="dashboard-action-group",
                                    children=[
                                        html.H5("Merge & Export", className="dashboard-action-title"),
                                        html.Div(
                                            className="dashboard-action-buttons",
                                            children=[
                                                html.Button(
                                                    "Merge Files",
                                                    id="merge-btn",
                                                    className="dashboard-action-button dashboard-action-primary",
                                                ),
                                                html.Button(
                                                    "Download Merged CSV",
                                                    id="download-merged-btn",
                                                    className="dashboard-action-button dashboard-action-secondary",
                                                ),
                                            ],
                                        ),
                                    ],
                                ),
                            ],
                        ),
                        html.Div(id="preview-area", className="sa-dynamic-block"),
                        html.Div(id="duplicate-output", className="sa-dynamic-block"),
                    ],
                ),
                # Section 5: Data Analysis Workspace Tabs
                html.Section(
                    className="sa-section",
                    children=[
                        html.Div(
                            className="sa-section-heading-row",
                            children=[
                                html.Span("WORKSPACE", className="sa-eyebrow"),
                                html.H2("Data Analysis Workspace", className="sa-section-title"),
                            ],
                        ),
                        html.Div(
                            className="sa-tabs-shell",
                            children=[
                                dcc.Tabs(
                                    className="sa-tabs",
                                    parent_className="sa-tabs-parent",
                                    children=[
                                        dcc.Tab(
                                            label="Visualization",
                                            value="tab-visualization",
                                            className="sa-tab",
                                            selected_className="sa-tab sa-tab-selected",
                                            children=[
                                                html.Div(
                                                    className="sa-tab-content",
                                                    children=[
                                                        html.Div(id="summary-stats", className="sa-dynamic-block-flush"),
                                                        dbc.Row(
                                                            className="g-4 mt-1",
                                                            children=[
                                                                dbc.Col(
                                                                    dbc.Card(
                                                                        className="sa-surface sa-chart-card h-100",
                                                                        children=[
                                                                            dbc.CardHeader(
                                                                                className="sa-card-header-compact",
                                                                                children=[
                                                                                    html.H5("Chart Output", className="sa-card-title"),
                                                                                    html.Span("Interactive Plotly view", className="sa-helper-text"),
                                                                                ],
                                                                            ),
                                                                            dbc.CardBody(
                                                                                dcc.Loading(
                                                                                    type="circle",
                                                                                    color="#2563eb",
                                                                                    children=[
                                                                                        dcc.Graph(
                                                                                            id="output-graph",
                                                                                            figure=make_empty_figure("Upload a dataset, choose axes and a chart type to plot"),
                                                                                            config=GRAPH_CONFIG,
                                                                                        )
                                                                                    ],
                                                                                )
                                                                            ),
                                                                        ],
                                                                    ),
                                                                    xs=12,
                                                                    xl=7,
                                                                ),
                                                                dbc.Col(
                                                                    dbc.Card(
                                                                        className="sa-surface sa-chart-card h-100",
                                                                        children=[
                                                                            dbc.CardHeader(
                                                                                className="sa-card-header-compact",
                                                                                children=[
                                                                                    html.H5("Correlation Heatmap", className="sa-card-title"),
                                                                                    html.Span("Numeric columns", className="sa-helper-text"),
                                                                                ],
                                                                            ),
                                                                            dbc.CardBody(
                                                                                dcc.Loading(
                                                                                    type="circle",
                                                                                    color="#2563eb",
                                                                                    children=[
                                                                                        dcc.Graph(
                                                                                            id="heatmap-graph",
                                                                                            figure=make_empty_figure("Upload a dataset with 2+ numeric columns to view correlations"),
                                                                                            config=GRAPH_CONFIG,
                                                                                        )
                                                                                    ],
                                                                                )
                                                                            ),
                                                                        ],
                                                                    ),
                                                                    xs=12,
                                                                    xl=5,
                                                                ),
                                                            ],
                                                        ),
                                                    ],
                                                )
                                            ],
                                        ),
                                        dcc.Tab(
                                            label="Comparison",
                                            value="tab-comparison",
                                            className="sa-tab",
                                            selected_className="sa-tab sa-tab-selected",
                                            children=[
                                                html.Div(
                                                    className="sa-tab-content",
                                                    children=[
                                                        html.Div(id="comparison-output", className="sa-dynamic-block-flush"),
                                                        html.Div(id="common-columns-output", className="sa-dynamic-block"),
                                                    ],
                                                )
                                            ],
                                        ),
                                        dcc.Tab(
                                            label="Merge",
                                            value="tab-merge",
                                            className="sa-tab",
                                            selected_className="sa-tab sa-tab-selected",
                                            children=[
                                                html.Div(
                                                    className="sa-tab-content",
                                                    children=[
                                                        html.Div(
                                                            className="sa-merge-control mb-3",
                                                            children=[
                                                                html.Label("Join Column", htmlFor="merge-column", className="sa-label"),
                                                                dcc.Dropdown(
                                                                    id="merge-column",
                                                                    className="dashboard-dropdown",
                                                                    placeholder="Select common column to merge on",
                                                                ),
                                                            ],
                                                        ),
                                                        html.Div(id="merge-output"),
                                                    ],
                                                )
                                            ],
                                        ),
                                        dcc.Tab(
                                            label="Reports & Insights",
                                            value="tab-reports",
                                            className="sa-tab",
                                            selected_className="sa-tab sa-tab-selected",
                                            children=[
                                                html.Div(
                                                    className="sa-tab-content",
                                                    children=[
                                                        html.Div(
                                                            className="sa-reports-grid",
                                                            children=[
                                                                html.Div(id="overview-report", className="sa-report-slot"),
                                                                html.Div(id="quality-score", className="sa-report-slot"),
                                                                html.Div(id="insights-panel", className="sa-report-slot"),
                                                                html.Div(id="recommendation-panel", className="sa-report-slot"),
                                                                html.Div(id="quality-report", className="sa-report-slot"),
                                                                html.Div(id="outlier-report", className="sa-report-slot"),
                                                                html.Div(id="strong-correlations", className="sa-report-slot"),
                                                                html.Div(id="top-correlations", className="sa-report-slot"),
                                                                dbc.Card(
                                                                    className="sa-surface sa-chart-card sa-report-span-2",
                                                                    children=[
                                                                        dbc.CardHeader(
                                                                            className="sa-card-header-compact",
                                                                            children=[
                                                                                html.H5("Missing Values by Column", className="sa-card-title"),
                                                                                html.Span("Completeness breakdown", className="sa-helper-text"),
                                                                            ],
                                                                        ),
                                                                        dbc.CardBody(
                                                                            dcc.Graph(
                                                                                id="missing-chart",
                                                                                figure=make_empty_figure("Upload a dataset to view missing values by column"),
                                                                                config=GRAPH_CONFIG,
                                                                            )
                                                                        ),
                                                                    ],
                                                                ),
                                                            ],
                                                        ),
                                                        html.Div(
                                                            className="sa-surface sa-datatypes-bar mt-4",
                                                            children=[
                                                                html.Div(
                                                                    className="sa-card-header-compact",
                                                                    children=[
                                                                        html.Div(
                                                                            children=[
                                                                                html.H5("Column Schema", className="sa-card-title"),
                                                                                html.Span(
                                                                                    "Inspect inferred pandas data types for the selected dataset.",
                                                                                    className="sa-helper-text",
                                                                                ),
                                                                            ]
                                                                        ),
                                                                        html.Button(
                                                                            "Show Column Data Types",
                                                                            id="datatype-btn",
                                                                            className="btn sa-btn sa-btn-secondary",
                                                                        ),
                                                                    ],
                                                                ),
                                                                html.Div(id="datatype-output", className="p-3"),
                                                            ],
                                                        ),
                                                    ],
                                                )
                                            ],
                                        ),
                                    ],
                                )
                            ],
                        ),
                    ],
                ),
                # Section 6: Download Center
                html.Section(
                    className="sa-section",
                    children=[
                        html.Div(
                            className="sa-surface sa-download-card",
                            children=[
                                html.Div(
                                    className="sa-card-header",
                                    children=[
                                        html.Div(
                                            children=[
                                                html.Span("EXPORT", className="sa-eyebrow"),
                                                html.H2("Download Center", className="sa-section-title"),
                                            ]
                                        ),
                                        dbc.RadioItems(
                                            id="report-type",
                                            options=[
                                                {"label": "Report Only", "value": "report"},
                                                {"label": "Report + Dataset", "value": "full"},
                                            ],
                                            value="report",
                                            inline=True,
                                            className="sa-segmented-radio",
                                        ),
                                    ],
                                ),
                                dbc.Row(
                                    className="g-4 align-items-center sa-card-body",
                                    children=[
                                        dbc.Col(
                                            [
                                                html.Div("Include in Report", className="sa-label mb-2"),
                                                dbc.Checklist(
                                                    id="report-options",
                                                    options=[
                                                        {"label": "Dataset Overview", "value": "overview"},
                                                        {"label": "Data Quality Report", "value": "quality"},
                                                        {"label": "Original Dataset", "value": "dataset"},
                                                    ],
                                                    value=["overview", "quality"],
                                                    switch=True,
                                                    className="sa-switch-list",
                                                ),
                                            ],
                                            xs=12,
                                            lg=7,
                                        ),
                                        dbc.Col(
                                            html.Div(
                                                className="sa-download-actions",
                                                children=[
                                                    dbc.Button(
                                                        "Download Analysis Report",
                                                        id="download-report-btn",
                                                        className="sa-btn sa-btn-primary w-100",
                                                    ),
                                                    dbc.Button(
                                                        "Download Filtered CSV",
                                                        id="download-btn",
                                                        className="sa-btn sa-btn-outline w-100",
                                                    ),
                                                ],
                                            ),
                                            xs=12,
                                            lg=5,
                                        ),
                                    ],
                                ),
                            ],
                        ),
                    ],
                ),
                # Footer
                html.Footer(
                    className="sa-footer",
                    children=[
                        html.Div(
                            children=[
                                html.Strong("Dataset Explorer Dashboard"),
                                html.Span(" — Built with Dash, Plotly, Pandas & Bootstrap", className="sa-footer-muted"),
                            ]
                        ),
                        html.Div(
                            className="sa-footer-links",
                            children=[
                                html.A(
                                    "GitHub",
                                    href="https://github.com/saiswaraj2006",
                                    target="_blank",
                                    className="sa-footer-link",
                                ),
                                html.A(
                                    "LinkedIn",
                                    href="https://www.linkedin.com/in/sai-swaraj-7557ab3ba",
                                    target="_blank",
                                    className="sa-footer-link",
                                ),
                            ],
                        ),
                    ],
                ),
            ],
        ),
    ],
)
def parse_multiple(contents_list, content_hash=None):
    if not contents_list:
        return []
    sliced = contents_list[:_MAX_FILES]
    cache_key = _make_cache_key(content_hash or _hash_contents(sliced))
    cached = _df_cache_get(cache_key)
    if cached is not None:
        return cached

    dfs = []
    for content in sliced:
        if not isinstance(content, str) or "," not in content:
            dfs.append(pd.DataFrame())
            continue
        content_type, content_string = content.split(",", 1)
        try:
            decoded = base64.b64decode(content_string)
        except Exception:
            dfs.append(pd.DataFrame())
            continue
        df = None
        for encoding in ("utf-8-sig", "latin-1"):
            try:
                df = pd.read_csv(io.StringIO(decoded.decode(encoding)), low_memory=False)
                break
            except Exception:
                continue
        if df is None:
            try:
                df = pd.read_excel(io.BytesIO(decoded))
            except Exception:
                df = pd.DataFrame()
        del decoded
        dfs.append(df)

    _df_cache_set(cache_key, dfs)
    return dfs


def _load_with_key(stored_data, fallback_contents=None):
    """Resolve user-scoped token from LRU cache in O(1), with graceful miss recovery.
    If the entry expired (TTL), was evicted, or the server restarted, transparently
    re-parses fallback_contents when supplied.
    """
    if not stored_data:
        if fallback_contents:
            sliced = fallback_contents[:_MAX_FILES]
            key = _make_cache_key(_hash_contents(sliced))
            return key, parse_multiple(sliced)
        return None, []
    if isinstance(stored_data, dict) and "key" in stored_data:
        content_hash = stored_data["key"]
        key = _make_cache_key(content_hash)
        dfs = _df_cache_get(key)
        if dfs is not None:
            return key, dfs
        if fallback_contents:
            logger.info("Cache miss for session entry; re-hydrating from uploaded contents.")
            dfs = parse_multiple(fallback_contents)
            return _make_cache_key(_hash_contents(fallback_contents[:_MAX_FILES])), dfs
        logger.debug("Cache miss with no fallback contents available.")
        return key, []
    if isinstance(stored_data, list):
        dfs = [
            pd.read_json(io.StringIO(data), orient="split")
            for data in stored_data
        ]
        return None, dfs
    return None, []


def load_stored_data(stored_data):
    _, dfs = _load_with_key(stored_data)
    return dfs


def apply_structured_filter(df, col, op, raw_value):
    """Apply a safe vectorized pandas filter without eval/query."""
    if not col or col not in df.columns:
        return df, None

    op = op or "eq"
    series = df[col]

    if op == "isnull":
        return df[series.isna()], None
    if op == "notnull":
        return df[series.notna()], None

    if raw_value is None or str(raw_value).strip() == "":
        return df, None

    val_str = str(raw_value).strip()

    if op in ("contains", "startswith"):
        text_series = series.astype(str)
        if op == "contains":
            mask = series.notna() & text_series.str.contains(val_str, case=False, na=False, regex=False)
        else:
            mask = series.notna() & text_series.str.lower().str.startswith(val_str.lower(), na=False)
        return df[mask], None

    if op in ("gt", "ge", "lt", "le"):
        try:
            num_val = float(val_str)
        except ValueError:
            return df, f"Enter a numeric value for '{col}' when using '{op}'."
        numeric_series = pd.to_numeric(series, errors="coerce")
        if op == "gt":
            mask = numeric_series > num_val
        elif op == "ge":
            mask = numeric_series >= num_val
        elif op == "lt":
            mask = numeric_series < num_val
        else:
            mask = numeric_series <= num_val
        return df[mask.fillna(False)], None

    # Equality / inequality (handles numeric and string columns safely)
    if pd.api.types.is_numeric_dtype(series):
        try:
            num_val = float(val_str)
        except ValueError:
            return df, f"Column '{col}' is numeric; enter a number to compare."
        mask = (series == num_val) if op == "eq" else (series != num_val)
        return df[mask.fillna(op == "ne")], None

    text_series = series.astype(str)
    mask = series.notna() & (text_series == val_str)
    if op == "ne":
        mask = ~mask
    return df[mask], None
@app.callback(
    Output("kpi-cards", "children"),
    Input("file-select", "value"),
    Input("stored-data", "data"),
    prevent_initial_call=True
)
def update_kpis(selected_file, stored_data):

    cache_key, dfs = _load_with_key(stored_data)

    if not dfs:
        return ""

    idx = selected_file if selected_file is not None else 0

    if idx >= len(dfs):
        idx = 0

    st = _get_dataset_stats(cache_key, idx, dfs[idx])
    missing_pct = st["missing_pct"]
    score = st["score"]
    df = dfs[idx]
    return dbc.Row(
        className="g-3",
        children=[
            dbc.Col(
                html.Div(
                    className="sa-kpi-card sa-kpi-blue",
                    children=[
                        html.Div("Total Rows", className="sa-kpi-label"),
                        html.Div(f"{len(df):,}", className="sa-kpi-value"),
                        html.Div("Records in selected dataset", className="sa-kpi-meta"),
                    ],
                ),
                xs=6,
                lg=3,
            ),
            dbc.Col(
                html.Div(
                    className="sa-kpi-card sa-kpi-emerald",
                    children=[
                        html.Div("Columns", className="sa-kpi-label"),
                        html.Div(f"{len(df.columns):,}", className="sa-kpi-value"),
                        html.Div("Features / fields", className="sa-kpi-meta"),
                    ],
                ),
                xs=6,
                lg=3,
            ),
            dbc.Col(
                html.Div(
                    className="sa-kpi-card sa-kpi-amber",
                    children=[
                        html.Div("Missing Values", className="sa-kpi-label"),
                        html.Div(f"{missing_pct}%", className="sa-kpi-value"),
                        html.Div("Share of empty cells", className="sa-kpi-meta"),
                    ],
                ),
                xs=6,
                lg=3,
            ),
            dbc.Col(
                html.Div(
                    className="sa-kpi-card sa-kpi-violet",
                    children=[
                        html.Div("Quality Score", className="sa-kpi-label"),
                        html.Div(f"{score}/100", className="sa-kpi-value"),
                        html.Div("Completeness & uniqueness", className="sa-kpi-meta"),
                    ],
                ),
                xs=6,
                lg=3,
            ),
        ],
    )
#smart Recommendation 
'''
example ⇓
-> Dataset contains 12 duplicate rows
->Salary has 25 missing values
->Age and Experience are highly correlated
->consider cleaning missing values before analysis'''
@app.callback(
    Output("recommendation-panel", "children"),
    Input("file-select", "value"),
    Input("stored-data", "data"),
    prevent_initial_call=True
)
def recommendations(selected_file, stored_data):

    cache_key, dfs = _load_with_key(stored_data)

    if not dfs:
        return ""
    idx = selected_file if selected_file is not None else 0
    if idx >= len(dfs):
        idx = 0
    st = _get_dataset_stats(cache_key, idx, dfs[idx])
    recommendations = []
    missing = st["missing_total"]
    if missing > 0:
        recommendations.append(
            html.Li(
                f"Dataset contains {missing:,} missing values. Consider imputation or dropping incomplete rows.",
                className="sa-list-item",
            )
        )
    duplicates = st["dup_total"]

    if duplicates > 0:
        recommendations.append(
            html.Li(
                f"Dataset contains {duplicates:,} duplicate rows that may skew summary statistics.",
                className="sa-list-item",
            )
        )
    if st["cols"] > 20:
        recommendations.append(
            html.Li(
                "High column count detected. Focus on key features when visualizing or correlating.",
                className="sa-list-item",
            )
        )
    if not recommendations:
        recommendations.append(
            html.Li(
                "No data quality issues detected. Dataset looks clean and ready for analysis.",
                className="sa-list-item",
            )
        )
    return dbc.Card(
        className="sa-surface sa-info-card h-100",
        children=[
            dbc.CardHeader(
                className="sa-card-header-compact",
                children=[html.H5("Smart Recommendations", className="sa-card-title")],
            ),
            dbc.CardBody(html.Ul(recommendations, className="sa-clean-list")),
        ],
    )
@app.callback(
    Output("insights-panel", "children"),
    Input("file-select", "value"),
    Input("stored-data", "data"),
    prevent_initial_call=True
)
def dataset_insights(selected_file, stored_data):
    cache_key, dfs = _load_with_key(stored_data)
    if not dfs:
        return ""
    idx = selected_file if selected_file is not None else 0
    if idx >= len(dfs):
        idx = 0
    df = dfs[idx]
    if df.empty:
        return dbc.Alert(
            "Dataset is empty.",
            color="warning"
        )

    st = _get_dataset_stats(cache_key, idx, df)
    missing_series = st["missing_by_col"]
    missing_col = missing_series.idxmax() if len(missing_series) else "N/A"
    missing_count = int(missing_series.max()) if len(missing_series) else 0
    numeric_cols = st["num_count"]
    categorical_cols = st["cat_count"]
    return dbc.Card(
        className="sa-surface sa-info-card h-100",
        children=[
            dbc.CardHeader(
                className="sa-card-header-compact",
                children=[html.H5("Dataset Insights", className="sa-card-title")],
            ),
            dbc.CardBody(
                html.Div(
                    className="sa-stat-rows",
                    children=[
                        html.Div([html.Span("Most missing column", className="sa-stat-key"), html.Span(f"{missing_col} ({missing_count:,})", className="sa-stat-val")], className="sa-stat-row"),
                        html.Div([html.Span("Numeric columns", className="sa-stat-key"), html.Span(f"{numeric_cols}", className="sa-stat-val")], className="sa-stat-row"),
                        html.Div([html.Span("Categorical columns", className="sa-stat-key"), html.Span(f"{categorical_cols}", className="sa-stat-val")], className="sa-stat-row"),
                        html.Div([html.Span("Total rows", className="sa-stat-key"), html.Span(f"{len(df):,}", className="sa-stat-val")], className="sa-stat-row"),
                    ],
                )
            ),
        ],
    )
# Helper function to parse uploaded file
@app.callback(
    [Output("merge-column", "options"),
     Output("merge-column", "value")],
    Input("stored-data", "data"),
    prevent_initial_call=True
)
def update_merge_columns(stored_data):
    if stored_data is None:
        return [], None

    dfs = load_stored_data(stored_data)

    if len(dfs) < 2:
        return [], None

    common = _intersect_columns(dfs)
    logger.debug("Common columns detected across %d files: %s", len(dfs), common)
    options = [{"label": col, "value": col} for col in common]
    default_value = common[0] if common else None

    return options, default_value
@app.callback(
    Output("strong-correlations", "children"),
    Input("file-select", "value"),
    Input("stored-data", "data"),
    prevent_initial_call=True
)
def strong_correlations(selected_file, stored_data):
    cache_key, dfs = _load_with_key(stored_data)
    if not dfs:
        return ""
    idx = selected_file if selected_file is not None else 0
    if idx >= len(dfs):
        idx = 0

    bundle = _get_corr_bundle(cache_key, idx, dfs[idx])
    if bundle["total_numeric"] < 2:
        return ""
    if bundle["corr"].empty:
        return dbc.Alert(
            "No valid active numeric columns found (all constant or empty).",
            color="info"
        )
    pairs = [p for p in bundle["pairs"] if abs(p[2]) >= 0.75]
    if not pairs:
        return dbc.Card(
            className="sa-surface sa-info-card",
            children=[
                dbc.CardHeader(
                    className="sa-card-header-compact",
                    children=[html.H5("Strong Correlations", className="sa-card-title"), html.Span("|r| ≥ 0.75", className="sa-badge")],
                ),
                dbc.CardBody(html.P("No strong correlations (|r| ≥ 0.75) detected in this dataset.", className="sa-helper-text mb-0")),
            ],
        )
    results = [
        html.Div(
            className="sa-corr-row",
            children=[
                html.Div(
                    className="sa-corr-labels",
                    children=[
                        html.Span(f"{col1} ↔ {col2}", className="sa-corr-pair"),
                        html.Span(
                            f"{val:+.2f}",
                            className=f"sa-corr-val {'sa-corr-pos' if val >= 0 else 'sa-corr-neg'}",
                        ),
                    ],
                ),
                html.Div(
                    className="sa-bar-track",
                    children=[
                        html.Div(
                            className=f"sa-bar-fill {'sa-bar-pos' if val >= 0 else 'sa-bar-neg'}",
                            style={"width": f"{min(100, int(round(abs(val) * 100)))}%"},
                        )
                    ],
                ),
            ],
        )
        for col1, col2, val in pairs[:6]
    ]
    notes = []
    if bundle["capped"]:
        notes.append(f"top {_MAX_HEATMAP_COLS} highest-variance of {bundle['active_numeric']} active numeric columns")
    if bundle["dropped_constant"]:
        notes.append(f"excluded {bundle['dropped_constant']} constant/empty column(s)")
    body_children = []
    if notes:
        body_children.append(
            html.Small(
                "Analysis uses " + "; ".join(notes) + ".",
                className="sa-helper-text d-block mb-2",
            )
        )
    body_children.append(html.Div(results, className="sa-corr-list"))
    return dbc.Card(
        className="sa-surface sa-info-card",
        children=[
            dbc.CardHeader(
                className="sa-card-header-compact",
                children=[
                    html.H5("Strong Correlations", className="sa-card-title"),
                    html.Span(f"{len(pairs)} found · |r| ≥ 0.75", className="sa-badge sa-badge-accent"),
                ],
            ),
            dbc.CardBody(body_children),
        ],
    )
@app.callback(
    [Output("download-comparison", "data"),
     Output("download-toast", "is_open", allow_duplicate=True)],
    Input("download-comparison-btn", "n_clicks"),
    State("stored-data", "data"),
    State("upload-data", "filename"),
    prevent_initial_call=True
)
def download_comparison(n_clicks, stored_data, filenames):
    if stored_data is None or not filenames or len(filenames) < 2:
        return None, no_update
    cache_key, dfs = _load_with_key(stored_data)
    if len(dfs) < 2:
        return None, no_update
    names = _disambiguate_names(filenames[:len(dfs)])
    comparison = pd.DataFrame(_comparison_rows(cache_key, dfs, names))

    return dcc.send_data_frame(
        comparison.to_csv,
        "comparison_report.csv",
        index=False
    ), True
@app.callback(
    Output("missing-chart", "figure"),
    Input("file-select", "value"),
    Input("stored-data", "data"),
    prevent_initial_call=True
)
def missing_values_chart(selected_file, stored_data):

    dfs = load_stored_data(stored_data)
    if not dfs:
        return make_empty_figure("Upload a dataset to view missing values by column")

    idx = selected_file if selected_file is not None else 0

    if idx >= len(dfs):
        idx = 0

    df = dfs[idx]

    missing = df.isnull().sum()
    total_rows = max(len(df), 1)
    missing_df = (
        pd.DataFrame({
            "Column": missing.index.astype(str),
            "Missing": missing.values.astype(int),
        })
        .assign(Pct=lambda d: (d["Missing"] / total_rows) * 100.0)
        .sort_values("Missing", ascending=True)
    )
    total_missing = int(missing_df["Missing"].sum())
    if total_missing == 0:
        return make_empty_figure("No missing values detected — all columns are 100% complete")

    # Semantic color encoding: brick red (>20%), amber (5-20%), slate (>0% & <5%), neutral (0)
    bar_colors = [
        "#b91c1c" if pct >= 20 else "#d97706" if pct >= 5 else "#64748b" if cnt > 0 else "#e2e8f0"
        for cnt, pct in zip(missing_df["Missing"], missing_df["Pct"])
    ]
    labels = [f"{cnt:,} ({pct:.1f}%)" if cnt > 0 else "0" for cnt, pct in zip(missing_df["Missing"], missing_df["Pct"])]

    fig = px.bar(
        missing_df,
        x="Missing",
        y="Column",
        orientation="h",
        text=labels,
        labels={"Missing": "Missing cells", "Column": ""},
    )
    fig.update_traces(
        marker_color=bar_colors,
        marker_line_width=0,
        textposition="outside",
        cliponaxis=False,
        textfont={"size": 11, "color": VIZ_SUBTLE},
        hovertemplate="<b>%{y}</b><br>Missing: %{x:,}<extra></extra>",
    )
    fig = apply_tufte_style(
        fig,
        title="Missing Values by Column",
        subtitle=f"{total_missing:,} missing cells total · Red ≥ 20%  ·  Amber 5–20%  ·  Slate < 5%",
        show_xgrid=True,
        show_ygrid=False,
        margin={"l": 120, "r": 76, "t": 62, "b": 40},
    )
    fig.update_xaxes(rangemode="tozero", showline=False, zeroline=True, zerolinecolor=VIZ_AXIS)
    fig.update_yaxes(showline=True, linecolor=VIZ_AXIS, linewidth=1)
    fig.update_layout(height=max(260, min(560, 42 * len(missing_df) + 100)))

    return fig
@app.callback(
    Output("outlier-report", "children"),
    Input("file-select", "value"),
    Input("stored-data", "data"),
    prevent_initial_call=True
)
def outlier_report(selected_file, stored_data):

    dfs = load_stored_data(stored_data)
    if not dfs:
        return ""

    idx = selected_file if selected_file is not None else 0

    if idx >= len(dfs):
        idx = 0

    df = dfs[idx]

    numeric_cols = df.select_dtypes(
        include="number"
    ).columns

    report = []
    total_rows = max(len(df), 1)
    total_outliers = 0

    for col in numeric_cols:
        Q1 = df[col].quantile(0.25)
        Q3 = df[col].quantile(0.75)
        IQR = Q3 - Q1
        lower = Q1 - 1.5 * IQR
        upper = Q3 + 1.5 * IQR
        count = int(((df[col] < lower) | (df[col] > upper)).sum())
        total_outliers += count
        pct = (count / total_rows) * 100.0
        severity = "clean" if count == 0 else ("warn" if pct < 5 else "high")
        report.append(
            html.Div(
                className="sa-corr-row",
                children=[
                    html.Div(
                        className="sa-corr-labels",
                        children=[
                            html.Span(col, className="sa-corr-pair"),
                            html.Span(
                                f"{count:,} ({pct:.1f}%)" if count > 0 else "0 clean",
                                className=f"sa-outlier-pill sa-outlier-{severity}",
                            ),
                        ],
                    ),
                    html.Div(
                        className="sa-bar-track",
                        children=[
                            html.Div(
                                className=f"sa-bar-fill sa-bar-outlier-{severity}",
                                style={"width": f"{min(100, int(round(pct * 4))) if count > 0 else 0}%"},
                            )
                        ],
                    ),
                ],
            )
        )
    return dbc.Card(
        className="sa-surface sa-info-card",
        children=[
            dbc.CardHeader(
                className="sa-card-header-compact",
                children=[
                    html.H5("Outlier Report (IQR)", className="sa-card-title"),
                    html.Span(
                        f"{total_outliers:,} total" if total_outliers > 0 else "All clean",
                        className=f"sa-status-badge {'sa-status-success' if total_outliers == 0 else 'sa-status-warning'}",
                    ),
                ],
            ),
            dbc.CardBody(
                html.Div(report, className="sa-corr-list")
                if report
                else html.P("No numeric columns found for outlier detection.", className="sa-helper-text mb-0")
            ),
        ],
    )
@app.callback(
    Output("top-correlations", "children"),
    Input("file-select", "value"),
    Input("stored-data", "data"),
    prevent_initial_call=True
)
def top_correlations(selected_file, stored_data):
    cache_key, dfs = _load_with_key(stored_data)
    if not dfs:
        return ""
    idx = selected_file if selected_file is not None else 0
    if idx >= len(dfs):
        idx = 0

    bundle = _get_corr_bundle(cache_key, idx, dfs[idx])
    if bundle["total_numeric"] < 2:
        return ""
    pairs = bundle["pairs"]
    if not pairs:
        return dbc.Alert(
            "No valid correlations found (constant or empty columns excluded).",
            color="info"
        )

    top = [
        html.Div(
            className="sa-corr-row",
            children=[
                html.Div(
                    className="sa-corr-labels",
                    children=[
                        html.Span(f"{c1} ↔ {c2}", className="sa-corr-pair"),
                        html.Span(
                            f"{val:+.2f}",
                            className=f"sa-corr-val {'sa-corr-pos' if val >= 0 else 'sa-corr-neg'}",
                        ),
                    ],
                ),
                html.Div(
                    className="sa-bar-track",
                    children=[
                        html.Div(
                            className=f"sa-bar-fill {'sa-bar-pos' if val >= 0 else 'sa-bar-neg'}",
                            style={"width": f"{min(100, int(round(abs(val) * 100)))}%"},
                        )
                    ],
                ),
            ],
        )
        for c1, c2, val in pairs[:5]
    ]
    notes = []
    if bundle["capped"]:
        notes.append(f"top {_MAX_HEATMAP_COLS} highest-variance of {bundle['active_numeric']} active numeric columns")
    if bundle["dropped_constant"]:
        notes.append(f"excluded {bundle['dropped_constant']} constant/empty column(s)")
    body_children = []
    if notes:
        body_children.append(
            html.Small(
                "Analysis uses " + "; ".join(notes) + ".",
                className="sa-helper-text d-block mb-2",
            )
        )
    body_children.append(html.Div(top, className="sa-corr-list"))
    return dbc.Card(
        className="sa-surface sa-info-card",
        children=[
            dbc.CardHeader(
                className="sa-card-header-compact",
                children=[
                    html.H5("Top Correlations", className="sa-card-title"),
                    html.Span(f"Top {min(5, len(pairs))} pairs", className="sa-badge"),
                ],
            ),
            dbc.CardBody(body_children),
        ],
    )
@app.callback(
    Output("merge-output", "children"),
    Input("merge-btn", "n_clicks"),
    State("stored-data", "data"),
    State("merge-column", "value"),
    prevent_initial_call=True
)
def merge_files(n_clicks, stored_data, merge_col):

    if stored_data is None:
        return dbc.Alert("Upload at least 2 files first.", color="warning")

    if merge_col is None:
        return dbc.Alert("Select a join column above before merging.", color="info")

    cache_key, dfs = _load_with_key(stored_data)

    if len(dfs) < 2:
        return dbc.Alert("Please upload at least 2 datasets to merge.", color="warning")

    missing_in = [i + 1 for i, d in enumerate(dfs) if merge_col not in d.columns]
    if missing_in:
        return dbc.Alert(
            f"Column '{merge_col}' is missing in dataset(s): {missing_in}.",
            color="warning"
        )

    merged, merge_error = _get_merged(cache_key, dfs, merge_col, how="inner")
    if merge_error:
        return dbc.Alert(
            f"Could not merge {len(dfs)} datasets on '{merge_col}': {merge_error}",
            color="danger"
        )
    return dbc.Card(
        className="sa-surface sa-info-card",
        children=[
            dbc.CardHeader(
                className="sa-card-header-compact",
                children=[
                    html.H5("Merged Dataset", className="sa-card-title"),
                    html.Span(f"{len(merged):,} rows × {len(merged.columns):,} columns", className="sa-badge"),
                ],
            ),
            dbc.CardBody(
                dash_table.DataTable(
                    data=merged.head().to_dict("records"),
                    columns=[{"name": c, "id": c} for c in merged.columns],
                    page_size=10,
                    style_table=TABLE_STYLE_TABLE,
                    style_header=TABLE_STYLE_HEADER,
                    style_cell=TABLE_STYLE_CELL,
                    style_data_conditional=TABLE_STYLE_DATA_CONDITIONAL,
                )
            ),
        ],
    )
@app.callback(
    Output("overview-report", "children"),
    Input("file-select", "value"),
    Input("stored-data", "data"),
    prevent_initial_call=True
)
def dataset_overview(selected_file, stored_data):
    cache_key, dfs = _load_with_key(stored_data)
    if not dfs:
        return ""
    idx = selected_file if selected_file is not None else 0
    if idx >= len(dfs):
        idx = 0
    df = dfs[idx]
    st = _get_dataset_stats(cache_key, idx, df)
    return dbc.Card(
        className="sa-surface sa-info-card h-100",
        children=[
            dbc.CardHeader(
                className="sa-card-header-compact",
                children=[
                    html.H5("Dataset Overview", className="sa-card-title"),
                    html.Span(pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"), className="sa-helper-text"),
                ],
            ),
            dbc.CardBody(
                html.Div(
                    className="sa-stat-rows",
                    children=[
                        html.Div([html.Span("Rows", className="sa-stat-key"), html.Span(f"{st['rows']:,}", className="sa-stat-val")], className="sa-stat-row"),
                        html.Div([html.Span("Columns", className="sa-stat-key"), html.Span(f"{st['cols']:,}", className="sa-stat-val")], className="sa-stat-row"),
                        html.Div([html.Span("Missing values", className="sa-stat-key"), html.Span(f"{st['missing_total']:,}", className="sa-stat-val")], className="sa-stat-row"),
                        html.Div([html.Span("Duplicate rows", className="sa-stat-key"), html.Span(f"{st['dup_total']:,}", className="sa-stat-val")], className="sa-stat-row"),
                        html.Div([html.Span("Memory usage", className="sa-stat-key"), html.Span(f"{st['mem_mb']:.2f} MB", className="sa-stat-val")], className="sa-stat-row"),
                        html.Div([html.Span("Numeric columns", className="sa-stat-key"), html.Span(f"{st['num_count']}", className="sa-stat-val")], className="sa-stat-row"),
                        html.Div([html.Span("Categorical columns", className="sa-stat-key"), html.Span(f"{st['cat_count']}", className="sa-stat-val")], className="sa-stat-row"),
                    ],
                )
            ),
        ],
    )
@app.callback(
    [Output("filter-value", "disabled"),
     Output("filter-value", "placeholder")],
    Input("filter-operator", "value"),
)
def toggle_filter_value(filter_op):
    if filter_op in ("isnull", "notnull"):
        return True, "No value needed for null check"
    if filter_op in ("gt", "ge", "lt", "le"):
        return False, "Enter a numeric value (e.g., 50000)"
    return False, "e.g., HR or 50000"


#callback for table+graph
@app.callback(
    [Output("file-select","options"),
     Output("x-axis-dropdown", "options"),
     Output("y-axis-dropdown", "options"),
     Output("filter-column", "options"),
     Output("output-graph","figure"),
     Output("column-select", "options"),
     Output("column-select", "value"),
     Output("summary-stats","children")
     ],
    [Input("stored-data", "data"),
     Input("file-select","value"),
     Input("x-axis-dropdown", "value"),
     Input("y-axis-dropdown", "value"),
     Input("chart-type-dropdown", "value"),
     Input("filter-column", "value"),
     Input("filter-operator", "value"),
     Input("filter-value", "value"),
    ],
    State("upload-data","filename"),
    prevent_initial_call=True
)
def update_dashboard(stored_data, selected_file, x_col, y_col, chart_type, filter_col, filter_op, filter_val, filenames):
    if stored_data is None:
        return [], [], [], [], make_empty_figure("Upload a dataset, choose axes and a chart type to plot"), [], [], ""
    dfs = load_stored_data(stored_data)
    if not dfs:
        return [], [], [], [], make_empty_figure("Could not read uploaded dataset"), [], [], ""
    # Decide which file to use: dropdown or card click
    idx = selected_file if selected_file is not None else 0
    if idx>=len(dfs):
        idx=0
    df = dfs[idx]
    total_rows = len(df)
    # Apply safe structured filter
    filter_active = bool(filter_col and filter_col in df.columns and (
        filter_op in ("isnull", "notnull") or (filter_val is not None and str(filter_val).strip() != "")
    ))
    df, filter_error = apply_structured_filter(df, filter_col, filter_op, filter_val)
    # Dropdown options
    if filenames is None:
        filenames = []
    display_names = _disambiguate_names(filenames[:_MAX_FILES])
    file_options = [
        {"label": name, "value": i}
        for i, name in enumerate(display_names)
    ]
    axis_options = [
        {"label": col, "value": col}
        for col in df.columns
    ]
    all_options = [
        {"label": col, "value": col}
        for col in df.columns
    ]
    valid_x = x_col if (x_col and x_col in df.columns) else None
    valid_y = y_col if (y_col and y_col in df.columns) else None
    # Graph
    fig = None
    chart_hint = None

    if not chart_type:
        chart_hint = "Select a chart type to render your visualization"
    elif df.empty:
        chart_hint = "No rows match the current filter"
    elif chart_type in ("histogram", "pie"):
        if not valid_x:
            chart_hint = "Select an X-axis column for this chart"
        elif chart_type == "histogram":
            fig = px.histogram(df, x=valid_x, color_discrete_sequence=["#3b6998"])
            fig.update_traces(
                marker_line_color="#ffffff",
                marker_line_width=1,
                opacity=0.92,
                hovertemplate=f"<b>{valid_x}</b>: %{{x}}<br>Count: %{{y:,}}<extra></extra>",
            )
            median_val = pd.to_numeric(df[valid_x], errors="coerce").median() if pd.api.types.is_numeric_dtype(df[valid_x]) else None
            if median_val is not None and pd.notna(median_val):
                fig.add_vline(
                    x=median_val,
                    line_dash="dash",
                    line_color="#b45309",
                    line_width=1.6,
                    annotation_text=f"Median: {median_val:,.2f}",
                    annotation_position="top right",
                    annotation_font={"size": 11, "color": "#b45309"},
                )
            fig = apply_tufte_style(
                fig,
                title=f"Distribution of {valid_x}",
                subtitle="Frequency histogram with white bin separators · drag to zoom",
                zero_y=True,
            )
            fig.update_yaxes(title_text="Count")
            fig.update_layout(bargap=0.04, hovermode="x unified")
        else:
            # Donut chart with top-7 rollup + "Other" and direct labeling (Okabe-Ito palette)
            counts = df[valid_x].astype(str).value_counts()
            max_slices = 7
            if len(counts) > max_slices:
                top_counts = counts.iloc[:max_slices]
                other_total = counts.iloc[max_slices:].sum()
                pie_df = pd.DataFrame({
                    valid_x: list(top_counts.index) + ["Other"],
                    "Count": list(top_counts.values) + [other_total],
                })
                pie_sub = f"Top {max_slices} categories shown; {len(counts) - max_slices} grouped into Other"
            else:
                pie_df = pd.DataFrame({valid_x: counts.index, "Count": counts.values})
                pie_sub = f"{len(counts)} categories · hover slices for exact counts"
            fig = px.pie(
                pie_df,
                names=valid_x,
                values="Count",
                hole=0.48,
                color_discrete_sequence=OKABE_ITO,
            )
            fig.update_traces(
                textposition="outside",
                textinfo="label+percent",
                textfont={"size": 11.5, "color": "#334155"},
                marker={"line": {"color": "#ffffff", "width": 2}},
                pull=[0.025 if i == 0 else 0 for i in range(len(pie_df))],
                sort=False,
                hovertemplate="<b>%{label}</b><br>Count: %{value:,} (%{percent})<extra></extra>",
            )
            fig = apply_tufte_style(
                fig,
                title=f"Composition of {valid_x}",
                subtitle=pie_sub,
                show_xgrid=False,
                show_ygrid=False,
                show_legend=False,
                margin={"l": 24, "r": 24, "t": 68, "b": 28},
            )
            fig.update_xaxes(visible=False)
            fig.update_yaxes(visible=False)
    elif not valid_x or not valid_y:
        chart_hint = "Select both X-axis and Y-axis columns for this chart type"
    elif chart_type == "scatter":
        if (
            pd.api.types.is_numeric_dtype(df[valid_x])
            and pd.api.types.is_numeric_dtype(df[valid_y])
        ):
            plot_df = df[[valid_x, valid_y]] if valid_x != valid_y else pd.DataFrame({valid_x: df[valid_x], "_y": df[valid_y]})
            y_key = valid_y if valid_x != valid_y else "_y"
            total_pts = len(plot_df)
            sampled = False
            if total_pts > _MAX_SCATTER_POINTS:
                plot_df = plot_df.sample(n=_MAX_SCATTER_POINTS, random_state=42)
                sampled = True
            use_webgl = len(plot_df) > _WEBGL_THRESHOLD
            fig = px.scatter(
                plot_df,
                x=valid_x,
                y=y_key,
                labels={"_y": valid_y} if y_key == "_y" else None,
                color_discrete_sequence=["#0f766e"],
                render_mode="webgl" if use_webgl else "svg",
            )
            fig.update_traces(
                marker={
                    "size": 5 if use_webgl else 7,
                    "opacity": 0.55 if use_webgl else 0.68,
                    "line": {"width": 0 if use_webgl else 0.6, "color": "#ffffff"},
                },
                hovertemplate=f"<b>{valid_x}</b>: %{{x}}<br><b>{valid_y}</b>: %{{y}}<extra></extra>",
            )
            sub = (
                f"Sampled {_MAX_SCATTER_POINTS:,} of {total_pts:,} rows (WebGL accelerated)"
                if sampled
                else f"{total_pts:,} observations · {'WebGL accelerated · ' if use_webgl else ''}drag to box-zoom, +/- to zoom"
            )
            fig = apply_tufte_style(
                fig,
                title=f"{valid_y} vs. {valid_x}",
                subtitle=sub,
                show_xgrid=True,
                show_ygrid=True,
            )
            fig.update_layout(hovermode="closest")
        else:
            chart_hint = "Scatter plot requires numeric X and Y columns"
    elif chart_type == "box":
        x_is_num = pd.api.types.is_numeric_dtype(df[valid_x])
        y_is_num = pd.api.types.is_numeric_dtype(df[valid_y])
        is_horizontal = x_is_num and not y_is_num
        cat_col = valid_y if is_horizontal else (valid_x if (y_is_num and not x_is_num) else None)
        use_color = bool(cat_col and df[cat_col].nunique(dropna=True) <= 8)
        fig = px.box(
            df,
            x=valid_x,
            y=valid_y,
            color=cat_col if use_color else None,
            orientation="h" if is_horizontal else "v",
            color_discrete_sequence=OKABE_ITO if use_color else ["#5b5f97"],
            points="outliers",
        )
        fig.update_traces(
            line={"width": 1.5},
            marker={"size": 4, "opacity": 0.65},
            boxmean=False,
        )
        fig = apply_tufte_style(
            fig,
            title=f"Distribution of {valid_x} by {valid_y}" if is_horizontal else f"Distribution of {valid_y} by {valid_x}",
            subtitle="Hover a box for unified quartiles & min/max · outlier dots shown",
            show_xgrid=is_horizontal,
            show_ygrid=not is_horizontal,
            show_legend=False,
            margin={"l": 72 if is_horizontal else 48, "r": 24, "t": 62, "b": 46},
        )
        # Collapse overlapping diagonal box callouts into one crisp unified tooltip
        fig.update_layout(hovermode="y unified" if is_horizontal else "x unified")
    elif chart_type == "bar":
        if pd.api.types.is_numeric_dtype(df[valid_y]) and valid_x != valid_y:
            agg_df = (
                df.groupby(valid_x, dropna=False)[valid_y]
                .sum()
                .reset_index()
                .sort_values(valid_y, ascending=False)
            )
            agg_df[valid_x] = agg_df[valid_x].astype(str)
            bar_sub = f"Sorted sum of {valid_y} · leading category highlighted (baseline at 0)"
            if len(agg_df) > 15:
                agg_df = agg_df.iloc[:15]
                bar_sub = f"Top 15 categories by sum of {valid_y} · leading category highlighted"
            bar_colors = ["#0f766e" if i == 0 else VIZ_MUTED for i in range(len(agg_df))]
            fig = px.bar(
                agg_df,
                x=valid_x,
                y=valid_y,
                text_auto=".2s",
            )
            fig.update_traces(
                marker_color=bar_colors,
                marker_line_width=0,
                textposition="outside",
                cliponaxis=False,
                textfont={"size": 11, "color": "#475569"},
                hovertemplate=f"<b>%{{x}}</b><br>Total {valid_y}: %{{y:,.2f}}<extra></extra>",
            )
            fig = apply_tufte_style(
                fig,
                title=f"{valid_y} by {valid_x}",
                subtitle=bar_sub,
                zero_y=True,
                margin={"l": 48, "r": 24, "t": 68, "b": 48},
            )
            fig.update_layout(hovermode="x unified")
        else:
            counts = df[valid_x].astype(str).value_counts().reset_index()
            counts.columns = [valid_x, "Count"]
            if len(counts) > 15:
                counts = counts.iloc[:15]
            bar_colors = ["#0f766e" if i == 0 else VIZ_MUTED for i in range(len(counts))]
            fig = px.bar(counts, x=valid_x, y="Count", text_auto=True)
            fig.update_traces(
                marker_color=bar_colors,
                marker_line_width=0,
                textposition="outside",
                cliponaxis=False,
                textfont={"size": 11, "color": "#475569"},
            )
            fig = apply_tufte_style(
                fig,
                title=f"Count by {valid_x}",
                subtitle="Sorted frequency · leading category highlighted (baseline at 0)",
                zero_y=True,
            )
            fig.update_layout(hovermode="x unified")
    elif chart_type == "line":
        if valid_x == valid_y:
            line_df = pd.DataFrame({valid_x: df[valid_x], "_y": df[valid_y]}).dropna().sort_values(valid_x)
            y_key = "_y"
        else:
            line_df = df[[valid_x, valid_y]].dropna().sort_values(valid_x)
            y_key = valid_y
        use_webgl = len(line_df) > _WEBGL_THRESHOLD
        if len(line_df) > _MAX_SCATTER_POINTS:
            step = max(1, len(line_df) // _MAX_SCATTER_POINTS)
            line_df = line_df.iloc[::step]
        fig = px.line(
            line_df,
            x=valid_x,
            y=y_key,
            labels={"_y": valid_y} if y_key == "_y" else None,
            color_discrete_sequence=["#1e3a5f"],
            render_mode="webgl" if use_webgl else "svg",
        )
        fig.update_traces(
            line={"width": 2.1, "shape": "linear"},
            hovertemplate=f"<b>{valid_x}</b>: %{{x}}<br><b>{valid_y}</b>: %{{y:,.2f}}<extra></extra>",
        )
        fig = apply_tufte_style(
            fig,
            title=f"{valid_y} over {valid_x}",
            subtitle=f"Ordered by {valid_x} · {'WebGL accelerated · ' if use_webgl else ''}hover to inspect, drag to zoom",
            show_xgrid=False,
            show_ygrid=True,
        )
        fig.update_layout(hovermode="x unified")
        if len(line_df) >= 20 and (pd.api.types.is_numeric_dtype(line_df[valid_x]) or pd.api.types.is_datetime64_any_dtype(line_df[valid_x])):
            fig.update_xaxes(rangeslider={"visible": True, "thickness": 0.06, "bgcolor": "#f1f5f9"})

    if fig:
        fig.update_layout(
            uirevision=f"{idx}-{valid_x}-{valid_y}-{chart_type}",
            dragmode="zoom",
            hoverdistance=20,
        )
    else:
        fig = make_empty_figure(chart_hint or "Choose axes and a chart type to generate a chart")
    # Summary stats
    cards = []
    if filter_error:
        cards.append(
            dbc.Col(
                dbc.Alert(f"Invalid filter: {filter_error}", color="warning"),
                width=12
            )
        )
    elif filter_active and df.empty:
        cards.append(
            dbc.Col(
                dbc.Alert("No rows match the current filter.", color="info"),
                width=12
            )
        )
    elif filter_active:
        cards.append(
            dbc.Col(
                html.Div(
                    [
                        html.Span("Filter active", className="sa-badge sa-badge-accent me-2"),
                        html.Span(
                            f"Showing {len(df):,} of {total_rows:,} rows",
                            className="sa-helper-text",
                        ),
                    ],
                    className="sa-filter-status",
                ),
                width=12,
            )
        )
    for col in [valid_x, valid_y]:
        if col and not df.empty:
            if pd.api.types.is_numeric_dtype(df[col]):
                stats = df[col].describe()
                mean_val = f"{stats['mean']:.2f}" if pd.notna(stats["mean"]) else "N/A"
                median_val = f"{df[col].median():.2f}" if pd.notna(df[col].median()) else "N/A"
                card = html.Div(
                    className="sa-kpi-card sa-kpi-blue",
                    children=[
                        html.Div(col, className="sa-kpi-label"),
                        html.Div(f"Mean: {mean_val}", className="sa-kpi-value-sm"),
                        html.Div(f"Median: {median_val}  ·  Count: {int(stats['count']):,}", className="sa-kpi-meta"),
                    ],
                )
            else:
                card = html.Div(
                    className="sa-kpi-card sa-kpi-emerald",
                    children=[
                        html.Div(col, className="sa-kpi-label"),
                        html.Div(f"{df[col].nunique():,} unique", className="sa-kpi-value-sm"),
                        html.Div(f"Non-null count: {df[col].count():,}", className="sa-kpi-meta"),
                    ],
                )
            cards.append(
                dbc.Col(card, xs=12, md=6)
            )
    ctx = callback_context
    triggered_id = ctx.triggered[0]["prop_id"].split(".")[0] if ctx.triggered else None
    reset_columns = triggered_id in ("stored-data", "file-select")
    return (
        file_options if triggered_id == "stored-data" else no_update,
        axis_options if reset_columns else no_update,
        axis_options if reset_columns else no_update,
        axis_options if reset_columns else no_update,
        fig,
        all_options if reset_columns else no_update,
        [col for col in df.columns] if reset_columns else no_update,
        dbc.Row(cards, className="g-3 mb-2") if cards else "",
    )
@app.callback(   #show file cards
    Output("file-card", "children"),
    Input("stored-data", "data"),
    State("upload-data", "filename")
)
def show_file_cards(stored_data, filenames):
    logger.debug("Uploaded filenames: %s", filenames)
    if stored_data is None:
        return html.Div(
            "No datasets uploaded yet. Drop CSV or Excel files above to inspect them.",
            className="sa-empty-state",
        )
    if filenames is None:
        return []
    cols = []
    if len(filenames) > _MAX_FILES:
        cols.append(
            dbc.Col(
                dbc.Alert(
                    f"Only the first {_MAX_FILES} files are loaded. Extra files were ignored.",
                    color="warning",
                    className="mb-2 py-2",
                ),
                width=12,
            )
        )
    dfs = load_stored_data(stored_data)
    display_names = _disambiguate_names(filenames[:_MAX_FILES])
    col_lg = 4 if len(display_names) > 2 else 6
    for i, name in enumerate(display_names):
        if i >= len(dfs):
            break
        card = html.Div(
            className="sa-file-card",
            children=[
                html.Div(
                    className="sa-file-card-top",
                    children=[
                        html.Div(
                            children=[
                                html.Div(name, className="sa-file-name"),
                                html.Div(
                                    f"{len(dfs[i]):,} rows  ·  {len(dfs[i].columns):,} columns",
                                    className="sa-file-meta",
                                ),
                            ]
                        ),
                        dbc.Button(
                            "Preview",
                            id={"type": "preview-btn", "index": i},
                            className="sa-btn sa-btn-secondary sa-btn-sm",
                        ),
                    ],
                ),
            ],
        )
        cols.append(dbc.Col(card, xs=12, md=6, lg=col_lg))
    return dbc.Row(cols, className="g-3 mt-1")
@app.callback(
    Output("preview-area", "children"),
    Input({"type":"preview-btn","index":ALL}, "n_clicks"),
    State("stored-data", "data"),
    State("upload-data", "filename"),
    prevent_initial_call=True
)
def show_selected_preview(n_clicks, stored_data, filenames):
    if stored_data is None:
        return html.Div(
            "Upload a CSV or Excel dataset to preview its rows.",
            className="sa-empty-state",
        )
    ctx = callback_context
    if not ctx.triggered or not ctx.triggered[0].get("value"):
        return no_update
    button_id = json.loads(
        ctx.triggered[0]["prop_id"].split(".")[0]
    )
    idx = button_id["index"]
    dfs = load_stored_data(stored_data)
    if idx >= len(dfs) or not filenames or idx >= len(filenames):
        return no_update
    df = dfs[idx]
    table = dash_table.DataTable(
        data=df.head().to_dict("records"),
        columns=[{"name": c, "id": c} for c in df.columns],
        page_size=5,
        style_table=TABLE_STYLE_TABLE,
        style_header=TABLE_STYLE_HEADER,
        style_cell=TABLE_STYLE_CELL,
        style_data_conditional=TABLE_STYLE_DATA_CONDITIONAL,
    )
    return dbc.Card(
        className="sa-surface sa-info-card",
        children=[
            dbc.CardHeader(
                className="sa-card-header-compact",
                children=[
                    html.H5(f"Preview: {filenames[idx]}", className="sa-card-title"),
                    html.Span(f"Showing first {min(5, len(df))} of {len(df):,} rows", className="sa-helper-text"),
                ],
            ),
            dbc.CardBody(table),
        ],
    )
@app.callback(
    Output("datatype-output", "children"),
    Input("datatype-btn", "n_clicks"),
    State("stored-data", "data"),
    State("file-select", "value"),
    prevent_initial_call=True
)
def show_datatypes(n_clicks, stored_data, selected_file):
    if stored_data is None:
        return dbc.Alert("Upload a file first.", color="warning")
    dfs = load_stored_data(stored_data)
    if not dfs:
        return dbc.Alert("No valid dataset found.", color="warning")
    idx = selected_file if selected_file is not None else 0
    if idx >= len(dfs):
        idx = 0
    df = dfs[idx]
    total_rows = max(len(df), 1)
    nulls = df.isna().sum()
    datatype_df = pd.DataFrame({
        "Column": df.columns.astype(str),
        "Data Type": [str(dtype) for dtype in df.dtypes],
        "Non-Null": [int(total_rows - nulls[c]) if len(df) else 0 for c in df.columns],
        "Missing %": [round((float(nulls[c]) / total_rows) * 100, 1) if len(df) else 0.0 for c in df.columns],
        "Unique": [int(df[c].nunique(dropna=True)) for c in df.columns],
    })
    return dash_table.DataTable(
        data=datatype_df.to_dict("records"),
        columns=[{"name": i, "id": i} for i in datatype_df.columns],
        page_size=10,
        style_table=TABLE_STYLE_TABLE,
        style_header=TABLE_STYLE_HEADER,
        style_cell=TABLE_STYLE_CELL,
        style_data_conditional=TABLE_STYLE_DATA_CONDITIONAL,
    )
@app.callback(
    Output("duplicate-output", "children"),
    Input("duplicate-btn", "n_clicks"),
    State("stored-data", "data"),
    State("file-select", "value"),
    prevent_initial_call=True
)
def show_duplicates(n_clicks, stored_data, selected_file):
    if stored_data is None:
        return dbc.Alert(
            "Upload a file first",
            color="warning"
        )
    dfs = load_stored_data(stored_data)
    if not dfs:
        return dbc.Alert(
            "No valid dataset found.",
            color="warning"
        )
    idx = selected_file if selected_file is not None else 0
    if idx >= len(dfs):
        idx = 0
    df = dfs[idx]
    all_duplicates = df[df.duplicated()]
    total_duplicates = len(all_duplicates)
    if total_duplicates == 0:
        return dbc.Alert(
            "No duplicate rows found in the selected dataset.",
            color="success"
        )
    return dbc.Card(
        className="sa-surface sa-info-card",
        children=[
            dbc.CardHeader(
                className="sa-card-header-compact",
                children=[
                    html.H5("Duplicate Rows", className="sa-card-title"),
                    html.Span(f"{total_duplicates:,} found (showing up to 20)", className="sa-badge sa-badge-accent"),
                ],
            ),
            dbc.CardBody(
                dash_table.DataTable(
                    data=all_duplicates.head(20).to_dict("records"),
                    columns=[{"name": c, "id": c} for c in all_duplicates.columns],
                    page_size=10,
                    style_table=TABLE_STYLE_TABLE,
                    style_header=TABLE_STYLE_HEADER,
                    style_cell=TABLE_STYLE_CELL,
                    style_data_conditional=TABLE_STYLE_DATA_CONDITIONAL,
                )
            ),
        ],
    )
@app.callback(
    Output("comparison-output", "children"),
    Input("compare-btn", "n_clicks"),
    State("stored-data", "data"),
    State("upload-data", "filename"),
    prevent_initial_call=True
)
def compare_files(n_clicks, stored_data, filenames):
    if stored_data is None or not filenames or len(filenames) < 2:
        return dbc.Alert("Upload at least 2 files to compare.", color="warning")
    cache_key, dfs = _load_with_key(stored_data)
    if len(dfs) < 2:
        return dbc.Alert("Please upload at least 2 datasets to compare.", color="warning")
    names = _disambiguate_names(filenames[:len(dfs)])
    comparison = pd.DataFrame(_comparison_rows(cache_key, dfs, names))
    return dbc.Card(
        className="sa-surface sa-info-card",
        children=[
            dbc.CardHeader(
                className="sa-card-header-compact",
                children=[
                    html.H5("Dataset Comparison", className="sa-card-title"),
                    html.Span(f"{len(dfs)} datasets · single-pass summary", className="sa-badge"),
                ],
            ),
            dbc.CardBody(
                dash_table.DataTable(
                    data=comparison.to_dict("records"),
                    columns=[{"name": i, "id": i} for i in comparison.columns],
                    page_size=20,
                    sort_action="native",
                    style_table=TABLE_STYLE_TABLE,
                    style_header=TABLE_STYLE_HEADER,
                    style_cell=TABLE_STYLE_CELL,
                    style_data_conditional=TABLE_STYLE_DATA_CONDITIONAL,
                )
            ),
        ],
    )
@app.callback(
    Output("common-columns-output", "children"),
    Input("common-btn", "n_clicks"),
    State("stored-data", "data"),
    prevent_initial_call=True
)
def common_columns(n_clicks, stored_data):
    if stored_data is None:
        return dbc.Alert("Upload at least 2 files first.", color="warning")
    dfs = load_stored_data(stored_data)

    if len(dfs) < 2:
        return dbc.Alert("Please upload at least 2 datasets to inspect common columns.", color="warning")
    common = _intersect_columns(dfs)
    return dbc.Card(
        className="sa-surface sa-info-card",
        children=[
            dbc.CardHeader(
                className="sa-card-header-compact",
                children=[
                    html.H5("Common Columns", className="sa-card-title"),
                    html.Span(f"{len(common)} shared across {len(dfs)} files", className="sa-badge"),
                ],
            ),
            dbc.CardBody(
                html.Div(
                    [html.Span(col, className="sa-pill") for col in common],
                    className="sa-pill-group",
                )
                if common
                else html.P(f"No common columns found across all {len(dfs)} datasets.", className="sa-helper-text mb-0")
            ),
        ],
    )
@app.callback(
    Output("quality-score", "children"),
    Input("file-select", "value"),
    Input("stored-data", "data"),
    prevent_initial_call=True
)
#quality status (Excellent/warning/Danger)
def dataset_score(selected_file, stored_data):
    cache_key, dfs = _load_with_key(stored_data)
    if not dfs:
        return ""
    idx = selected_file if selected_file is not None else 0
    if idx >= len(dfs):
        idx = 0
    df = dfs[idx]
    if df.empty:
        return dbc.Alert(
        "Dataset is empty",
        color="warning"
    )
    st = _get_dataset_stats(cache_key, idx, df)
    missing_pct = st["missing_pct"]
    duplicate_pct = st["dup_pct"]
    score = st["score"]
    color = (
        "success" if score >= 80
        else "warning" if score >= 50
        else "danger"
    )
    return dbc.Card(
        className="sa-surface sa-info-card h-100",
        children=[
            dbc.CardHeader(
                className="sa-card-header-compact",
                children=[
                    html.H5("Dataset Quality Score", className="sa-card-title"),
                    html.Span(
                        "Excellent" if score >= 80 else "Needs Attention" if score >= 50 else "Poor Quality",
                        className=f"sa-status-badge sa-status-{color}",
                    ),
                ],
            ),
            dbc.CardBody([
                html.Div(f"{score}/100", className="sa-kpi-value mb-2"),
                dbc.Progress(
                    value=score,
                    color=color,
                    className="sa-progress mb-3",
                ),
                html.Div(
                    className="sa-stat-rows",
                    children=[
                        html.Div([html.Span("Missing cells", className="sa-stat-key"), html.Span(f"{missing_pct:.2f}%", className="sa-stat-val")], className="sa-stat-row"),
                        html.Div([html.Span("Duplicate rows", className="sa-stat-key"), html.Span(f"{duplicate_pct:.2f}%", className="sa-stat-val")], className="sa-stat-row"),
                    ],
                ),
            ]),
        ],
    )
@app.callback(
    Output("quality-report","children"),
    Input("file-select","value"),
    Input("stored-data","data"),
    prevent_initial_call=True
)
def quality_report(selected_file, stored_data):
    cache_key, dfs = _load_with_key(stored_data)
    if not dfs:
        return ""
    idx = selected_file if selected_file is not None else 0
    if idx >= len(dfs):
        idx = 0
    st = _get_dataset_stats(cache_key, idx, dfs[idx])
    return dbc.Card(
        className="sa-surface sa-info-card h-100",
        children=[
            dbc.CardHeader(
                className="sa-card-header-compact",
                children=[html.H5("Data Quality Report", className="sa-card-title")],
            ),
            dbc.CardBody(
                html.Div(
                    className="sa-stat-rows",
                    children=[
                        html.Div([html.Span("Missing values", className="sa-stat-key"), html.Span(f"{st['missing_total']:,}", className="sa-stat-val")], className="sa-stat-row"),
                        html.Div([html.Span("Duplicate rows", className="sa-stat-key"), html.Span(f"{st['dup_total']:,}", className="sa-stat-val")], className="sa-stat-row"),
                        html.Div([html.Span("Columns", className="sa-stat-key"), html.Span(f"{st['cols']:,}", className="sa-stat-val")], className="sa-stat-row"),
                        html.Div([html.Span("Rows", className="sa-stat-key"), html.Span(f"{st['rows']:,}", className="sa-stat-val")], className="sa-stat-row"),
                    ],
                )
            ),
        ],
    )
@app.callback(
    [Output("download-merged", "data"),
     Output("download-toast", "is_open", allow_duplicate=True)],
    Input("download-merged-btn", "n_clicks"),
    State("stored-data", "data"),
    State("merge-column", "value"),
    prevent_initial_call=True
)
def download_merged_file(n_clicks, stored_data, merge_col):
    logger.debug("Download merged requested for column: %s", merge_col)
    if stored_data is None:
        return None, no_update
    if merge_col is None:
        logger.debug("No merge column selected")
        return None, no_update
    cache_key, dfs = _load_with_key(stored_data)
    if len(dfs) < 2:
        return None, no_update
    if any(merge_col not in d.columns for d in dfs):
        return None, no_update
    payload_key = (cache_key, merge_col) if cache_key else None
    if payload_key is not None:
        with _CACHE_LOCK:
            cached_payload = _MERGED_CSV_CACHE.get(payload_key)
            if cached_payload is not None:
                _MERGED_CSV_CACHE.move_to_end(payload_key)
                return cached_payload, True
    merged, merge_error = _get_merged(cache_key, dfs, merge_col, how="inner")
    if merge_error:
        return None, no_update
    payload = dcc.send_data_frame(
        merged.to_csv,
        "merged_dataset.csv",
        index=False
    )
    if payload_key is not None:
        with _CACHE_LOCK:
            _MERGED_CSV_CACHE[payload_key] = payload
            _MERGED_CSV_CACHE.move_to_end(payload_key)
            while len(_MERGED_CSV_CACHE) > _MAX_MERGED_CSV_ENTRIES:
                _MERGED_CSV_CACHE.popitem(last=False)
    return payload, True
@app.callback(
    Output("heatmap-graph", "figure"),
    [Input("heatmap-btn", "n_clicks"),
     Input("stored-data", "data"),
     Input("file-select", "value")],
    prevent_initial_call=True
)
def generate_heatmap(n_clicks, stored_data, selected_file):
    if stored_data is None:
        return make_empty_figure("Upload a dataset with 2+ numeric columns to view correlations")
    cache_key, dfs = _load_with_key(stored_data)
    if len(dfs) == 0:
        return make_empty_figure("No valid dataset found")

    idx = selected_file if selected_file is not None else 0
    if idx >= len(dfs):
        idx = 0
    bundle = _get_corr_bundle(cache_key, idx, dfs[idx])
    corr = bundle["corr"]
    if corr.empty or corr.shape[0] < 2:
        return make_empty_figure("Need at least 2 non-constant numeric columns to generate a correlation heatmap")
    fig = px.imshow(
        corr,
        text_auto=".2f",
        color_continuous_scale=[[0.0, "#b2182b"], [0.5, "#f8fafc"], [1.0, "#2166ac"]],
        zmin=-1,
        zmax=1,
        aspect="auto",
        labels={"color": "r"},
    )
    fig.update_traces(
        xgap=2,
        ygap=2,
        textfont={"size": 10.5},
        hovertemplate="<b>%{x}</b> vs <b>%{y}</b><br>Pearson r: %{z:.2f}<extra></extra>",
    )
    sub_parts = ["Diverging scale centered at 0 · Blue positive · Red negative"]
    if bundle["capped"]:
        sub_parts.append(f"Top {_MAX_HEATMAP_COLS} variance of {bundle['active_numeric']} active cols")
    if bundle["dropped_constant"]:
        sub_parts.append(f"{bundle['dropped_constant']} constant col(s) hidden")
    sub = " · ".join(sub_parts)
    fig = apply_tufte_style(
        fig,
        title="Correlation Matrix",
        subtitle=sub,
        show_xgrid=False,
        show_ygrid=False,
        margin={"l": 20, "r": 20, "t": 62, "b": 24},
    )
    fig.update_layout(
        coloraxis_colorbar={"title": "r", "thickness": 14, "len": 0.85},
        uirevision=f"heatmap-{idx}",
    )
    fig.update_xaxes(showline=False)
    fig.update_yaxes(showline=False)
    return fig  
@app.callback(
    Output("stored-data", "data"),
    Input("upload-data", "contents")
)
def store_data(contents):
    if contents is None:
        return None
    sliced = contents[:_MAX_FILES]
    content_hash = _hash_contents(sliced)
    dfs = parse_multiple(sliced, content_hash=content_hash)
    if not dfs:
        return None
    # Store only a tiny O(1) content hash token in the browser; server scopes it by owner_id
    return {"key": content_hash, "count": len(dfs)}
@app.callback(
    [Output("download-data","data"),
     Output("download-toast","is_open", allow_duplicate=True)],
    Input("download-btn","n_clicks"),
    State("stored-data","data"),
    State("file-select","value"),
    State("filter-column", "value"),
    State("filter-operator", "value"),
    State("filter-value", "value"),
    State("column-select","value"),
    prevent_initial_call=True
)
def download_filtered(n_clicks, stored_data, selected_file, filter_col, filter_op, filter_val, selected_cols):
    if stored_data is None:
        return None, no_update
    dfs = load_stored_data(stored_data)
    if not dfs:
        return None, no_update
    idx = selected_file if selected_file is not None else 0

    if idx >= len(dfs):
        idx = 0
    df = dfs[idx]
    filter_active = bool(filter_col and filter_col in df.columns and (
        filter_op in ("isnull", "notnull") or (filter_val is not None and str(filter_val).strip() != "")
    ))
    df, filter_error = apply_structured_filter(df, filter_col, filter_op, filter_val)
    if filter_error:
        return None, no_update
    if selected_cols:
        valid_cols = [c for c in selected_cols if c in df.columns]
        if valid_cols:
            df = df[valid_cols]
    # Build dynamic filename
    if filter_active:
        parts = [filter_col, filter_op or "eq"]
        if filter_op not in ("isnull", "notnull") and filter_val is not None:
            parts.append(str(filter_val))
        safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", "_".join(parts)).strip("_")
        filename = f"filtered_{safe_name or 'data'}.csv"
    else:
        filename = f"filtered_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    return dcc.send_data_frame(df.to_csv, filename, index=False), True
#callback for downloading the "Analysis Report" 
@app.callback(
    [Output("download-report", "data"),
     Output("download-toast", "is_open", allow_duplicate=True)],
    Input("download-report-btn", "n_clicks"),
    State("report-type", "value"),
    State("report-options", "value"),
    State("stored-data", "data"),
    State("file-select", "value"),
    prevent_initial_call=True
)
def download_analysis_report(
    n_clicks,
    report_type,
    report_options,
    stored_data,
    selected_file
):
    if stored_data is None:
        return None, no_update
    dfs = load_stored_data(stored_data)
    if not dfs:
        return None, no_update
    idx = selected_file if selected_file is not None else 0
    if idx >= len(dfs):
        idx = 0
    df = dfs[idx]
    report_options = report_options or []

    report = []
    report.append("ANALYSIS REPORT")
    report.append(f"Generated On: {pd.Timestamp.now()}")# when downloading
    #the timestamp is present
    report.append("")
    if "overview" in report_options:
        report.append("DATASET OVERVIEW")
        report.append(f"Rows: {len(df)}")
        report.append(f"Columns: {len(df.columns)}")
        report.append("")
    if "quality" in report_options:
        report.append("DATA QUALITY REPORT")
        report.append(
            f"Missing Values: {df.isna().sum().sum()}"
        )
        report.append(
            f"Duplicate Rows: {df.duplicated().sum()}"
        )
        report.append("")

    if report_type == "full" or "dataset" in report_options:
        report.append("")
        report.append("ORIGINAL DATASET")
        report.append("")
        report.append(df.to_csv(index=False))

    content = "\n".join(report)
    return dict(
        content=content,
        filename="analysis_report.txt"
    ), True
if __name__ == "__main__":
    debug_mode = os.getenv("DASH_DEBUG", "false").lower() in ("1", "true", "yes")
    port = int(os.getenv("PORT", "8050"))
    host = os.getenv("HOST", "127.0.0.1")
    app.run(debug=debug_mode, host=host, port=port)
