import html
import sqlite3
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "backend" / "db.sqlite3"
HTML_PATH = ROOT / "marketing_impact.html"
TBILISI = timedelta(hours=4)
PERIOD_START = date(2026, 9, 1)
PERIOD_END = date(2026, 12, 26)
LAG_MIN = -7
LAG_MAX = 10
PROFILE_LAG_MIN = -7
PROFILE_LAG_MAX = 10
LONG_PAUSE_DAYS = 7
EPISODE_GAP_DAYS = 2
BEFORE_AFTER_WINDOWS = (2, 3, 4, 7)
CHARGE_UNIT = 50.0
ALPHA = 0.05
MIN_SHIFT = 14
WEEKDAYS = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
MONTHS = {
    1: "января",
    2: "февраля",
    3: "марта",
    4: "апреля",
    5: "мая",
    6: "июня",
    7: "июля",
    8: "августа",
    9: "сентября",
    10: "октября",
    11: "ноября",
    12: "декабря",
}
SHORT_MONTHS = {
    1: "янв",
    2: "фев",
    3: "мар",
    4: "апр",
    5: "май",
    6: "июн",
    7: "июл",
    8: "авг",
    9: "сен",
    10: "окт",
    11: "ноя",
    12: "дек",
}
HOLIDAYS = {
    date(2026, 10, 14),
    date(2026, 11, 23),
    date(2026, 12, 31),
    date(2027, 1, 1),
    date(2027, 1, 2),
    date(2027, 1, 7),
}
COLOR_ORDERS = "#3f6b58"
COLOR_SPEND = "#8f3d4b"
COLOR_NEW = "#3d6f8f"
COLOR_INK = "#1f1a17"
COLOR_MUTED = "#6f655e"
COLOR_LINE = "#efe8df"
COLOR_BAND = "#f3e6d8"

CSS = """
:root {
  color-scheme: light;
  --bg: #f3efe8;
  --paper: #fffdf9;
  --ink: #1f1a17;
  --muted: #6f655e;
  --line: #e7dfd4;
  --berry: #8f3d4b;
  --moss: #3f6b58;
  --sand: #cfc3b4;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background:
    radial-gradient(900px 420px at 0% -10%, #efe2d2 0%, transparent 55%),
    var(--bg);
  color: var(--ink);
  font: 16px/1.45 "Avenir Next", "Segoe UI", sans-serif;
}
main {
  max-width: 1120px;
  margin: 0 auto;
  padding: 36px 20px 72px;
}
.hero { padding: 8px 4px 4px; }
.eyebrow {
  margin: 0 0 12px;
  color: var(--berry);
  font-size: 12px;
  letter-spacing: 0.16em;
  text-transform: uppercase;
}
h1, h2, h3 {
  font-family: "Iowan Old Style", Palatino, Georgia, serif;
  font-weight: 500;
  letter-spacing: -0.03em;
}
h1 {
  margin: 0 0 16px;
  font-size: 56px;
  line-height: 0.95;
}
h2 { margin: 0 0 8px; font-size: 32px; }
h3 { margin: 0 0 12px; font-size: 22px; }
.lede, .note, .footer { color: #3f3834; }
.lede { max-width: 72ch; margin: 0; }
.note { margin: 0 0 18px; color: var(--muted); font-size: 14px; }
.footer { margin: 22px 4px 0; color: var(--muted); font-size: 13px; }
.kpis {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
  margin: 28px 0 8px;
}
.kpi, section {
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: 18px;
}
.kpi { padding: 18px 20px 16px; }
section { margin-top: 16px; padding: 26px 26px 22px; }
.label {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}
.value {
  margin: 8px 0 0;
  font-family: "Iowan Old Style", Palatino, Georgia, serif;
  font-size: clamp(26px, 3vw, 34px);
  letter-spacing: -0.03em;
  line-height: 1.05;
}
.hint { margin: 8px 0 0; color: var(--muted); font-size: 14px; }
.legend { display: flex; flex-wrap: wrap; gap: 14px; margin: 8px 0 14px; }
.legend-item { display: inline-flex; align-items: center; gap: 8px; color: var(--muted); font-size: 13px; }
.legend-item i { width: 10px; height: 10px; border-radius: 99px; display: inline-block; }
svg { width: 100%; height: auto; display: block; }
.table-wrap { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-size: 14px; }
th {
  text-align: left;
  color: var(--muted);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.07em;
  text-transform: uppercase;
}
td, th { padding: 9px 10px; border-bottom: 1px solid var(--line); vertical-align: top; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
.verdict { font-size: 20px; line-height: 1.4; margin: 0 0 12px; }
.split { display: grid; grid-template-columns: 1fr 1fr; gap: 28px; margin-top: 8px; }
@media (max-width: 800px) {
  h1 { font-size: 40px; }
  .kpis, .split { grid-template-columns: 1fr; }
}
"""


class Order:
    def __init__(
        self,
        order_id: int,
        due: date,
        created: date,
        client_id: int | None,
        flowwow: bool,
        wolt: bool,
        website: bool,
        revenue: float,
    ) -> None:
        self.order_id = order_id
        self.due = due
        self.created = created
        self.client_id = client_id
        self.flowwow = flowwow
        self.wolt = wolt
        self.website = website
        self.revenue = revenue
        self.direct = not flowwow and not wolt
        self.first = False


class Charge:
    def __init__(self, day: date, amount: float) -> None:
        self.day = day
        self.amount = amount


class Episode:
    def __init__(self, start: date, end: date, amount: float, charges: int) -> None:
        self.start = start
        self.end = end
        self.amount = amount
        self.charges = charges


class Pause:
    def __init__(self, start: date, end: date, days: int) -> None:
        self.start = start
        self.end = end
        self.days = days


class Fit:
    def __init__(
        self,
        extra: float,
        extra_low: float,
        extra_high: float,
        pvalue: float,
        nobs: int,
        mean_orders: float,
        coef: float,
        se: float,
    ) -> None:
        self.extra = extra
        self.extra_low = extra_low
        self.extra_high = extra_high
        self.pvalue = pvalue
        self.nobs = nobs
        self.mean_orders = mean_orders
        self.coef = coef
        self.se = se


class WindowFit:
    def __init__(self, name: str, fit: Fit) -> None:
        self.name = name
        self.fit = fit


class ModelResult:
    def __init__(self, axis: str, spend_kind: str, windows: list[WindowFit], joint: Fit) -> None:
        self.axis = axis
        self.spend_kind = spend_kind
        self.windows = windows
        self.joint = joint


class LagPoint:
    def __init__(self, lag: int, corr: float) -> None:
        self.lag = lag
        self.corr = corr


class ProfilePoint:
    def __init__(self, lag: int, mean: float, low: float, high: float, n: int) -> None:
        self.lag = lag
        self.mean = mean
        self.low = low
        self.high = high
        self.n = n


class WindowMean:
    def __init__(self, before: float, after: float) -> None:
        self.before = before
        self.after = after
        self.delta = after - before


class EpisodeWindow:
    def __init__(
        self,
        start: date,
        created: WindowMean,
        due: WindowMean,
    ) -> None:
        self.start = start
        self.created = created
        self.due = due


class BeforeAfter:
    def __init__(
        self,
        n: int,
        created: WindowMean,
        due: WindowMean,
        created_adjusted: float,
        episodes: list[EpisodeWindow],
    ) -> None:
        self.n = n
        self.created = created
        self.due = due
        self.created_adjusted = created_adjusted
        self.episodes = episodes


class RobustnessRow:
    def __init__(self, name: str, fit: Fit, note: str) -> None:
        self.name = name
        self.fit = fit
        self.note = note


