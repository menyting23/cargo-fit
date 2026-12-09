"""Plotly 3D view of a packing result."""

from __future__ import annotations

import plotly.graph_objects as go
from plotly.colors import qualitative

from .packing import PackResult

PALETTE = qualitative.Plotly + qualitative.D3 + qualitative.Set3

# triangles for the 6 faces of a box with vertices ordered as in _box_vertices
_I = [7, 0, 0, 0, 4, 4, 6, 6, 4, 0, 3, 2]
_J = [3, 4, 1, 2, 5, 6, 5, 2, 0, 1, 6, 3]
_K = [0, 7, 2, 3, 6, 7, 1, 1, 5, 5, 7, 6]
# edges as a single polyline, None breaks the line
_EDGES = [0, 1, 2, 3, 0, 4, 5, 6, 7, 4, None, 1, 5, None, 2, 6, None, 3, 7]


def _box_vertices(pos, size):
    x, y, z = pos
    l, w, h = size
    xs = [x, x, x + l, x + l, x, x, x + l, x + l]
    ys = [y, y + w, y + w, y, y, y + w, y + w, y]
    zs = [z, z, z, z, z + h, z + h, z + h, z + h]
    return xs, ys, zs


def _edges(pos, size):
    xs, ys, zs = _box_vertices(pos, size)
    pick = lambda vs: [None if i is None else vs[i] for i in _EDGES]  # noqa: E731
    return pick(xs) + [None], pick(ys) + [None], pick(zs) + [None]


def empty_figure(message: str = "") -> go.Figure:
    fig = go.Figure()
    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        xaxis=dict(visible=False),
        yaxis=dict(visible=False),
        height=650,
        annotations=[dict(text=message, showarrow=False, font=dict(size=16))] if message else [],
    )
    return fig


def plot_result(result: PackResult) -> go.Figure:
    truck = result.truck
    refs = sorted({p.item.ref for p in result.placed})
    color = {ref: PALETTE[i % len(PALETTE)] for i, ref in enumerate(refs)}

    fig = go.Figure()
    for ref in refs:
        placed = [p for p in result.placed if p.item.ref == ref]
        xs, ys, zs, i, j, k = [], [], [], [], [], []
        for n, p in enumerate(placed):
            bx, by, bz = _box_vertices(p.position, p.size)
            xs += bx
            ys += by
            zs += bz
            i += [v + 8 * n for v in _I]
            j += [v + 8 * n for v in _J]
            k += [v + 8 * n for v in _K]
        # one mesh per item type keeps the figure fast and gives a clickable legend entry
        fig.add_trace(
            go.Mesh3d(
                x=xs, y=ys, z=zs, i=i, j=j, k=k,
                name=f"{ref} ({len(placed)})", legendgroup=ref, showlegend=True,
                color=color[ref], opacity=0.9, flatshading=True, hoverinfo="name",
            )
        )
        ex, ey, ez = [], [], []
        for p in placed:
            a, b, c = _edges(p.position, p.size)
            ex += a
            ey += b
            ez += c
        fig.add_trace(
            go.Scatter3d(
                x=ex, y=ey, z=ez, mode="lines", legendgroup=ref, showlegend=False,
                line=dict(color="black", width=2), hoverinfo="skip",
            )
        )

    # outline of the usable space and of the full cargo box
    for size, dash, label in ((truck.usable, "dash", "usable space"), ((truck.length, truck.width, truck.height), "solid", "cargo box")):
        a, b, c = _edges((0, 0, 0), size)
        fig.add_trace(
            go.Scatter3d(x=a, y=b, z=c, mode="lines", name=label, line=dict(color="#aaaaaa", width=3, dash=dash), hoverinfo="skip")
        )

    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        height=650,
        margin=dict(l=0, r=0, t=30, b=0),
        legend=dict(itemclick="toggle", itemdoubleclick="toggleothers"),
        scene=dict(
            xaxis=dict(title="Length (cab to doors)", range=[0, truck.length]),
            yaxis=dict(title="Width", range=[0, truck.width]),
            zaxis=dict(title="Height", range=[0, truck.height]),
            aspectmode="data",
        ),
    )
    return fig
