"""python -m regimehmm [update] [--asof YYYY-MM-DD] [--workers N]

update (기본): 재료 읽기 → 빠진 점검일 모델 학습 → 시점 기록 상태 → 지표 → 전달 파일 쓰기. 여러 번 돌려도 같다(멱등).
첫 실행은 2019-01 부터 점검일 95여 개를 학습한다 (에어 8코어 기준 수 분). 그 뒤로는 점검일 다음 실행에서 한 번씩만 학습한다.
--asof 를 주면 그날까지의 재료만으로 계산한다 (지난날 재현·검사용, 전달 파일은 쓰지 않는다).
"""
import argparse
import sys
import time

import pandas as pd

from . import collect, config as C, deliver, indicators, states


def p7_series() -> pd.Series | None:
    p = C.MF_ROOT / "output" / "market_layer" / "regime_history.parquet"
    if not p.exists():
        return None
    h = pd.read_parquet(p, columns=["p7"]); h.index = pd.to_datetime(h.index)
    return h.p7


def run(asof=None, workers=8, write=True, log=print) -> dict:
    t0 = time.time()
    F = collect.features()
    if asof is not None:
        F = F.loc[:pd.Timestamp(asof)]
    days = F.index
    D_all = states.check_dates(days)
    D = [d for d in D_all if d >= pd.Timestamp(C.CHAIN_START)]
    log(f"재료 {days[0].date()}~{days[-1].date()} · 운영 점검일 {len(D)}개" + (f" ({D[0].date()}~{D[-1].date()})" if D else " (아직 없음 — 기준 모델로 읽는다)"))
    sm = states.ensure_models(F, C.SLOW, D, workers, log); fm = states.ensure_models(F, C.FAST, D, workers, log)
    S = states.daily_states(F, sm, fm)
    Dd = indicators.daily(S)
    p7 = p7_series()
    Dd["k200"] = F.k200.reindex(Dd.index); Dd["kq150"] = F.kq150.reindex(Dd.index)
    Dd["p7"] = p7.reindex(Dd.index).astype("boolean") if p7 is not None else pd.NA
    T = indicators.tables(Dd, F[["k200", "kq150"]], p7)
    R = indicators.reading(Dd, T, p7)
    rows = []
    for key, ms in (("slow", sm), ("fast", fm)):
        for i, m in enumerate(ms[1:], 1):
            ag = states.agreement(F, ms[i - 1], m)
            rows.append(dict(key=key, check_date=m["check_date"], train_from=m["train"][0], n=m["n"], mode=m.get("mode"),
                             ll=round(m["ll"], 1), ll_best_random=round(m.get("ll_best_random", float("nan")), 1),
                             agree_random=m.get("agree_random"), match_dist_max=max(m["match_dist"]), agree_prev=ag,
                             review=bool(ag < C.REVIEW_AGREE or max(m["match_dist"]) > C.REVIEW_DIST)))
    log_df = pd.DataFrame(rows, columns=["key", "check_date", "train_from", "n", "mode", "ll", "ll_best_random", "agree_random",
                                         "match_dist_max", "agree_prev", "review"])
    review = log_df[log_df.review].tail(4).to_dict("records")
    nxt = states.next_check_date(days[-1])
    meta = dict(sources=F.attrs.get("sources", {}), models=dict(slow=sm[-1]["check_date"], fast=fm[-1]["check_date"]),
                next_check_date=None if nxt is None else str(nxt.date()), review=review,
                history_note="CHAIN_START 전 날은 기준 모델(학습 구간 안)로 읽은 것, 그 뒤는 시점 기록", runtime_sec=round(time.time() - t0, 1))
    if write and asof is None:
        latest = deliver.write_all(Dd, T, R, log_df, meta)
    else:
        latest = dict(**R, **meta)
    log("\n".join(latest["lines"]))
    return dict(latest=latest, daily=Dd, tables=T, model_log=log_df)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="regimehmm")
    ap.add_argument("cmd", nargs="?", default="update", choices=["update"])
    ap.add_argument("--asof"); ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args(argv)
    run(a.asof, a.workers)


if __name__ == "__main__":
    sys.exit(main())