class Economy:
    def __init__(
        self,
        extra: float,
        extra_low: float,
        extra_high: float,
        cost: float | None,
        cost_low: float | None,
        cost_high: float | None,
        revenue_per_dollar: float,
        revenue_low: float,
        revenue_high: float,
        avg_check: float,
        spend: float,
    ) -> None:
        self.extra = extra
        self.extra_low = extra_low
        self.extra_high = extra_high
        self.cost = cost
        self.cost_low = cost_low
        self.cost_high = cost_high
        self.revenue_per_dollar = revenue_per_dollar
        self.revenue_low = revenue_low
        self.revenue_high = revenue_high
        self.avg_check = avg_check
        self.spend = spend


def daterange(start: date, end: date) -> list[date]:
    days: list[date] = []
    current = start
    while current <= end:
        days.append(current)
        current += timedelta(days=1)
    return days


def parse_day(value: str) -> date:
    return date.fromisoformat(value[:10])


def tbilisi_day(value: str) -> date:
    stamp = datetime.fromisoformat(value)
    return (stamp + TBILISI).date()


def connect() -> sqlite3.Connection:
    return sqlite3.connect(f"file:{DB_PATH}?immutable=1", uri=True)


def load_orders(connection: sqlite3.Connection) -> list[Order]:
    rows = connection.execute(
        """
        select
            id,
            date,
            created_at,
            client_id,
            flowwow_order_id,
            wolt_order_id,
            website_order_id,
            payment_type,
            cake_price,
            delivery_price
        from crm_crmorder
        where deleted = 0
        order by id
        """
    ).fetchall()
    orders: list[Order] = []
    for row in rows:
        payment = row[7]
        orders.append(
            Order(
                int(row[0]),
                parse_day(row[1]),
                tbilisi_day(row[2]),
                None if row[3] is None else int(row[3]),
                row[4] is not None or payment == "flowwow",
                row[5] is not None or payment == "wolt",
                row[6] is not None,
                float(row[8]) + float(row[9]),
            )
        )
    return orders


def load_charges(connection: sqlite3.Connection) -> list[Charge]:
    rows = connection.execute(
        """
        select date, amount
        from crm_financialtransaction
        where expense_type = 'marketing'
        order by date, id
        """
    ).fetchall()
    charges: list[Charge] = []
    for row in rows:
        amount = -float(row[1])
        if amount <= 0:
            raise ValueError(row)
        charges.append(Charge(parse_day(row[0]), amount))
    return charges


def mark_first_orders(orders: list[Order]) -> None:
    seen: set[int] = set()
    ranked = sorted(orders, key=lambda order: (order.created, order.order_id))
    for order in ranked:
        if not order.direct:
            order.first = False
            continue
        if order.client_id is None:
            order.first = True
            continue
        if order.client_id in seen:
            order.first = False
            continue
        seen.add(order.client_id)
        order.first = True


def empty_series(days: list[date]) -> dict[date, float]:
    return {day: 0.0 for day in days}


def add_orders(
    series: dict[date, float],
    orders: list[Order],
    axis: str,
    predicate,
) -> None:
    for order in orders:
        if not predicate(order):
            continue
        day = order.created if axis == "created" else order.due
        if day in series:
            series[day] += 1.0


def add_revenue(
    series: dict[date, float],
    orders: list[Order],
    axis: str,
    predicate,
) -> None:
    for order in orders:
        if not predicate(order):
            continue
        day = order.created if axis == "created" else order.due
        if day in series:
            series[day] += order.revenue


def charge_spend(days: list[date], charges: list[Charge]) -> dict[date, float]:
    spend = empty_series(days)
    for charge in charges:
        if charge.day in spend:
            spend[charge.day] += charge.amount
    return spend


def allocated_spend(days: list[date], charges: list[Charge]) -> tuple[dict[date, float], list[Pause]]:
    spend = empty_series(days)
    pauses: list[Pause] = []
    if not charges:
        return spend, pauses
    by_day: dict[date, float] = {}
    for charge in charges:
        by_day[charge.day] = by_day.get(charge.day, 0.0) + charge.amount
    ordered = sorted(by_day)
    first = ordered[0]
    if first in spend:
        spend[first] += by_day[first]
    for previous, current in zip(ordered, ordered[1:]):
        gap = (current - previous).days
        amount = by_day[current]
        if gap > LONG_PAUSE_DAYS:
            pauses.append(Pause(previous + timedelta(days=1), current, gap))
            if current in spend:
                spend[current] += amount
            continue
        if gap <= 0:
            if current in spend:
                spend[current] += amount
            continue
        share = amount / gap
        for offset in range(1, gap + 1):
            day = previous + timedelta(days=offset)
            if day in spend:
                spend[day] += share
    return spend, pauses


def build_episodes(charges: list[Charge]) -> list[Episode]:
    if not charges:
        return []
    by_day: dict[date, float] = {}
    counts: dict[date, int] = {}
    for charge in charges:
        by_day[charge.day] = by_day.get(charge.day, 0.0) + charge.amount
        counts[charge.day] = counts.get(charge.day, 0) + 1
    ordered = sorted(by_day)
    episodes: list[Episode] = []
    start = ordered[0]
    end = ordered[0]
    amount = by_day[start]
    n = counts[start]
    for day in ordered[1:]:
        if (day - end).days <= EPISODE_GAP_DAYS:
            end = day
            amount += by_day[day]
            n += counts[day]
            continue
        episodes.append(Episode(start, end, amount, n))
        start = day
        end = day
        amount = by_day[day]
        n = counts[day]
    episodes.append(Episode(start, end, amount, n))
    return episodes


def weekday_means(series: dict[date, float], days: list[date]) -> dict[int, float]:
    buckets: dict[int, list[float]] = {index: [] for index in range(7)}
    for day in days:
        buckets[day.weekday()].append(series[day])
    means: dict[int, float] = {}
    for index, values in buckets.items():
        means[index] = float(np.mean(values)) if values else 0.0
    return means


def residuals(series: dict[date, float], days: list[date]) -> dict[date, float]:
    means = weekday_means(series, days)
    return {day: series[day] - means[day.weekday()] for day in days}


def pearson(left: list[float], right: list[float]) -> float:
    if len(left) < 3:
        return 0.0
    a = np.asarray(left, dtype=float)
    b = np.asarray(right, dtype=float)
    if float(np.std(a)) == 0.0 or float(np.std(b)) == 0.0:
        return 0.0
    return float(np.corrcoef(a, b)[0, 1])


def lag_correlations(
    spend: dict[date, float],
    orders: dict[date, float],
    days: list[date],
) -> list[LagPoint]:
    residual = residuals(orders, days)
    points: list[LagPoint] = []
    for lag in range(LAG_MIN, LAG_MAX + 1):
        xs: list[float] = []
        ys: list[float] = []
        for day in days:
            other = day + timedelta(days=lag)
            if other not in residual:
                continue
            xs.append(spend[day])
            ys.append(residual[other])
        points.append(LagPoint(lag, pearson(xs, ys)))
    return points


def max_positive_corr(points: list[LagPoint]) -> LagPoint:
    chosen = points[0]
    for point in points:
        if point.lag < 0:
            continue
        if point.corr > chosen.corr or chosen.lag < 0:
            chosen = point
    return chosen


def max_negative_corr(points: list[LagPoint]) -> LagPoint:
    chosen = points[0]
    for point in points:
        if point.lag >= 0:
            continue
        if chosen.lag >= 0 or point.corr > chosen.corr:
            chosen = point
    return chosen


def window_days(start: date, n: int, after: bool) -> list[date]:
    if after:
        return [start + timedelta(days=offset) for offset in range(n)]
    return [start - timedelta(days=offset) for offset in range(n, 0, -1)]


