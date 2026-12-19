from dash import Dash, html, dcc, Input, Output, State, no_update
import plotly.express as px
import pandas as pd
import io
import os
import logging
import base64#base64 string
import hashlib
import threading
import json
import re
from collections import OrderedDict
from datetime import datetime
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
    "scrollZoom": True,
    "modeBarButtonsToRemove": ["lasso2d", "select2d"],
}

# Thread-safe O(1) LRU cache for parsed uploads & stored JSON to avoid re-parsing on every callback
_CACHE_LOCK = threading.Lock()
_DF_CACHE = OrderedDict()
_JSON_CACHE = OrderedDict()
_MAX_CACHE_ENTRIES = 12
_WEBGL_THRESHOLD = 2000
_MAX_SCATTER_POINTS = 50000
_MAX_HEATMAP_COLS = 20


def _cache_get(cache, key):
    with _CACHE_LOCK:
        value = cache.get(key)
        if value is not None:
            cache.move_to_end(key)
        return value


def _cache_set(cache, key, value):
    with _CACHE_LOCK:
        cache[key] = value
        cache.move_to_end(key)
        while len(cache) > _MAX_CACHE_ENTRIES:
            cache.popitem(last=False)


def _hash_contents(items):
    h = hashlib.sha256()
    for item in items:
        s = item if isinstance(item, str) else str(item)
        h.update(str(len(s)).encode("ascii"))
        h.update(b":")
        h.update(s.encode("utf-8", errors="ignore"))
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
                                html.Span("Up to 2 Datasets", className="sa-badge"),
                                html.Span("Interactive EDA", className="sa-badge sa-badge-accent"),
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
                                        html.Div("Add 1 or 2 CSV / Excel files", className="sa-step-desc"),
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
                                            "Hold Ctrl / Cmd to select two files together",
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
                                                            html.A("browse to select up to 2 CSV / Excel files"),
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
                                                                html.Div(id="strong-correlations", className="sa-report-slot"),
                                                                html.Div(id="top-correlations", className="sa-report-slot"),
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
def parse_multiple(contents_list):
    if not contents_list:
        return []
    sliced = contents_list[:2]
    cache_key = _hash_contents(sliced)
    cached = _cache_get(_DF_CACHE, cache_key)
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
        dfs.append(df)

    _cache_set(_DF_CACHE, cache_key, dfs)
    return dfs


def load_stored_data(stored_data):
    if not stored_data:
        return []
    cache_key = _hash_contents(stored_data)
    cached = _cache_get(_JSON_CACHE, cache_key)
    if cached is not None:
        return cached

    dfs = [
        pd.read_json(io.StringIO(data), orient="split")
        for data in stored_data
    ]
    _cache_set(_JSON_CACHE, cache_key, dfs)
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

    dfs = load_stored_data(stored_data)

    if not dfs:
        return ""

    idx = selected_file if selected_file is not None else 0

    if idx >= len(dfs):
        idx = 0

    df = dfs[idx]
    total_cells = df.shape[0] * df.shape[1]
    if total_cells == 0:
        missing_pct = 0.0
        score = 0
    else:
        missing_pct = round(
            (df.isna().sum().sum() / total_cells) * 100,
            2
        )
        score = max(
            0,
            round(
                100 -
                missing_pct -
                (df.duplicated().sum() / len(df)) * 100
            )
        )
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

    dfs = load_stored_data(stored_data)

    if not dfs:
        return ""
    idx = selected_file if selected_file is not None else 0
    if idx >= len(dfs):
        idx = 0
    df = dfs[idx]
    recommendations = []
    missing = df.isna().sum().sum()
    if missing > 0:
        recommendations.append(
            html.Li(
                f"Dataset contains {missing:,} missing values. Consider imputation or dropping incomplete rows.",
                className="sa-list-item",
            )
        )
    duplicates = df.duplicated().sum()

    if duplicates > 0:
        recommendations.append(
            html.Li(
                f"Dataset contains {duplicates:,} duplicate rows that may skew summary statistics.",
                className="sa-list-item",
            )
        )
    if len(df.columns) > 20:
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
    dfs = load_stored_data(stored_data)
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

    missing_col = df.isnull().sum().idxmax()
    missing_count = df.isnull().sum().max()

    numeric_cols = len(
        df.select_dtypes(include="number").columns
    )
    categorical_cols = len(
        df.select_dtypes(exclude="number").columns
    )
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
    Input("upload-data", "contents"),
    prevent_initial_call=True
)
def update_merge_columns(contents):
    if contents is None:
        return [], None

    dfs = parse_multiple(contents)

    if len(dfs) < 2:
        return [], None 

    common = list(
        set(dfs[0].columns) &
        set(dfs[1].columns)
    )
    logger.debug("Common columns detected: %s", common)
    options = [
        {"label": col, "value": col}
        for col in common
    ]

    default_value = common[0] if common else None

    return options, default_value
