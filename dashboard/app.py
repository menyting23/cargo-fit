"""cargo-fit dashboard: pick a truck and a customer's items, then see how they pack."""

from __future__ import annotations

import os

import dash_bootstrap_components as dbc
from dash import ALL, Dash, Input, Output, Patch, State, callback, ctx, dcc, html, no_update

from cargo_fit.local_source import LocalDataSource
from cargo_fit.packing import pack
from cargo_fit.plot import empty_figure, plot_result
from cargo_fit.strapi_client import StrapiClient, StrapiError

MAX_ITEMS = int(os.environ.get("MAX_ITEMS", "2000"))

# DATA_FILE set -> standalone mode (reads a seed JSON, e.g. the public demo); otherwise Strapi.
DATA_FILE = os.environ.get("DATA_FILE")
client = LocalDataSource(DATA_FILE) if DATA_FILE else StrapiClient()

app = Dash(__name__, title="cargo-fit", external_stylesheets=[dbc.themes.DARKLY])
server = app.server


def item_row(index: int, options: list[dict]) -> dbc.Row:
    return dbc.Row(
        [
            dbc.Col(
                dcc.Dropdown(options, id={"type": "item-ref", "index": index}, placeholder="Item", className="text-dark"),
                width=7,
            ),
            dbc.Col(dbc.Input(id={"type": "item-qty", "index": index}, type="number", min=1, step=1, placeholder="Qty"), width=3),
            dbc.Col(
                dbc.Button("✕", id={"type": "remove-row", "index": index}, color="secondary", outline=True, size="sm"),
                width=2,
            ),
        ],
        id={"type": "row", "index": index},
        className="g-2 mb-2 align-items-center",
    )


def percent_input(id_: str, label: str, value: int) -> dbc.InputGroup:
    return dbc.InputGroup(
        [dbc.InputGroupText(label), dbc.Input(id=id_, type="number", min=10, max=100, step=1, value=value), dbc.InputGroupText("%")],
        size="sm",
        className="mb-2",
    )


controls = dbc.Card(
    dbc.CardBody(
        [
            html.Div(id="options-alert"),
            dbc.Label("Truck"),
            dcc.Dropdown(id="truck", placeholder="Select truck", className="text-dark mb-3"),
            dbc.Label("Customer"),
            dcc.Dropdown(id="customer", placeholder="Select customer", className="text-dark mb-3"),
            dbc.Label("Items"),
            html.Div(id="item-rows"),
            dbc.Button("+ Add item", id="add-row", color="secondary", size="sm", className="mb-3"),
            html.Details(
                [
                    html.Summary("Settings"),
                    html.Small("Usable share of the cargo box (safety margin):", className="d-block my-2"),
                    percent_input("margin-length", "Length", 90),
                    percent_input("margin-width", "Width", 90),
                    percent_input("margin-height", "Height", 80),
                    html.Small("Minimum base support for stacked items:", className="d-block my-2"),
                    dcc.Slider(50, 100, 5, value=100, id="min-support", marks={50: "50%", 75: "75%", 100: "100%"}),
                ],
                className="mb-3",
            ),
            dbc.Button("Calculate", id="calculate", color="primary", className="w-100"),
            dbc.Button("Reload data", id="reload", color="link", size="sm", className="w-100 mt-1"),
        ]
    )
)

app.layout = dbc.Container(
    [
        dcc.Store(id="item-options", data=[]),
        dcc.Store(id="row-counter", data=1),
        html.H3("cargo-fit", className="my-3"),
        dbc.Alert(
            [
                "Live demo with fictional data. Pick a truck and a customer, add items, then Calculate. ",
                html.A("Source on GitHub", href="https://github.com/menyting23/cargo-fit", target="_blank"),
            ],
            color="info",
            className="py-2",
        )
        if DATA_FILE
        else None,
        dbc.Row(
            [
                dbc.Col(controls, md=4, lg=3),
                dbc.Col(
                    [
                        html.Div(id="calc-alert"),
                        dcc.Loading(dcc.Graph(id="graph", figure=empty_figure("Select a truck and items, then Calculate"))),
                        html.Pre(id="summary", className="mt-3"),
                    ],
                    md=8,
                    lg=9,
                ),
            ]
        ),
    ],
    fluid=True,
)


