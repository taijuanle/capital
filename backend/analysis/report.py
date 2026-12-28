"""把一条运行记录导出成离线网页报告和 CSV 表格（spec.md US2，research.md R8）。

只读运行记录，不重新计算；同一条记录多次导出，除导出时间外内容相同。
网页不引用任何外部脚本、字体或图片，图形是内联 SVG；CSV 为带 BOM 的 UTF-8。
"""

from __future__ import annotations

import csv
import io
import math
from datetime import datetime
from decimal import Decimal
from html import escape

from backend.analysis.compare import BIAS_WARNING

REPORT_KINDS = ("BACKTEST", "COMPARE_ITEM", "REPLAY", "ROBUSTNESS")
TABLES = ("fills", "equity", "rows")

UP, DOWN, STRATEGY, BUY_HOLD, MUTED = "#d9363e", "#2f9e44", "#2b59c3", "#8a94a6", "#6b7280"

KIND_TEXT = {
    "BACKTEST": "回测",
    "COMPARE_ITEM": "对比中的一次回测",
    "REPLAY": "历史重放",
    "ROBUSTNESS": "参数稳健性网格",
}

# (字段, 名称, 显示方式)：rate 按百分比，money 按金额，flag 为是否计入
FEE_FIELDS = {
    "CN": (
        ("commission_rate", "佣金率", "rate"),
        ("commission_min", "最低佣金", "money"),
        ("stamp_tax_sell", "卖出印花税", "rate"),
        ("transfer_fee_rate", "过户费率", "rate"),
        ("slippage", "滑点", "rate"),
    ),
    "US": (
        ("commission_per_share", "每股佣金", "money"),
        ("commission_min", "最低佣金", "money"),
        ("platform_per_share", "每股平台费", "money"),
        ("platform_min", "最低平台费", "money"),
        ("commission_platform_cap_rate", "佣金加平台费上限（占成交额）", "rate"),
        ("settlement_per_share", "每股交收费", "money"),
        ("sec_fee_enabled", "卖出监管费", "flag"),
        ("slippage", "滑点", "rate"),
    ),
}

FEE_PARTS = (
    ("commission", "佣金"),
    ("stamp_tax", "印花税"),
    ("transfer_fee", "过户费"),
    ("platform_fee", "平台费"),
    ("settlement_fee", "交收费"),
    ("total", "费用合计"),
)
MARKET_FEE_SKIP = {
    "CN": {"platform_fee", "settlement_fee"},
    "US": {"stamp_tax", "transfer_fee"},
}


class ExportError(ValueError):
    pass


# ---- 格式 ----


def pct(v, digits: int = 2) -> str:
    if v is None:
        return "—"
    return f"{float(v) * 100:.{digits}f}%"


def signed_pct(v, digits: int = 2) -> str:
    if v is None:
        return "—"
    return f"{'+' if float(v) > 0 else ''}{float(v) * 100:.{digits}f}%"


def money(v) -> str:
    if v is None or v == "":
        return "—"
    return f"{Decimal(str(v)):,.2f}"


def rate(v) -> str:
    """费率之类的小比例：按原值换成百分比，不丢位数（0.00025 → 0.025%）。"""
    s = format((Decimal(str(v)) * 100).normalize(), "f")
    return f"{s}%"


def metric_value(m: dict, currency: str) -> str:
    v = m.get("value")
    if v is None:
        return "—"
    if isinstance(v, str):
        return v
    unit = m.get("unit", "")
    if unit == "%":
        return pct(v)
    if unit == "":
        return f"{v:.2f}"
    if unit in ("元", "美元"):
        return f"{money(v)} {currency}"
    return f"{v:,} {unit}" if isinstance(v, int) else f"{v:,.2f} {unit}"


def tone(v) -> str:
    if v is None or float(v) == 0:
        return ""
    return "up" if float(v) > 0 else "down"


def side_text(side: str) -> str:
    return "买入" if side == "BUY" else "卖出"


def axis_value(axis: dict, v) -> str:
    if axis.get("type") == "percent":
        return f"{format((Decimal(str(v)) * 100).normalize(), 'f')}%"
    return str(v)


# ---- HTML 片段 ----


def _e(x) -> str:
    return escape("" if x is None else str(x))


