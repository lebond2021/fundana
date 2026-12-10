"""多重检验校正：Deflated Sharpe Ratio（P1-1 配套）。

问题：walkforward 一次会算 10 个排序键 × 24~26 个队列，取"最好的那个键"再宣布有效，
等于在 N 次试验里挑最大值。样本内最大值的期望随 N 单调上升，即使所有键都无预测力，
也会有一个键看起来显著。

做法：Bailey & López de Prado (2014) 的 Deflated Sharpe Ratio。把逐队列 IC 当成一条
收益序列，算其 Sharpe，再扣掉"在 N 次独立试验下纯噪声能达到的最大 Sharpe 期望"，
最后给出扣减后的概率。DSR < 0.95 时，不能把该键的 IC 当成已验证。

口径与限制（写进报告）：
- n_trials 必须是"真正试过的次数"，而不是报告里留下的键数；只增不减会让 DSR 偏保守；
- 假设各试验独立，排序键之间高度相关时 sr0 会被高估（保守方向，可接受）；
- IC 序列本身有自相关（相邻队列前瞻窗口重叠 11 个月）时，有效样本数小于队列数，
  DSR 会偏高；本模块同时返回 effective_n（按 lag-1 自相关折算）供报告披露。
"""
from __future__ import annotations

import math
from typing import Any, Iterable, Sequence

EULER_GAMMA = 0.5772156649015329


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_ppf(p: float) -> float:
    """标准正态分位（Acklam 有理逼近，绝对误差 < 1.15e-9）。不引 scipy。"""
    if not 0.0 < p < 1.0:
        raise ValueError("p 必须在 (0,1) 内: %r" % (p,))
    a = (-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00)
    b = (-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01)
    c = (-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00)
    d = (7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00)
    plow, phigh = 0.02425, 1 - 0.02425
    if p < plow:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
               ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    if p > phigh:
        q = math.sqrt(-2 * math.log(1 - p))
        return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
                ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / \
           (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)


def _mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs)


def _stdev(xs: Sequence[float]) -> float:
    if len(xs) < 2:
        return 0.0
    m = _mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def _skew_kurt(xs: Sequence[float]) -> tuple[float, float]:
    """返回 (偏度, 峰度)；峰度为非超额口径（正态 = 3）。"""
    n = len(xs)
    if n < 4:
        return 0.0, 3.0
    m = _mean(xs)
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / n)
    if sd == 0:
        return 0.0, 3.0
    skew = sum(((x - m) / sd) ** 3 for x in xs) / n
    kurt = sum(((x - m) / sd) ** 4 for x in xs) / n
    return skew, kurt


def lag1_autocorr(xs: Sequence[float]) -> float | None:
    if len(xs) < 4:
        return None
    m = _mean(xs)
    den = sum((x - m) ** 2 for x in xs)
    if den == 0:
        return None
    num = sum((xs[i] - m) * (xs[i + 1] - m) for i in range(len(xs) - 1))
    return num / den


def effective_n(xs: Sequence[float]) -> float:
    """按 lag-1 自相关折算的有效样本数：重叠前瞻窗口下队列之间不独立。"""
    rho = lag1_autocorr(xs)
    n = len(xs)
    if rho is None or rho <= 0:
        return float(n)
    return max(1.0, n * (1 - rho) / (1 + rho))


def expected_max_sharpe(n_trials: int, n_obs: float) -> float:
    """N 次独立试验、零真实 Sharpe 下最大 Sharpe 的期望（sr 方差近似 1/(n-1)）。"""
    if n_trials < 2 or n_obs < 2:
        return 0.0
    var = 1.0 / (n_obs - 1.0)
    z1 = _norm_ppf(1.0 - 1.0 / n_trials)
    z2 = _norm_ppf(1.0 - 1.0 / (n_trials * math.e))
    return math.sqrt(var) * ((1.0 - EULER_GAMMA) * z1 + EULER_GAMMA * z2)


def deflated_sharpe(series: Iterable[float], n_trials: int,
                    *, use_effective_n: bool = True) -> dict[str, Any]:
    """逐队列 IC（或逐期收益）序列 → DSR 与全部中间量。

    series 里的 None 会被丢弃；样本 < 4 或方差为 0 时返回 ok=False，不伪造概率。
    """
    xs = [float(v) for v in series if v is not None]
    n = len(xs)
    trials = max(1, int(n_trials))
    if n < 4:
        return {"ok": False, "reason": "too_few_obs", "n": n, "n_trials": trials}
    mean = _mean(xs)
    sd = _stdev(xs)
    if sd == 0:
        return {"ok": False, "reason": "zero_variance", "n": n, "n_trials": trials}
    sr = mean / sd
    n_eff = effective_n(xs) if use_effective_n else float(n)
    sr0 = expected_max_sharpe(trials, max(2.0, n_eff))
    skew, kurt = _skew_kurt(xs)
    denom = 1.0 - skew * sr + (kurt - 1.0) / 4.0 * sr * sr
    if denom <= 0:
        return {"ok": False, "reason": "degenerate_denominator", "n": n,
                "n_trials": trials, "sr": round(sr, 4)}
    z = (sr - sr0) * math.sqrt(max(1.0, n_eff - 1.0)) / math.sqrt(denom)
    return {
        "ok": True,
        "n": n,
        "effective_n": round(n_eff, 2),
        "n_trials": trials,
        "mean": round(mean, 5),
        "sd": round(sd, 5),
        "sr": round(sr, 4),
        "sr0": round(sr0, 4),
        "z": round(z, 4),
        "dsr": round(_norm_cdf(z), 4),
        "skew": round(skew, 3),
        "kurtosis": round(kurt, 3),
        "lag1_autocorr": (None if lag1_autocorr(xs) is None
                          else round(lag1_autocorr(xs), 3)),
        "verdict": "significant" if _norm_cdf(z) >= 0.95 else "not_significant",
    }


def p_value_of_sr(sr: float, n_obs: float, skew: float = 0.0, kurt: float = 3.0) -> float | None:
    """单侧 p 值（PSR 的补），用于报告里"这个 IC 有多容易被噪声造出来"。"""
    if n_obs < 2:
        return None
    denom = 1.0 - skew * sr + (kurt - 1.0) / 4.0 * sr * sr
    if denom <= 0:
        return None
    z = sr * math.sqrt(n_obs - 1.0) / math.sqrt(denom)
    return round(1.0 - _norm_cdf(z), 4)
