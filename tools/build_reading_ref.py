"""시장 읽기 기준 통계표 → regimehmm/reading/ref_stats.json (한 번 만들고 커밋, 재료 정의가 바뀔 때만 다시).

⑦ 판정이 과거에 얼마나 맞았는지를 느·빠·VK 추세·옵션구조 칸마다, ⑦ 전환이 10거래일 안에 되돌아간 비율을 전환 방향 × 칸마다 센다.
- ⑦ = 통일장 v1.0 동결본 (전 종목 브레드스, 2016-04-22~) — v1.1 이력은 2023-06 부터라 긴 통계를 못 낸다. 매일 읽는 ⑦ 은 운영판(v1.1).
- 느·빠 = output/states_daily.parquet (2026-12-11 전은 기준 모델이 학습 구간 안에서 읽은 값 — 표본 밖이 아니다).
- VK 추세·옵션구조 = LLV indicators/gauge_layer_b.parquet (OptGauge composite, 인과적 히스테리시스).
- 정답 = 사후 2상태: 앞뒤 10거래일 로그수익 / (250일 변동성·√20) > ±0.35 → 상승/하락, 사이는 보합, 10일 미만 구간은 이웃에 붙이고
  보합은 직전 상태로 이어 붙인다 (연구 regime_truth_20261209 truth_S(10, 0.35, 10) 와 같은 정의). 구간 2016-04-22~2026-05-29.
연구 원본: Claude outputs/market_frame_20261210/step2_complement.py (2026-12-11).
"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from regimehmm import config as C  # noqa: E402
from regimehmm.reading.tools_ref import tercile, trailing_pct  # noqa: E402

A, B = pd.Timestamp("2016-04-22"), pd.Timestamp("2026-05-29")
WHIP_DAYS, MIN_YEAR_DAYS = 10, 20
OUT = ROOT / "regimehmm" / "reading" / "ref_stats.json"


def merge_short(lab: pd.Series, L: int) -> pd.Series:
    lab = lab.copy()
    while True:
        v = lab.to_numpy(); sid = np.r_[0, np.cumsum(v[1:] != v[:-1])]
        seg = pd.DataFrame({"sid": sid, "v": v}).groupby("sid").agg(v=("v", "first"), n=("v", "size"))
        seg["s"] = pd.Series(np.arange(len(v))).groupby(sid).first()
        short = seg[seg.n < L]
        if short.empty:
            return lab
        j = short.n.idxmin(); i0, n = seg.loc[j, "s"], seg.loc[j, "n"]
        cand = [seg.loc[x] for x in (j - 1, j + 1) if x in seg.index]
        lab.iloc[i0:i0 + n] = max(cand, key=lambda x: x.n).v


def truth(k: pd.Series, w=10, th=0.35, L=10) -> pd.Series:
    lk = np.log(k); r = lk.diff(); vol = r.rolling(250, min_periods=120).std().bfill()
    z = (lk.shift(-w) - lk.shift(w)) / (vol * np.sqrt(2 * w))
    lab = pd.Series(np.where(z > th, 1, np.where(z < -th, -1, 0)), index=k.index).where(z.notna())
    lab = lab.loc[A - pd.Timedelta(days=200):B].dropna().astype(int)
    idx = lab.index; lab = merge_short(lab.reset_index(drop=True), L); lab.index = idx
    return lab.loc[A:B].replace(0, np.nan).ffill().bfill().astype(int).map({1: "상승", -1: "하락"})


def load() -> pd.DataFrame:
    rh = pd.read_parquet(C.MF_ROOT / "output/market_layer/archive/regime_history_v1.0_all.parquet")
    rh.index = pd.to_datetime(rh.index)
    t = pd.DataFrame({"p7": rh.p7.map({True: "상승", False: "하락"}), "k200": rh.k200_close.astype(float)})
    t["truth"] = truth(t.k200)
    s = pd.read_parquet(C.OUT_DIR / "states_daily.parquet"); s.index = pd.to_datetime(s.index)
    t["느"] = s.slow.map(lambda v: f"느{int(v)}" if pd.notna(v) else None)
    t["빠"] = s.fast.map(lambda v: f"빠{int(v)}" if pd.notna(v) else None)
    g = pd.read_parquet(C.LLV_ROOT / "data/indicators/gauge_layer_b.parquet"); g.index = pd.to_datetime(g["Date"])
    t["VK추세"] = g.VK_trend; t["옵션구조"] = g.Struct_state
    # 옵션 백분위 3구간 (롤250: 저 ≤33.3 · 중 · 고 ≥66.7). 스큐는 결측 없는 고정형 95/105 (정본 ±0.5σ 는 2016~19 결측 804일)
    for name, col in OPT_TERCILE.items():
        p = g[f"{col}__P_roll250"] if f"{col}__P_roll250" in g else trailing_pct(g[col])
        t[name] = tercile(p)
    return t


OPT_TERCILE = {"스큐": "Skew_9505", "PCR": "PCR_OI_all", "VRP": "VRP"}


FRAMES = ["느", "빠", "VK추세", "옵션구조", "스큐", "PCR", "VRP"]


def build() -> dict:
    full = load()
    t = full.loc[A:B].dropna(subset=["p7", "truth"]).copy()
    t["ok"] = t.p7 == t.truth; t["year"] = t.index.year
    base = {p: round(float(t[t.p7 == p].ok.mean() * 100), 1) for p in ("상승", "하락")}
    yb = t.groupby(["p7", "year"]).ok.mean() * 100
    agree = {}
    for p in ("상승", "하락"):
        agree[p] = {}
        for f in FRAMES:
            agree[p][f] = {}
            for c, g in t[(t.p7 == p) & t[f].notna()].groupby(f):
                yy = g.groupby("year").ok.agg(["mean", "size"]); yy = yy[yy["size"] >= MIN_YEAR_DAYS]
                d = g.ok.mean() * 100 - base[p]
                same = int((np.sign(yy["mean"] * 100 - yb.loc[p].reindex(yy.index)) == np.sign(d)).sum())
                agree[p][f][str(c)] = dict(days=int(len(g)), agree=round(float(g.ok.mean() * 100), 1),
                                           years=int(len(yy)), years_same=same)
    # ⑦ 전환 → 10거래일 안에 되돌아감 = 헛전환
    p = full.p7.loc[A:B].dropna(); ch = p[p != p.shift()].index[1:]
    rows = []
    for d in ch:
        i = p.index.get_loc(d); seg = p.iloc[i:i + WHIP_DAYS]
        rows.append(dict(date=d, to=p.loc[d], whip=bool((seg != p.loc[d]).any()), **{f: full.loc[d, f] for f in FRAMES}))
    fl = pd.DataFrame(rows)
    flips = {"_all": {to: dict(n=int((fl.to == to).sum()), whip=round(float(fl[fl.to == to].whip.mean() * 100), 1)) for to in ("상승", "하락")}}
    for to in ("상승", "하락"):
        z = fl[fl.to == to]; flips[to] = {}
        for f in FRAMES:
            flips[to][f] = {str(c): dict(n=int(len(g)), whip=round(float(g.whip.mean() * 100), 1),
                                         dates=[x.strftime("%Y-%m-%d") for x in g.date])
                            for c, g in z.groupby(f)}
    return dict(built=pd.Timestamp.now(tz="Asia/Seoul").strftime("%Y-%m-%d %H:%M"), period=[A.strftime("%Y-%m-%d"), B.strftime("%Y-%m-%d")],
                p7_source="MagicFormula archive/regime_history_v1.0_all.parquet", hmm_source="RegimeHMM output/states_daily.parquet (anchor)",
                truth="사후 2상태 0.35× (앞뒤 10일, 10일 미만 병합, 보합 이월)", whip_days=WHIP_DAYS, min_year_days=MIN_YEAR_DAYS,
                n_days=int(len(t)), base=base, agree=agree, flips=flips)


if __name__ == "__main__":
    ref = build()
    OUT.write_text(json.dumps(ref, ensure_ascii=False, indent=1))
    print(OUT, ref["n_days"], ref["base"], ref["flips"]["_all"])