@app.callback(
    Output("strong-correlations", "children"),
    Input("file-select", "value"),
    Input("stored-data", "data"),
    prevent_initial_call=True
)
def strong_correlations(selected_file, stored_data):
    dfs = load_stored_data(stored_data)
    if not dfs:
        return ""
    idx = selected_file if selected_file is not None else 0

    if idx >= len(dfs):
        idx = 0

    df = dfs[idx]

    numeric_df = df.select_dtypes(include="number")

    if numeric_df.shape[1] < 2:
        return ""

    # Limit columns for performance
    limited = False
    if numeric_df.shape[1] > 15:
        numeric_df = numeric_df.iloc[:, :15]
        limited = True

    corr = numeric_df.corr()
    if corr.empty:
        return dbc.Alert(
            "No numeric columns found.",
            color="warning"
        )
    results = [
        html.Li(
            f"{col1} ↔ {col2} = {corr.loc[col1, col2]:.2f}",
            className="sa-list-item",
        )
        for col1, col2 in combinations(corr.columns, 2)
        if pd.notna(corr.loc[col1, col2]) and abs(corr.loc[col1, col2]) >= 0.75
    ]
    if not results:
        return dbc.Alert(
            "No strong correlations found.",
            color="info"
        )
    body_children = []
    if limited:
        body_children.append(
            html.Small(
                "Showing correlation analysis for first 15 numeric columns to improve performance.",
                className="sa-helper-text d-block mb-2",
            )
        )
    body_children.append(html.Ul(results, className="sa-clean-list"))
    return dbc.Card(
        className="sa-surface sa-info-card h-100",
        children=[
            dbc.CardHeader(
                className="sa-card-header-compact",
                children=[html.H5("Strong Correlations", className="sa-card-title")],
            ),
            dbc.CardBody(body_children),
        ],
    )
