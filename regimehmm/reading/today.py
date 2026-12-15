"""그날의 시장 읽기를 계산한다 (판단은 여기서 끝, 문장은 render.py). 순서와 문구의 정본은 SKILL.md.

재료 (모두 읽기 전용):
  ⑦·국면 = MagicFormula output/market_layer/regime_history.parquet (운영판, 08:40 확정 판정이 다시 씀)
  느·빠   = RegimeHMM output/states_daily.parquet · latest.json
  VK·옵션 = LLV data/indicators/gauge_layer_b.parquet (08:01)
  체온    = SpotGauge output/나우캐스트_온도일지.csv (전날 20:30) — 환경변수 SPOTGAUGE_LOG 로 바꿀 수 있다
"""
from __future__ import annotations

import json
import os
import sys
import tomllib
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from .. import config as C

HERE = Path(__file__).resolve().parent
SETTINGS = tomllib.loads((HERE / "settings.toml").read_text())
REF = json.loads((HERE / "ref_stats.json").read_text())
Z = SETTINGS["zone"]

P7_FILE = C.MF_ROOT / "output" / "market_layer" / "regime_history.parquet"
GAUGE_FILE = C.LLV_ROOT / "data" / "indicators" / "gauge_layer_b.parquet"
SPOT_FILE = Path(os.environ.get("SPOTGAUGE_LOG") or C.STOLAB_ROOT / "SpotGauge" / "output" / "나우캐스트_온도일지.csv")
STATES_FILE = C.OUT_DIR / "states_daily.parquet"
LATEST_FILE = C.OUT_DIR / "latest.json"
UPDN = {True: "상승", False: "하락"}


def expected_date(today: date | None = None) -> date | None:
    """확정 재료가 있어야 할 날 = 오늘 직전 거래일 (LLV 거래일 달력). 달력을 못 읽으면 None."""
    today = today or date.today()
    try:
        if str(C.LLV_ROOT) not in sys.path:
            sys.path.insert(0, str(C.LLV_ROOT))
        from stolab_data.trading_calendar import get_recent_trading_days
        return get_recent_trading_days(today, 1)[0]
    except Exception:
        return None


def is_trading_day(d: date) -> bool | None:
    try:
        if str(C.LLV_ROOT) not in sys.path:
            sys.path.insert(0, str(C.LLV_ROOT))
        from stolab_data.trading_calendar import is_trading_day as f
        return bool(f(d))
    except Exception:
        return None


# ── 칸 판정 ──────────────────────────────────────────────────────────────
def truth_mix(frame: str, cat) -> dict:
    """그 칸에서 사후 정답이 가장 많았던 방향과 비율 — P(정답 방향 | 칸), Helm 판정과 무관 (케인 2026-12-15 ⓑ).
    기준 통계의 날 수 × Helm 일치율로 되살린다: 정답 상승 = Helm 상승·맞음 + Helm 하락·틀림."""
    u = REF["agree"]["상승"].get(frame, {}).get(str(cat)); d = REF["agree"]["하락"].get(frame, {}).get(str(cat))
    du, dd = (u or {}).get("days", 0), (d or {}).get("days", 0)
    if du + dd == 0:
        return {}
    up = (du * u["agree"] if u else 0) + (dd * (100 - d["agree"]) if d else 0)
    p_up = up / (du + dd)
    return dict(truth_dir="상승" if p_up >= 50 else "하락", truth_pct=round(max(p_up, 100 - p_up), 1), truth_days=int(du + dd))


def agree_zone(p7: str, frame: str, cat) -> dict:
    """⑦ 이 p7 일 때 그 칸에서 과거 ⑦ 이 맞은 비율 → 받쳐 줌 / 보통 / 의심 (+ 사례 적음).
    truth_* = 그 칸의 실제(사후 정답) 방향 — 배지 옆에 같이 적는다."""
    t = truth_mix(frame, cat)
    s = REF["agree"].get(p7, {}).get(frame, {}).get(str(cat))
    if not s:
        return dict(frame=frame, cat=str(cat), zone="기록 없음", few=True, **t)
    z = "받쳐 줌" if s["agree"] >= Z["agree_strong"] else "의심" if s["agree"] < Z["agree_weak"] else "보통"
    few = s["days"] < Z["min_days"] or s["years"] < Z["min_years"]
    return dict(frame=frame, cat=str(cat), zone=z, few=few, base=REF["base"][p7], **s, **t)


