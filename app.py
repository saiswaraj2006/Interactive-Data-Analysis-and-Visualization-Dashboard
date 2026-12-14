from dash import Dash, html, dcc, Input, Output, State
import plotly.express as px
import pandas as pd
import io
import base64#base64 string
import dash_bootstrap_components as dbc
from dash import dash_table
from dash.dependencies import ALL
from dash import callback_context
from itertools import combinations
app = Dash(__name__, external_stylesheets=[dbc.themes.BOOTSTRAP])
app.layout = html.Div(
    id="main-container",
    children=[
        dbc.Card(dbc.CardBody([
                html.H2("📊 Dataset Explorer Dashboard",
                        style={"fontWeight": "700","marginBottom": "10px"}),
                html.P("Upload, Analyze, Visualize, Compare and Merge Datasets.",
                style={
                "fontSize": "18px",
                "opacity": "0.95"
                }
            )
        ]),
        style={
        "background":
        "linear-gradient(135deg, #2563EB, #4F46E5)",
        "color": "white",
        "borderRadius": "18px",
        "padding": "15px",
        "border": "none",
        "boxShadow": "0 12px 30px rgba(37,99,235,0.25)"
        }
    ),
dbc.Card(
    dbc.CardBody([
        html.Div(
            [
                html.Span(
                    "🌙 Dark Mode",
                    style={
                        "fontWeight": "600",
                        "fontSize": "16px",
                        "marginRight": "12px"
                    }
                ),

                dbc.Switch(
                    id="theme-switch",
                    value=False
                )
            ],
            style={
                "display": "flex",
                "alignItems": "center",
                "gap": "10px"
            }
        )
    ]),
    className="theme-toggle",
    style={
        "display": "inline-block",
        "marginTop": "15px",
        "marginBottom": "20px",
        "padding":"8px 15px",
        "background": "rgba(255,255,255,0.95)",
        "borderRadius": "18px",
        "boxShadow": "0 6px 18px rgba(0,0,0,0.10)",
        "border": "1px solid #E2E8F0"
    }
),
    dcc.Upload(
        id="upload-data",
        children=html.Div(["Drag and Drop or ", html.A("Select Up To 2 CSV File")
                           ]),
        style={"width": "100%","maxWidth":"700px","height": "90px","lineHeight": "90px","borderWidth": "2px",
                "borderStyle": "dashed","borderColor": "#2563EB","borderRadius": "16px","backgroundColor": "#FFFFFF",
                "textAlign": "center","margin": "15px 0","fontSize": "18px","fontWeight": "600",
                "boxShadow": "0 4px 12px rgba(37,99,235,0.08)"
        },
        multiple=True#here i changed the format to multiple= True because it also accepts the 
        #multiple uploads of the .csv files
    ),
    dcc.Store(id="stored-data"),
    html.Small(
        "Tip: Hold Ctrl and select two files together.",
    style={
        "color": "gray",
        "marginLeft": "10px",
        "display": "block"
    }
    ),
    html.Div(
    id="kpi-cards",
    style={"marginTop": "20px"}
    ),
    dcc.Input(
        id="filter-input",
        type="text",
        placeholder="Enter filter (e.g., Department=='HR')",
        style={
        "width": "50%",
        "marginTop": "10px",
        "padding": "12px",
        "borderRadius": "8px",
        "border": "1px solid #ced4da",
        "boxShadow": "0 2px 6px rgba(0,0,0,0.05)"
        }
    ),
    html.Div(
            id="insights-panel",
            style={
                "marginTop": "20px",
                "marginBottom": "20px"
                }
        ),
    html.Div(
        id="datatype-report",
        style={"marginTop":"10px"}
    ),
dbc.Card(
    [
        dbc.CardHeader(
            "📊 Visualization Controls",
            id="controls-header",
            style={
                "fontWeight": "bold",
                "fontSize": "20px"
            }
        ),
        dbc.CardBody([
            html.Label(
                "📂 Select Dataset",style={"fontWeight": "600","color": "#0F172A"}),
            dcc.Dropdown(
                id="file-select",
                className="dark-dropdown",
                placeholder="Select a file to preview"
            ),
            html.Br(),
            html.Label("📈 X Axis",
                style={
                    "fontWeight": "600",
                    "color": "#0F172A"}),
            dcc.Dropdown(
                id="x-axis-dropdown",
                className="dark-dropdown",
                placeholder="Select X-axis"
            ),
            html.Br(),
            html.Label("📉 Y Axis",
                    style={"fontWeight": "600","color": "#0F172A"}),
            dcc.Dropdown(
                id="y-axis-dropdown",
                className="dark-dropdown",
                placeholder="Select Y-axis"
            ),
            html.Br(),
            html.Label("📊 Chart Type",style={"fontWeight": "600","color": "#0F172A"}),
            dcc.Dropdown(
                id="chart-type-dropdown",
                className="dark-dropdown",
                options=[
                    {"label": "Scatter Plot", "value": "scatter"},
                    {"label": "Box Plot", "value": "box"},
                    {"label": "Bar Chart", "value": "bar"},
                    {"label": "Histogram", "value": "histogram"},
                    {"label": "Line Chart", "value": "line"},
                    {"label": "Pie Chart", "value": "pie"}
                ],
                placeholder="Choose a Chart Type"
            ),
            html.Br(),
            html.Br()
        ])
    ],
    id="controls-card",
    style={
        "marginTop": "20px",
        "marginBottom": "20px"
    }
),
    html.H3(
    "👀 Dataset Preview",
    style={"fontWeight": "700","color":"#0F172A"}
    ),
    html.Div(id="preview-area"),
    
    html.Button(
    "Generate Correlation Heatmap",
    id="heatmap-btn",
    className="btn btn-danger",
    style={"marginTop": "10px"}
    ),
    html.Div(
        id="checklist-container",
        children=[
            dcc.Checklist(
                id="column-select",
                options=[],
                value=[],
                inline=True,
            )
        ],
        style={"marginTop": "10px"}
    ),
    html.Div(id="summary-stats",style={"marginTop":"20px"}),
    html.H3(
    "📂 Uploaded Files",
    style={"marginTop": "20px"}
    ),
    html.Div(id="file-card"),

    html.Button(
    "Show Duplicate Rows",
    id="duplicate-btn",
    className="btn btn-danger",
    style={"marginTop": "15px"}
    ),
    html.Div(
    id="duplicate-output",
    style={"marginTop": "20px"}
    ),
    html.Button(
    "Compare Files",
    id="compare-btn",
    className="btn btn-success",
    style={"marginTop": "15px"}
    ),
    html.Button(
    "Download Comparison Report",
    id="download-comparison-btn",
    className="btn btn-secondary",
    style={
        "marginTop": "15px",
        "marginLeft": "10px"
    }
    ),
    dcc.Download(id="download-comparison"),
    html.Button(
    "Common Columns",
    id="common-btn",
    className="btn btn-info",
    style={
        "marginTop": "15px",
        "marginLeft": "10px"
        }
    ),
    html.Button(
            "Download Merged CSV",
            id="download-merged-btn",
            className="btn btn-dark"
    ),
    dcc.Download(id="download-merged"),

    html.Button(
        "Merge Files",
        id="merge-btn",
        className="btn btn-warning",
        style={
            "marginTop": "15px",
            "marginLeft": "10px"
        }
    ),
    html.Div(
        id="recommendation-panel",
        style={
            "marginTop": "20px",
            "marginBottom": "20px"
        }
    ),
    html.H2(
    "📊 Data Analysis Workspace",
    style={
        "marginTop": "30px",
        "marginBottom": "15px",
        "textAlign": "center"
        }
    ),
dcc.Tabs([
    dcc.Tab(label="📊 Visualization",value="tab-visualization", children=[
        dbc.Card(
        dbc.CardBody([
            html.H5(
                "📊 Visualization",
                style={
                "fontWeight": "700",
                "color": "#2563EB"
                }
            ),
        html.Hr(),
        dcc.Loading(
            type="circle",
            children=[
                dcc.Graph(id="output-graph")
            ]
        )
    ]),
    style={
        "border": "1px solid #E2E8F0",
        "borderRadius": "16px",
        "boxShadow": "0 4px 12px rgba(0,0,0,0.06)"
    }
    ),
        dbc.Card(
            dbc.CardBody([
                html.H5(
                    "🔥 Correlation Heatmap",
                    style={
                    "fontWeight": "700",
                    "color": "#2563EB"
                    }
                ),
        html.Hr(),
        dcc.Loading(
            type="cube",
            children=[
                dcc.Graph(id="heatmap-graph")
            ]
        ),
    ]),
    style={
        "marginTop": "20px",
        "border": "1px solid #E2E8F0",
        "borderRadius": "16px",
        "boxShadow": "0 4px 12px rgba(0,0,0,0.06)"}
    ),
]
),
    dcc.Tab(label="⚖️ Comparison",value="tab-comparison", children=[
        html.Div(id="comparison-output"),
        html.Div(id="common-columns-output")
    ]),
    dcc.Tab(label="🔀 Merge", value="tab-merge",children=[
        dcc.Dropdown(id="merge-column",
                     className="dark-dropdown"),
        html.Div(id="merge-output")
    ]),
    dcc.Tab(label="📑 Reports",value="tab-reports", children=[
    html.Div(id="quality-report"),
    html.Br(),
    html.Div(id="quality-score"),
    html.Br(),
    dcc.Graph(id="missing-chart"),
    html.Br(),
    html.Div(id="outlier-report"),
    html.Br(),
    html.Div(id="strong-correlations"),
    html.Br(),
    html.Div(id="top-correlations"),
    html.Br(),
    html.Div(id="overview-report"),
    html.Br(),
    html.Button(
        "Show Column Data Types",
        id="datatype-btn",
        className="btn btn-primary"
    ),
    html.Br(),
    html.Br(),
    html.Div(id="datatype-output")
    ]
    ),
]),
    # Toast component (hidden by default)
    dbc.Toast(
        "File downloaded successfully!",
        id="download-toast",
        header="Download Complete",
        is_open=False,
        dismissable=True,
        icon="success",
        duration=4000,  # auto-hide after 4 seconds
        style={"position": "fixed", "top": 10, "right": 10, "width": 300}),
    html.H2(
    "📥 Download Center",
    style={
        "color": "#0d6efd",
        "fontWeight": "bold",
        "marginTop": "20px"
        }
    ),
    dbc.RadioItems(
    id="report-type",
    options=[
        {
            "label": " 📄 Report Only",
            "value": "report"
        },
        {
            "label": " 📊 Report + Dataset",
            "value": "full"
        }
    ],
    value="report",
    inline=True,
    input_checked_style={
        "backgroundColor": "#0d6efd",
        "borderColor": "#0d6efd"
        }
    ),
html.Br(),

dbc.Card(
    dbc.CardBody([

        html.H5(
            "📑 Include in Report",
            style={
                "fontWeight": "700",
                "color": "#2563EB",
                "marginBottom": "15px"
            }
        ),
        dbc.Checklist(
            id="report-options",
            options=[
                {
                    "label": " 📊 Dataset Overview",
                    "value": "overview"
                },
                {
                    "label": " 📈 Data Quality Report",
                    "value": "quality"
                },
                {
                    "label": " 💾 Original Dataset",
                    "value": "dataset"
                }
            ],
            value=["overview", "quality"],
            switch=True
        )

    ]),
    style={
        "border": "1px solid #E2E8F0",
        "borderRadius": "16px",
        "padding": "10px",
        "background": "white",
        "boxShadow": "0 4px 12px rgba(0,0,0,0.06)",
        "marginTop": "10px",
        "marginBottom": "20px"
    }
),
    dbc.Row([
        dbc.Col(
            dbc.Button(
                "📥 Download Report",
                id="download-report-btn",
                color="success",
                size="lg",
                className="w-100",
                style={"height":"70px","fontSize":"20px","fontWeight":"bold"}
            ),
            width=6
        ),
        dbc.Col(
            dbc.Button(#this is bootstrap stylish button 
                "📄 Download Filtered CSV",
                id="download-btn",
                color="primary",
                size="lg",
                className="w-100",
                style={"height":"70px","fontSize":"20px","fontWeight":"bold"}
            ),
            width=6
        )
    ]),
dcc.Download(id="download-report"),
dcc.Download(id="download-data"),
    html.Hr(),

    html.Hr(),
    dbc.Card(
        dbc.CardBody([
            html.H5(
                "📊 Interactive Data Analytics Dashboard",
                style={"fontWeight": "700",
                        "color": "#2563EB"
                }
            ),
            html.P("Built with Dash, Plotly, Pandas and Bootstrap."),
            html.P(["GitHub: ",
                html.A("View Profile",
                        href="https://github.com/saiswaraj2006",#the github link
                        target="_blank" #The link opens in a new browser tab
                    )
            ]),
            html.P(["LinkedIn: ",
            html.A("Connect with Me",
                    href="https://www.linkedin.com/in/sai-swaraj-7557ab3ba",
                    target="_blank"
                )
            ])
        ]),
        style={
            "border":"1px solid #E2E8F0",
            "borderRadius":"16px",
            "boxShadow":"0 4px 12px rgba(0,0,0,0.06)",
            "marginTop":"30px"
        }
    ),
    ]
    )
