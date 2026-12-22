"""Forecast weekly busy-hour demand 52 weeks ahead, and test the forecast honestly.

One LightGBM model learns from every site. Trees cannot extend a trend beyond what they have
seen, so the model predicts growth relative to each site's recent level, not Mbps.
"""

from __future__ import annotations

from dataclasses import dataclass

import lightgbm as lgb
import numpy as np
import pandas as pd

HORIZON = 52
LOOKBACK = 65  # weeks of history one feature row needs
MIN_WEEKS = LOOKBACK + HORIZON + 26
AREAS = {"urban": 0, "suburban": 1, "rural": 2}


def _features(log: np.ndarray, weeks: np.ndarray, area: np.ndarray, t: int) -> pd.DataFrame:
    """Rows for every site and horizon, using only weeks up to and including ``t``."""
    past = log[: t + 1]
    n = log.shape[1]
    level = past[-4:].mean(0)
    recent = past[-13:].mean(0)
    base = {
        "growth_quarter": recent - past[-26:-13].mean(0),
        "growth_year": recent - past[-65:-52].mean(0),
        "level_vs_quarter": level - recent,
        "noise": (past[-26:] - past[-26:].mean(0)).std(0),
        "area": area,
    }
    h = np.arange(1, HORIZON + 1)
    last_year = past[t + h - 52]  # the same week one year before the target
    out = {k: np.tile(v, HORIZON) for k, v in base.items()}
    out["horizon"] = np.repeat(h, n)
    out["season_last_year"] = (last_year - past[-56:-52].mean(0)).ravel()
    angle = 2 * np.pi * ((weeks[t] + h) % 52.18) / 52.18
    out["sin"], out["cos"] = np.repeat(np.sin(angle), n), np.repeat(np.cos(angle), n)
    out["trend_guess"] = out["growth_year"] * out["horizon"] / 52
    return pd.DataFrame(out)


