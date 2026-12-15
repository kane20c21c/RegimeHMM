"""R&O 페이지 그래프용 시계열 — 유니버스 동일가중 지수 + Current · Tide · Helm (케인 2026-12-15).

    python3 -m regimehmm.reading series [--asof YYYY-MM-DD]   → output/reading/series.parquet

유니버스 동일가중 지수 ((나)안, 케인 2026-12-15):
  · 종목 = 지금 와이드버스 중 ETF·우선주를 뺀 개별 종목 (LLV ticker_groups.universe_eligible).
  · 명단 = 그 종목들에 유니버스 규칙(LLV ticker_groups — v1 거래대금, 2026-12-11 점검부터 v2 시총 조건)을
    점검일마다 다시 적용한 명단. 점검일 다음 거래일부터 바뀐다 (membership_mask — 운영 명단과 같은 함수).
  · 하루 수익 = 그날 명단 종목 중 전날·당일 종가가 다 있는 종목의 종가 수익률 단순 평균 (±35% 로 자름 — RegimeHMM RET_CLIP).
  · 지수 = 패널 첫날 100 에서 누적.
  ⚠ 와이드버스는 '지금' 명단이다 — 과거에 와이드버스 밖이던 종목도 패널에 백필돼 있으면 들어간다 (LLV 패널이 곧 와이드버스).
  ⚠ 첫 점검일 전(2023-01 초)은 와이드버스 개별 종목 전부.

Current · Tide = output/states_daily.parquet, Helm · 국면 = MagicFormula regime_history.parquet (운영판 v1.1, 2023-06~).
읽기 전용 재료만 쓰고, 이 파일 하나만 쓴다. 계산은 여기서 끝 — HomAlone 페이지는 읽어서 그리기만 한다.
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from .. import config as C

OUT_FILE = C.OUT_DIR / "reading" / "series.parquet"
P7_FILE = C.MF_ROOT / "output" / "market_layer" / "regime_history.parquet"
STATES_FILE = C.OUT_DIR / "states_daily.parquet"


def _tg():
    if str(C.LLV_ROOT) not in sys.path:
        sys.path.insert(0, str(C.LLV_ROOT))
    from stolab_data import ticker_groups as TG
    return TG


def universe_ew(upto=None) -> pd.DataFrame:
    """날짜 → ew_ret(%), ew_idx(첫날 100), ew_n(그날 수익을 센 종목 수), uni_n(그날 명단 수)."""
    TG = _tg()
    px = TG._panel(TG.UNIVERSE_COLS)
    px = px[px.Ticker.isin(TG.universe_eligible())]
    if upto is not None:
        px = px[px.Date <= pd.Timestamp(upto)]
    px = px.sort_values(["Ticker", "Date"]).reset_index(drop=True)
    px["member"] = TG.membership_mask(px).to_numpy()
    c = pd.to_numeric(px.Close, errors="coerce").where(lambda x: x > 0)
    prev = c.groupby(px.Ticker).shift(1)
    px["ret"] = (c / prev - 1).clip(-C.RET_CLIP, C.RET_CLIP)
    m = px[px.member]
    g = m.dropna(subset=["ret"]).groupby("Date").ret
    out = pd.DataFrame({"ew_ret": g.mean() * 100, "ew_n": g.size()})
    out["uni_n"] = m.groupby("Date").size()
    out = out.reindex(sorted(px.Date.unique())).astype({"ew_n": "Int64", "uni_n": "Int64"})
    out["ew_ret"] = out.ew_ret.fillna(0.0)
    out["ew_idx"] = 100 * (1 + out.ew_ret / 100).cumprod()
    out.index.name = "date"
    return out


def build(upto=None) -> pd.DataFrame:
    ew = universe_ew(upto)
    s = pd.read_parquet(STATES_FILE, columns=["slow", "slow_name", "fast", "fast_name"]); s.index = pd.to_datetime(s.index)
    h = pd.read_parquet(P7_FILE, columns=["p7", "regime"]); h.index = pd.to_datetime(h.index)
    t = ew.join(s, how="left").join(h, how="left")
    t["helm"] = t.p7.map({True: "상승", False: "하락"})
    t = t.drop(columns=["p7"])
    for col in ("slow", "fast"):
        t[col] = t[col].astype("Int64")
    return t


def write(upto=None):
    t = build(upto)
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT_FILE.with_suffix(".tmp")
    t.to_parquet(tmp); tmp.replace(OUT_FILE)
    return f"{OUT_FILE} ({t.index.min():%Y-%m-%d}~{t.index.max():%Y-%m-%d}, {len(t)}일, 지수 {t.ew_idx.iloc[-1]:.2f})"