def parse_multiple(contents_list):
    dfs = []
    for content in contents_list[:2]:
        content_type, content_string = content.split(",")
        decoded = base64.b64decode(content_string)
        try:
            df = pd.read_csv(io.StringIO(decoded.decode("utf-8")))
        except Exception:
            try:
                df = pd.read_excel(io.BytesIO(decoded))
            except Exception:
                df = pd.DataFrame()
        dfs.append(df)
    return dfs
def load_stored_data(stored_data):

    if stored_data is None:
        return []
    return [
        pd.read_json(data, orient="split")
        for data in stored_data
    ]
@app.callback(
    Output("column-select", "labelStyle"),
    Input("theme-switch", "value")
)
def update_checklist_labels(is_dark):#this is used in the checklist Dark mode
    return {
        "color": "white" if is_dark else "black",
        "fontSize": "18px",
        "marginRight": "15px"
    }
@app.callback(
    Output("kpi-cards", "children"),
    Input("file-select", "value"),
    State("stored-data", "data"),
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
    missing_pct = round(
        (df.isna().sum().sum() /
        (df.shape[0] * df.shape[1])) * 100,
        2
    )
    if len(df) == 0:
        score=0
    else:
        score = round(
            100 -
            missing_pct -
            (df.duplicated().sum()/len(df))*100
        )
    return dbc.Row([
        dbc.Col(
            dbc.Card(
                dbc.CardBody([
                    html.Div("📊", style={"fontSize": "28px","marginBottom": "10px"}),
                    html.H6("Rows",
                        style={
                                "color": "#64748B",
                                "fontWeight": "600"}
                            ),
                    html.H2(len(df),
                        style={
                                "fontWeight": "700",
                                "color": "#0F172A"
                            }
                        ),

                ]),
                style={
                    "border":"1px solid #E2E8F0",
                    "borderTop": "4px solid #2563EB",
                    "borderRadius":"16px",
                    "boxShadow":"0 4px 12px rgba(0,0,0,0.06)"
                }
            
            ), width=3
        ),

        dbc.Col(dbc.Card(dbc.CardBody([html.Div("📋",style={"fontSize": "28px","marginBottom": "10px"}),
            html.H6("Columns",
                    style={
                        "color": "#64748B",
                        "fontWeight": "600"
                    }
                ),
            html.H2(
                len(df.columns),
                style={"fontWeight": "700","color":"#0F172A"}
            ),
        ]),
        style={
            "border":"1px solid #E2E8F0",
            "borderTop": "4px solid #10B981",
            "borderRadius":"16px",
            "boxShadow":"0 4px 12px rgba(0,0,0,0.06)"
        }
    ),
    width=3),

        dbc.Col(
    dbc.Card(
        dbc.CardBody([
            html.Div(
                "⚠️",
                style={
                    "fontSize": "28px",
                    "marginBottom": "10px"
                }
            ),
            html.H6(
                "Missing %",
                style={
                    "color": "#64748B",
                    "fontWeight": "600"
                }
            ),
            html.H2(
                f"{missing_pct}%",
                style={
                    "fontWeight": "700","color": "#0F172A"
                }
            ),
        ]),
        style={
            "border":"1px solid #E2E8F0",
            "borderTop": "4px solid #F59E0B",
            "borderRadius":"16px",
            "boxShadow":"0 4px 12px rgba(0,0,0,0.06)"
        }
    ),
    width=3),
        dbc.Col(
    dbc.Card(
        dbc.CardBody([
            html.Div(
                "⭐",
                style={
                    "fontSize": "28px",
                    "marginBottom": "10px"
                }
            ),
            html.H6(
                "Quality",
                style={
                    "color": "#64748B",
                    "fontWeight": "600"
                }
            ),
            html.H2(
                f"{score}/100",
                style={
                    "fontWeight": "700","color": "#0F172A"
                }
            ),
        ]),
        style={
            "border":"1px solid #E2E8F0",
            "borderTop": "4px solid #8B5CF6",
            "borderRadius":"16px",
            "boxShadow":"0 4px 12px rgba(0,0,0,0.06)"
        }
    ),
    width=3)
])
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
    State("stored-data", "data"),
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
                f"⚠ Dataset contains {missing} missing values.",style={"marginBottom":"8px"}
            )
        )
    duplicates = df.duplicated().sum()

    if duplicates > 0:
        recommendations.append(
            html.Li(
                f"🔄 Dataset contains {duplicates} duplicate rows."
            )
        )
    if len(df.columns) > 20:
        recommendations.append(
            html.Li(
                "📊 Large number of columns detected."
            )
        )
    if not recommendations:
        recommendations.append(
            html.Li(
                "✅ Dataset looks clean."
            )
        )
    return dbc.Card(
    dbc.CardBody([
        html.H5(
            "🤖 Smart Recommendations",
            style={
                "fontWeight": "700",
                "color": "#2563EB"
            }
        ),
        html.Hr(),
        html.Ul(recommendations)
    ]),
    style={
        "border": "1px solid #E2E8F0",
        "borderRadius": "16px",
        "boxShadow": "0 4px 12px rgba(0,0,0,0.06)"}
    )