@app.callback(
    [Output("download-comparison", "data"),
     Output("download-toast", "is_open", allow_duplicate=True)],
    Input("download-comparison-btn", "n_clicks"),
    State("upload-data", "contents"),
    State("upload-data", "filename"),
    prevent_initial_call=True
)
def download_comparison(n_clicks, contents, filenames):
    if contents is None or not filenames or len(filenames) < 2:
        return None, no_update
    dfs = parse_multiple(contents)
    if len(dfs) < 2:
        return None, no_update
    df1 = dfs[0]
    df2 = dfs[1]
    name1, name2 = filenames[0], filenames[1]
    if name1 == name2:
        name1, name2 = f"{name1} (1)", f"{name2} (2)"

    comparison = pd.DataFrame({
        "Metric": [
            "Rows",
            "Columns",
            "Missing Values",
            "Duplicate Rows"
        ],
        name1: [
            len(df1),
            len(df1.columns),
            int(df1.isna().sum().sum()),
            int(df1.duplicated().sum())
        ],
        name2: [
            len(df2),
            len(df2.columns),
            int(df2.isna().sum().sum()),
            int(df2.duplicated().sum())
        ]
    })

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

    for col in numeric_cols:

        Q1 = df[col].quantile(0.25)
        Q3 = df[col].quantile(0.75)

        IQR = Q3 - Q1

        lower = Q1 - 1.5 * IQR
        upper = Q3 + 1.5 * IQR

        count = len(
            df[
                (df[col] < lower) |
                (df[col] > upper)
            ]
        )
        report.append(
            html.Div(
                [html.Span(col, className="sa-stat-key"), html.Span(f"{count:,} outliers", className="sa-stat-val")],
                className="sa-stat-row",
            )
        )
    return dbc.Card(
        className="sa-surface sa-info-card h-100",
        children=[
            dbc.CardHeader(
                className="sa-card-header-compact",
                children=[html.H5("Outlier Report (IQR)", className="sa-card-title")],
            ),
            dbc.CardBody(
                html.Div(report, className="sa-stat-rows")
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

    dfs = load_stored_data(stored_data)

    if not dfs:
        return ""

    idx = selected_file if selected_file is not None else 0

    if idx >= len(dfs):
        idx = 0

    df = dfs[idx]

    numeric_df = df.select_dtypes(include="number")

    if numeric_df.shape[1] < 2:
        return ""

    limited = False

    if numeric_df.shape[1] > 15:
        numeric_df = numeric_df.iloc[:, :15]
        limited = True


    corr = numeric_df.corr()

    if corr.empty:
        return dbc.Alert(
            "No numeric columns found",
            color="warning"
        )

    pairs = [
        (col1, col2, corr.loc[col1, col2])
        for col1, col2 in combinations(corr.columns, 2)
        if pd.notna(corr.loc[col1, col2])
    ]

    if not pairs:
        return dbc.Alert(
            "No valid correlations found.",
            color="info"
        )

    pairs.sort(
        key=lambda x: abs(x[2]),
        reverse=True
    )

    top = [
        html.Li(
            f"{c1} ↔ {c2} : {val:.2f}",
            className="sa-list-item",
        )
        for c1, c2, val in pairs[:3]
    ]
    body_children = []
    if limited:
        body_children.append(
            html.Small(
                "Showing correlation analysis for first 15 numeric columns to improve performance.",
                className="sa-helper-text d-block mb-2",
            )
        )
    body_children.append(html.Ul(top, className="sa-clean-list"))
    return dbc.Card(
        className="sa-surface sa-info-card h-100",
        children=[
            dbc.CardHeader(
                className="sa-card-header-compact",
                children=[html.H5("Top Correlations", className="sa-card-title")],
            ),
            dbc.CardBody(body_children),
        ],
    )
@app.callback(
    Output("merge-output", "children"),
    Input("merge-btn", "n_clicks"),
    State("upload-data", "contents"),
    State("merge-column", "value"),
    prevent_initial_call=True
)
def merge_files(n_clicks, contents, merge_col):

    if contents is None:
        return dbc.Alert("Upload two files first.", color="warning")

    if merge_col is None:
        return dbc.Alert("Select a join column above before merging.", color="info")

    dfs = parse_multiple(contents)

    if len(dfs) < 2:
        return dbc.Alert("Please upload two datasets to merge.", color="warning")

    if merge_col not in dfs[0].columns or merge_col not in dfs[1].columns:
        return dbc.Alert(
            f"Column '{merge_col}' is not present in both datasets.",
            color="warning"
        )

    try:
        merged = pd.merge(
            dfs[0],
            dfs[1],
            on=merge_col,
            how="inner"
        )
    except Exception as e:
        return dbc.Alert(
            f"Could not merge datasets on '{merge_col}': {e}",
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
    dfs = load_stored_data(stored_data)
    if not dfs:
        return ""
    idx = selected_file if selected_file is not None else 0
    if idx >= len(dfs):
        idx = 0
    df = dfs[idx]
    memory_mb = (
        df.memory_usage(deep=True).sum()
        / 1024 / 1024
    )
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
                        html.Div([html.Span("Rows", className="sa-stat-key"), html.Span(f"{len(df):,}", className="sa-stat-val")], className="sa-stat-row"),
                        html.Div([html.Span("Columns", className="sa-stat-key"), html.Span(f"{len(df.columns):,}", className="sa-stat-val")], className="sa-stat-row"),
                        html.Div([html.Span("Missing values", className="sa-stat-key"), html.Span(f"{int(df.isna().sum().sum()):,}", className="sa-stat-val")], className="sa-stat-row"),
                        html.Div([html.Span("Duplicate rows", className="sa-stat-key"), html.Span(f"{int(df.duplicated().sum()):,}", className="sa-stat-val")], className="sa-stat-row"),
                        html.Div([html.Span("Memory usage", className="sa-stat-key"), html.Span(f"{memory_mb:.2f} MB", className="sa-stat-val")], className="sa-stat-row"),
                        html.Div([html.Span("Numeric columns", className="sa-stat-key"), html.Span(f"{len(df.select_dtypes(include='number').columns)}", className="sa-stat-val")], className="sa-stat-row"),
                        html.Div([html.Span("Categorical columns", className="sa-stat-key"), html.Span(f"{len(df.select_dtypes(exclude='number').columns)}", className="sa-stat-val")], className="sa-stat-row"),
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
    [Input("upload-data", "contents"),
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
def update_dashboard(contents, selected_file, x_col, y_col, chart_type, filter_col, filter_op, filter_val, filenames):
    if contents is None:
        return [], [], [], [], make_empty_figure("Upload a dataset, choose axes and a chart type to plot"), [], [], ""
    dfs = parse_multiple(contents)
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
        filenames=[]
    file_options = [
        {"label": name, "value": i}
        for i, name in enumerate(filenames[:2])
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
                subtitle="Frequency histogram with white bin separators · scroll to zoom",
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
                else f"{total_pts:,} observations · {'WebGL accelerated · ' if use_webgl else ''}scroll to zoom, drag to box-zoom"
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
    reset_columns = triggered_id in ("upload-data", "file-select")
    return (
        file_options if triggered_id == "upload-data" else no_update,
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
    Input("upload-data", "contents"),
    State("upload-data", "filename")
)
def show_file_cards(contents, filenames):
    logger.debug("Uploaded filenames: %s", filenames)
    if contents is None:
        return html.Div(
            "No datasets uploaded yet. Drop CSV or Excel files above to inspect them.",
            className="sa-empty-state",
        )
    if filenames is None:
        return []
    cols=[]  
    if len(filenames) > 2:#adding the message to guide the user
        cols.append(
            dbc.Col(
                dbc.Alert("Only the first 2 files are loaded. Extra files were ignored.", color="warning", className="mb-2 py-2"),
                width=12
            )
        )
    dfs = parse_multiple(contents)
    for i, name in enumerate(filenames[:2]):#for first 2 files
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
        cols.append(dbc.Col(card, xs=12, md=6))
    return dbc.Row(cols, className="g-3 mt-1")
@app.callback(
    Output("preview-area", "children"),
    Input({"type":"preview-btn","index":ALL}, "n_clicks"),
    State("upload-data", "contents"),
    State("upload-data", "filename"),
    prevent_initial_call=True
)
def show_selected_preview(n_clicks, contents, filenames):
    if contents is None:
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
    dfs = parse_multiple(contents)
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
    State("upload-data", "contents"),
    State("file-select", "value"),
    prevent_initial_call=True
)
def show_datatypes(n_clicks, contents, selected_file):
    if contents is None:
        return dbc.Alert("Upload a file first.", color="warning")
    dfs = parse_multiple(contents)
    if not dfs:
        return dbc.Alert("No valid dataset found.", color="warning")
    idx = selected_file if selected_file is not None else 0
    if idx >= len(dfs):
        idx = 0
    df = dfs[idx]
    datatype_df = pd.DataFrame({
        "Column": df.columns,
        "Data Type": [str(dtype) for dtype in df.dtypes]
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
    State("upload-data", "contents"),
    State("file-select", "value"),
    prevent_initial_call=True
)
def show_duplicates(n_clicks, contents, selected_file):
    if contents is None:
        return dbc.Alert(
            "Upload a file first",
            color="warning"
        )
    dfs = parse_multiple(contents)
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
    State("upload-data", "contents"),
    State("upload-data", "filename"),
    prevent_initial_call=True
)
def compare_files(n_clicks, contents, filenames):
    if contents is None or not filenames or len(filenames) < 2:
        return dbc.Alert("Upload two files first.", color="warning")
    dfs = parse_multiple(contents)
    if len(dfs) < 2:
        return dbc.Alert("Please upload two datasets to compare.", color="warning")
    df1 = dfs[0]
    df2 = dfs[1]
    name1, name2 = filenames[0], filenames[1]
    if name1 == name2:
        name1, name2 = f"{name1} (1)", f"{name2} (2)"
    def calc_metrics(frame):
        total_cells = frame.shape[0] * frame.shape[1]
        missing = int(frame.isna().sum().sum())
        dups = int(frame.duplicated().sum())
        missing_pct = round((missing / total_cells) * 100, 2) if total_cells else 0.0
        dup_pct = round((dups / len(frame)) * 100, 2) if len(frame) else 0.0
        return [len(frame), len(frame.columns), missing, dups, missing_pct, dup_pct]
    comparison = pd.DataFrame({
        "Metric":[
            "Rows",
            "Columns",
            "Missing Values",
            "Duplicate Rows",
            "Missing %",
            "Duplicate %"
        ],
        name1: calc_metrics(df1),
        name2: calc_metrics(df2)
    })
    return dbc.Card(
        className="sa-surface sa-info-card",
        children=[
            dbc.CardHeader(
                className="sa-card-header-compact",
                children=[html.H5("Dataset Comparison", className="sa-card-title")],
            ),
            dbc.CardBody(
                dash_table.DataTable(
                    data=comparison.to_dict("records"),
                    columns=[{"name": i, "id": i} for i in comparison.columns],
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
    Output("common-columns-output", "children"),
    Input("common-btn", "n_clicks"),
    State("upload-data", "contents"),
    prevent_initial_call=True
)
def common_columns(n_clicks, contents):
    if contents is None:
        return dbc.Alert("Upload two files first.", color="warning")
    dfs = parse_multiple(contents)

    if len(dfs) < 2:
        return dbc.Alert("Please upload two datasets to inspect common columns.", color="warning")
    common = sorted(
    list(set(dfs[0].columns) & set(dfs[1].columns))
    )
    return dbc.Card(
        className="sa-surface sa-info-card",
        children=[
            dbc.CardHeader(
                className="sa-card-header-compact",
                children=[
                    html.H5("Common Columns", className="sa-card-title"),
                    html.Span(f"{len(common)} shared", className="sa-badge"),
                ],
            ),
            dbc.CardBody(
                html.Div(
                    [html.Span(col, className="sa-pill") for col in common],
                    className="sa-pill-group",
                )
                if common
                else html.P("No common columns found between the two datasets.", className="sa-helper-text mb-0")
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
    dfs =load_stored_data(stored_data)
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
    missing_pct = (
        df.isna().sum().sum()
        /
        (df.shape[0] * df.shape[1])
    ) * 100
    duplicate_pct =0 if len(df)==0 else (
        df.duplicated().sum()/len(df)
    ) * 100
    score = max(
        0,
        round(100 - missing_pct - duplicate_pct)
    )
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
    dfs = load_stored_data(stored_data)
    if not dfs:
        return ""
    idx = selected_file if selected_file is not None else 0
    if idx >= len(dfs):
        idx = 0
    df = dfs[idx]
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
                        html.Div([html.Span("Missing values", className="sa-stat-key"), html.Span(f"{int(df.isna().sum().sum()):,}", className="sa-stat-val")], className="sa-stat-row"),
                        html.Div([html.Span("Duplicate rows", className="sa-stat-key"), html.Span(f"{int(df.duplicated().sum()):,}", className="sa-stat-val")], className="sa-stat-row"),
                        html.Div([html.Span("Columns", className="sa-stat-key"), html.Span(f"{len(df.columns):,}", className="sa-stat-val")], className="sa-stat-row"),
                        html.Div([html.Span("Rows", className="sa-stat-key"), html.Span(f"{len(df):,}", className="sa-stat-val")], className="sa-stat-row"),
                    ],
                )
            ),
        ],
    )
@app.callback(
    [Output("download-merged", "data"),
     Output("download-toast", "is_open", allow_duplicate=True)],
    Input("download-merged-btn", "n_clicks"),
    State("upload-data", "contents"),
    State("merge-column", "value"),
    prevent_initial_call=True
)
def download_merged_file(n_clicks, contents, merge_col):
    logger.debug("Download merged requested for column: %s", merge_col)
    if contents is None:
        return None, no_update
    if merge_col is None:
        logger.debug("No merge column selected")
        return None, no_update
    dfs = parse_multiple(contents)
    if len(dfs) < 2:
        return None, no_update
    if merge_col not in dfs[0].columns or merge_col not in dfs[1].columns:
        return None, no_update
    try:
        merged = pd.merge(
            dfs[0],
            dfs[1],
            on=merge_col,
            how="inner"
        )
    except Exception:
        return None, no_update
    return dcc.send_data_frame(
        merged.to_csv,
        "merged_dataset.csv",
        index=False
    ), True
@app.callback(
    Output("heatmap-graph", "figure"),
    [Input("heatmap-btn", "n_clicks"),
     Input("upload-data", "contents"),
     Input("file-select", "value")],
    prevent_initial_call=True
)
def generate_heatmap(n_clicks, contents, selected_file):
    if contents is None:
        return make_empty_figure("Upload a dataset with 2+ numeric columns to view correlations")
    dfs = parse_multiple(contents)
    if len(dfs) == 0:
        return make_empty_figure("No valid dataset found")

    idx = selected_file if selected_file is not None else 0
    if idx >= len(dfs):
        idx = 0
    df = dfs[idx]
    numeric_df = df.select_dtypes(include="number")
    if numeric_df.shape[1] < 2:
        return make_empty_figure("Need at least 2 numeric columns to generate a correlation heatmap")

    capped = False
    if numeric_df.shape[1] > _MAX_HEATMAP_COLS:
        # Select highest-variance numeric columns for O(N * K^2) bounded correlation speed
        top_cols = numeric_df.var().sort_values(ascending=False).head(_MAX_HEATMAP_COLS).index
        numeric_df = numeric_df[top_cols]
        capped = True

    corr = numeric_df.corr()
    if corr.empty or corr.shape[0] < 2:
        return make_empty_figure("Need at least 2 numeric columns to generate a correlation heatmap")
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
    sub = (
        f"Top {_MAX_HEATMAP_COLS} highest-variance numeric columns · Blue positive · Red negative"
        if capped
        else "Diverging scale centered at 0 · Blue positive · Red negative"
    )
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
    dfs = parse_multiple(contents)
    if not dfs:
        return None

    return [df.to_json(date_format="iso", orient="split")
            for df in dfs]
@app.callback(
    [Output("download-data","data"),
     Output("download-toast","is_open", allow_duplicate=True)],
    Input("download-btn","n_clicks"),
    State("upload-data","contents"),
    State("file-select","value"),
    State("filter-column", "value"),
    State("filter-operator", "value"),
    State("filter-value", "value"),
    State("column-select","value"),
    prevent_initial_call=True
)
def download_filtered(n_clicks, contents, selected_file, filter_col, filter_op, filter_val, selected_cols):
    if contents is None:
        return None, no_update
    dfs = parse_multiple(contents)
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
    State("upload-data", "contents"),
    State("file-select", "value"),
    prevent_initial_call=True
)
def download_analysis_report(
    n_clicks,
    report_type,
    report_options,
    contents,
    selected_file
):
    if contents is None:
        return None, no_update
    dfs = parse_multiple(contents)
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