def _table(head: list[str], rows: list[list[str]], numeric: set[int] | None = None) -> str:
    """单元格内容已转义或是可信的 HTML 片段；numeric 为右对齐的列号。"""
    numeric = numeric or set()
    th = "".join(
        f'<th class="{"num" if i in numeric else ""}">{_e(h)}</th>' for i, h in enumerate(head)
    )
    body = "".join(
        "<tr>"
        + "".join(f'<td class="{"num" if i in numeric else ""}">{c}</td>' for i, c in enumerate(r))
        + "</tr>"
        for r in rows
    )
    return f"<table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table>"


def _colored(text: str, v) -> str:
    cls = tone(v)
    return f'<span class="{cls}">{_e(text)}</span>' if cls else _e(text)


def _section(title: str, body: str, note: str = "") -> str:
    n = f'<p class="muted">{_e(note)}</p>' if note else ""
    return f"<section><h2>{_e(title)}</h2>{n}{body}</section>"


def _empty(text: str) -> str:
    return f'<p class="muted">{_e(text)}</p>'


# ---- SVG ----

W, PAD_L, PAD_R, PAD_T, PAD_B = 960, 64, 16, 12, 28


def _scale(lo: float, hi: float, h: int):
    if hi == lo:
        hi, lo = hi + 1, lo - 1
    inner = h - PAD_T - PAD_B
    return lambda v: PAD_T + (hi - v) / (hi - lo) * inner


def _x(n: int):
    inner = W - PAD_L - PAD_R
    return lambda i: PAD_L + (i / max(n - 1, 1)) * inner


def _path(xs, ys) -> str:
    pts = [f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys, strict=True) if y is not None]
    return "M" + " L".join(pts) if pts else ""


def _line(xs, ys, color: str) -> str:
    return f'<path d="{_path(xs, ys)}" class="line" stroke="{color}"/>'