@app.callback(
    Output("insights-panel", "children"),
    Input("file-select", "value"),
    State("stored-data", "data"),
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
    dbc.CardBody([
        html.H5(
            "🔍 Dataset Insights",
            style={
                "fontWeight": "700",
                "color": "#2563EB"
            }
        ),

        html.Hr(),

        html.P(
            f"Most Missing Values: {missing_col} ({missing_count})"
        ),

        html.P(
            f"Numeric Columns: {numeric_cols}"
        ),

        html.P(
            f"Categorical Columns: {categorical_cols}"
        ),

        html.P(
            f"Total Rows: {len(df)}"
        )
    ]),
    style={
        "border": "1px solid #E2E8F0",
        "borderRadius": "16px",
        "boxShadow": "0 4px 12px rgba(0,0,0,0.06)"}
    )
# Helper function to parse uploaded file
@app.callback(
    [Output("merge-column", "options"),
     Output("merge-column", "value")],
    Input("upload-data", "contents"),
    prevent_initial_call=True
)
def update_merge_columns(contents):

    dfs = parse_multiple(contents)

    if len(dfs) < 2:
        return [], None 

    common = list(
        set(dfs[0].columns) &
        set(dfs[1].columns)
    )
    print("COMMON COLUMNS:", common)
    options = [
        {"label": col, "value": col}
        for col in common
    ]

    default_value = common[0] if common else None

    return options, default_value