def window_average(series: dict[date, float], window: list[date]) -> float | None:
    values: list[float] = []
    for day in window:
        if day not in series:
            return None
        values.append(series[day])
    return sum(values) / len(values)


def before_after(
    episodes: list[Episode],
    created: dict[date, float],
    due: dict[date, float],
    n: int,
) -> BeforeAfter:
    created_means = weekday_means(created, list(created))
    rows: list[EpisodeWindow] = []
    adjusted: list[float] = []
    for episode in episodes:
        before = window_days(episode.start, n, False)
        after = window_days(episode.start, n, True)
        created_before = window_average(created, before)
        created_after = window_average(created, after)
        due_before = window_average(due, before)
        due_after = window_average(due, after)
        if created_before is None or created_after is None or due_before is None or due_after is None:
            continue
        rows.append(
            EpisodeWindow(
                episode.start,
                WindowMean(created_before, created_after),
                WindowMean(due_before, due_after),
            )
        )
        before_residual = sum(created[day] - created_means[day.weekday()] for day in before) / n
        after_residual = sum(created[day] - created_means[day.weekday()] for day in after) / n
        adjusted.append(after_residual - before_residual)
    created_before_mean = sum(row.created.before for row in rows) / len(rows)
    created_after_mean = sum(row.created.after for row in rows) / len(rows)
    due_before_mean = sum(row.due.before for row in rows) / len(rows)
    due_after_mean = sum(row.due.after for row in rows) / len(rows)
    return BeforeAfter(
        n,
        WindowMean(created_before_mean, created_after_mean),
        WindowMean(due_before_mean, due_after_mean),
        sum(adjusted) / len(adjusted),
        rows,
    )


def episode_profile(
    episodes: list[Episode],
    orders: dict[date, float],
    days: list[date],
) -> list[ProfilePoint]:
    residual = residuals(orders, days)
    points: list[ProfilePoint] = []
    for lag in range(PROFILE_LAG_MIN, PROFILE_LAG_MAX + 1):
        values: list[float] = []
        for episode in episodes:
            day = episode.start + timedelta(days=lag)
            if day in residual:
                values.append(residual[day])
        n = len(values)
        if n == 0:
            points.append(ProfilePoint(lag, 0.0, 0.0, 0.0, 0))
            continue
        mean = float(np.mean(values))
        if n == 1:
            points.append(ProfilePoint(lag, mean, mean, mean, n))
            continue
        se = float(np.std(values, ddof=1) / np.sqrt(n))
        points.append(ProfilePoint(lag, mean, mean - 1.96 * se, mean + 1.96 * se, n))
    return points


def holiday_flag(day: date) -> int:
    if day in HOLIDAYS:
        return 1
    if day + timedelta(days=1) in HOLIDAYS:
        return 1
    return 0


def window_sum(spend: dict[date, float], day: date, start_lag: int, end_lag: int) -> float:
    total = 0.0
    for lag in range(start_lag, end_lag + 1):
        previous = day - timedelta(days=lag)
        if previous in spend:
            total += spend[previous]
    return total


def design_frame(
    orders: dict[date, float],
    spend: dict[date, float],
    days: list[date],
    origin: date,
) -> pd.DataFrame:
    rows = []
    for day in days:
        rows.append(
            {
                "day": day,
                "orders": orders[day],
                "spend_01": window_sum(spend, day, 0, 1),
                "spend_24": window_sum(spend, day, 2, 4),
                "spend_57": window_sum(spend, day, 5, 7),
                "spend_04": window_sum(spend, day, 0, 4),
                "trend": (day - origin).days / 30.0,
                "holiday": holiday_flag(day),
                "season": 1 if day >= date(2026, 12, 20) else 0,
                "wd1": 1 if day.weekday() == 1 else 0,
                "wd2": 1 if day.weekday() == 2 else 0,
                "wd3": 1 if day.weekday() == 3 else 0,
                "wd4": 1 if day.weekday() == 4 else 0,
                "wd5": 1 if day.weekday() == 5 else 0,
                "wd6": 1 if day.weekday() == 6 else 0,
            }
        )
    return pd.DataFrame(rows)


CONTROL_COLUMNS = [
    "trend",
    "holiday",
    "season",
    "wd1",
    "wd2",
    "wd3",
    "wd4",
    "wd5",
    "wd6",
]


def active_columns(frame: pd.DataFrame, columns: list[str]) -> list[str]:
    active: list[str] = []
    for column in columns:
        values = frame[column].to_numpy(dtype=float)
        if float(np.min(values)) == float(np.max(values)):
            continue
        active.append(column)
    return active


def fit_count(frame: pd.DataFrame, columns: list[str], spend_column: str) -> Fit:
    used = active_columns(frame, columns)
    y = frame["orders"].to_numpy(dtype=float)
    x = sm.add_constant(frame[used].to_numpy(dtype=float), has_constant="add")
    result = sm.GLM(y, x, family=sm.families.Poisson()).fit(cov_type="HC1")
    index = used.index(spend_column) + 1
    coef = float(result.params[index])
    se = float(result.bse[index])
    pvalue = float(result.pvalues[index])
    mu = result.predict(x)
    scale = float(np.mean(mu)) * CHARGE_UNIT
    extra = scale * coef
    extra_low = scale * (coef - 1.96 * se)
    extra_high = scale * (coef + 1.96 * se)
    return Fit(
        extra,
        extra_low,
        extra_high,
        pvalue,
        int(result.nobs),
        float(np.mean(y)),
        coef,
        se,
    )


def fit_model(
    orders: dict[date, float],
    spend: dict[date, float],
    days: list[date],
    origin: date,
    axis: str,
    spend_kind: str,
) -> ModelResult:
    frame = design_frame(orders, spend, days, origin)
    windows = [
        WindowFit("0–1 день", fit_count(frame, ["spend_01", *CONTROL_COLUMNS], "spend_01")),
        WindowFit("2–4 дня", fit_count(frame, ["spend_24", *CONTROL_COLUMNS], "spend_24")),
        WindowFit("5–7 дней", fit_count(frame, ["spend_57", *CONTROL_COLUMNS], "spend_57")),
    ]
    joint = fit_count(frame, ["spend_04", *CONTROL_COLUMNS], "spend_04")
    return ModelResult(axis, spend_kind, windows, joint)


def shift_spend(spend: dict[date, float], days: list[date], offset: int) -> dict[date, float]:
    values = [spend[day] for day in days]
    n = len(values)
    shifted = values[-offset:] + values[:-offset] if offset else values
    return {days[index]: shifted[index] for index in range(n)}


def permutation_pvalue(
    orders: dict[date, float],
    spend: dict[date, float],
    days: list[date],
    origin: date,
    observed: float,
) -> tuple[float, int]:
    n = len(days)
    hits = 0
    total = 0
    for offset in range(MIN_SHIFT, n - MIN_SHIFT + 1):
        shifted = shift_spend(spend, days, offset)
        fit = fit_count(
            design_frame(orders, shifted, days, origin),
            ["spend_04", *CONTROL_COLUMNS],
            "spend_04",
        )
        total += 1
        if abs(fit.extra) >= abs(observed):
            hits += 1
    return (hits + 1) / (total + 1), total


def drop_top_days(orders: dict[date, float], days: list[date], share: float) -> list[date]:
    ranked = sorted(days, key=lambda day: orders[day], reverse=True)
    drop_n = max(1, int(round(len(days) * share)))
    dropped = set(ranked[:drop_n])
    return [day for day in days if day not in dropped]


def subset_series(series: dict[date, float], days: list[date]) -> dict[date, float]:
    return {day: series[day] for day in days}


