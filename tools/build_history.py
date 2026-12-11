"""동결 이력 만들기 (에어에서 한 번) — 연구 세트(MagicFormula/korean_mkt_study/data_2015, 시장 전체·KRX 직접)에
와이드버스 규칙을 적용해 2015-01 ~ 이음새 전날의 규모 집계를 만들어 data/bucket_daily_history.parquet 로 저장한다.

와이드버스 규칙 (config.TOP_* · WIDEBUS_OUT_MONTHS, LLV ticker_groups 와 같게)
  매월 마지막 거래일 20일 평균 거래대금 상위 300 → 다음 달 편입, 상위 300 밖 3개월 연속이면 편출.
규모 구간은 그 명단 안의 전월말 시총 순위로 나눈다 (대형 1~50 · 중형 51~300 · Q = 300위 안 코스닥).
브레드스 비율(br_up · br_dn · breadth_ratio)도 같은 명단 안에서 센다 — 전날보다 종가가 오른 종목 ÷ (오른 + 내린) (케인 2026-12-11:
예측 대상은 전 시장이 아니라 유니버스의 변화 → 통일장 v1.1 처럼 와이드버스로).

운영(미니)은 연구 폴더를 읽지 않는다 (StoLab '한 방향 원칙'). 그래서 이 결과 파일을 저장소에 넣어 두고,
이음새(config.SEAM) 부터는 LLV 패널로 이어 붙인다 (regimehmm.collect.bucket_daily).

  python tools/build_history.py            # 동결 이력 저장
  python tools/build_history.py --full     # 대조용: 연구 세트 전 구간 집계를 output/research_bucket_daily.parquet 로
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from regimehmm import config as C
from regimehmm.collect import aggregate, size_bucket

RESEARCH = C.MF_ROOT / "korean_mkt_study" / "data_2015"


def _load():
    p = pd.read_parquet(RESEARCH / "prices.parquet").reset_index(); p["date"] = pd.to_datetime(p.date)
    m = pd.read_parquet(RESEARCH / "meta.parquet").reset_index(); m["date"] = pd.to_datetime(m.date)
    fl = pd.read_parquet(RESEARCH / "investor_flow.parquet").reset_index(); fl["date"] = pd.to_datetime(fl.date)
    return p.sort_values(["ticker", "date"]), m, fl


def membership(p: pd.DataFrame, m: pd.DataFrame) -> dict:
    """{적용월(Period): 와이드버스 명단 set}. 월말 거래대금 상위 300 편입, 3개월 연속 밖이면 편출."""
    p = p.copy(); p["tv"] = p.close * p.volume
    p["a20"] = p.groupby("ticker").tv.transform(lambda s: s.rolling(C.TOP_WIN, min_periods=C.TOP_MINP).mean())
    p["age"] = p.groupby("ticker").cumcount() + 1
    p["ym"] = p.date.dt.to_period("M")
    last_day = p.groupby("ym").date.transform("max")
    e = p[p.date == last_day]                                    # 그 달 마지막 거래일에 상장돼 있는 종목만
    bad = m[~m.market.isin(["KOSPI", "KOSDAQ"]) | m.is_pref.fillna(False) | m.is_spac.fillna(False) | m.is_managed.fillna(False)]
    bad = set(zip(bad.date.dt.to_period("M"), bad.ticker))
    e = e[(e.age >= C.TOP_MIN_AGE) & e.a20.notna() & pd.Series([(a, t) not in bad for a, t in zip(e.ym, e.ticker)], index=e.index)]
    top = {ym: set(g.nlargest(C.TOP_N, "a20").ticker) for ym, g in e.groupby("ym")}
    out, mem, miss = {}, set(), {}
    for ym in sorted(top):
        t = top[ym]
        for x in list(mem):
            miss[x] = 0 if x in t else miss.get(x, 0) + 1
            if miss[x] >= C.WIDEBUS_OUT_MONTHS:
                mem.discard(x)
        mem |= t
        for x in t:
            miss[x] = 0
        out[ym + 1] = set(mem)
    return out


def research_bucket_daily(mem: dict | None = None) -> pd.DataFrame:
    p, m, fl = _load()
    mem = membership(p, m) if mem is None else mem
    m = m[m.market.isin(["KOSPI", "KOSDAQ"]) & ~m.is_pref.fillna(False) & ~m.is_spac.fillna(False)].copy()
    m["ym"] = (m.date + pd.offsets.MonthBegin(1)).dt.to_period("M")
    m = m[[t in mem.get(ym, ()) for ym, t in zip(m.ym, m.ticker)]].copy()
    m["rank"] = m.groupby("date").mktcap.rank(ascending=False, method="first")
    m["bucket"] = size_bucket(m["rank"]); m["kosdaq"] = m.market == "KOSDAQ"
    p["ret"] = p.groupby("ticker").close.pct_change().clip(-C.RET_CLIP, C.RET_CLIP)
    p["tv"] = p.close * p.volume; p["ym"] = p.date.dt.to_period("M")
    x = p.merge(m[["ym", "ticker", "bucket", "kosdaq", "mktcap"]].rename(columns={"mktcap": "w"}), on=["ym", "ticker"])
    x = x.merge(fl[["date", "ticker", "외국인", "기관"]].rename(columns={"외국인": "fo", "기관": "inst"}), on=["date", "ticker"], how="left")
    A = aggregate(x)
    # 와이드버스 브레드스 — 그달 명단 안에서 전날 대비 오른·내린 종목 수
    p["chg"] = p.groupby("ticker").close.diff()
    y = p[[t in mem.get(ym, ()) for ym, t in zip(p.ym, p.ticker)]]
    A["br_up"] = (y.chg > 0).groupby(y.date).sum().reindex(A.index).astype("float64")
    A["br_dn"] = (y.chg < 0).groupby(y.date).sum().reindex(A.index).astype("float64")
    A["breadth_ratio"] = A.br_up / (A.br_up + A.br_dn)
    A.attrs["members"] = {str(k): len(v) for k, v in mem.items()}
    return A


if __name__ == "__main__":
    A = research_bucket_daily()
    if "--full" in sys.argv:
        C.OUT_DIR.mkdir(parents=True, exist_ok=True); A.to_parquet(C.OUT_DIR / "research_bucket_daily.parquet")
        print("대조용", A.index[[0, -1]], len(A))
    H = A[A.index < pd.Timestamp(C.SEAM)]
    C.DATA_DIR.mkdir(parents=True, exist_ok=True); H.to_parquet(C.HISTORY_FILE)
    n = pd.Series(A.attrs["members"]); print("와이드버스 종목 수 (적용월)", n.min(), "~", n.max(), "중앙", n.median())
    print("동결 이력", H.index[[0, -1]], len(H), "→", C.HISTORY_FILE)