@app.callback(
    Output("strong-correlations", "children"),
    Input("file-select", "value"),
    State("stored-data", "data"),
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
    if numeric_df.shape[1] > 15:
        numeric_df = numeric_df.iloc[:, :15]

    corr = numeric_df.corr()
    if corr.empty:
        return dbc.Alert(
            "No numeric columns found.",
            color="warning"
        )
    results = [
    html.Li(
        f"{col1} ↔ {col2} = {abs(corr.loc[col1, col2]):.2f}",
        style={"marginBottom": "6px"}
    )
    for col1, col2 in combinations(corr.columns, 2)
    if abs(corr.loc[col1, col2]) >= 0.75
    ]
    if not results:
        return dbc.Alert(
            "No strong correlations found.",
            color="info"
        )
    return dbc.Card(
    dbc.CardBody([
        html.H5(
            "🔥 Strong Correlations",
            style={
                "fontWeight": "700",
                "color": "#2563EB"
            }
        ),
        html.Hr(),

        html.Small(
            "Showing correlation analysis for first 15 numeric columns to improve performance.",
            style={
                "color": "gray",
                "fontStyle": "italic"
                }
            ),

        html.Br(),
        html.Br(),

        html.Ul(results)
    ]),
    style={
        "border": "1px solid #E2E8F0",
        "borderRadius": "16px",
        "boxShadow": "0 4px 12px rgba(0,0,0,0.06)"
        }
    )
@app.callback(
    Output("download-comparison", "data"),
    Input("download-comparison-btn", "n_clicks"),
    State("upload-data", "contents"),
    State("upload-data", "filename"),
    prevent_initial_call=True
)
def download_comparison(n_clicks, contents, filenames):
    if contents is None:
        return None
    dfs = parse_multiple(contents)
    if len(dfs) < 2:
        return None
    df1 = dfs[0]
    df2 = dfs[1]

    comparison = pd.DataFrame({
        "Metric": [
            "Rows",
            "Columns",
            "Missing Values",
            "Duplicate Rows"
        ],
        filenames[0]: [
            len(df1),
            len(df1.columns),
            int(df1.isna().sum().sum()),
            int(df1.duplicated().sum())
        ],
        filenames[1]: [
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
    )
@app.callback(
    Output("missing-chart", "figure"),
    Input("file-select", "value"),
    State("stored-data", "data"),
    prevent_initial_call=True
)
def missing_values_chart(selected_file, stored_data):

    dfs = load_stored_data(stored_data)

    idx = selected_file if selected_file is not None else 0

    if idx >= len(dfs):
        idx = 0

    df = dfs[idx]

    missing = df.isnull().sum()

    fig = px.bar(
        x=missing.index,
        y=missing.values,
        labels={
            "x": "Columns",
            "y": "Missing Values"
        },
        title="Missing Values by Column"
    )

    return fig
@app.callback(
    Output("outlier-report", "children"),
    Input("file-select", "value"),
    State("stored-data", "data"),
    prevent_initial_call=True
)
def outlier_report(selected_file, stored_data):

    dfs = load_stored_data(stored_data)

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
        html.Li(f"📊 {col}: {count} outliers",style={"marginBottom":"6px"})
        )
    return dbc.Card(
    dbc.CardBody([
        html.H5(
            "🚨 Outlier Report",
            style={
                "fontWeight":"700",
                "color":"#2563EB"
            }
        ),
        html.Hr(),
        html.Ul(report)
    ]),
    style={
        "border":"1px solid #E2E8F0",
        "borderRadius":"16px",
        "boxShadow":"0 4px 12px rgba(0,0,0,0.06)"
        }
    )
@app.callback(
    Output("top-correlations", "children"),
    Input("file-select", "value"),
    State("stored-data", "data"),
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
        (col1, col2, abs(corr.loc[col1, col2]))
        for col1, col2 in combinations(corr.columns, 2)
    ]

    pairs.sort(
        key=lambda x: x[2],
        reverse=True
    )

    top = [
        html.Li(
            f"{c1} ↔ {c2} : {val:.2f}"
        )
        for c1, c2, val in pairs[:3]
    ]
    return dbc.Card(
        dbc.CardBody([
            html.H5(
                "📈 Top Correlations",
                style={
                    "fontWeight": "700",
                    "color": "#2563EB"
                }
            ),
            html.Hr(),

            html.Small(
                "Showing correlation analysis for first 15 numeric columns to improve performance.",
            style={
                    "color": "gray",
                    "fontStyle": "italic",
                    "display": "block" if limited else "none",
                    "marginBottom": "10px"
                }
            ),
        ]),
        style={
            "border": "1px solid #E2E8F0",
            "borderRadius": "16px",
            "boxShadow": "0 4px 12px rgba(0,0,0,0.06)"
        }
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
        return "Upload two files first"

    if merge_col is None:
        return "Select a merge column"

    dfs = parse_multiple(contents)

    if len(dfs) < 2:
        return "Upload two files"

    merged = pd.merge(
        dfs[0],
        dfs[1],
        on=merge_col,
        how="inner"
    )
    return dbc.Card(
        dbc.CardBody([
            html.H5("Merged Dataset"),
            html.P(f"Rows: {len(merged)}"),
            html.P(f"Columns: {len(merged.columns)}"),

            dash_table.DataTable(
                data=merged.head().to_dict("records"),
                columns=[
                    {"name": c, "id": c}
                    for c in merged.columns
                ],
                page_size=10,
                style_table={
                            "borderRadius":"12px",
                            "overflow":"hidden"
                },
                style_header={
                    "backgroundColor": "#198754",
                    "color": "white",
                    "fontWeight": "bold",
                    "textAlign": "center"
                },
                style_cell={
                    "padding": "10px",
                    "textAlign": "left",
                    "border": "1px solid #dee2e6"
                },
                style_data_conditional=[
                    {
                        "if": {"row_index": "odd"},
                        "backgroundColor": "#f8f9fa"
                    }
                ]
            )
        ])
    )
@app.callback(
    Output("overview-report", "children"),
    Input("file-select", "value"),
    State("upload-data", "contents"),
    prevent_initial_call=True
)
def dataset_overview(selected_file, contents):
    dfs = parse_multiple(contents)
    idx = selected_file if selected_file is not None else 0
    if idx >= len(dfs):
        idx = 0
    df = dfs[idx]
    memory_mb = (
        df.memory_usage(deep=True).sum()
        / 1024 / 1024
    )
    return dbc.Card(
    dbc.CardBody([
        html.H4(
            "📊 Dataset Overview",
            style={
                "fontWeight":"700",
                "color":"#2563EB"
            }
        ),
        html.Hr(),
        html.P(f"📄 Rows: {len(df)}"),
        html.P(f"📋 Columns: {len(df.columns)}"),
        html.P(f"⚠️ Missing Values: {df.isna().sum().sum()}"),
        html.P(f"🔁 Duplicate Rows: {df.duplicated().sum()}"),
        html.P(f"💾 Memory Usage: {memory_mb:.2f} MB"),

        html.P(
            f"🔢 Numeric Columns: {len(df.select_dtypes(include='number').columns)}"
        ),
        html.P(
            f"📝 Categorical Columns: {len(df.select_dtypes(exclude='number').columns)}"
        ),
        html.Hr(),
        html.P(
            f"🕒 Analysis Time: {pd.Timestamp.now().strftime('%Y-%m-%d %H:%M')}"
        )
    ]),
    style={
        "border":"1px solid #E2E8F0",
        "borderRadius":"16px",
        "boxShadow":"0 4px 12px rgba(0,0,0,0.06)"
        }
    )
#callback for table+graph
@app.callback(
    [Output("file-select","options"),
     Output("x-axis-dropdown", "options"),
     Output("y-axis-dropdown", "options"),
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
     Input("filter-input","value"),
     Input("theme-switch","value")
    ],
    State("upload-data","filename"),
    prevent_initial_call=True
)
def update_dashboard(contents, selected_file, x_col, y_col, chart_type, filter_value, is_dark, filenames):
    if contents is None:
        return [], [], [], {}, [], [], ""
    dfs = parse_multiple(contents)
    # Decide which file to use: dropdown or card click
    idx = selected_file if selected_file is not None else 0
    if idx>=len(dfs):
        idx=0
    df = dfs[idx]
    # Apply filter
    if filter_value:
        try:
            df = df.query(filter_value)
        except Exception as e:
            print("Invalid filter:", e)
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
    # Graph
    fig = {}

    if x_col and y_col:
        if chart_type == "scatter":
            if (
                pd.api.types.is_numeric_dtype(df[x_col])
                and
                pd.api.types.is_numeric_dtype(df[y_col])
            ):
                fig = px.scatter(df, x=x_col, y=y_col)

        elif chart_type == "box":
            fig = px.box(df, x=x_col, y=y_col)

        elif chart_type == "bar":
            fig = px.bar(df, x=x_col, y=y_col)
        elif chart_type == "histogram":
            fig = px.histogram(df, x=x_col)
        elif chart_type == "line":
            fig = px.line(df, x=x_col, y=y_col)
        elif chart_type == "pie":
            fig = px.pie(df, names=x_col,title=f"Distribution of {x_col}")
        # Apply dark/light theme to graph
        if fig:
            fig.update_layout(
                template="plotly_dark" if is_dark else "plotly_white"
            )
# Summary stats
    cards = []
    for col in [x_col, y_col]:
        if col:
            if pd.api.types.is_numeric_dtype(df[col]):
                stats = df[col].describe()
                card = dbc.Card(
                    dbc.CardBody([
                        html.H5(f"📊 {col}"),
                        html.P(f"Mean: {stats['mean']:.2f}"),
                        html.P(f"Median: {df[col].median():.2f}"),
                        html.P(f"Count: {int(stats['count'])}")
                    ])
                )
            else:
                card = dbc.Card(
                    dbc.CardBody([
                        html.H5(f"📄 {col}"),
                        html.P(
                            f"Unique Values: {df[col].nunique()}"
                        ),
                        html.P(
                            f"Count: {df[col].count()}"
                        )
                    ])
                )
            cards.append(
                dbc.Col(card, width=6)
            )
    return (
    file_options,
    axis_options,
    axis_options,
    fig,
    all_options,
    [col for col in df.columns],
    dbc.Row(cards)
    )
@app.callback(   #show file cards
    Output("file-card", "children"),
    Input("upload-data", "contents"),
    State("upload-data", "filename")
)
def show_file_cards(contents, filenames):
    print(filenames)
    if contents is None:
        return dbc.Alert(
            "📂 Upload datasets to view file cards.",
            color="info"
        )
    if filenames is None:
        return []
    cols=[]  
    if len(filenames) > 2:#adding the message to guide the user
        cols.append(
            dbc.Col(
            html.Div("⚠️ Please upload only 2 files. Extra files ignored.",
                     style={"color": "red", "marginBottom": "10px"}),
                     width=12
            )
        )
    dfs = parse_multiple(contents)
    for i, name in enumerate(filenames[:2]):#for first 2 files
        card = dbc.Card(
    dbc.CardBody([

        html.H5(
            f"📄 {name}",
            style={
                "fontWeight": "700",
                "color": "#2563EB"
            }
        ),

        html.Hr(),
        html.P(f"📊 Rows: {len(dfs[i])}"),
        html.P(
            f"📋 Columns: {len(dfs[i].columns)}"
        ),
        dbc.Button(
            "🔍 Preview",
            id={
                "type":"preview-btn",
                "index":i
            },
            color="primary",
            size="sm",
            className="w-100"
        )
    ]),
    style={
        "marginBottom":"10px",
        "border":"1px solid #E2E8F0",
        "borderRadius":"16px",
        "boxShadow":"0 4px 12px rgba(0,0,0,0.06)"
        }
    )
        cols.append(dbc.Col(card, width=6)) #each card takes half row
    return dbc.Row(cols)
@app.callback(
    Output("preview-area", "children"),
    Input({"type":"preview-btn","index":ALL}, "n_clicks"),
    State("upload-data", "contents"),
    State("upload-data", "filename"),
    prevent_initial_call=True
)
def show_selected_preview(n_clicks, contents, filenames):
    if contents is None:
        return dbc.Card(
            dbc.CardBody([
                html.H4("📂 No Dataset Uploaded"),
                html.P(
                    "Upload a CSV file to preview your data."
                )
            ]),
            style={
                "border": "1px solid #E2E8F0",
                "borderRadius": "16px",
                "boxShadow": "0 4px 12px rgba(0,0,0,0.06)"
            }
        )
    ctx = callback_context
    if not ctx.triggered:
        return []
    import json
    #for safer version
    button_id = json.loads(
    ctx.triggered[0]["prop_id"].split(".")[0]
    )
    idx = button_id["index"]
    dfs = parse_multiple(contents)
    df = dfs[idx]
    table = dash_table.DataTable(
        data=df.head().to_dict("records"),
        columns=[
            {"name":c,"id":c}
            for c in df.columns
        ],
        page_size=5,
        style_table={
                "borderRadius":"12px",
                "overflow":"hidden"
        },
        style_header={
        "backgroundColor": "#333",
        "color": "white",
        "fontWeight": "bold"
        },
        style_cell={
        "backgroundColor": "#222",
        "color": "white",
        "textAlign": "left"
        },
        style_data_conditional=[
            {
                "if": {"row_index": "odd"},
                "backgroundColor": "#2d2d2d"
            }
        ]
    )
    return dbc.Card(
    dbc.CardBody([
        html.H5(
            f"📄 Preview of {filenames[idx]}",
            style={
                "fontWeight": "700",
                "color": "#2563EB"
            }
        ),

        html.Hr(),

        table
    ]),
    style={
        "border":"1px solid #E2E8F0",
        "borderRadius":"16px",
        "boxShadow":"0 4px 12px rgba(0,0,0,0.06)"
        }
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
        return "Upload a file first"
    dfs = parse_multiple(contents)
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
        columns=[
            {"name": i, "id": i}
            for i in datatype_df.columns
        ],
        page_size=10,
        style_table={
                    "borderRadius":"12px",
                    "overflow":"hidden"
        },
        style_header={
            "backgroundColor": "#0d6efd",
            "color": "white",
            "fontWeight": "bold"
        },
        style_cell={
            "textAlign": "left",
            "padding": "10px"
        }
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
    idx = selected_file if selected_file is not None else 0
    if idx >= len(dfs):
        idx = 0
    df = dfs[idx]
    duplicates = df[df.duplicated()].head(100)
    if duplicates.empty:
        return dbc.Alert(
            "✅ No duplicate rows found",
            color="success"
        )
    return dbc.Card(
        dbc.CardBody([
            html.H5(
                f"Duplicate Rows ({len(duplicates)})"
            ),
            dash_table.DataTable(
                data=duplicates.head(20).to_dict("records"),
                columns=[
                    {"name": c, "id": c}
                    for c in duplicates.columns
                ],
                page_size=10,
                style_table={
                "borderRadius":"12px",
                "overflow":"hidden"
                }

            )
        ])
    )
@app.callback(
    Output("comparison-output", "children"),
    Input("compare-btn", "n_clicks"),
    State("upload-data", "contents"),
    State("upload-data", "filename"),
    prevent_initial_call=True
)
def compare_files(n_clicks, contents, filenames):
    if contents is None:
        return "Upload 2 files first"
    dfs = parse_multiple(contents)
    if len(dfs) < 2:
        return "Please upload two files"
    df1 = dfs[0]
    df2 = dfs[1]
    comparison = pd.DataFrame({
        "Metric":[
            "Rows",
            "Columns",
            "Missing Values",
            "Duplicate Rows",
            "Missing %",
            "Duplicate %"
        ],
        filenames[0]:[
            len(df1),
            len(df1.columns),
            df1.isna().sum().sum(),
            df1.duplicated().sum(),
            round(
                df1.isna().sum().sum() /
                (df1.shape[0]*df1.shape[1]) * 100,
                2
            ),
            round(
                df1.duplicated().sum() /
                len(df1) * 100,
                2
            )
        ],
        filenames[1]:[
            len(df2),
            len(df2.columns),
            df2.isna().sum().sum(),
            df2.duplicated().sum(),
            round(
                df2.isna().sum().sum() /
                (df2.shape[0]*df2.shape[1]) * 100,
                2
            ),
            round(
                df2.duplicated().sum() /
                len(df2) * 100,
                2
            )
        ]
    })
    return dash_table.DataTable(
    data=comparison.to_dict("records"),
    columns=[
        {"name": i, "id": i}
        for i in comparison.columns
    ],
    page_size=10,
    style_table={
                "borderRadius":"12px",
                "overflow":"hidden"
    },
    style_header={
        "backgroundColor": "#0d6efd",
        "color": "white",
        "fontWeight": "bold"
    },
    style_cell={
        "textAlign": "center",
        "padding": "10px"
    },
    style_data_conditional=[
        {
            "if": {"row_index": "odd"},
            "backgroundColor": "#f8f9fa"
        }
    ]
)
@app.callback(
    Output("common-columns-output", "children"),
    Input("common-btn", "n_clicks"),
    State("upload-data", "contents"),
    prevent_initial_call=True
)
def common_columns(n_clicks, contents):
    if contents is None:
        return "Upload two files first"
    dfs = parse_multiple(contents)

    if len(dfs) < 2:
        return "Please upload two files"
    common = sorted(
    list(set(dfs[0].columns) & set(dfs[1].columns))
    )
    return dbc.Card(
        dbc.CardBody([
            html.H5("Common Columns"),

            html.Ul([
                html.Li(col)
                for col in common
            ])
        ])
    )
@app.callback(
    Output("quality-score", "children"),
    Input("file-select", "value"),
    State("stored-data", "data"),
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
    dbc.CardBody([
        html.H4(f"📊 Dataset Quality Score: {score}/100"),
        html.P(
            "✅ Excellent"
            if score >= 80
            else "⚠️ Needs Attention"
            if score >= 50
            else "❌ Poor Data Quality"
        ),
        dbc.Progress(
            value=score,
            color=color,
            striped=True,
            animated=True
        ),
        html.Br(),
        html.P(f"Missing %: {missing_pct:.2f}%"),
        html.P(f"Duplicate %: {duplicate_pct:.2f}%")
    ])
)
@app.callback(
    Output("quality-report","children"),
    Input("file-select","value"),
    State("stored-data","data"),
    prevent_initial_call=True
)
def quality_report(selected_file, stored_data):
    dfs = parse_multiple(stored_data)
    if not dfs:
        return ""
    idx = selected_file if selected_file is not None else 0
    if idx >= len(dfs):
        idx = 0
    df = dfs[idx]
    return dbc.Card(
    dbc.CardBody([
        html.H5(
            "📋 Data Quality Report",
            style={
                "fontWeight": "700",
                "color": "#2563EB"
            }
        ),
        html.Hr(),
        html.P(f"Missing Values: {df.isna().sum().sum()}"),
        html.P(f"Duplicate Rows: {df.duplicated().sum()}"),
        html.P(f"Columns: {len(df.columns)}"),
        html.P(f"Rows: {len(df)}")
    ]),
    style={
        "border":"1px solid #E2E8F0",
        "borderRadius":"16px",
        "boxShadow":"0 4px 12px rgba(0,0,0,0.06)"
        }
    )
@app.callback(
    Output("download-merged", "data"),
    Input("download-merged-btn", "n_clicks"),
    State("upload-data", "contents"),
    State("merge-column", "value"),
    prevent_initial_call=True
)
def download_merged_file(n_clicks, contents, merge_col):
    print("Download button clicked")
    print("Merge column:", merge_col)
    if contents is None:
        return None
    if merge_col is None:
        print("No merge column selected")
        return None
    dfs = parse_multiple(contents)
    if len(dfs) < 2:
        return None
    merged = pd.merge(
        dfs[0],
        dfs[1],
        on=merge_col,
        how="inner"
    )
    return dcc.send_data_frame(
        merged.to_csv,
        "merged_dataset.csv",
        index=False
    )
@app.callback(
    Output("heatmap-graph", "figure"),
    Input("heatmap-btn", "n_clicks"),
    Input("theme-switch", "value"),
    State("upload-data", "contents"),
    State("file-select", "value"),
    prevent_initial_call=True
)
def generate_heatmap(n_clicks, is_dark, contents, selected_file):
    if contents is None:
        return {}
    dfs = parse_multiple(contents)
    if len(dfs) == 0:
        return {}

    idx = selected_file if selected_file is not None else 0
    if idx >= len(dfs):
        idx = 0
    df = dfs[idx]
    corr = df.corr(numeric_only=True)
    if corr.empty:
        return px.imshow([[0]], title="No Numeric Columns Found")
    fig = px.imshow(
        corr,
        text_auto=True,
        title="Correlation Heatmap"
    )

    fig.update_layout(
        template="plotly_dark" if is_dark else "plotly_white"
    )
    return fig  
@app.callback(
    Output("main-container", "style"),
    Input("theme-switch", "value")
)
def switch_theme(is_dark):
    if is_dark:
        return {
            "backgroundColor": "#222",
            "color": "white",
            "minHeight": "100vh",
            "padding": "20px"
        }
    return {
    "backgroundColor": "#f5f7fb",
    "color": "black",
    "minHeight": "100vh",
    "padding": "20px"
    }
@app.callback(
    Output("controls-card", "style"),
    Input("theme-switch", "value")
)
def update_controls_card(is_dark):

    if is_dark:
        return {
            "backgroundColor": "#2b2b2b",
            "color": "white",
            "border": "1px solid #444",
            "marginTop": "20px",
            "marginBottom": "20px"
        }

    return {
        "backgroundColor": "white",
        "color": "black",
        "border": "1px solid #dee2e6",
        "borderRadius": "12px",
        "boxShadow": "0 4px 12px rgba(0,0,0,0.08)",
        "marginTop": "20px",
        "marginBottom": "20px"
    }
#for dropdown dark mode
@app.callback(
    [Output("file-select", "style"),
     Output("x-axis-dropdown", "style"),
     Output("y-axis-dropdown", "style"),
     Output("chart-type-dropdown", "style")],
    Input("theme-switch", "value")
)
def update_dropdown_theme(is_dark):

    if is_dark:
        style = {
            "backgroundColor": "#333",
            "color": "white"
        }
    else:
        style = {
            "backgroundColor": "white",
            "color": "black"
        }
    return style, style, style, style
@app.callback(
    Output("controls-header", "style"),
    Input("theme-switch", "value")
)
def update_header(is_dark):

    return {
        "fontWeight": "bold",
        "fontSize": "20px",
        "backgroundColor": "#1f1f1f" if is_dark else "#0d6efd",
        "color": "white"
    }
@app.callback(
    Output("filter-input", "style"),
    Input("theme-switch", "value")
)
def update_filter_theme(is_dark):

    if is_dark:
        return {
            "width": "50%",
            "marginTop": "10px",
            "backgroundColor": "#333",
            "color": "white",
            "border": "1px solid #666"
        }

    return {
        "width": "50%",
        "marginTop": "10px",
        "backgroundColor": "white",
        "color": "black",
        "border": "1px solid #ccc"
    }
@app.callback(
    Output("stored-data", "data"),
    Input("upload-data", "contents")
)
def store_data(contents):

    if contents is None:
        return None
    dfs = parse_multiple(contents)

    return [df.to_json(date_format="iso", orient="split")
            for df in dfs]
@app.callback(
    [Output("download-data","data"),
     Output("download-toast","is_open")],
    Input("download-btn","n_clicks"),
    State("upload-data","contents"),
    State("file-select","value"),
    State("filter-input","value"),
    State("column-select","value"),
    prevent_initial_call=True
)
def download_filtered(n_clicks, contents, selected_file, filter_value, selected_cols):
    if contents is None:
        return None, False
    dfs=parse_multiple(contents)
    idx = selected_file if selected_file is not None else 0

    if idx >= len(dfs):
        idx = 0
    df = dfs[idx]
    if filter_value:
        try:
            df = df.query(filter_value)
        except Exception as e:
            print("Invalid filter:", e)
    if selected_cols:
        df=df[selected_cols]
    # Build dynamic filename
    #here if i filter with-> Department=="HR", then the file name is 
    #named as the "filtered_Department_HR.csv"
    if filter_value:
        safe_name = filter_value.replace("==", "_").replace("'", "").replace(" ", "")
        filename = f"filtered_{safe_name}.csv"
    else:
        #else if no filter applies i imported the datetime module 
        #the timestamp will be saved
        #eg: filtered_20261013_2122.csv
        from datetime import datetime
        filename = f"filtered_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    return dcc.send_data_frame(df.to_csv, filename),True
#callback for downloading the "Analysis Report" 
@app.callback(
    Output("download-report", "data"),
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
        return None
    dfs = parse_multiple(contents)
    idx = selected_file if selected_file is not None else 0
    if idx >= len(dfs):
        idx = 0
    df = dfs[idx]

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

    if report_type == "full":
        report.append("")
        report.append("ORIGINAL DATASET")
        report.append("")
        report.append(df.to_csv(index=False))

    content = "\n".join(report)
    return dict(
        content=content,
        filename="analysis_report.txt"
    )
if __name__ == "__main__":
    app.run(debug=True)
