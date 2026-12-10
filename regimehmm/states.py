"""② 상태 — 느린 6개 · 빠른 4개.

출발  : 케인이 고른 모델(models/anchor.json, 연구 전 기간 학습). 운영 시작 점검일(config.CHAIN_START) 전의 날은 이 모델로 읽는다
        (학습 구간 안 — 지표 표의 긴 이력용, states_daily 의 *_model = "anchor").
재학습: 매월 유니버스 점검일(옵션 만기가 든 주의 금요일)의 종가까지로, 직전 모델에서 이어 학습해 다음 거래일부터 쓴다.
        매번 새로 학습(시작점 40개 1등)도 함께 돌려 우도·일치율을 남기고, 이어 학습이 크게 갈리면 재검토 표시만 한다.
        (2026-12-10 시험: 매번 새로 학습하면 빠른 모델 상태 뜻이 2026-05·11 에 바뀌었고(직전과 54% 일치),
         이어 학습은 매달 90~99% 일치. 단, 출발 모델에 없는 상태는 이어 학습으로 생기지 않아 출발점을 고른 모델로 둔다.)
이름  : 상태 평균(원래 단위)을 기준 모델과 헝가리안으로 짝지어 번호를 붙인다.
기록  : 그날 쓰던 모델의 실시간 필터 확률(그날까지 재료만) = 시점 기록. 지나간 날을 새 모델로 고쳐 쓰지 않는다.
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment

from . import config as C
from .hmm import filtered, fit

MODEL_OUT = C.OUT_DIR / "models"


# ── 점검일 ────────────────────────────────────────────────────────────────
def check_dates(days: pd.DatetimeIndex) -> list[pd.Timestamp]:
    if str(C.LLV_ROOT) not in sys.path:
        sys.path.insert(0, str(C.LLV_ROOT))
    from stolab_data.ticker_groups import _is_td, expiry_week_friday
    have = set(days.date); last = days.max().date()
    is_td = lambda d: (d in have) if d <= last else _is_td(d)   # 지난날은 실제 거래일, 앞날은 KRX 캘린더
    out = []
    for per in pd.period_range(days.min(), days.max(), freq="M"):
        c = expiry_week_friday(per.year, per.month, is_td)
        if c <= last:                                            # 이번 달 점검일이 아직 안 왔으면 뺀다
            out.append(pd.Timestamp(c))
    return out


def next_check_date(last: pd.Timestamp) -> pd.Timestamp:
    """last 다음에 오는 점검일 (KRX 캘린더)."""
    if str(C.LLV_ROOT) not in sys.path:
        sys.path.insert(0, str(C.LLV_ROOT))
    from stolab_data.ticker_groups import expiry_week_friday
    for per in pd.period_range(last, last + pd.Timedelta(days=62), freq="M"):
        c = pd.Timestamp(expiry_week_friday(per.year, per.month))
        if c > last:
            return c


# ── 학습 ─────────────────────────────────────────────────────────────────
def design(F: pd.DataFrame, spec: dict, end) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    X = F[spec["cols"]].astype("float64").dropna().loc[C.TRAIN_START:end]
    mean, sd = X.mean().to_numpy(), X.std().to_numpy()
    return (X - mean) / sd, mean, sd


def _fit_one(args):
    X, K, seed = args
    return fit(X, K, seed=seed, diag=C.DIAG)


def _warm(prev: dict, mean, sd) -> dict:
    """직전 모델(원래 단위로 되돌려)을 새 표준화 눈금으로 옮긴 시작값."""
    mu = (np.array(prev["mu"]) * np.array(prev["sd"]) + np.array(prev["mean"]) - mean) / sd
    s = (np.array(prev["sd"]) / sd) ** 2
    cov = np.array([np.diag(np.diag(c) * s) for c in np.array(prev["cov"])])
    return dict(pi=prev["pi"], A=prev["A"], mu=mu, cov=cov)


def anchor() -> dict:
    return json.loads((C.MODEL_DIR / "anchor.json").read_text())


def anchor_model(spec: dict) -> dict:
    """기준 모델을 재학습 모델과 같은 꼴로 (check_date = 'anchor')."""
    a = anchor()[spec["key"]]
    return dict(key=spec["key"], check_date="anchor", train=a["train"], n=None, cols=a["cols"], mean=a["mean"], sd=a["sd"], K=a["K"],
                **{k: a["model"][k] for k in ("pi", "A", "mu", "cov", "ll")}, start="anchor", match_dist=[0.0] * a["K"], mode="anchor")


def align(m: dict, mean, sd, anc: dict) -> tuple[np.ndarray, np.ndarray]:
    """모델 상태 → 기준 번호. 비용 = 원래 단위 평균 차이를 기준 모델 표준편차로 나눈 제곱합."""
    raw = m["mu"] * sd + mean; ref = np.array(anc["mu_raw"]); asd = np.array(anc["sd"])
    cost = (((raw[:, None, :] - ref[None, :, :]) / asd) ** 2).sum(-1)
    r, c = linear_sum_assignment(cost)
    order = r[np.argsort(c)]                     # order[기준 번호] = 모델 상태
    return order, np.sqrt(cost[order, np.arange(len(order))])


def fit_at(F: pd.DataFrame, spec: dict, end: pd.Timestamp, prev: dict | None = None, pool=None,
           n_seeds: int = C.N_SEEDS, mode: str | None = None) -> dict:
    """mode 'best' = 시작점 n_seeds 개 + 이어 학습 중 우도 1등, 'warm' = 직전 모델에서 이어 학습한 것을 쓴다
    (시작점 1등은 비교용으로 우도 차이·일치율만 남긴다). 직전 모델이 없으면 둘 다 'best'."""
    mode = mode or C.REFIT
    Z, mean, sd = design(F, spec, end); X = Z.to_numpy(); K = spec["K"]
    jobs = [(X, K, s) for s in range(n_seeds)]
    cands = list(pool.map(_fit_one, jobs)) if pool else [_fit_one(j) for j in jobs]
    rnd = max(cands, key=lambda m: m["ll"]); warm = None
    if prev is not None:
        warm = fit(X, K, init=_warm(prev, mean, sd), diag=C.DIAG)
        cands.append(warm)
    best = warm if (mode == "warm" and warm is not None) else max(cands, key=lambda m: m["ll"])
    anc = anchor()[spec["key"]]
    order, dist = align(best, mean, sd, anc)
    # 비교: 새로 학습한 1등과 상태가 얼마나 같은가 (둘 다 기준 번호로, 학습 구간 실시간 필터)
    ro = align(rnd, mean, sd, anc)[0]
    pb = np.argsort(order)[filtered(X, best).argmax(1)]; pr = np.argsort(ro)[filtered(X, rnd).argmax(1)]
    agree_random = round(float((pb == pr).mean() * 100), 1)
    return dict(key=spec["key"], check_date=str(end.date()), train=[str(Z.index[0].date()), str(Z.index[-1].date())], n=len(Z),
                cols=spec["cols"], mean=mean.tolist(), sd=sd.tolist(), K=K,
                pi=best["pi"][order].tolist(), A=best["A"][np.ix_(order, order)].tolist(),
                mu=best["mu"][order].tolist(), cov=best["cov"][order].tolist(), ll=best["ll"], iters=best["iters"],
                start=str(best["seed"]), match_dist=np.round(dist, 3).tolist(), mode=mode,
                ll_best_random=rnd["ll"], agree_random=agree_random, random_best=_np_model(rnd, ro))


def _np_model(m, order):
    """비교용 후보(시작점 1등)를 기준 번호로 돌려 저장할 꼴로."""
    return dict(pi=m["pi"][order].tolist(), A=m["A"][np.ix_(order, order)].tolist(), mu=m["mu"][order].tolist(),
                cov=m["cov"][order].tolist(), ll=m["ll"], seed=str(m["seed"]))


def model_path(key: str, check_date: str):
    return MODEL_OUT / f"{key}_{check_date}.json"


def load_model(key: str, check_date: str) -> dict | None:
    p = model_path(key, check_date)
    return json.loads(p.read_text()) if p.exists() else None


def ensure_models(F: pd.DataFrame, spec: dict, dates: list[pd.Timestamp], workers: int = 8, log=print, mode=None,
                  start: dict | None = None) -> list[dict]:
    """점검일마다 모델이 없으면 학습해 저장한다 (있으면 그대로 — 지나간 모델은 다시 만들지 않는다).
    start = 사슬의 출발 모델 (기본: 기준 모델). 반환 = [출발 모델, 점검일 모델들…]."""
    MODEL_OUT.mkdir(parents=True, exist_ok=True)
    prev = anchor_model(spec) if start is None else start
    out = [prev]
    todo = [d for d in dates if load_model(spec["key"], str(d.date())) is None]
    pool = ProcessPoolExecutor(workers) if todo and workers > 1 else None
    try:
        for d in dates:
            m = load_model(spec["key"], str(d.date()))
            if m is None:
                m = fit_at(F, spec, d, prev, pool, mode=mode)
                model_path(spec["key"], m["check_date"]).write_text(json.dumps(m))
                log(f"  학습 {spec['key']} {m['check_date']} n={m['n']} 시작={m['start']} 짝거리 최대 {max(m['match_dist']):.2f}")
            out.append(m); prev = m
    finally:
        if pool:
            pool.shutdown()
    return out


# ── 상태 계산 ────────────────────────────────────────────────────────────
def _np(m):
    return dict(pi=np.array(m["pi"]), A=np.array(m["A"]), mu=np.array(m["mu"]), cov=np.array(m["cov"]))


def probs(F: pd.DataFrame, m: dict, end=None) -> pd.DataFrame:
    """모델 하나로 학습 시작일부터 end 까지 실시간 필터 확률 (그날까지 재료만)."""
    X = F[m["cols"]].astype("float64").dropna().loc[m["train"][0]:end]
    P = filtered(((X - np.array(m["mean"])) / np.array(m["sd"])).to_numpy(), _np(m))
    return pd.DataFrame(P, index=X.index, columns=range(1, m["K"] + 1))


def pit(F: pd.DataFrame, models: list[dict]) -> pd.DataFrame:
    """시점 기록: 점검일 c_i 모델을 (c_i, c_{i+1}] 에 쓴다. 열 = 확률 1..K, model."""
    parts = []
    for i, m in enumerate(models):
        b = pd.Timestamp(models[i + 1]["check_date"]) if i + 1 < len(models) else None
        P = probs(F, m, b)
        if m["check_date"] != "anchor":
            P = P[P.index > pd.Timestamp(m["check_date"])]
        parts.append(P.assign(model=m["check_date"]))
    return pd.concat(parts)


def daily_states(F: pd.DataFrame, slow_models: list[dict], fast_models: list[dict]) -> pd.DataFrame:
    S, Fa = pit(F, slow_models), pit(F, fast_models)
    out = pd.DataFrame(index=S.index.intersection(Fa.index)); out.index.name = "date"   # 두 상태가 다 있는 날
    for tag, P, spec in (("slow", S, C.SLOW), ("fast", Fa, C.FAST)):
        p = P.drop(columns="model").reindex(out.index)
        out[tag] = p.idxmax(axis=1).astype("Int64"); out[f"{tag}_prob"] = p.max(axis=1).round(4)
        for k in p.columns:
            out[f"p_{tag}_{k}"] = p[k].round(4)
        out[f"{tag}_model"] = P.model.reindex(out.index)
    return out


def agreement(F: pd.DataFrame, a: dict, b: dict) -> float:
    """두 모델의 상태 일치율(%) — 앞 모델의 학습 구간에서, 둘 다 실시간 필터, 이름 붙인 번호 그대로."""
    pa = probs(F, a, a["train"][1]).idxmax(axis=1); pb = probs(F, b, a["train"][1]).idxmax(axis=1)
    j = pd.concat([pa, pb], axis=1).dropna()
    return round(float((j.iloc[:, 0] == j.iloc[:, 1]).mean() * 100), 1)