def error(message: str) -> dbc.Alert:
    return dbc.Alert(message, color="danger", dismissable=True)


@callback(
    Output("truck", "options"),
    Output("customer", "options"),
    Output("options-alert", "children"),
    Input("reload", "n_clicks"),
)
def load_options(_):
    try:
        trucks = [{"label": o.label, "value": o.ref} for o in client.trucks()]
        customers = [{"label": o.label, "value": o.ref} for o in client.customers()]
    except StrapiError as exc:
        return [], [], error(str(exc))
    if not trucks:
        return trucks, customers, dbc.Alert("No trucks in Strapi yet. Add some in the admin panel.", color="warning")
    return trucks, customers, None


@callback(
    Output("item-rows", "children"),
    Output("item-options", "data"),
    Output("row-counter", "data"),
    Output("calc-alert", "children", allow_duplicate=True),
    Input("customer", "value"),
    Input("add-row", "n_clicks"),
    Input({"type": "remove-row", "index": ALL}, "n_clicks"),
    State({"type": "row", "index": ALL}, "id"),
    State("item-options", "data"),
    State("row-counter", "data"),
    prevent_initial_call="initial_duplicate",
)
def update_rows(customer, _add, _remove, row_ids, options, counter):
    trigger = ctx.triggered_id
    if trigger is None or trigger == "customer":
        options = []
        if customer:
            try:
                options = [{"label": o.label, "value": o.ref} for o in client.customer_items(customer)]
            except StrapiError as exc:
                return [item_row(0, [])], [], 1, error(str(exc))
        return [item_row(0, options)], options, 1, None

    rows = Patch()
    if trigger == "add-row":
        rows.append(item_row(counter, options))
        return rows, no_update, counter + 1, no_update

    # remove button: ignore the callback firing for newly-rendered buttons (n_clicks is None)
    if not ctx.triggered[0]["value"]:
        return no_update, no_update, no_update, no_update
    position = [r["index"] for r in row_ids].index(trigger["index"])
    del rows[position]
    return rows, no_update, counter, no_update


@callback(
    Output("graph", "figure"),
    Output("summary", "children"),
    Output("calc-alert", "children"),
    Input("calculate", "n_clicks"),
    State("truck", "value"),
    State({"type": "item-ref", "index": ALL}, "value"),
    State({"type": "item-qty", "index": ALL}, "value"),
    State("margin-length", "value"),
    State("margin-width", "value"),
    State("margin-height", "value"),
    State("min-support", "value"),
    prevent_initial_call=True,
)
def calculate(_, truck_ref, refs, qtys, ml, mw, mh, min_support):
    if not truck_ref:
        return no_update, no_update, error("Select a truck.")

    quantities: dict[str, int] = {}
    for ref, qty in zip(refs, qtys):
        if not ref and not qty:
            continue
        if not ref or not qty or int(qty) < 1:
            return no_update, no_update, error("Every item row needs an item and a quantity of at least 1.")
        quantities[ref] = quantities.get(ref, 0) + int(qty)
    if not quantities:
        return no_update, no_update, error("Add at least one item.")
    if sum(quantities.values()) > MAX_ITEMS:
        return no_update, no_update, error(f"Too many items (max {MAX_ITEMS}).")

    margins = []
    for value in (ml, mw, mh):
        if value is None or not 10 <= value <= 100:
            return no_update, no_update, error("Margins must be between 10 % and 100 %.")
        margins.append(value / 100)

    try:
        truck = client.truck(truck_ref, tuple(margins))
        items = client.items(quantities)
    except (StrapiError, ValueError) as exc:
        return no_update, no_update, error(str(exc))

    result = pack(truck, items, min_support=(min_support or 100) / 100)
    return plot_result(result), result.summary(), None


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8050")), debug=os.environ.get("DASH_DEBUG") == "true")