def _date_ticks(dates: list[str], x, h: int) -> str:
    n = len(dates)
    idx = sorted({0, n // 4, n // 2, 3 * n // 4, n - 1}) if n else []
    anchor = {0: "start", n - 1: "end"}
    return "".join(
        f'<text x="{x(i):.1f}" y="{h - 8}" text-anchor="{anchor.get(i, "middle")}" '
        f'class="tick">{_e(dates[i])}</text>'
        for i in idx
    )


def nice_ticks(lo: float, hi: float, max_ticks: int = 7) -> list[float]:
    if hi == lo:
        pad = abs(hi) * 0.01 or 0.01
        lo, hi = lo - pad, hi + pad
    top = math.floor(math.log10(hi - lo))
    for exp in range(top - 2, top + 2):
        for m in (1, 2, 2.5, 5):
            step = m * 10.0**exp
            first = math.floor(lo / step + 1e-9)
            last = math.ceil(hi / step - 1e-9)
            if last - first + 1 <= max_ticks:
                return [round(k * step, 12) for k in range(first, last + 1)]
    return [lo, hi]


def _y_ticks(ticks: list[float], y, fmt) -> str:
    out = []
    for v in ticks:
        yy = y(v)
        out.append(
            f'<line x1="{PAD_L}" x2="{W - PAD_R}" y1="{yy:.1f}" y2="{yy:.1f}" class="grid"/>'
            f'<text x="{PAD_L - 6}" y="{yy + 4:.1f}" text-anchor="end" class="tick">'
            f"{_e(fmt(v))}</text>"
        )
    return "".join(out)


def equity_svg(equity: list[dict], initial_cash: float) -> str:
    if not equity:
        return _empty("没有逐日记录。")
    h = 280
    dates = [r["date"] for r in equity]
    strat = [float(r["equity"]) / initial_cash - 1 for r in equity]
    bh = [
        float(r["buy_hold_equity"]) / initial_cash - 1 if r.get("buy_hold_equity") else None
        for r in equity
    ]
    vals = strat + [v for v in bh if v is not None]
    ticks = nice_ticks(min(vals), max(vals))
    x, y = _x(len(equity)), _scale(ticks[0], ticks[-1], h)
    xs = [x(i) for i in range(len(equity))]
    return (
        f'<svg viewBox="0 0 {W} {h}" role="img" aria-label="资金曲线">'
        + _y_ticks(ticks, y, lambda v: f"{v * 100:+.4g}%" if v else "0%")
        + _line(xs, [y(v) if v is not None else None for v in bh], BUY_HOLD)
        + _line(xs, [y(v) for v in strat], STRATEGY)
        + _date_ticks(dates, x, h)
        + "</svg>"
    )


def position_svg(equity: list[dict]) -> str:
    if not equity:
        return ""
    h = 110
    x, y = _x(len(equity)), _scale(0.0, 1.0, h)
    xs = [x(i) for i in range(len(equity))]
    top = _path(xs, [y(float(r["position_pct"])) for r in equity])
    area = f"{top} L{xs[-1]:.1f},{y(0):.1f} L{xs[0]:.1f},{y(0):.1f} Z"
    return (
        f'<svg viewBox="0 0 {W} {h}" role="img" aria-label="仓位占比">'
        + _y_ticks([0.0, 0.25, 0.5, 0.75, 1.0], y, lambda v: f"{v * 100:.0f}%")
        + f'<path d="{area}" fill="{STRATEGY}" fill-opacity="0.18" stroke="none"/>'
        + _date_ticks([r["date"] for r in equity], x, h)
        + "</svg>"
    )


def price_svg(equity: list[dict], markers: list[dict]) -> str:
    rows = [r for r in equity if r.get("close")]
    if not rows:
        return _empty("没有价格记录。")
    h = 300
    dates = [r["date"] for r in rows]
    closes = [float(r["close"]) for r in rows]
    pos = {d: i for i, d in enumerate(dates)}
    mk = [(pos[m["date"]], float(m["price"]), m["side"]) for m in markers if m["date"] in pos]
    vals = closes + [p for _, p, _ in mk]
    ticks = nice_ticks(min(vals), max(vals))
    x, y = _x(len(rows)), _scale(ticks[0], ticks[-1], h)
    tri = []
    for i, p, side in mk:
        cx, cy = x(i), y(p)
        if side == "BUY":
            pts = f"{cx:.1f},{cy + 3:.1f} {cx - 5:.1f},{cy + 12:.1f} {cx + 5:.1f},{cy + 12:.1f}"
            tri.append(f'<polygon points="{pts}" fill="{UP}"/>')
        else:
            pts = f"{cx:.1f},{cy - 3:.1f} {cx - 5:.1f},{cy - 12:.1f} {cx + 5:.1f},{cy - 12:.1f}"
            tri.append(f'<polygon points="{pts}" fill="{DOWN}"/>')
    return (
        f'<svg viewBox="0 0 {W} {h}" role="img" aria-label="价格走势与买卖点">'
        + _y_ticks(ticks, y, lambda v: f"{v:,.10g}")
        + _line([x(i) for i in range(len(rows))], [y(c) for c in closes], "#374151")
        + "".join(tri)
        + _date_ticks(dates, x, h)
        + "</svg>"
    )


# ---- 各部分 ----


def _currency(stock: dict) -> str:
    return "元" if stock.get("market") == "CN" else "美元"


def _metric(ms: list[dict], key: str):
    return next((m["value"] for m in ms if m["key"] == key), None)


def _header(rec: dict, stock: dict, exported_at: datetime) -> str:
    r = rec["result"]
    summary = r.get("summary", {})
    start = summary.get("start_effective") or rec.get("start")
    end = summary.get("end") or rec.get("end")
    cash = (rec.get("request") or {}).get("initial_cash")
    meta = [
        ("记录类型", KIND_TEXT.get(rec["kind"], rec["kind"])),
        ("区间", f"{start} 至 {end}"),
        ("初始资金", f"{money(cash)} {_currency(stock)}" if cash else "—"),
        ("运行编号", rec["run_id"]),
        ("运行时间", str(rec.get("created_at", "")).replace("T", " ")),
        ("引擎版本", rec.get("engine_version", "")),
    ]
    dl = "".join(f"<div><dt>{_e(k)}</dt><dd>{_e(v)}</dd></div>" for k, v in meta)
    when = f'<span id="exported-at">{_e(exported_at.strftime("%Y-%m-%d %H:%M"))}</span>'
    name = stock.get("name", rec.get("symbol"))
    title = f"{name}（{rec.get('symbol')}）· {rec.get('strategy_name')}"
    return (
        f"<header><h1>{_e(title)}</h1><dl>{dl}"
        f"<div><dt>导出时间</dt><dd>{when}</dd></div></dl></header>"
    )


def _verdict(r: dict) -> str:
    s = _metric(r["metrics"]["strategy"], "total_return")
    b = _metric(r["metrics"]["buy_hold"], "total_return")
    if s is None:
        return ""
    line = "这段时间没有买入持有的对照数据。"
    if b is not None:
        gap = s - b
        pts = f"{abs(gap) * 100:.2f}"
        if abs(gap) < 0.00005:
            line = "策略和一直拿着不动的结果一样。"
        elif gap > 0:
            line = f"策略比一直拿着不动多赚 {pts} 个百分点。"
        else:
            line = f"策略比一直拿着不动少赚 {pts} 个百分点。"

    def figure(label: str, v, size: str) -> str:
        return (
            f'<div><div class="muted">{label}</div>'
            f'<div class="{size} {tone(v)}">{_e(signed_pct(v))}</div></div>'
        )

    return (
        '<section class="verdict">'
        + figure("策略总收益", s, "big")
        + figure("一直拿着不动", b, "mid")
        + f'<p class="lead">{_e(line)}</p></section>'
    )


def _notes(notes: list[str]) -> str:
    items = "".join(f"<li>{_e(n)}</li>" for n in notes)
    warn = f'<p class="warn">{_e(BIAS_WARNING)}</p>'
    return _section("结果说明", (f'<ul class="notes">{items}</ul>' if items else "") + warn)


def _metrics(r: dict, currency: str) -> str:
    bh = {m["key"]: m for m in r["metrics"]["buy_hold"]}
    rows = [
        [
            _e(m["label"]),
            _e(metric_value(m, currency)),
            _e(metric_value(bh[m["key"]], currency)) if m["key"] in bh else "—",
            f'<span class="muted">{_e(m["explanation"])}</span>',
        ]
        for m in r["metrics"]["strategy"]
    ]
    rows += [
        [
            _e(m["label"]),
            "—",
            _e(metric_value(m, currency)),
            f'<span class="muted">{_e(m["explanation"])}</span>',
        ]
        for m in r["metrics"]["buy_hold"]
        if m["key"] not in {x["key"] for x in r["metrics"]["strategy"]}
    ]
    return _section("指标对照", _table(["指标", "策略", "买入持有", "说明"], rows, {1, 2}))


def _fund_plan(fp: dict | None, currency: str) -> str:
    if not fp:
        return ""
    weights = "、".join(pct(w, 1) for w in fp["tier_weights"])
    base = "这一轮开始时的总资产" if fp["base_on"] == "EQUITY_AT_ROUND_START" else "初始资金"
    text = (
        f"分 {fp['tiers']} 档买入，各档比例 {weights}（按{base}算），"
        f"买入后现金不低于总资产的 {pct(fp['reserve_cash_pct'], 0)}。"
        f"档位用完后又出现加仓信号 {fp['blocked']['FUND_PLAN_EXHAUSTED']} 次；"
        f"为保留现金少买或没买 {fp['blocked']['RESERVE_CASH']} 次。"
    )
    rows = [
        [str(i), str(u["tier"]), _e(u["date"]), f"{money(u['amount'])} {currency}"]
        for i, rnd in enumerate(fp["rounds"], start=1)
        for u in rnd
    ]
    table = _table(["轮次", "档位", "日期", "投入"], rows, {3}) if rows else ""
    return _section("资金计划使用情况", f"<p>{_e(text)}</p>{table}")


def _diag_value(item: dict) -> str:
    v = item.get("value")
    if v is None:
        return "—"
    if isinstance(v, str):
        return v
    unit = item.get("unit", "")
    if unit == "%":
        return pct(v)
    return f"{v:,} {unit}" if isinstance(v, int) else f"{v:,.2f} {unit}"


def _diagnostics(d: dict) -> str:
    rows = [
        [
            _e(it["label"]),
            _e(_diag_value(it)),
            f'<span class="muted">{_e(it["explanation"])}</span>',
        ]
        for it in d.get("summary", {}).values()
    ]
    body = _table(["项目", "结果", "说明"], rows, {1}) if rows else _empty("没有诊断结果。")
    return _section("交易习惯诊断", body)


def _fills(fills: list[dict], currency: str) -> str:
    rows = [
        [
            _e(f["date"]),
            f'<span class="{"up" if f["side"] == "BUY" else "down"}">{side_text(f["side"])}</span>',
            _e(f["price"]),
            f"{f['quantity']:,}",
            _e(money(f["amount"])),
            _e(money(f["fees"]["total"])),
            _e(money(f["cash_after"])),
            _e(f.get("reason") or ""),
        ]
        for f in fills
    ]
    body = (
        _table(
            ["日期", "方向", "成交价", "数量", "成交额", "费用", "成交后现金", "原因"],
            rows,
            {2, 3, 4, 5, 6},
        )
        if rows
        else _empty("这段时间里没有成交。")
    )
    return _section(f"逐笔成交（{len(fills)} 笔，金额单位：{currency}）", body)


def _rounds(rounds: list[dict], currency: str) -> str:
    rows = [
        [
            str(r["round_id"]),
            _e(r["start_date"]),
            _e(r["end_date"] or "未清仓"),
            _e(r["avg_cost"] or "—"),
            _e(money(r["buy_cost"])),
            _colored(money(r["pnl"]), float(r["pnl"])),
            _colored(signed_pct(r["pnl_pct"]), r["pnl_pct"]),
            _e(pct(r["max_floating_loss_pct"])),
            str(r["longest_underwater_days"]),
        ]
        for r in rounds
    ]
    head = [
        "轮次",
        "开始",
        "结束",
        "平均成本",
        "买入金额",
        "盈亏",
        "收益率",
        "最大浮亏",
        "最长亏损天数",
    ]
    body = _table(head, rows, {3, 4, 5, 6, 7, 8}) if rows else _empty("没有完整的一轮交易。")
    return _section(f"按轮统计（金额单位：{currency}）", body)


def _blocked(blocked: list[dict]) -> str:
    rows = [[_e(b["date"]), _e(b["reason_text"]), _e(b["detail"])] for b in blocked]
    body = _table(["日期", "原因", "详情"], rows) if rows else _empty("没有被规则挡住的下单。")
    return _section(f"被规则挡住（{len(blocked)} 次）", body)


def _settings(rec: dict, stock: dict) -> str:
    parts = []
    snap = rec.get("strategy_snapshot") or {}
    defs = (snap.get("raw") or {}).get("params") or {}
    given = (rec.get("request") or {}).get("params") or {}
    if defs:
        rows = []
        for k, d in defs.items():
            v = given.get(k, d.get("default"))
            shown = axis_value(d, v) if d.get("type") == "percent" else str(v)
            rows.append([_e(d.get("label", k)), _e(shown)])
        parts.append("<h3>策略参数</h3>" + _table(["参数", "取值"], rows, {1}))
    parts.append(_fees(rec, stock))
    dv = rec.get("data_version") or {}
    rows = [
        [_e(sym), _e(name), f"<code>{_e(str(h)[:12])}</code>"]
        for sym, files in dv.items()
        for name, h in files.items()
    ]
    if rows:
        parts.append(
            "<h3>数据版本</h3>"
            '<p class="muted">每个数据文件内容的校验值（前 12 位）；数据更新过，校验值就会变。</p>'
            + _table(["代码", "文件", "校验值"], rows)
        )
    return _section("运行设置", "".join(parts))


def _fees(rec: dict, stock: dict) -> str:
    market = stock.get("market")
    segs = ((rec.get("config_snapshot") or {}).get("fees") or {}).get(market) or []
    if not segs:
        return ""
    summary = rec["result"].get("summary", {})
    start = summary.get("start_effective") or rec.get("start") or ""
    end = summary.get("end") or rec.get("end") or "9999"
    used = [
        s
        for i, s in enumerate(segs)
        if s["from"] <= end and (i + 1 == len(segs) or segs[i + 1]["from"] > start)
    ]
    currency = _currency(stock)
    head = ["费用", *[f"{s['from']} 起" for s in used]]
    rows = []
    for key, label, kind in FEE_FIELDS[market]:
        cells = []
        for s in used:
            v = s.get(key)
            if kind == "rate":
                cells.append(rate(v))
            elif kind == "money":
                cells.append(f"{v} {currency}")
            else:
                cells.append("计入" if v else "不计")
        rows.append([_e(label), *map(_e, cells)])
    return "<h3>交易费用</h3>" + _table(head, rows, set(range(1, len(head))))


def _replay(r: dict) -> str:
    rp = r.get("replay")
    if not rp:
        return ""
    rev = rp["reveal"]
    rows = [
        [
            _e(x["label"]),
            _colored(
                signed_pct(_metric(x["metrics"], "total_return")),
                _metric(x["metrics"], "total_return"),
            ),
            _colored(signed_pct(x["vs_buy_hold"]), x["vs_buy_hold"]),
            _e(pct(_metric(x["metrics"], "max_drawdown"))),
            str(x["buy_count"]),
            str(x["sell_count"]),
        ]
        for x in rp["rows"]
    ]
    table = _table(
        ["做法", "总收益", "比买入持有", "最大回撤", "买入笔数", "卖出笔数"], rows, {1, 2, 3, 4, 5}
    )
    journal = "".join(
        f'<li><span class="muted">{_e(j.get("date") or "")}</span> {_e(j["text"])}</li>'
        for j in rp.get("journal", [])
    )
    reveal = (
        f"<p>这次重放的是 {_e(rev['name'])}（{_e(rev['symbol'])}），"
        f"{_e(rev['start'])} 至 {_e(rev['end'])}。</p>"
    )
    return _section("三方对比", reveal + table) + _section(
        "交易日记", f'<ul class="journal">{journal}</ul>' if journal else _empty("没有写日记。")
    )


def _robustness(r: dict) -> str:
    axes = r["axes"]
    s = r["summary"]
    h = r["halves"]
    y = r["yearly"]

    def params_text(p):
        return "，".join(f"{a['label']} {axis_value(a, p[a['param']])}" for a in axes) if p else "—"

    lead = (
        f"{s['count']} 组参数里，有 {s['beat_count']} 组跑赢一直拿着不动"
        f"（{pct(s['beat_ratio'], 0)}）。"
        f"比买入持有的中位数 {signed_pct(s['vs_buy_hold_median'])}，一半的组合落在 "
        f"{signed_pct(s['vs_buy_hold_q1'])} 到 {signed_pct(s['vs_buy_hold_q3'])} 之间。"
    )
    parts = [f'<p class="lead">{_e(lead)}</p>']
    if s.get("best"):
        parts.append(
            f"<p>最好的一组：{_e(params_text(s['best']['params']))}，比买入持有 "
            f"{_colored(signed_pct(s['best']['vs_buy_hold']), s['best']['vs_buy_hold'])}。</p>"
            f'<p class="warn">{_e(r["bias_warning"])}</p>'
        )
    out = _section("参数稳健性汇总", "".join(parts))

    head = [a["label"] for a in axes] + [
        "当前",
        "总收益",
        "比买入持有",
        "最大回撤",
        "交易轮数",
        "前半段比买入持有",
        "后半段比买入持有",
    ]
    rows = [
        [_e(axis_value(a, row["params"][a["param"]])) for a in axes]
        + [
            "是" if row["is_current"] else "",
            _colored(signed_pct(row["total_return"]), row["total_return"]),
            _colored(signed_pct(row["vs_buy_hold"]), row["vs_buy_hold"]),
            _e(pct(row["max_drawdown"])),
            str(row["round_trips"]),
            _e(signed_pct((row.get("first_half") or {}).get("vs_buy_hold"))),
            _e(signed_pct((row.get("second_half") or {}).get("vs_buy_hold"))),
        ]
        for row in r["rows"]
    ]
    out += _section("每组参数的结果", _table(head, rows, set(range(len(axes), len(head)))))

    if h.get("first_best"):
        text = (
            f"以 {h['split_date']} 为界，两段各自从空仓开始回测。"
            f"前半段最好的一组是 {params_text(h['first_best'])}，"
            f"前半段比买入持有 {signed_pct(h['first_best_first']['vs_buy_hold'])}，"
            f"后半段 {signed_pct(h['first_best_second']['vs_buy_hold'])}，"
            f"在后半段 {h['second_count']} 组里排第 {h['second_rank']}。"
        )
    else:
        text = h.get("note", "")
    out += _section("前后两段检验", f"<p>{_e(text)}</p>")

    rows = [
        [
            _e(f"{x['year']}" + (f"（只有 {x['days']} 个交易日）" if x["partial"] else "")),
            _colored(signed_pct(x["strategy_return"]), x["strategy_return"]),
            _colored(signed_pct(x["buy_hold_return"]), x["buy_hold_return"]),
            _colored(signed_pct(x["diff"]), x["diff"]),
        ]
        for x in y["rows"]
    ]
    out += _section(
        f"现在的参数逐年表现：{y['years']} 年里有 {y['beat_years']} 年跑赢一直拿着不动",
        _table(["年份", "策略", "买入持有", "差"], rows, {1, 2, 3}),
    )
    return out


CSS = """
*{box-sizing:border-box}
body{font-family:system-ui,-apple-system,"Segoe UI","Microsoft YaHei","PingFang SC",sans-serif;
 color:#111827;margin:0 auto;max-width:1040px;padding:32px 24px;line-height:1.55;font-size:14px}
h1{font-size:24px;margin:0 0 12px}h2{font-size:16px;margin:0 0 10px}
h3{font-size:14px;margin:16px 0 6px}
header dl{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));
 gap:6px 16px;margin:0}
dt{color:#6b7280;font-size:12px}dd{margin:0}
section{border:1px solid #e5e7eb;border-radius:8px;padding:16px;margin-top:16px;
 break-inside:avoid-page}
.verdict{display:flex;flex-wrap:wrap;gap:12px 48px;align-items:flex-end}
.verdict .lead{flex-basis:100%;margin:0}
.big{font-size:40px;font-weight:600}.mid{font-size:26px}.lead{font-size:16px}
.muted{color:#6b7280}.up{color:#d9363e}.down{color:#2f9e44}
.warn{border-left:3px solid #b7791f;padding-left:10px;color:#4b5563}
.notes{margin:0 0 8px;padding-left:18px;color:#4b5563}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{border-bottom:1px solid #e5e7eb;padding:4px 8px;text-align:left;vertical-align:top}
th{font-weight:500;color:#6b7280;white-space:nowrap}
.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
svg{width:100%;height:auto;display:block}
svg .line{fill:none;stroke-width:1.6}svg .grid{stroke:#eef0f3}
svg .tick{font-size:11px;fill:#6b7280}
.legend{display:flex;gap:16px;font-size:12px;color:#6b7280}
.legend i{display:inline-block;width:16px;height:2px;vertical-align:middle;margin-right:4px}
code{font-size:12px}
@media print{body{padding:0}section{border-color:#d1d5db}}
"""


def render_html(rec: dict, stock: dict, exported_at: datetime) -> str:
    """rec 为运行记录（字典）；stock 为 {symbol, name, market}。"""
    if rec.get("kind") not in REPORT_KINDS:
        raise ExportError(f"{KIND_TEXT.get(rec.get('kind'), rec.get('kind'))}记录不能导出报告")
    r = rec["result"]
    currency = _currency(stock)
    body = [_header(rec, stock, exported_at)]
    if rec["kind"] == "ROBUSTNESS":
        body.append(_robustness(r))
        body.append(f'<p class="muted">{_e(r.get("pool_warning", BIAS_WARNING))}</p>')
    else:
        initial = float((rec.get("request") or {}).get("initial_cash") or r["equity"][0]["equity"])
        legend = (
            f'<div class="legend"><span><i style="background:{STRATEGY}"></i>策略</span>'
            f'<span><i style="background:{BUY_HOLD}"></i>买入持有</span></div>'
        )
        body += [
            _verdict(r),
            _notes(r["summary"]["notes"]),
            _section("资金曲线：累计收益", legend + equity_svg(r["equity"], initial)),
            _section("仓位占比", position_svg(r["equity"])),
            _section(
                "价格走势与买卖点",
                price_svg(r["equity"], r.get("markers", [])),
                "当时的真实价格，不复权；红色向上三角为买入，绿色向下三角为卖出。",
            ),
            _metrics(r, currency),
            _fund_plan(r.get("fund_plan"), currency),
            _diagnostics(r.get("diagnostics", {})),
            _replay(r),
            _fills(r["fills"], currency),
            _rounds(r["round_trips"], currency),
            _blocked(r["blocked"]),
        ]
    body.append(_settings(rec, stock))
    title = f"回测报告 {stock.get('name', '')} {rec.get('strategy_name', '')} {rec['run_id']}"
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        f"<title>{_e(title)}</title><style>{CSS}</style></head><body>"
        + "".join(body)
        + "</body></html>"
    )


# ---- CSV ----


def _csv(head: list[str], rows: list[list]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(head)
    w.writerows(rows)
    return "\ufeff" + buf.getvalue()


def _fills_csv(r: dict, market: str | None) -> str:
    skip = MARKET_FEE_SKIP.get(market or "", set())
    parts = [(k, label) for k, label in FEE_PARTS if k not in skip]
    head = ["日期", "方向", "成交价", "数量", "成交额", *[label for _, label in parts],
            "滑点成本", "成交后现金", "原因", "档位"]  # fmt: skip
    rows = [
        [f["date"], side_text(f["side"]), f["price"], f["quantity"], f["amount"]]
        + [f["fees"].get(k, "0.00") for k, _ in parts]
        + [f["slippage_cost"], f["cash_after"], f.get("reason") or "", f.get("tier") or ""]
        for f in r["fills"]
    ]
    return _csv(head, rows)


def _equity_csv(r: dict) -> str:
    head = ["日期", "总资产", "买入持有总资产", "现金", "持股数", "仓位", "收盘价", "平均成本"]
    rows = [
        [
            e["date"],
            e["equity"],
            e.get("buy_hold_equity") or "",
            e["cash"],
            e["quantity"],
            f"{e['position_pct']:.6f}",
            e["close"],
            e.get("avg_cost") or "",
        ]  # fmt: skip
        for e in r["equity"]
    ]
    return _csv(head, rows)


def _compare_rows_csv(rows: list[dict]) -> str:
    head = ["做法", "总收益", "比买入持有", "最大回撤", "买入笔数", "卖出笔数", "平均买入价",
            "卖飞次数", "资金不足次数", "运行编号"]  # fmt: skip
    out = [
        [
            x["label"],
            pct(_metric(x["metrics"], "total_return")),
            pct(x["vs_buy_hold"]),
            pct(_metric(x["metrics"], "max_drawdown")),
            x["buy_count"],
            x["sell_count"],
            x.get("avg_buy_price") or "",
            x["diagnostics"].get("sold_early", ""),
            x["diagnostics"].get("no_money", ""),
            x.get("run_id", ""),
        ]
        for x in rows
    ]
    return _csv(head, out)


def _grid_rows_csv(r: dict) -> str:
    axes = r["axes"]
    head = [a["label"] for a in axes] + [
        "当前参数", "总收益", "比买入持有", "最大回撤", "交易轮数",
        "资金不足次数", "前半段比买入持有", "后半段比买入持有",
    ]  # fmt: skip
    rows = [
        [axis_value(a, x["params"][a["param"]]) for a in axes]
        + [
            "是" if x["is_current"] else "",
            pct(x["total_return"]),
            pct(x["vs_buy_hold"]),
            pct(x["max_drawdown"]),
            x["round_trips"],
            x["no_money"],
            pct((x.get("first_half") or {}).get("vs_buy_hold")),
            pct((x.get("second_half") or {}).get("vs_buy_hold")),
        ]
        for x in r["rows"]
    ]
    return _csv(head, rows)


def to_csv(rec: dict, table: str, market: str | None = None) -> str:
    """table 为 fills、equity 或 rows；记录里没有这张表时抛 ExportError。
    给了 market 时，成交明细只留这个市场会收的费用列。"""
    if table not in TABLES:
        raise ExportError(f"没有 {table} 这张表，可选 {'、'.join(TABLES)}")
    r = rec.get("result") or {}
    kind = rec.get("kind")
    if table in ("fills", "equity"):
        if table not in r:
            raise ExportError(f"{KIND_TEXT.get(kind, kind)}记录没有逐笔成交和每日资金")
        return _fills_csv(r, market) if table == "fills" else _equity_csv(r)
    if kind == "ROBUSTNESS":
        return _grid_rows_csv(r)
    rows = r.get("rows") or (r.get("replay") or {}).get("rows")
    if not rows:
        raise ExportError("这条记录不是对比，没有结果表")
    return _compare_rows_csv(rows)
