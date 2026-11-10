"""Plots of the Gate 3 evaluation as SVG text, generated from the result file and from nothing else.

No plotting library is used: a figure is a pure function of the numbers in the result, so it can be
regenerated and compared byte for byte, and no dependency is added for it. Every figure has its numbers in a
table of the report as well. Colours come from a validated three-hue categorical set (blue, orange, aqua;
checked for colour-vision deficiency on both surfaces) plus neutral ink; a fourth group is drawn in neutral
with its own marker shape, and every group has a shape of its own, so identity never rests on colour alone.
Each mark carries a ``<title>`` with its exact values.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from html import escape
from typing import Any, Final

_FONT: Final = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"
_STYLE: Final = (
    ".surface{fill:#fcfcfb}.ink{fill:#0b0b0b}.muted{fill:#52514e}.grid{stroke:#e6e5e0;stroke-width:1}"
    ".axis{stroke:#c3c2b7;stroke-width:1}.ref{stroke:#52514e;stroke-width:1}"
    ".s1{fill:#2a78d6}.s2{fill:#eb6834}.s3{fill:#1baf7a}.s4{fill:#52514e}"
    ".l1{stroke:#2a78d6;stroke-width:2;fill:none;stroke-linejoin:round;stroke-linecap:round}"
    ".w1{stroke:#2a78d6;stroke-width:2;stroke-linecap:round}.ring{stroke:#fcfcfb;stroke-width:2}"
    "text{font-family:" + _FONT + ";font-size:12px}.title{font-size:14px;font-weight:600}"
    "@media (prefers-color-scheme: dark){.surface{fill:#1a1a19}.ink{fill:#f0efec}.muted{fill:#c3c2b7}"
    ".grid{stroke:#33332f}.axis{stroke:#52514e}.ref{stroke:#c3c2b7}"
    ".s1{fill:#3987e5}.s2{fill:#d95926}.s3{fill:#199e70}.s4{fill:#c3c2b7}"
    ".l1,.w1{stroke:#3987e5}.ring{stroke:#1a1a19}}"
)
_CHAR: Final = 6.4
"""Estimated width of one character of 12px text, for label fitting."""
_SHORT: Final = {
    "lm_abu_simbel_great_temple": "Abu Simbel",
    "lm_great_sphinx": "Great Sphinx",
    "lm_hatshepsut_temple": "Hatshepsut",
    "lm_qaitbay_citadel": "Qaitbay",
}


def _n(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _svg(width: int, height: int, title: str, subtitle: str, body: Sequence[str]) -> str:
    head = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" '
        f'height="{height}" role="img" aria-label="{escape(title, quote=True)}">'
    )
    parts = [
        head,
        f"<title>{escape(title)}</title>",
        f"<desc>{escape(subtitle)}</desc>",
        f"<style>{_STYLE}</style>",
        f'<rect class="surface" width="{width}" height="{height}"/>',
        f'<text class="ink title" x="16" y="24">{escape(title)}</text>',
        f'<text class="muted" x="16" y="42">{escape(subtitle)}</text>',
        *body,
        "</svg>",
    ]
    return "\n".join(parts) + "\n"


class _Frame:
    """A plot area with linear scales from the unit square (or given ranges) to pixels."""

    def __init__(
        self,
        left: float,
        top: float,
        width: float,
        height: float,
        x_range: tuple[float, float] = (0.0, 1.0),
        y_range: tuple[float, float] = (0.0, 1.0),
    ) -> None:
        self.left, self.top, self.width, self.height = left, top, width, height
        self.x_range, self.y_range = x_range, y_range

    def x(self, value: float) -> float:
        low, high = self.x_range
        return self.left + (value - low) / (high - low) * self.width

    def y(self, value: float) -> float:
        low, high = self.y_range
        return self.top + self.height - (value - low) / (high - low) * self.height

    def axes(
        self, x_label: str, y_label: str, x_ticks: Sequence[float], y_ticks: Sequence[float]
    ) -> list[str]:
        bottom = self.top + self.height
        out: list[str] = []
        for tick in y_ticks:
            out.append(
                f'<line class="grid" x1="{_n(self.left)}" x2="{_n(self.left + self.width)}" '
                f'y1="{_n(self.y(tick))}" y2="{_n(self.y(tick))}"/>'
            )
            out.append(
                f'<text class="muted" x="{_n(self.left - 8)}" y="{_n(self.y(tick) + 4)}" '
                f'text-anchor="end">{_n(tick)}</text>'
            )
        for tick in x_ticks:
            out.append(
                f'<text class="muted" x="{_n(self.x(tick))}" y="{_n(bottom + 18)}" '
                f'text-anchor="middle">{_n(tick)}</text>'
            )
        out.append(
            f'<line class="axis" x1="{_n(self.left)}" x2="{_n(self.left + self.width)}" '
            f'y1="{_n(bottom)}" y2="{_n(bottom)}"/>'
        )
        out.append(
            f'<text class="muted" x="{_n(self.left + self.width / 2)}" y="{_n(bottom + 38)}" '
            f'text-anchor="middle">{escape(x_label)}</text>'
        )
        out.append(
            f'<text class="muted" x="{_n(self.left)}" y="{_n(self.top - 16)}">{escape(y_label)}</text>'
        )
        return out


def _marker(kind: str, x: float, y: float, css: str, tip: str) -> str:
    """A ringed marker of about 8px: circle, triangle, square or diamond."""
    title = f"<title>{escape(tip)}</title>"
    if kind == "circle":
        return f'<circle class="{css} ring" cx="{_n(x)}" cy="{_n(y)}" r="4">{title}</circle>'
    if kind == "square":
        corner = f'x="{_n(x - 3.6)}" y="{_n(y - 3.6)}"'
        return f'<rect class="{css} ring" {corner} width="7.2" height="7.2">{title}</rect>'
    if kind == "triangle":
        points = f"{_n(x)},{_n(y - 4.8)} {_n(x + 4.6)},{_n(y + 3.6)} {_n(x - 4.6)},{_n(y + 3.6)}"
    else:
        points = f"{_n(x)},{_n(y - 5)} {_n(x + 5)},{_n(y)} {_n(x)},{_n(y + 5)} {_n(x - 5)},{_n(y)}"
    return f'<polygon class="{css} ring" points="{points}">{title}</polygon>'


def _ticks(low: float, high: float, step: float) -> list[float]:
    count = round((high - low) / step)
    return [round(low + index * step, 6) for index in range(count + 1)]


def risk_coverage(results: Mapping[str, Any]) -> str:
    """Selective prediction of the production rule score: risk among accepted images against coverage."""
    reference = results["recognition"]["reference"]
    curve = results["recognition"]["variants"][reference]["risk_coverage"]
    frame = _Frame(64, 76, 520, 280)
    body = frame.axes(
        "coverage: share of all evaluated images accepted",
        "risk: share of accepted images that are wrong or unknown",
        _ticks(0, 1, 0.2),
        _ticks(0, 1, 0.2),
    )
    points = sorted((point["coverage"], point["risk"]) for point in curve)
    if points:
        path = " ".join(f"{_n(frame.x(c))},{_n(frame.y(r))}" for c, r in points)
        body.append(f'<polyline class="l1" points="{path}"/>')
        for point in curve:
            tip = (
                f"threshold {point['threshold']:.3f}: coverage {point['coverage']:.3f}, risk "
                f"{point['risk']:.3f} ({point['accepted_known']} known and {point['accepted_unknown']} "
                "unknown images accepted)"
            )
            body.append(_marker("circle", frame.x(point["coverage"]), frame.y(point["risk"]), "s1", tip))
        end_c, end_r = points[-1]
        body.append(
            f'<text class="ink" x="{_n(frame.x(end_c) - 8)}" y="{_n(frame.y(end_r) - 10)}" '
            f'text-anchor="end">all accepted: risk {end_r:.2f}</text>'
        )
    return _svg(
        640,
        400,
        "Risk and coverage of the recognition score",
        f"Similarity threshold swept over the {results['split']} split; known, near-OOD and far-OOD images.",
        body,
    )


def reliability(results: Mapping[str, Any]) -> str:
    """Stated confidence against accuracy among accepted known images, in ten bins."""
    reference = results["recognition"]["reference"]
    block = results["recognition"]["variants"][reference]["reliability"]
    frame = _Frame(64, 76, 520, 280)
    body = frame.axes(
        "rescaled confidence of the identification (bin mean)",
        "accuracy of accepted known images in the bin",
        _ticks(0, 1, 0.2),
        _ticks(0, 1, 0.2),
    )
    body.append(
        f'<line class="ref" x1="{_n(frame.x(0))}" y1="{_n(frame.y(0))}" x2="{_n(frame.x(1))}" '
        f'y2="{_n(frame.y(1))}"/>'
    )
    body.append(
        f'<text class="muted" x="{_n(frame.x(0.62))}" y="{_n(frame.y(0.56))}">'
        "confidence equals accuracy</text>"
    )
    for item in block["bins"]:
        if not item["count"]:
            continue
        tip = (
            f"confidence {item['lower']:.1f} to {item['upper']:.1f}: {item['count']} images, mean "
            f"confidence {item['mean_confidence']:.3f}, accuracy {item['accuracy']:.3f}"
        )
        body.append(_marker("circle", frame.x(item["mean_confidence"]), frame.y(item["accuracy"]), "s1", tip))
    ece = block["ece"]
    return _svg(
        640,
        400,
        "Reliability of the stated confidence",
        "Expected calibration error "
        + (f"{ece:.3f}" if ece is not None else "not available")
        + ": the confidence is a rescaled score, not a probability.",
        body,
    )


_GROUPS: Final = (
    ("primary", "known landmark", "circle", "s1"),
    ("distractor_near", "near-OOD lookalike", "triangle", "s2"),
    ("distractor_far", "far-OOD image", "square", "s3"),
    ("ambiguous", "ambiguous view", "diamond", "s4"),
)


def similarity_margin(results: Mapping[str, Any]) -> str:
    """Every evaluated image by its two decision scores, with the two thresholds of the production rule."""
    recognition = results["recognition"]
    policy = recognition["variants"][recognition["reference"]]["policy"]
    rows = [row for row in recognition["rows"] if row["similarity"] is not None]
    low_x = math.floor(min([0.0, *(row["similarity"] for row in rows)]) * 5) / 5
    high_y = math.ceil(max([0.6, *(row["margin"] for row in rows)]) * 5) / 5
    frame = _Frame(64, 96, 560, 320, (low_x, 1.0), (0.0, high_y))
    body = frame.axes(
        "similarity to the nearest gallery landmark",
        "margin over the second landmark",
        _ticks(frame.x_range[0], 1.0, 0.2),
        _ticks(0.0, frame.y_range[1], 0.2),
    )
    legend_x = 16.0
    present = {row["label_status"] for row in rows}
    for status, label, kind, css in _GROUPS:
        if status not in present:
            continue
        body.append(_marker(kind, legend_x + 6, 62, css, label))
        body.append(f'<text class="muted" x="{_n(legend_x + 16)}" y="66">{escape(label)}</text>')
        legend_x += 28 + len(label) * _CHAR
    threshold_x, threshold_y = frame.x(policy["threshold"]), frame.y(policy["min_margin"])
    body.append(
        f'<line class="ref" x1="{_n(threshold_x)}" x2="{_n(threshold_x)}" y1="{_n(frame.top)}" '
        f'y2="{_n(frame.top + frame.height)}"/>'
    )
    body.append(
        f'<line class="ref" x1="{_n(frame.left)}" x2="{_n(frame.left + frame.width)}" '
        f'y1="{_n(threshold_y)}" y2="{_n(threshold_y)}"/>'
    )
    body.append(
        f'<text class="ink" x="{_n(frame.left + frame.width - 6)}" y="{_n(frame.top + 14)}" '
        f'text-anchor="end">accepted: right of {policy["threshold"]:.3f} and above '
        f"{policy['min_margin']:.3f}</text>"
    )
    order = {status: index for index, (status, *_rest) in enumerate(_GROUPS)}
    for row in sorted(rows, key=lambda item: (-order.get(item["label_status"], 9), item["image_id"])):
        match = next((group for group in _GROUPS if group[0] == row["label_status"]), _GROUPS[3])
        named = row["truth"] or row["distractor_category"] or row["label_status"]
        tip = (
            f"{row['image_id']} ({named}): similarity {row['similarity']:.3f}, margin {row['margin']:.3f}, "
            f"{'accepted as ' + str(row['predicted']) if row['accepted'] else 'rejected'}"
        )
        body.append(_marker(match[2], frame.x(row["similarity"]), frame.y(row["margin"]), match[3], tip))
    return _svg(
        680,
        470,
        "Decision scores of every evaluated image",
        f"{len(rows)} images of the {results['split']} split; lines mark the calibrated thresholds.",
        body,
    )


_PANELS: Final = (
    ("false_rejection_rate", "known images rejected", 0.05),
    ("near_false_acceptance_rate", "near-OOD accepted", 0.15),
    ("far_false_acceptance_rate", "far-OOD accepted", 0.05),
)


def operating_points(results: Mapping[str, Any]) -> str:
    """One row per recognition variant, one panel per rate: estimate, 95 % interval and the target."""
    variants = results["recognition"]["variants"]
    names = list(variants)
    label_width = max(len(name) for name in names) * _CHAR + 16
    panel_width, gap, row_height, top = 170.0, 28.0, 26.0, 96.0
    height = int(top + row_height * len(names) + 56)
    width = int(label_width + (panel_width + gap) * len(_PANELS) + 16)
    body: list[str] = []
    for index, name in enumerate(names):
        y = top + row_height * index + row_height / 2
        body.append(
            f'<text class="ink" x="{_n(label_width - 8)}" y="{_n(y + 4)}" text-anchor="end">'
            f"{escape(name)}</text>"
        )
    for position, (key, label, target) in enumerate(_PANELS):
        frame = _Frame(
            label_width + position * (panel_width + gap), top, panel_width, row_height * len(names)
        )
        bottom = top + row_height * len(names)
        body.append(f'<text class="muted" x="{_n(frame.left)}" y="{_n(top - 12)}">{escape(label)}</text>')
        for tick in (0.0, 0.5, 1.0):
            body.append(
                f'<line class="grid" x1="{_n(frame.x(tick))}" x2="{_n(frame.x(tick))}" y1="{_n(top)}" '
                f'y2="{_n(bottom)}"/>'
            )
            body.append(
                f'<text class="muted" x="{_n(frame.x(tick))}" y="{_n(bottom + 16)}" '
                f'text-anchor="middle">{_n(tick)}</text>'
            )
        body.append(
            f'<line class="ref" x1="{_n(frame.x(target))}" x2="{_n(frame.x(target))}" y1="{_n(top)}" '
            f'y2="{_n(bottom)}"><title>target: at most {target}</title></line>'
        )
        body.append(
            f'<text class="muted" x="{_n(frame.x(target) + 4)}" y="{_n(bottom + 32)}">'
            f"target {_n(target)}</text>"
        )
        for index, name in enumerate(names):
            value = variants[name]["open_set"][key]
            if value["value"] is None:
                continue
            y = top + row_height * index + row_height / 2
            interval = value["ci95"]
            if interval:
                body.append(
                    f'<line class="w1" x1="{_n(frame.x(interval[0]))}" x2="{_n(frame.x(interval[1]))}" '
                    f'y1="{_n(y)}" y2="{_n(y)}"/>'
                )
            tip = f"{name}, {label}: {value['count']}/{value['n']} = {value['value']:.3f}" + (
                f", 95 % interval {interval[0]:.3f} to {interval[1]:.3f}" if interval else ""
            )
            body.append(_marker("circle", frame.x(value["value"]), y, "s1", tip))
    return _svg(
        width,
        height,
        "Operating points of the recognition variants",
        f"Rates on the {results['split']} split with 95 % intervals over photographer groups; "
        "thresholds from the calibration split.",
        body,
    )


def near_ood_categories(results: Mapping[str, Any]) -> str:
    """Near-OOD false acceptance per lookalike category under the production policy."""
    recognition = results["recognition"]
    table = recognition["variants"][recognition["reference"]]["near_ood_by_category"]
    rows = sorted(
        ((name.removeprefix("Category:"), entry) for name, entry in table.items()),
        key=lambda item: (-item[1]["false_accepts"], item[0]),
    )
    label_width = max([len(name) for name, _ in rows] or [10]) * _CHAR + 16
    row_height, top, bar_width = 26.0, 76.0, 300.0
    height = int(top + row_height * max(len(rows), 1) + 40)
    width = int(label_width + bar_width + 120)
    largest = max([entry["n"] for _name, entry in rows] or [1])
    body: list[str] = []
    for index, (name, entry) in enumerate(rows):
        y = top + row_height * index
        body.append(
            f'<text class="ink" x="{_n(label_width - 8)}" y="{_n(y + 17)}" text-anchor="end">'
            f"{escape(name)}</text>"
        )
        length = bar_width * entry["false_accepts"] / largest
        if length > 0:
            radius = min(4.0, length / 2)
            x0, x1 = label_width, label_width + length
            body.append(
                f'<path class="s2" d="M{_n(x0)},{_n(y + 5)} H{_n(x1 - radius)} Q{_n(x1)},{_n(y + 5)} '
                f"{_n(x1)},{_n(y + 5 + radius)} V{_n(y + 21 - radius)} Q{_n(x1)},{_n(y + 21)} "
                f'{_n(x1 - radius)},{_n(y + 21)} H{_n(x0)} Z"><title>{escape(name)}: '
                f"{entry['false_accepts']} of {entry['n']} accepted</title></path>"
            )
        body.append(
            f'<text class="muted" x="{_n(label_width + length + 8)}" y="{_n(y + 17)}">'
            f"{entry['false_accepts']} of {entry['n']}</text>"
        )
    body.append(
        f'<line class="axis" x1="{_n(label_width)}" x2="{_n(label_width)}" y1="{_n(top)}" '
        f'y2="{_n(top + row_height * max(len(rows), 1))}"/>'
    )
    return _svg(
        width,
        height,
        "Near-OOD images accepted, by lookalike category",
        f"Images accepted as a known landmark, of the category's images in the {results['split']} split.",
        body,
    )


def render_plots(results: Mapping[str, Any]) -> dict[str, str]:
    """File name to SVG text for every figure of the report."""
    return {
        "risk_coverage.svg": risk_coverage(results),
        "reliability.svg": reliability(results),
        "similarity_margin.svg": similarity_margin(results),
        "operating_points.svg": operating_points(results),
        "near_ood_categories.svg": near_ood_categories(results),
    }


def short_name(landmark_id: str) -> str:
    return _SHORT.get(landmark_id, landmark_id)