def flip_zone(to: str, frame: str, cat) -> dict:
    s = REF["flips"].get(to, {}).get(frame, {}).get(str(cat))
    if not s:
        return dict(frame=frame, cat=str(cat), zone="기록 없음", few=True, n=0)
    z = "전환 단단함" if s["whip"] <= Z["whip_low"] else "헛전환 잦음" if s["whip"] >= Z["whip_high"] else "보통"
    return dict(frame=frame, cat=str(cat), zone=z, few=s["n"] < Z["min_flips"], base=REF["flips"]["_all"][to]["whip"],
                n=s["n"], whip=s["whip"], dates=s["dates"][-3:])


def headline(zones: list[dict]) -> str:
    """사례가 충분한 칸만 센다. 예측이 아니라 '⑦ 판정이 선 자리' 의 묘사."""
    z = [x["zone"] for x in zones if not x.get("few")]
    sup, sus = z.count("받쳐 줌"), z.count("의심")
    if sus and not sup:
        return "Helm 판정이 약한 자리"
    if sup >= 2 and not sus:
        return "Helm 판정을 받쳐 주는 자리"
    if sup and sus:
        return "틀끼리 엇갈리는 자리"
    if sup == 1:
        return "Helm 판정을 조금 받쳐 주는 자리"
    return "Helm 판정에 더할 말이 적은 자리"


# ── 재료 ─────────────────────────────────────────────────────────────────
def _mtime(p: Path) -> str | None:
    return datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M") if p.exists() else None


def read_p7(asof=None) -> dict:
    h = pd.read_parquet(P7_FILE); h.index = pd.to_datetime(h.index)
    if asof is not None:
        h = h.loc[:pd.Timestamp(asof)]
    h = h[h.p7.notna()]
    p = h.p7.astype(bool); last = p.index[-1]
    sid = (p != p.shift()).cumsum(); run = p[sid == sid.iloc[-1]]
    flip_date = run.index[0] if sid.iloc[-1] > 1 else None
    return dict(date=last, p7=UPDN[bool(p.iloc[-1])], regime=str(h.regime.iloc[-1]), regime_day=int(h.regime_day.iloc[-1]),
                p7_day=int(len(run)), flip_date=flip_date, prev=UPDN[not bool(p.iloc[-1])] if flip_date is not None else None,
                k200=float(h.k200_close.iloc[-1]), k200_ret=float(h.k200_ret.iloc[-1]) * 100, mtime=_mtime(P7_FILE))


def read_hmm(asof=None) -> pd.DataFrame:
    s = pd.read_parquet(STATES_FILE); s.index = pd.to_datetime(s.index)
    return s.loc[:pd.Timestamp(asof)] if asof is not None else s


# Barometer 에서 묘사하는 OptGauge 지표 (판정은 VK 추세 하나 — SKILL.md §3). 백분위는 롤250 만 (OptGauge 규칙: P_full 표시 안 함)
BARO = [("TS_diff", "기간구조(TS)"), ("Skew", "스큐(±0.5σ)"), ("PCR_OI_all", "PCR"), ("VRP", "VRP"), ("ATM_IV", "ATM IV")]
FLAG_NAMES = {"VK": "VK", "ATM_IV": "ATM IV", "Skew": "스큐", "TS_diff": "기간구조", "PCR_OI_all": "PCR", "VRP": "VRP",
              "VRP_fast": "VRP(빠른)", "VK_basis_adj": "VK 베이시스", "BF_05s": "날개", "BF_blend30": "날개(30일)",
              "CPgap_front": "근월 콜풋 괴리", "YZ20": "YZ 실현변동성", "on_share": "밤 몫"}


def read_gauge(asof=None) -> pd.DataFrame:
    cols = ["Date", "VK", "dVK", "VK_trend", "VK_trend_days", "Struct_state", "VK__P_roll250"]
    cols += [c for m, _ in BARO for c in (m, f"{m}__P_roll250")] + [f"{m}__flag" for m in FLAG_NAMES] + ["Skew_9505"]
    g = pd.read_parquet(GAUGE_FILE, columns=list(dict.fromkeys(cols)))
    g.index = pd.to_datetime(g.pop("Date"))
    g = g.loc[:pd.Timestamp(asof)] if asof is not None else g
    # 판정용 3구간 — 기준 통계(tools/build_reading_ref.py)와 같은 정의
    from .tools_ref import tercile, trailing_pct
    g["스큐_p"] = trailing_pct(g["Skew_9505"]); g["스큐_3"] = tercile(g["스큐_p"])
    g["PCR_p"] = g["PCR_OI_all__P_roll250"]; g["PCR_3"] = tercile(g["PCR_p"])
    g["VRP_p"] = g["VRP__P_roll250"]; g["VRP_3"] = tercile(g["VRP_p"])
    return g