def _week_index(index: pd.DatetimeIndex) -> np.ndarray:
    return ((index - pd.Timestamp("2000-01-03")).days // 7).to_numpy()


def lightgbm_forecast(wide: pd.DataFrame, area_type: pd.Series, seed: int = 0) -> np.ndarray:
    """Return a (52, sites) array of Mbps for the weeks after the last row of ``wide``."""
    if len(wide) < MIN_WEEKS:
        raise ValueError(f"At least {MIN_WEEKS} complete weeks of traffic are needed")
    log = np.log(wide.to_numpy())
    weeks, area = _week_index(wide.index), area_type.map(AREAS).to_numpy()
    last = len(log) - 1
    rows, targets = [], []
    for t in range(LOOKBACK - 1, last, 2):
        reach = min(HORIZON, last - t)
        x = _features(log, weeks, area, t)
        keep = (x["horizon"] <= reach).to_numpy()
        rows.append(x[keep])
        targets.append((log[t + 1 : t + 1 + reach] - log[t - 3 : t + 1].mean(0)).ravel())
    x, y = pd.concat(rows), np.concatenate(targets)
    # Predict what the simple trend misses, so the model starts from a sensible guess.
    model = lgb.LGBMRegressor(
        n_estimators=250, learning_rate=0.04, num_leaves=15, min_child_samples=400,
        subsample=0.7, subsample_freq=1, colsample_bytree=0.8, reg_lambda=10,
        random_state=seed, verbose=-1)
    model.fit(x, y - x["trend_guess"])
    new = _features(log, weeks, area, last)
    change = model.predict(new) + new["trend_guess"].to_numpy()
    return np.exp(change.reshape(HORIZON, -1) + log[-4:].mean(0))


def growth_naive(wide: pd.DataFrame, area_type: pd.Series | None = None) -> np.ndarray:
    """Baseline: same week last year, scaled by growth over the past year."""
    v = wide.to_numpy()
    growth = v[-13:].mean(0) / v[-65:-52].mean(0)
    return v[-52:] * growth


def flat_naive(wide: pd.DataFrame, area_type: pd.Series | None = None) -> np.ndarray:
    """Baseline: next year looks like the last four weeks."""
    return np.tile(wide.to_numpy()[-4:].mean(0), (HORIZON, 1))


METHODS = {
    "LightGBM": lightgbm_forecast,
    "Last year plus growth": growth_naive,
    "No change": flat_naive,
}


@dataclass
class Backtest:
    summary: pd.DataFrame
    log_errors: dict[str, np.ndarray]  # actual minus forecast in logs: (folds, 52, sites)
    interval_coverage: float

    @property
    def best(self) -> str:
        return str(self.summary.loc[self.summary["wape"].idxmin(), "method"])


def sustained(util: np.ndarray, threshold: float, weeks: int = 4) -> np.ndarray:
    """First week index where the ``weeks``-week average passes the threshold, or -1."""
    c = np.cumsum(np.vstack([np.zeros((1, util.shape[1])), util]), axis=0)
    over = (c[weeks:] - c[:-weeks]) / weeks >= threshold
    return np.where(over.any(0), over.argmax(0) + weeks - 1, -1)


def _spread(errors: np.ndarray, q: float) -> np.ndarray:
    """Error quantile per week ahead, smoothed over nearby weeks. ``errors``: (folds, 52, n)."""
    out = [np.quantile(errors[:, max(0, h - 4) : h + 5], q) for h in range(HORIZON)]
    return np.maximum.accumulate(np.array(out))[:, None]


def backtest(wide: pd.DataFrame, area_type: pd.Series, capacity: np.ndarray, threshold: float,
             quantile: float = 0.9) -> Backtest:
    """Pretend it is one and two years ago, forecast, then compare with what happened."""
    origins = [len(wide) - 2 * HORIZON, len(wide) - HORIZON]
    if origins[1] < MIN_WEEKS:
        raise ValueError(f"At least {MIN_WEEKS + HORIZON} complete weeks of traffic are needed")
    if origins[0] < MIN_WEEKS:
        origins = origins[1:]
    rows, errors = [], {}
    for name, method in METHODS.items():
        logs, wape, hit, missed, false = [], [], 0, 0, 0
        for o in origins:
            pred = method(wide.iloc[:o], area_type)
            real = wide.to_numpy()[o : o + HORIZON]
            logs.append(np.log(real / pred))
            wape.append(np.abs(real - pred).sum() / real.sum())
            flagged = sustained(pred / capacity, threshold) >= 0
            truly = sustained(real / capacity, threshold) >= 0
            hit += int((flagged & truly).sum())
            missed += int((~flagged & truly).sum())
            false += int((flagged & ~truly).sum())
        errors[name] = np.stack(logs)
        rows.append({"method": name, "wape": float(np.mean(wape)),
                     "bias": float(np.expm1(-errors[name].mean())),
                     "full_sites_caught": hit, "full_sites_missed": missed, "false_alarms": false})
    summary = pd.DataFrame(rows)
    best = errors[summary.loc[summary["wape"].idxmin(), "method"]]
    coverage = float("nan")
    if len(best) == 2:  # set the margin on the first fold, test it on the second
        coverage = float((best[1] <= _spread(best[:1], quantile)).mean())
    return Backtest(summary, errors, coverage)


def forecast(wide: pd.DataFrame, area_type: pd.Series, test: Backtest,
             quantile: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Middle and high-demand forecasts from whichever method won the backtest."""
    mid = METHODS[test.best](wide, area_type)
    high = mid * np.exp(np.maximum(_spread(test.log_errors[test.best], quantile), 0))
    index = pd.date_range(wide.index[-1] + pd.Timedelta(weeks=1), periods=HORIZON, freq="7D")
    return (pd.DataFrame(mid, index, wide.columns), pd.DataFrame(high, index, wide.columns))