def economy_from_fit(fit: Fit, avg_check: float, spend: float) -> Economy:
    cost = None if fit.extra <= 0 else CHARGE_UNIT / fit.extra
    cost_low = None if fit.extra_high <= 0 else CHARGE_UNIT / fit.extra_high
    cost_high = None if fit.extra_low <= 0 else CHARGE_UNIT / fit.extra_low
    revenue_per_dollar = fit.extra * avg_check / CHARGE_UNIT
    revenue_low = fit.extra_low * avg_check / CHARGE_UNIT
    revenue_high = fit.extra_high * avg_check / CHARGE_UNIT
    return Economy(
        fit.extra,
        fit.extra_low,
        fit.extra_high,
        cost,
        cost_low,
        cost_high,
        revenue_per_dollar,
        revenue_low,
        revenue_high,
        avg_check,
        spend,
    )


def format_day(value: date) -> str:
    return f"{value.day:02d}.{value.month:02d}.{value.year}"


def format_long(value: date) -> str:
    return f"{value.day} {MONTHS[value.month]} {value.year}"


def format_short(value: date) -> str:
    return f"{value.day} {SHORT_MONTHS[value.month]}"


def format_num(value: float, digits: int = 2) -> str:
    quantum = Decimal("1") if digits == 0 else Decimal("0." + "0" * (digits - 1) + "1")
    quantized = Decimal(str(value)).quantize(quantum, rounding=ROUND_HALF_UP)
    text = f"{quantized:.{digits}f}"
    if text.startswith("-"):
        return "−" + text[1:]
    return text


def format_usd(value: float) -> str:
    return f"${format_num(value)}"


def format_gel(value: float) -> str:
    quantized = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    negative = quantized < 0
    whole, frac = f"{abs(quantized):.2f}".split(".")
    parts: list[str] = []
    while whole:
        parts.append(whole[-3:])
        whole = whole[:-3]
    sign = "−" if negative else ""
    return f"{sign}{' '.join(reversed(parts))}.{frac} ₾"


def format_p(value: float) -> str:
    if value < 0.001:
        return "<0.001"
    return format_num(value, 3)


def nice_ceiling(value: float) -> float:
    if value <= 0:
        return 1.0
    base = value * 1.08
    exponent = 0
    while base >= 10:
        base /= 10
        exponent += 1
    while base < 1:
        base *= 10
        exponent -= 1
    for step in (1, 2, 5):
        if base <= step:
            return step * (10**exponent)
    return 10 * (10**exponent)


def format_axis(value: float) -> str:
    if abs(value - round(value)) < 0.05:
        return f"{round(value):.0f}"
    return f"{value:.1f}"


def legend(items: list[tuple[str, str]]) -> str:
    parts = []
    for name, color in items:
        parts.append(
            f'<span class="legend-item"><i style="background:{html.escape(color)}"></i>{html.escape(name)}</span>'
        )
    return f'<div class="legend">{"".join(parts)}</div>'


def svg_bars(
    labels: list[str],
    values: list[float],
    color: str,
    title: str,
    overlays: list[float] | None,
    overlay_color: str,
) -> str:
    width = 840
    height = 300
    pad_left = 58
    pad_right = 48 if overlays is not None else 12
    pad_top = 26
    pad_bottom = 42
    inner_w = width - pad_left - pad_right
    inner_h = height - pad_top - pad_bottom
    count = len(labels)
    peak = max(values) if values else 0.0
    ceiling = nice_ceiling(peak)
    overlay_peak = max(overlays) if overlays else 0.0
    overlay_ceiling = nice_ceiling(overlay_peak) if overlays is not None else 1.0
    parts = [
        f'<svg viewBox="0 0 {width} {height}" role="img" style="font-family:Avenir Next,Segoe UI,sans-serif">',
        f"<title>{html.escape(title)}</title>",
    ]
    for step in range(5):
        tick = ceiling * step / 4
        y = pad_top + inner_h - (tick / ceiling) * inner_h
        parts.append(
            f'<line x1="{pad_left}" y1="{y:.1f}" x2="{width - pad_right}" y2="{y:.1f}" stroke="{COLOR_LINE}"/>'
        )
        parts.append(
            f'<text x="{pad_left - 8}" y="{y + 4:.1f}" text-anchor="end" fill="{COLOR_MUTED}" font-size="11">{html.escape(format_axis(tick))}</text>'
        )
        if overlays is not None:
            overlay_tick = overlay_ceiling * step / 4
            parts.append(
                f'<text x="{width - pad_right + 8}" y="{y + 4:.1f}" fill="{COLOR_SPEND}" font-size="11">{html.escape(format_axis(overlay_tick))}</text>'
            )
    group_w = inner_w / count
    bar_w = group_w * 0.62
    label_step = 1 if count <= 20 else max(1, count // 12)
    for index, label in enumerate(labels):
        group_x = pad_left + index * group_w
        value = values[index]
        bar_h = (value / ceiling) * inner_h
        x = group_x + (group_w - bar_w) / 2
        y = pad_top + inner_h - bar_h
        parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" rx="2" fill="{color}"/>'
        )
        if overlays is not None and overlays[index] > 0:
            oy = pad_top + inner_h - (overlays[index] / overlay_ceiling) * inner_h
            cx = group_x + group_w / 2
            parts.append(f'<circle cx="{cx:.1f}" cy="{oy:.1f}" r="3.2" fill="{overlay_color}"/>')
        if index % label_step == 0 or index == count - 1:
            parts.append(
                f'<text x="{group_x + group_w / 2:.1f}" y="{height - 16}" text-anchor="middle" fill="{COLOR_MUTED}" font-size="11">{html.escape(label)}</text>'
            )
    parts.append("</svg>")
    return "".join(parts)