def read_spot(asof=None) -> dict | None:
    if not SPOT_FILE.exists():
        return None
    s = pd.read_csv(SPOT_FILE, parse_dates=["date"], encoding="utf-8-sig").set_index("date").sort_index()
    if asof is not None:
        s = s.loc[:pd.Timestamp(asof)]
    s = s.dropna(subset=["hot60"])
    if s.empty:
        return None
    sp = SETTINGS["spot"]; w = s.hot60.iloc[-sp["pct_window"] - 1:-1]
    pct = float((w < s.hot60.iloc[-1]).mean() * 100) if len(w) >= sp["pct_min"] else None
    heat = float(s.heat_pct.iloc[-1]) if "heat_pct" in s and pd.notna(s.heat_pct.iloc[-1]) else None
    hz = None if heat is None else "달아오름" if heat >= sp["heat_hot"] else "식음" if heat <= sp["heat_cold"] else "보통"
    ch20 = float(s.hot60.iloc[-1] - s.hot60.iloc[-21]) if len(s) > 20 else None
    return dict(date=s.index[-1], temp=float(s.hot60.iloc[-1]), temp_pct=pct, temp_n=len(w), temp_ch20=ch20,
                heat=heat, heat_zone=hz, mtime=_mtime(SPOT_FILE))


def _row_at(df: pd.DataFrame, d: pd.Timestamp):
    """d 의 줄, 없으면 d 이전 마지막 줄 (name = 실제 날짜 → 렌더에서 'MM-DD 기준' 으로 밝힌다)."""
    x = df.loc[:d]
    return x.iloc[-1] if len(x) else None


def load_env() -> None:
    """LLV 거래일 달력이 KIS 키를 쓴다 — 운영 .env 를 읽는다 (SpotGauge 메일과 같은 곳)."""
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    for p in (C.STOLAB_ROOT / "StockPortfolio" / ".env", C.STOLAB_ROOT / "MorningBrief" / ".env", C.LLV_ROOT / ".env"):
        if p.exists():
            load_dotenv(p, override=False)


