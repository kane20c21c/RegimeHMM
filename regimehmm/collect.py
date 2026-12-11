"""① 수집 — 상태 계산에 쓰는 재료를 LLV 에서 읽어 하루 한 줄로 만든다.

재료 (모두 그날 종가·확정치까지만 쓴다)
  규모 집계  : 대형(L) · 중형(M) · 와이드버스 코스닥(Q) 의 시총가중 수익, 외국인·기관 순매수, KRX 거래대금
               구간은 와이드버스 안의 전월말 시총 순위로 나눈다.
               2026-11 까지 = data/bucket_daily_history.parquet (연구 세트에 와이드버스 규칙을 적용해 한 번 만든 동결 이력,
                              tools/build_history.py)
               2026-12 부터 = LLV ohlcv/panel.parquet (와이드버스 — 거래대금 상위 300 규칙으로 모이기 시작한 달)
  브레드스  : **와이드버스** 개별 종목의 (상승 ÷ 상승+하락) → 20일 지수평균 − 직전 250일 중앙값 (통일장 v1.1 과 같은 정의·같은 종목군)
               2026-11 까지 = 동결 이력의 breadth_ratio (규모 집계와 같은 명단), 2026-12 부터 = LLV market_breadth Source=WIDE 확정치
               (LLV 08:01 아침 단계가 확정 패널로 센다 — 통일장 ⑦ 08:40 과 같은 재료). 2026-12-11 케인: 예측 대상은 유니버스의 변화라 전 종목에서 바꿈.
  VK        : LLV indicators/gauge_daily.parquet 의 VK, 250일 표준점수
  지수      : LLV KOSPI200 · KOSDAQ150 종가 (지표용, 상태 재료는 아님)

수급 분모는 KRX 거래대금(종가 × KRX 거래량 Volume_J) 이다. LLV 의 Volume·Amount 는 NXT 를 합친 통합값이라
그대로 쓰면 2025-03 이후 수급 비율이 작아진다 (연구 세트와 대조: 대형 20일 −1.06 vs −0.68 → 분모를 맞추면 −1.06 vs −1.07).
"""
import sys
import numpy as np
import pandas as pd

from . import config as C

BUCKETS = ("L", "M", "Q")
AGG_COLS = [f"{v}_{b}" for b in BUCKETS for v in ("ret", "fo", "inst", "tv", "n")]


# ── 규모 집계 (연구 세트·LLV 공용) ─────────────────────────────────────────
def size_bucket(rank: pd.Series) -> np.ndarray:
    return np.select([rank <= C.CUT_L, rank <= C.CUT_M], ["L", "M"], "X")


def aggregate(x: pd.DataFrame) -> pd.DataFrame:
    """x: date, ticker, ret, tv, fo, inst, w(전월말 시총), bucket(L/M/X), kosdaq(bool) → 날짜별 구간 집계."""
    x = x[x.bucket != "X"].copy()
    x["Q"] = np.where(x.kosdaq, "Q", "-")
    out = {}
    for b, sel in (("L", x.bucket == "L"), ("M", x.bucket == "M"), ("Q", x.Q == "Q")):
        g = x[sel]; r = g.dropna(subset=["ret"]); gr = r.assign(wr=r.ret * r.w).groupby("date")
        gd = g.groupby("date")
        out[f"ret_{b}"] = gr.wr.sum() / gr.w.sum()
        out[f"fo_{b}"] = gd.fo.sum(); out[f"inst_{b}"] = gd.inst.sum(); out[f"tv_{b}"] = gd.tv.sum()
        out[f"n_{b}"] = gd.ticker.nunique()
    return pd.DataFrame(out).sort_index()[AGG_COLS]


def _llv_path(*p):
    return C.LLV_ROOT.joinpath(*p)


def _is_pref(ticker: pd.Series, name: pd.Series) -> pd.Series:
    return (ticker.str[-1] != "0") | name.fillna("").str.contains(r"\d?우[A-C]?$|\(전환\)$", regex=True)


def llv_bucket_daily(start: str = C.SEAM) -> pd.DataFrame:
    """LLV 와이드버스 패널 → 규모 집계. 순위는 패널 안에서 전월말 시총으로 매긴다."""
    q = pd.read_parquet(_llv_path("data", "ohlcv", "panel.parquet"),
                        columns=["Date", "Ticker", "Name", "Close", "Volume_J", "MarketCap", "Foreign_Net", "Inst_Net"])
    q = q.rename(columns={"Date": "date", "Ticker": "ticker", "Foreign_Net": "fo", "Inst_Net": "inst"})
    q["date"] = pd.to_datetime(q.date).astype("datetime64[ns]")
    # 시장 구분: LLV month_end (전 종목, 월말) — 그 달 말 기준, 없으면 가장 가까운 것. ETF 는 여기 없어 빠진다.
    me = pd.read_parquet(_llv_path("data", "month_end.parquet"), columns=["Date", "Ticker", "Market"])
    me = me.rename(columns={"Date": "date", "Ticker": "ticker"}); me["date"] = pd.to_datetime(me.date).astype("datetime64[ns]")
    mk = me.sort_values("date").drop_duplicates("ticker", keep="last").set_index("ticker").Market
    q = q.sort_values(["ticker", "date"])
    q["ret"] = q.groupby("ticker").Close.pct_change().clip(-C.RET_CLIP, C.RET_CLIP)
    q["tv"] = q.Close * q.Volume_J
    q["ym"] = q.date.dt.to_period("M")
    q = q[~_is_pref(q.ticker, q.Name) & ~q.Name.fillna("").str.contains("스팩")]
    # 전월말 순위
    e = q[q.MarketCap > 0].groupby(["ym", "ticker"]).last().reset_index()[["ym", "ticker", "date", "MarketCap"]]
    e = pd.merge_asof(e.sort_values("date"), me.sort_values("date")[["date", "ticker", "Market"]], on="date", by="ticker",
                      direction="backward")
    e["Market"] = e.Market.fillna(e.ticker.map(mk))
    e = e[e.Market.isin(["KOSPI", "KOSDAQ"])]
    e["rank"] = e.groupby("ym").MarketCap.rank(ascending=False, method="first")
    e["bucket"] = size_bucket(e["rank"]); e["kosdaq"] = e.Market == "KOSDAQ"; e["ym"] = e.ym + 1
    x = q.merge(e[["ym", "ticker", "bucket", "kosdaq", "MarketCap"]].rename(columns={"MarketCap": "w"}), on=["ym", "ticker"])
    x = x[x.date >= pd.Timestamp(start)]
    return aggregate(x)