def svg_lines(
    labels: list[str],
    series: list[tuple[str, str, list[float]]],
    title: str,
    zero_line: bool,
) -> str:
    width = 840
    height = 300
    pad_left = 58
    pad_right = 12
    pad_top = 26
    pad_bottom = 42
    inner_w = width - pad_left - pad_right
    inner_h = height - pad_top - pad_bottom
    count = len(labels)
    peak = 0.0
    floor = 0.0
    for _name, _color, values in series:
        for value in values:
            peak = max(peak, value)
            floor = min(floor, value)
    if zero_line:
        span = max(abs(peak), abs(floor), 0.1)
        ceiling = nice_ceiling(span)
        floor = -ceiling
        peak = ceiling
    else:
        ceiling = nice_ceiling(peak)
        floor = 0.0
    parts = [
        f'<svg viewBox="0 0 {width} {height}" role="img" style="font-family:Avenir Next,Segoe UI,sans-serif">',
        f"<title>{html.escape(title)}</title>",
    ]
    ticks = 4
    for step in range(ticks + 1):
        tick = floor + (peak - floor) * step / ticks
        y = pad_top + inner_h - ((tick - floor) / (peak - floor)) * inner_h
        parts.append(
            f'<line x1="{pad_left}" y1="{y:.1f}" x2="{width - pad_right}" y2="{y:.1f}" stroke="{COLOR_LINE}"/>'
        )
        parts.append(
            f'<text x="{pad_left - 8}" y="{y + 4:.1f}" text-anchor="end" fill="{COLOR_MUTED}" font-size="11">{html.escape(format_axis(tick))}</text>'
        )
    if zero_line:
        y0 = pad_top + inner_h - ((0.0 - floor) / (peak - floor)) * inner_h
        parts.append(
            f'<line x1="{pad_left}" y1="{y0:.1f}" x2="{width - pad_right}" y2="{y0:.1f}" stroke="{COLOR_MUTED}"/>'
        )
    group_w = inner_w / max(count - 1, 1)
    label_step = 1 if count <= 20 else max(1, count // 12)
    for index, label in enumerate(labels):
        x = pad_left + index * group_w
        if index % label_step == 0 or index == count - 1:
            parts.append(
                f'<text x="{x:.1f}" y="{height - 16}" text-anchor="middle" fill="{COLOR_MUTED}" font-size="11">{html.escape(label)}</text>'
            )
    for _name, color, values in series:
        coords = []
        for index, value in enumerate(values):
            x = pad_left + index * group_w
            y = pad_top + inner_h - ((value - floor) / (peak - floor)) * inner_h
            coords.append(f"{x:.1f},{y:.1f}")
        parts.append(
            f'<polyline fill="none" stroke="{color}" stroke-width="2.2" points="{" ".join(coords)}"/>'
        )
    parts.append("</svg>")
    return "".join(parts)


def svg_profile(points: list[ProfilePoint], title: str) -> str:
    width = 840
    height = 300
    pad_left = 58
    pad_right = 12
    pad_top = 26
    pad_bottom = 42
    inner_w = width - pad_left - pad_right
    inner_h = height - pad_top - pad_bottom
    peak = 0.1
    floor = -0.1
    for point in points:
        peak = max(peak, point.high, point.mean)
        floor = min(floor, point.low, point.mean)
    span = max(abs(peak), abs(floor))
    ceiling = nice_ceiling(span)
    floor = -ceiling
    peak = ceiling
    parts = [
        f'<svg viewBox="0 0 {width} {height}" role="img" style="font-family:Avenir Next,Segoe UI,sans-serif">',
        f"<title>{html.escape(title)}</title>",
    ]
    for step in range(5):
        tick = floor + (peak - floor) * step / 4
        y = pad_top + inner_h - ((tick - floor) / (peak - floor)) * inner_h
        parts.append(
            f'<line x1="{pad_left}" y1="{y:.1f}" x2="{width - pad_right}" y2="{y:.1f}" stroke="{COLOR_LINE}"/>'
        )
        parts.append(
            f'<text x="{pad_left - 8}" y="{y + 4:.1f}" text-anchor="end" fill="{COLOR_MUTED}" font-size="11">{html.escape(format_axis(tick))}</text>'
        )
    y0 = pad_top + inner_h - ((0.0 - floor) / (peak - floor)) * inner_h
    parts.append(
        f'<line x1="{pad_left}" y1="{y0:.1f}" x2="{width - pad_right}" y2="{y0:.1f}" stroke="{COLOR_MUTED}"/>'
    )
    count = len(points)
    group_w = inner_w / count
    zero_index = None
    for index, point in enumerate(points):
        if point.lag == 0:
            zero_index = index
        x = pad_left + index * group_w + group_w / 2
        y_low = pad_top + inner_h - ((point.low - floor) / (peak - floor)) * inner_h
        y_high = pad_top + inner_h - ((point.high - floor) / (peak - floor)) * inner_h
        y_mean = pad_top + inner_h - ((point.mean - floor) / (peak - floor)) * inner_h
        parts.append(
            f'<line x1="{x:.1f}" y1="{y_high:.1f}" x2="{x:.1f}" y2="{y_low:.1f}" stroke="{COLOR_NEW}" stroke-width="2"/>'
        )
        parts.append(f'<circle cx="{x:.1f}" cy="{y_mean:.1f}" r="3.4" fill="{COLOR_ORDERS}"/>')
        parts.append(
            f'<text x="{x:.1f}" y="{height - 16}" text-anchor="middle" fill="{COLOR_MUTED}" font-size="11">{point.lag}</text>'
        )
    if zero_index is not None:
        x = pad_left + zero_index * group_w
        parts.insert(
            2,
            f'<rect x="{x:.1f}" y="{pad_top}" width="{group_w:.1f}" height="{inner_h:.1f}" fill="{COLOR_BAND}" opacity="0.55"/>',
        )
    parts.append("</svg>")
    return "".join(parts)


def weekly_points(days: list[date], series: dict[date, float]) -> tuple[list[str], list[float]]:
    labels: list[str] = []
    values: list[float] = []
    index = 0
    while index < len(days):
        chunk = days[index : index + 7]
        labels.append(format_short(chunk[0]))
        values.append(sum(series[day] for day in chunk))
        index += 7
    return labels, values


def table(headers: list[str], rows: list[list[str]], numeric: set[int]) -> str:
    head = []
    for index, header in enumerate(headers):
        css = ' class="num"' if index in numeric else ""
        head.append(f"<th{css}>{html.escape(header)}</th>")
    body = []
    for row in rows:
        cells = []
        for index, cell in enumerate(row):
            css = ' class="num"' if index in numeric else ""
            cells.append(f"<td{css}>{cell}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    return (
        '<div class="table-wrap"><table><thead><tr>'
        + "".join(head)
        + "</tr></thead><tbody>"
        + "".join(body)
        + "</tbody></table></div>"
    )


def fit_cells(fit: Fit) -> list[str]:
    return [
        format_num(fit.extra),
        f"{format_num(fit.extra_low)} … {format_num(fit.extra_high)}",
        format_p(fit.pvalue),
        format_num(fit.mean_orders),
        str(fit.nobs),
    ]


def verdict_text(
    created_fit: Fit,
    due_fit: Fit,
    created_p: float,
    due_p: float,
    created_peak: LagPoint,
    due_peak: LagPoint,
    created_lead: LagPoint,
    due_lead: LagPoint,
) -> str:
    created_ok = created_p < ALPHA and created_fit.extra_low > 0 and created_peak.corr > created_lead.corr
    due_ok = due_p < ALPHA and due_fit.extra_low > 0 and due_peak.corr > due_lead.corr
    if created_ok or due_ok:
        axis = "дате оформления" if created_ok else "дате выдачи"
        peak = created_peak if created_ok else due_peak
        fit = created_fit if created_ok else due_fit
        pvalue = created_p if created_ok else due_p
        return (
            f"По {axis} видна связь: больше всего заказов на лаге {peak.lag} дн. "
            f"На $50 в окне 0–4 дня модель даёт {format_num(fit.extra)} дополнительных заказа "
            f"(95% интервал {format_num(fit.extra_low)} … {format_num(fit.extra_high)}, "
            f"проверка сдвигом p={format_p(pvalue)}). "
            "Это связь в наблюдаемых данных, не доказанная причина."
        )
    return (
        "Эффект не доказан. На доступном объёме связь расходов с числом заказов "
        "не отделяется от случайных колебаний. Это не значит, что реклама не влияет: "
        "меньший эффект мог потеряться в шуме."
    )


def avg_check(orders: list[Order], start: date, end: date) -> float:
    values = [
        order.revenue
        for order in orders
        if order.direct and start <= order.due <= end
    ]
    if not values:
        return 0.0
    return float(np.mean(values))


def count_orders(orders: list[Order], start: date, end: date, predicate) -> int:
    total = 0
    for order in orders:
        if predicate(order) and start <= order.due <= end:
            total += 1
    return total


def render(payload: dict) -> str:
    days: list[date] = payload["days"]
    charges: list[Charge] = payload["charges"]
    pauses: list[Pause] = payload["pauses"]
    episodes: list[Episode] = payload["episodes"]
    created_direct: dict[date, float] = payload["created_direct"]
    due_direct: dict[date, float] = payload["due_direct"]
    created_new: dict[date, float] = payload["created_new"]
    created_repeat: dict[date, float] = payload["created_repeat"]
    due_revenue: dict[date, float] = payload["due_revenue"]
    charge_daily: dict[date, float] = payload["charge_daily"]
    alloc_daily: dict[date, float] = payload["alloc_daily"]
    created_lags_charge: list[LagPoint] = payload["created_lags_charge"]
    due_lags_charge: list[LagPoint] = payload["due_lags_charge"]
    created_lags_alloc: list[LagPoint] = payload["created_lags_alloc"]
    due_lags_alloc: list[LagPoint] = payload["due_lags_alloc"]
    created_profile: list[ProfilePoint] = payload["created_profile"]
    due_profile: list[ProfilePoint] = payload["due_profile"]
    before_after_rows: list[BeforeAfter] = payload["before_after"]
    created_model: ModelResult = payload["created_model"]
    due_model: ModelResult = payload["due_model"]
    created_model_alloc: ModelResult = payload["created_model_alloc"]
    due_model_alloc: ModelResult = payload["due_model_alloc"]
    created_perm: float = payload["created_perm"]
    due_perm: float = payload["due_perm"]
    perm_n: int = payload["perm_n"]
    robustness: list[RobustnessRow] = payload["robustness"]
    economy: Economy = payload["economy"]
    spend_total: float = payload["spend_total"]
    direct_n: int = payload["direct_n"]
    new_n: int = payload["new_n"]
    website_n: int = payload["website_n"]
    charge_days: int = payload["charge_days"]
    even_fifty: int = payload["even_fifty"]
    created_peak = max_positive_corr(created_lags_alloc)
    due_peak = max_positive_corr(due_lags_alloc)
    created_lead = max_negative_corr(created_lags_alloc)
    due_lead = max_negative_corr(due_lags_alloc)
    verdict = verdict_text(
        created_model_alloc.joint,
        due_model_alloc.joint,
        created_perm,
        due_perm,
        created_peak,
        due_peak,
        created_lead,
        due_lead,
    )
    week_labels, week_created = weekly_points(days, created_direct)
    _week_labels, week_due = weekly_points(days, due_direct)
    _week_labels, week_spend = weekly_points(days, charge_daily)
    _week_labels, week_new = weekly_points(days, created_new)
    _week_labels, week_repeat = weekly_points(days, created_repeat)
    _week_labels, week_revenue = weekly_points(days, due_revenue)
    week_rows = []
    for index, label in enumerate(week_labels):
        week_rows.append(
            [
                html.escape(label),
                format_usd(week_spend[index]),
                format_num(week_created[index], 0),
                format_num(week_due[index], 0),
                format_num(week_new[index], 0),
                format_num(week_repeat[index], 0),
                format_gel(week_revenue[index]),
            ]
        )
    day_labels = [format_short(day) for day in days]
    lag_labels = [str(point.lag) for point in created_lags_alloc]
    pause_rows = [
        [format_day(pause.start), format_day(pause.end), str(pause.days)]
        for pause in pauses
    ]
    episode_rows = [
        [
            format_day(episode.start),
            format_day(episode.end),
            str(episode.charges),
            format_usd(episode.amount),
        ]
        for episode in episodes
    ]
    before_after_summary = []
    for row in before_after_rows:
        before_after_summary.append(
            [
                str(row.n),
                str(len(row.episodes)),
                format_num(row.created.before),
                format_num(row.created.after),
                format_num(row.created.delta),
                format_num(row.created_adjusted),
                format_num(row.due.before),
                format_num(row.due.after),
                format_num(row.due.delta),
            ]
        )
    before_after_detail = []
    detail = next(row for row in before_after_rows if row.n == 4)
    for episode in detail.episodes:
        before_after_detail.append(
            [
                format_day(episode.start),
                format_num(episode.created.before),
                format_num(episode.created.after),
                format_num(episode.created.delta),
                format_num(episode.due.before),
                format_num(episode.due.after),
                format_num(episode.due.delta),
            ]
        )
    lag_rows = []
    for created_c, due_c, created_a, due_a in zip(
        created_lags_charge,
        due_lags_charge,
        created_lags_alloc,
        due_lags_alloc,
    ):
        lag_rows.append(
            [
                str(created_c.lag),
                format_num(created_c.corr, 2),
                format_num(due_c.corr, 2),
                format_num(created_a.corr, 2),
                format_num(due_a.corr, 2),
            ]
        )
    model_rows = []
    for model in (created_model, due_model, created_model_alloc, due_model_alloc):
        axis = "оформление" if model.axis == "created" else "выдача"
        kind = "списание" if model.spend_kind == "charge" else "разнесение"
        for window in model.windows:
            model_rows.append([axis, kind, window.name, *fit_cells(window.fit)])
        model_rows.append([axis, kind, "0–4 дня", *fit_cells(model.joint)])
    robust_rows = []
    for row in robustness:
        robust_rows.append([html.escape(row.name), *fit_cells(row.fit), html.escape(row.note)])
    cost_text = "—" if economy.cost is None else format_usd(economy.cost)
    cost_interval = "интервал не определён: в интервале эффекта есть ноль или минус"
    if economy.cost_low is not None and economy.cost_high is not None:
        cost_interval = f"{format_usd(economy.cost_low)} … {format_usd(economy.cost_high)}"
    pause_block = (
        table(["С", "По", "Дней"], pause_rows, {2})
        if pause_rows
        else "<p class='note'>Пауз длиннее 7 дней нет.</p>"
    )
    page = f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Маркетинг и заказы</title>
<style>{CSS}</style>
</head>
<body>
<main>
<header class="hero">
<p class="eyebrow">{html.escape(format_long(PERIOD_START))} — {html.escape(format_long(PERIOD_END))}</p>
<h1>Маркетинг и заказы</h1>
<p class="lede">Связь расходов на Facebook с числом прямых заказов. Дата оформления берётся в часовом поясе Тбилиси, дата выдачи — поле даты заказа. В анализе только прямые заказы: Flowwow и Wolt исключены.</p>
</header>
<div class="kpis">
<article class="kpi"><p class="label">Расход</p><p class="value">{html.escape(format_usd(spend_total))}</p><p class="hint">{len(charges)} списаний, {charge_days} дней</p></article>
<article class="kpi"><p class="label">Прямые заказы</p><p class="value">{direct_n}</p><p class="hint">по дате выдачи</p></article>
<article class="kpi"><p class="label">Новые клиенты</p><p class="value">{new_n}</p><p class="hint">первый прямой заказ клиента</p></article>
<article class="kpi"><p class="label">Пик лага, оформление</p><p class="value">{created_peak.lag} дн.</p><p class="hint">корреляция {html.escape(format_num(created_peak.corr, 2))} после разнесения расхода</p></article>
<article class="kpi"><p class="label">Пик лага, выдача</p><p class="value">{due_peak.lag} дн.</p><p class="hint">корреляция {html.escape(format_num(due_peak.corr, 2))}</p></article>
<article class="kpi"><p class="label">На $50, оформление</p><p class="value">{html.escape(format_num(created_model_alloc.joint.extra))}</p><p class="hint">доп. заказов, окно 0–4, разнесённый расход</p></article>
</div>
<section>
<h2>Вывод</h2>
<p class="verdict">{html.escape(verdict)}</p>
<p class="note">Порог случайности — проверка круговым сдвигом календаря расходов, {perm_n} сдвигов не меньше {MIN_SHIFT} дней. Для оформления p={html.escape(format_p(created_perm))}, для выдачи p={html.escape(format_p(due_perm))}.</p>
</section>
<section>
<h2>Данные</h2>
<p class="note">Списания почти всегда по $50: {even_fifty} из {len(charges)}. Остатки в конце месяцев похожи на пороговое списание: дата транзакции позже дней, когда реклама уже крутилась. Поэтому расход смотрится и в день списания, и разнесённым по дням после предыдущего списания. Паузы длиннее {LONG_PAUSE_DAYS} дней не разносятся.</p>
<p class="note">Сайт: {website_n}. Средний чек прямого заказа: {html.escape(format_gel(economy.avg_check))}.</p>
<h3>Серии списаний</h3>
<p class="note">Соседние списания с разрывом не больше {EPISODE_GAP_DAYS} дней собраны в одну серию, иначе окна вокруг них накладываются.</p>
{table(["Начало", "Конец", "Списаний", "Сумма"], episode_rows, {2, 3})}
<h3>Длинные паузы</h3>
{pause_block}
</section>
<section>
<h2>Общая картина</h2>
<p class="note">Столбцы — прямые заказы, точки — расход в день списания.</p>
<h3>По неделям, оформление</h3>
{legend([("Заказы", COLOR_ORDERS), ("Расход, $", COLOR_SPEND)])}
{svg_bars(week_labels, week_created, COLOR_ORDERS, "Заказы по неделям, оформление", week_spend, COLOR_SPEND)}
<h3>По неделям, выдача</h3>
{svg_bars(week_labels, week_due, COLOR_ORDERS, "Заказы по неделям, выдача", week_spend, COLOR_SPEND)}
{table(["Неделя", "Расход", "Оформление", "Выдача", "Новые", "Повторные", "Выручка"], week_rows, {1, 2, 3, 4, 5, 6})}
<h3>По дням, оформление</h3>
{svg_bars(day_labels, [created_direct[day] for day in days], COLOR_ORDERS, "Заказы по дням, оформление", [charge_daily[day] for day in days], COLOR_SPEND)}
<h3>По дням, выдача</h3>
{svg_bars(day_labels, [due_direct[day] for day in days], COLOR_ORDERS, "Заказы по дням, выдача", [charge_daily[day] for day in days], COLOR_SPEND)}
<h3>Новые клиенты по дням, оформление</h3>
{svg_bars(day_labels, [created_new[day] for day in days], COLOR_NEW, "Новые клиенты по дням", [alloc_daily[day] for day in days], COLOR_SPEND)}
<h3>Повторные заказы по дням, оформление</h3>
{svg_bars(day_labels, [created_repeat[day] for day in days], COLOR_ORDERS, "Повторные заказы по дням", [alloc_daily[day] for day in days], COLOR_SPEND)}
<h3>Выручка прямых заказов по дням, выдача</h3>
{svg_bars(day_labels, [due_revenue[day] for day in days], COLOR_SPEND, "Выручка по дням", [charge_daily[day] for day in days], COLOR_ORDERS)}
</section>
<section>
<h2>Профиль вокруг серии списаний</h2>
<p class="note">Среднее отклонение прямых заказов от нормы своего дня недели. Ноль — первый день серии. Усы — 95% интервал среднего.</p>
<h3>Оформление</h3>
{svg_profile(created_profile, "Профиль заказов вокруг списания, оформление")}
<h3>Выдача</h3>
{svg_profile(due_profile, "Профиль заказов вокруг списания, выдача")}
</section>
<section>
<h2>До и после включения</h2>
<p class="note">Старт — первый день серии списаний. До — N дней перед стартом. После — сам старт и ещё N−1 дней. В таблице среднее число прямых заказов в день. Поправка на день недели считается только для оформления.</p>
{table(["N", "Серий", "Оформление до", "Оформление после", "Разница", "С поправкой", "Выдача до", "Выдача после", "Разница"], before_after_summary, {0, 1, 2, 3, 4, 5, 6, 7, 8})}
<h3>Серии, N=4</h3>
{table(["Старт", "Оформление до", "Оформление после", "Разница", "Выдача до", "Выдача после", "Разница"], before_after_detail, {1, 2, 3, 4, 5, 6})}
</section>
<section>
<h2>Лаги</h2>
<p class="note">Корреляция расхода дня с отклонением заказов через N дней. Отрицательный лаг — заказы раньше расхода, это проверка на ложную связь.</p>
{legend([("Оформление, разнесение", COLOR_ORDERS), ("Выдача, разнесение", COLOR_SPEND)])}
{svg_lines(lag_labels, [("Оформление, разнесение", COLOR_ORDERS, [point.corr for point in created_lags_alloc]), ("Выдача, разнесение", COLOR_SPEND, [point.corr for point in due_lags_alloc])], "Корреляции по лагам", True)}
{table(["Лаг", "Оформление, списание", "Выдача, списание", "Оформление, разнесение", "Выдача, разнесение"], lag_rows, {1, 2, 3, 4})}
<p class="note">Пик оформления на лаге {created_peak.lag}: {html.escape(format_num(created_peak.corr, 2))}. Лучший отрицательный лаг оформления: {created_lead.lag} / {html.escape(format_num(created_lead.corr, 2))}. Пик выдачи на лаге {due_peak.lag}: {html.escape(format_num(due_peak.corr, 2))}. Лучший отрицательный лаг выдачи: {due_lead.lag} / {html.escape(format_num(due_lead.corr, 2))}.</p>
</section>
<section>
<h2>Модель</h2>
<p class="note">Пуассоновская регрессия с устойчивыми ошибками: расход в окнах 0–1, 2–4 и 5–7 дней, день недели, тренд, праздники и сезон с 20 декабря. Число в таблице — дополнительные прямые заказы на $50 расхода в этом окне. Строка 0–4 дня — отдельная модель по сумме расхода за эти дни.</p>
{table(["Ось", "Расход", "Окно", "На $50", "95% интервал", "p", "Среднее в день", "Дней"], model_rows, {3, 4, 5, 6, 7})}
</section>
<section>
<h2>Устойчивость</h2>
<p class="note">Та же оценка окна 0–4 дня после разнесения расхода, по дате оформления, если не сказано иное.</p>
{table(["Проверка", "На $50", "95% интервал", "p", "Среднее в день", "Дней", "Заметка"], robust_rows, {1, 2, 3, 4, 5})}
</section>
<section>
<h2>Деньги</h2>
<p class="note">Считается по модели оформления, окно 0–4 дня, разнесённый расход. Маржа не учитывается, только выручка заказа.</p>
<div class="kpis">
<article class="kpi"><p class="label">Доп. заказы на $50</p><p class="value">{html.escape(format_num(economy.extra))}</p><p class="hint">{html.escape(format_num(economy.extra_low))} … {html.escape(format_num(economy.extra_high))}</p></article>
<article class="kpi"><p class="label">Цена доп. заказа</p><p class="value">{html.escape(cost_text)}</p><p class="hint">{html.escape(cost_interval)}</p></article>
<article class="kpi"><p class="label">Выручка на $1</p><p class="value">{html.escape(format_gel(economy.revenue_per_dollar))}</p><p class="hint">{html.escape(format_gel(economy.revenue_low))} … {html.escape(format_gel(economy.revenue_high))}</p></article>
</div>
<p class="note">За период расход {html.escape(format_usd(economy.spend))}. Если оценка верна, это {html.escape(format_num(economy.extra * economy.spend / CHARGE_UNIT))} дополнительных прямых заказа.</p>
</section>
<section>
<h2>Ограничения</h2>
<p class="note">При таком числе дней уверенно виден эффект примерно от одного заказа в день. Меньший эффект может не отличиться от шума, поэтому слабый результат читается как «не доказано».</p>
<p class="note">Связь не равна причине: рекламу могли включать перед праздниками или в слабые недели. Отрицательные лаги как раз для этой проверки.</p>
<p class="note">Точнее всего поможет выгрузка из Meta Ads Manager по дням: расход, показы, клики, сообщения. Тогда окна считаются по реальным дням показа, а не по дате списания $50.</p>
<p class="note">Для доказательства нужен заранее заданный тест: чередовать периоды с рекламой и без неё по календарю, который записан до начала теста.</p>
</section>
<p class="footer">Источник — локальная копия backend/db.sqlite3, только чтение.</p>
</main>
</body>
</html>
"""
    return page


def robustness_rows(
    orders: list[Order],
    created_direct: dict[date, float],
    due_direct: dict[date, float],
    created_new: dict[date, float],
    charge_daily: dict[date, float],
    alloc_daily: dict[date, float],
    days: list[date],
    origin: date,
) -> list[RobustnessRow]:
    rows: list[RobustnessRow] = []
    base = fit_count(
        design_frame(created_direct, alloc_daily, days, origin),
        ["spend_04", *CONTROL_COLUMNS],
        "spend_04",
    )
    rows.append(RobustnessRow("База: оформление, разнесение", base, "окно 0–4"))
    charge_fit = fit_count(
        design_frame(created_direct, charge_daily, days, origin),
        ["spend_04", *CONTROL_COLUMNS],
        "spend_04",
    )
    rows.append(RobustnessRow("Расход в день списания", charge_fit, "оформление"))
    due_fit = fit_count(
        design_frame(due_direct, alloc_daily, days, origin),
        ["spend_04", *CONTROL_COLUMNS],
        "spend_04",
    )
    rows.append(RobustnessRow("Дата выдачи", due_fit, "разнесение"))
    no_dec_days = [day for day in days if day < date(2026, 12, 1)]
    no_dec = fit_count(
        design_frame(
            subset_series(created_direct, no_dec_days),
            subset_series(alloc_daily, no_dec_days),
            no_dec_days,
            origin,
        ),
        ["spend_04", *CONTROL_COLUMNS],
        "spend_04",
    )
    rows.append(RobustnessRow("Без декабря", no_dec, "оформление, разнесение"))
    trimmed_days = drop_top_days(created_direct, days, 0.05)
    trimmed = fit_count(
        design_frame(
            subset_series(created_direct, trimmed_days),
            subset_series(alloc_daily, trimmed_days),
            trimmed_days,
            origin,
        ),
        ["spend_04", *CONTROL_COLUMNS],
        "spend_04",
    )
    rows.append(RobustnessRow("Без 5% самых крупных дней", trimmed, "оформление, разнесение"))
    new_fit = fit_count(
        design_frame(created_new, alloc_daily, days, origin),
        ["spend_04", *CONTROL_COLUMNS],
        "spend_04",
    )
    rows.append(RobustnessRow("Только новые клиенты", new_fit, "оформление, разнесение"))
    created_repeat = empty_series(days)
    add_orders(created_repeat, orders, "created", lambda order: order.direct and not order.first)
    repeat_fit = fit_count(
        design_frame(created_repeat, alloc_daily, days, origin),
        ["spend_04", *CONTROL_COLUMNS],
        "spend_04",
    )
    rows.append(RobustnessRow("Только повторные заказы", repeat_fit, "оформление, разнесение"))
    website_created = empty_series(days)
    add_orders(website_created, orders, "created", lambda order: order.direct and order.website)
    website_fit = fit_count(
        design_frame(website_created, alloc_daily, days, origin),
        ["spend_04", *CONTROL_COLUMNS],
        "spend_04",
    )
    rows.append(RobustnessRow("Заказы с сайта", website_fit, "оформление, разнесение"))
    return rows


def main() -> None:
    connection = connect()
    orders = load_orders(connection)
    charges = load_charges(connection)
    connection.close()
    mark_first_orders(orders)
    days = daterange(PERIOD_START, PERIOD_END)
    period_charges = [charge for charge in charges if PERIOD_START <= charge.day <= PERIOD_END]
    created_direct = empty_series(days)
    due_direct = empty_series(days)
    created_new = empty_series(days)
    created_repeat = empty_series(days)
    due_repeat = empty_series(days)
    due_revenue = empty_series(days)
    add_orders(created_direct, orders, "created", lambda order: order.direct)
    add_orders(due_direct, orders, "due", lambda order: order.direct)
    add_orders(created_new, orders, "created", lambda order: order.direct and order.first)
    add_orders(created_repeat, orders, "created", lambda order: order.direct and not order.first)
    add_orders(due_repeat, orders, "due", lambda order: order.direct and not order.first)
    add_revenue(due_revenue, orders, "due", lambda order: order.direct)
    charge_daily = charge_spend(days, period_charges)
    alloc_daily, pauses = allocated_spend(days, period_charges)
    episodes = build_episodes(period_charges)
    created_lags_charge = lag_correlations(charge_daily, created_direct, days)
    due_lags_charge = lag_correlations(charge_daily, due_direct, days)
    created_lags_alloc = lag_correlations(alloc_daily, created_direct, days)
    due_lags_alloc = lag_correlations(alloc_daily, due_direct, days)
    created_profile = episode_profile(episodes, created_direct, days)
    due_profile = episode_profile(episodes, due_direct, days)
    before_after_rows = [
        before_after(episodes, created_direct, due_direct, n) for n in BEFORE_AFTER_WINDOWS
    ]
    created_model = fit_model(created_direct, charge_daily, days, PERIOD_START, "created", "charge")
    due_model = fit_model(due_direct, charge_daily, days, PERIOD_START, "due", "charge")
    created_model_alloc = fit_model(created_direct, alloc_daily, days, PERIOD_START, "created", "alloc")
    due_model_alloc = fit_model(due_direct, alloc_daily, days, PERIOD_START, "due", "alloc")
    created_obs = fit_count(
        design_frame(created_direct, alloc_daily, days, PERIOD_START),
        ["spend_04", *CONTROL_COLUMNS],
        "spend_04",
    )
    due_obs = fit_count(
        design_frame(due_direct, alloc_daily, days, PERIOD_START),
        ["spend_04", *CONTROL_COLUMNS],
        "spend_04",
    )
    created_perm, perm_n = permutation_pvalue(
        created_direct, alloc_daily, days, PERIOD_START, created_obs.extra
    )
    due_perm, _due_perm_n = permutation_pvalue(
        due_direct, alloc_daily, days, PERIOD_START, due_obs.extra
    )
    robustness = robustness_rows(
        orders,
        created_direct,
        due_direct,
        created_new,
        charge_daily,
        alloc_daily,
        days,
        PERIOD_START,
    )
    spend_total = sum(charge.amount for charge in period_charges)
    check = avg_check(orders, PERIOD_START, PERIOD_END)
    economy = economy_from_fit(created_obs, check, spend_total)
    payload = {
        "days": days,
        "charges": period_charges,
        "pauses": pauses,
        "episodes": episodes,
        "created_direct": created_direct,
        "due_direct": due_direct,
        "created_new": created_new,
        "created_repeat": created_repeat,
        "due_repeat": due_repeat,
        "due_revenue": due_revenue,
        "charge_daily": charge_daily,
        "alloc_daily": alloc_daily,
        "created_lags_charge": created_lags_charge,
        "due_lags_charge": due_lags_charge,
        "created_lags_alloc": created_lags_alloc,
        "due_lags_alloc": due_lags_alloc,
        "created_profile": created_profile,
        "due_profile": due_profile,
        "before_after": before_after_rows,
        "created_model": created_model,
        "due_model": due_model,
        "created_model_alloc": created_model_alloc,
        "due_model_alloc": due_model_alloc,
        "created_perm": created_perm,
        "due_perm": due_perm,
        "perm_n": perm_n,
        "robustness": robustness,
        "economy": economy,
        "spend_total": spend_total,
        "direct_n": count_orders(orders, PERIOD_START, PERIOD_END, lambda order: order.direct),
        "new_n": count_orders(orders, PERIOD_START, PERIOD_END, lambda order: order.direct and order.first),
        "website_n": count_orders(orders, PERIOD_START, PERIOD_END, lambda order: order.direct and order.website),
        "charge_days": len({charge.day for charge in period_charges}),
        "even_fifty": sum(1 for charge in period_charges if abs(charge.amount - 50.0) < 0.001),
    }
    HTML_PATH.write_text(render(payload), encoding="utf-8")
    print(HTML_PATH)


if __name__ == "__main__":
    main()