# ── 하루 읽기 ────────────────────────────────────────────────────────────
def build(asof=None, today: date | None = None) -> dict:
    today = today or date.today()
    load_env()
    P = read_p7(asof)
    S = read_hmm(asof); G = read_gauge(asof); SP = read_spot(asof)
    hmm_last, g_last = S.index[-1], G.index[-1]
    exp = expected_date(today) if asof is None else None
    # 읽는 날 = 직전 거래일(기대일). 층마다 그날 이전 마지막 값을 쓰고, 날짜가 다르면 렌더가 '(MM/DD 기준)' 을 붙인다.
    # (⑦ 이 늦어도 Current·Tide·Barometer 는 그날 값으로 읽는다 — 2026-12-11 미니 첫 실행에서 ⑦ 만 12-09 에 멈춘 사례)
    d = pd.Timestamp(exp) if exp is not None else max(P["date"], hmm_last, g_last)
    if asof is not None:
        d = min(d, pd.Timestamp(asof))
    s_row = _row_at(S, d); g_row = _row_at(G, d)

    out = dict(date=d.strftime("%Y-%m-%d"), generated=datetime.now().strftime("%Y-%m-%d %H:%M"),
               action=P, ref=dict(period=REF["period"], built=REF["built"], base=REF["base"]))
    zones = []
    # 2. 장 (느)
    if s_row is not None and pd.notna(s_row.slow):
        z = agree_zone(P["p7"], "느", f"느{int(s_row.slow)}"); zones.append(z)
        out["slow"] = dict(asof=s_row.name.strftime("%Y-%m-%d"), state=int(s_row.slow), name=s_row.slow_name, day=int(s_row.slow_day), prob=float(s_row.slow_prob),
                           prev=None if pd.isna(s_row.slow_prev) else int(s_row.slow_prev), zone=z)
        try:
            lj = json.loads(LATEST_FILE.read_text())
            if lj.get("date") == out["slow"]["asof"]:
                c = lj.get("cell", {})
                out["slow"]["clock"] = dict(exit5=c.get("exit5"), exit20=c.get("exit20"), remain_med=c.get("remain_med"),
                                            dest=c.get("dest"), cell=c.get("cell"), days=c.get("days"))
        except Exception:
            pass
    # 3. 흐름 (빠)
    if s_row is not None and pd.notna(s_row.fast):
        z = agree_zone(P["p7"], "빠", f"빠{int(s_row.fast)}"); zones.append(z)
        out["fast"] = dict(asof=s_row.name.strftime("%Y-%m-%d"), state=int(s_row.fast), name=s_row.fast_name, day=int(s_row.fast_day), prob=float(s_row.fast_prob), zone=z)
    # 4. 공포 (VK 추세 + 옵션구조 보조)
    if g_row is not None:
        z = agree_zone(P["p7"], "VK추세", g_row.VK_trend)
        B = SETTINGS["baro"]
        opt = [dict(agree_zone(P["p7"], k, g_row[f"{k}_3"]) if isinstance(g_row[f"{k}_3"], str) else dict(frame=k, cat=None, zone="값 없음", few=True),
                    pct=None if pd.isna(g_row[f"{k}_p"]) else float(g_row[f"{k}_p"]), judged=k in B["judged"]) for k in ("스큐", "PCR", "VRP")]
        zones += [z] * ("VK추세" in B["judged"]) + [o for o in opt if o["judged"]]
        zo = agree_zone(P["p7"], "옵션구조", g_row.Struct_state)
        out["fear"] = dict(asof=g_row.name.strftime("%Y-%m-%d"), vk=float(g_row.VK), dvk=None if pd.isna(g_row.dVK) else float(g_row.dVK), trend=g_row.VK_trend,
                           trend_days=None if pd.isna(g_row.VK_trend_days) else int(g_row.VK_trend_days),
                           struct=g_row.Struct_state, zone=z, struct_zone=zo, opt=opt,
                           vk_p250=None if pd.isna(g_row["VK__P_roll250"]) else float(g_row["VK__P_roll250"]),
                           extra=[dict(key=m, name=nm, value=None if pd.isna(g_row[m]) else float(g_row[m]),
                                       p250=None if pd.isna(g_row[f"{m}__P_roll250"]) else float(g_row[f"{m}__P_roll250"])) for m, nm in BARO],
                           flags=[f"{FLAG_NAMES[m]} {g_row[f'{m}__flag']}" for m in FLAG_NAMES if isinstance(g_row[f"{m}__flag"], str) and g_row[f"{m}__flag"]])
    # 5. 체온 (발열계) — ⑦ 판정에는 쓰지 않는다
    out["spot"] = SP
    # 6. 전환 점검
    if P["flip_date"] is not None and P["p7_day"] <= Z["flip_recent"]:
        f = P["flip_date"]
        fs = S.loc[f] if f in S.index else None; fg = G.loc[f] if f in G.index else None
        fz = []
        if fs is not None and pd.notna(fs.slow):
            fz.append(flip_zone(P["p7"], "느", f"느{int(fs.slow)}"))
        if fs is not None and pd.notna(fs.fast):
            fz.append(flip_zone(P["p7"], "빠", f"빠{int(fs.fast)}"))
        if fg is not None:
            fz.append(flip_zone(P["p7"], "VK추세", fg.VK_trend))
        out["flip"] = dict(date=f.strftime("%Y-%m-%d"), to=P["p7"], day=P["p7_day"], base=REF["flips"]["_all"][P["p7"]], zones=fz)
    out["headline"] = headline(zones)
    # 재료 신선도
    src = dict(p7=dict(last=P["date"].strftime("%Y-%m-%d"), mtime=P["mtime"]),
               hmm=dict(last=hmm_last.strftime("%Y-%m-%d"), mtime=_mtime(STATES_FILE)),
               gauge=dict(last=g_last.strftime("%Y-%m-%d"), mtime=_mtime(GAUGE_FILE)),
               spot=None if SP is None else dict(last=SP["date"].strftime("%Y-%m-%d"), mtime=SP["mtime"]))
    stale = []
    if exp is not None:
        e = pd.Timestamp(exp)
        for k in ("p7", "hmm", "gauge"):
            if pd.Timestamp(src[k]["last"]) < e:
                stale.append(k)
        if SP is None or SP["date"] < e:
            stale.append("spot")
    out["sources"] = src; out["expected"] = None if exp is None else exp.strftime("%Y-%m-%d"); out["stale"] = stale
    # 확정 재료 세 가지(⑦·느빠·VK)가 기대일까지 다 왔나 — 체온은 전날 저녁 값이라 기다리지 않는다
    out["ready"] = exp is not None and not [k for k in stale if k != "spot"]
    return out