def bucket_daily() -> pd.DataFrame:
    """동결 이력 + LLV 를 이음새에서 붙인 규모 집계."""
    h = pd.read_parquet(C.HISTORY_FILE)
    h = h[h.index < pd.Timestamp(C.SEAM)]
    return pd.concat([h[AGG_COLS], llv_bucket_daily(C.SEAM)]).sort_index()


# ── 시장 재료 ─────────────────────────────────────────────────────────────
def index_close(name: str) -> pd.Series:
    d = pd.read_parquet(_llv_path("data", "ohlcv", "tickers", f"{name}.parquet"))
    d["Date"] = pd.to_datetime(d["Date"])
    return d.drop_duplicates("Date", keep="last").set_index("Date").sort_index().Close.astype(float).rename(name)


def breadth_ratio() -> pd.Series:
    """와이드버스 브레드스 비율 — 이음새 전은 동결 이력, 이음새부터 LLV WIDE 확정치."""
    if str(C.LLV_ROOT) not in sys.path:
        sys.path.insert(0, str(C.LLV_ROOT))
    from stolab_data import market_breadth as mb
    h = pd.read_parquet(C.HISTORY_FILE, columns=["breadth_ratio"]).breadth_ratio
    h = h[h.index < pd.Timestamp(C.SEAM)]
    w = mb.ratio_series(mb.load_breadth(_llv_path("data", "market_breadth.parquet")), mb.SOURCE_WIDE, "close")
    w = w[w.index >= pd.Timestamp(C.SEAM)]
    return pd.concat([h, w]).dropna().sort_index().rename("breadth_ratio")


def breadth_value(ratio: pd.Series) -> pd.Series:
    """통일장(MagicFormula market_layer judge.breadth_value)과 같은 정의 — 비율 자체의 날짜축에서 계산."""
    r = ratio.dropna().sort_index()
    return r.ewm(span=20, adjust=False).mean() - r.rolling(250, min_periods=120).median()


def vk() -> pd.Series:
    g = pd.read_parquet(_llv_path("data", "indicators", "gauge_daily.parquet"))
    g["Date"] = pd.to_datetime(g["Date"])
    return g.drop_duplicates("Date", keep="last").set_index("Date").sort_index().VK.astype(float)


def z250(s: pd.Series) -> pd.Series:
    return ((s - s.rolling(250, min_periods=120).mean()) / s.rolling(250, min_periods=120).std()).clip(-5, 5)


# ── 재료 표 ───────────────────────────────────────────────────────────────
def features(agg: pd.DataFrame | None = None) -> pd.DataFrame:
    """하루 한 줄: 상태 재료 10개 + 지수 종가. 날짜축 = KOSPI200 거래일, 마지막 날 = 재료가 모두 확정된 날."""
    k200, kq150 = index_close("KOSPI200"), index_close("KOSDAQ150")
    br = breadth_ratio(); v = vk()
    agg = bucket_daily() if agg is None else agg
    last = min(k200.index.max(), br.index.max(), v.index.max(), agg.index.max())
    idx = k200.loc[:last].index
    F = pd.DataFrame(index=idx); F.index.name = "date"
    s = agg.reindex(idx).ffill(limit=3)
    for b in BUCKETS:
        lvl = (1 + agg[f"ret_{b}"].fillna(0)).cumprod().reindex(idx).ffill(limit=3)
        li = np.log(lvl); vol = li.diff().rolling(250, min_periods=120).std().shift(1)
        F[f"wgap_{b}"] = li - np.log(lvl.rolling(200).mean())
        F[f"wr5z_{b}"] = (li.diff(5) / (vol * np.sqrt(5))).clip(-6, 6)
        for n in (5, 20):
            F[f"wfor{n}_{b}"] = (agg[f"fo_{b}"].rolling(n).sum() / agg[f"tv_{b}"].rolling(n).sum() * 100).reindex(idx).ffill(limit=3)
            F[f"winst{n}_{b}"] = (agg[f"inst_{b}"].rolling(n).sum() / agg[f"tv_{b}"].rolling(n).sum() * 100).reindex(idx).ffill(limit=3)
        F[f"n_{b}"] = s[f"n_{b}"]
    F["breadth"] = breadth_value(br).reindex(idx)
    F["og_vk"] = z250(v.reindex(idx).ffill(limit=3))
    F["k200"] = k200.reindex(idx); F["kq150"] = kq150.reindex(idx).ffill(limit=3)
    F = F.astype("float64")
    F.attrs["sources"] = {"bucket_last": str(agg.index.max().date()), "k200_last": str(k200.index.max().date()),
                          "breadth_last": str(br.index.max().date()), "vk_last": str(v.index.max().date())}
    return F
