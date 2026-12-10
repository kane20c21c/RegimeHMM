"""③ 지표 — 상태를 읽는 데 쓰는 값. 모두 시점 기록(그날 쓰던 모델의 상태)에서 계산하고,
기준일(asof)에 이미 결과가 난 것만 센다 (앞날 수익은 asof 까지 20일이 지난 날만, 남은 날은 끝난 구간만).

일별 열   : 상태 이름, 칸(느×빠), 지금 구간 며칠째, 직전 느린 상태
칸 표     : 느린 상태 × 빠른 상태 24칸 — 일수, 느린 상태가 5·20일 안에 바뀐 비율, 남은 날 중앙, 행선지, 코스피 200 20일 뒤 수익
느린 표   : 상태별 일수·구간·길이 중앙·행선지, 통일장 ⑦ 상승/아님에 따른 20일 뒤 수익 (⑦ 을 믿을 만한 구간인가)
빠른 표   : 상태별 일수·길이 중앙·5·20일 뒤 수익
"""
import numpy as np
import pandas as pd

from . import config as C

SN, FN = C.SLOW["names"], C.FAST["names"]


def label(s: int, spec=C.SLOW) -> str:
    return f"{spec['short']}{s} {spec['names'][s - 1]}"


def runs(x: pd.Series) -> pd.DataFrame:
    """같은 값이 이어지는 구간: start, end, value, len, i0, i1(위치), closed(뒤에 다른 값이 왔나)."""
    v = x.to_numpy(); n = len(v)
    cut = np.r_[0, np.flatnonzero(v[1:] != v[:-1]) + 1, n]
    R = pd.DataFrame({"i0": cut[:-1], "i1": cut[1:] - 1})
    R["value"] = v[R.i0]; R["len"] = R.i1 - R.i0 + 1; R["start"] = x.index[R.i0]; R["end"] = x.index[R.i1]
    R["closed"] = R.i1 < n - 1
    R["next"] = [v[i + 1] if i + 1 < n else np.nan for i in R.i1]
    return R


def daily(S: pd.DataFrame) -> pd.DataFrame:
    """일별 읽기 열을 더한다."""
    D = S.copy()
    for tag, spec in (("slow", C.SLOW), ("fast", C.FAST)):
        x = D[tag].astype(int); R = runs(x)
        day = np.empty(len(x), int); prev = np.full(len(x), np.nan)
        for j, r in R.iterrows():
            day[r.i0:r.i1 + 1] = np.arange(1, r.len + 1)
            if j > 0:
                prev[r.i0:r.i1 + 1] = R.value[j - 1]
        D[f"{tag}_name"] = x.map(lambda s: spec["names"][s - 1])
        D[f"{tag}_day"] = day; D[f"{tag}_prev"] = pd.Series(prev, index=D.index).astype("Int64")
    D["cell"] = "느" + D.slow.astype(str) + "×빠" + D.fast.astype(str)
    return D


def _exit_info(slow: pd.Series) -> pd.DataFrame:
    """날마다: 느린 상태가 바뀌기까지 남은 날(그 날 포함 안 함), 바뀐 뒤 상태. 끝나지 않은 구간은 NaN."""
    R = runs(slow); rem = np.full(len(slow), np.nan); nxt = np.full(len(slow), np.nan)
    for _, r in R[R.closed].iterrows():
        rem[r.i0:r.i1 + 1] = np.arange(r.len, 0, -1); nxt[r.i0:r.i1 + 1] = r.next
    # 열린(마지막) 구간: 바뀌지 않은 날 수의 하한만 안다
    lo = np.full(len(slow), np.nan); r = R.iloc[-1]
    if not r.closed:
        lo[r.i0:r.i1 + 1] = np.arange(r.len, 0, -1) - 1
    return pd.DataFrame({"rem": rem, "next": nxt, "rem_lo": lo}, index=slow.index)


def _fwd(px: pd.Series, h: int) -> pd.Series:
    return (px.shift(-h) / px - 1) * 100


def tables(D: pd.DataFrame, px: pd.DataFrame, p7: pd.Series | None, asof=None, fwd: int = C.FWD) -> dict:
    """asof 기준 표들. px = k200, kq150 종가 (D 날짜 이후 asof 까지 있어야 앞날 수익이 계산된다)."""
    asof = pd.Timestamp(asof) if asof is not None else D.index.max()
    D = D.loc[:asof]; px = px.loc[:asof]
    E = _exit_info(D.slow.astype(int))
    k = px.k200.reindex(px.index); q = px.kq150
    f20 = _fwd(k, fwd).reindex(D.index); q20 = _fwd(q, fwd).reindex(D.index); f5 = _fwd(k, 5).reindex(D.index)

    def hit(h):   # 느린 상태가 h 일 안에 바뀌었나 (모르는 날은 NaN)
        out = pd.Series(np.nan, index=D.index)
        out[E.rem.notna()] = (E.rem[E.rem.notna()] <= h).astype(float)
        known_stay = E.rem_lo.notna() & (E.rem_lo >= h)
        out[known_stay] = 0.0
        return out
    x5, x20 = hit(5), hit(20)

    # 칸 표
    rows = []
    cell_runs = runs(D.cell)
    for s in range(1, C.SLOW["K"] + 1):
        for f in range(1, C.FAST["K"] + 1):
            m = (D.slow == s) & (D.fast == f)
            ep = cell_runs[cell_runs.value == f"느{s}×빠{f}"]
            # 에피소드의 행선지 = 그 에피소드가 든 느린 구간이 끝난 뒤 상태
            dest = E.next.iloc[ep.i0.to_numpy()].dropna().astype(int).value_counts() if len(ep) else pd.Series(dtype=int)
            rows.append(dict(slow=s, fast=f, cell=f"느{s}×빠{f}", days=int(m.sum()), share=round(m.mean() * 100, 2), episodes=len(ep),
                             exit5=round(x5[m].mean() * 100, 1) if x5[m].notna().any() else np.nan, n_exit5=int(x5[m].notna().sum()),
                             exit20=round(x20[m].mean() * 100, 1) if x20[m].notna().any() else np.nan, n_exit20=int(x20[m].notna().sum()),
                             remain_med=float(E.rem[m].median()) if E.rem[m].notna().any() else np.nan,
                             dest=" ".join(f"느{int(a)}:{int(b)}" for a, b in dest.items()),
                             k200_f20_mean=round(f20[m].mean(), 2), k200_f20_med=round(f20[m].median(), 2),
                             k200_f20_up=round((f20[m] > 0).mean() * 100, 1) if f20[m].notna().any() else np.nan,
                             kq150_f20_mean=round(q20[m].mean(), 2), n_f20=int(f20[m].notna().sum())))
    cell = pd.DataFrame(rows)

    # 느린 표 (+ ⑦)
    Rs = runs(D.slow.astype(int))
    P7 = (p7.reindex(D.index) if p7 is not None else pd.Series(pd.NA, index=D.index)).astype("boolean")
    p7_up, p7_dn = P7.fillna(False).astype(bool), (~P7).fillna(False).astype(bool)   # 결측(유효 구간 밖)은 어느 쪽에도 안 넣는다
    rows = []
    for s in range(1, C.SLOW["K"] + 1):
        m = D.slow == s; rr = Rs[(Rs.value == s) & Rs.closed]
        dest = rr.next.astype(int).value_counts()
        up = m & p7_up; dn = m & p7_dn
        a, b = f20[up], f20[dn]
        gap = a.mean() - b.mean() if a.notna().sum() and b.notna().sum() else np.nan
        rows.append(dict(slow=s, name=SN[s - 1], days=int(m.sum()), share=round(m.mean() * 100, 1), spells=int((Rs.value == s).sum()),
                         len_med=float(rr.len.median()) if len(rr) else np.nan,
                         dest=" ".join(f"느{int(i)}:{int(c)}" for i, c in dest.items()),
                         k200_f20_mean=round(f20[m].mean(), 2), kq150_f20_mean=round(q20[m].mean(), 2),
                         p7_up_share=round(float(up.sum() / max(int((up | dn).sum()), 1) * 100), 1),
                         f20_p7_up=round(a.mean(), 2), n_p7_up=int(a.notna().sum()),
                         f20_p7_dn=round(b.mean(), 2), n_p7_dn=int(b.notna().sum()), p7_gap=round(gap, 2),
                         p7_trust=bool(gap >= 2.0 and min(a.notna().sum(), b.notna().sum()) >= 30) if gap == gap else False))
    slow = pd.DataFrame(rows)

    # 빠른 표
    Rf = runs(D.fast.astype(int)); rows = []
    for f in range(1, C.FAST["K"] + 1):
        m = D.fast == f; rr = Rf[(Rf.value == f) & Rf.closed]
        rows.append(dict(fast=f, name=FN[f - 1], days=int(m.sum()), share=round(m.mean() * 100, 1), runs=int((Rf.value == f).sum()),
                         len_med=float(rr.len.median()) if len(rr) else np.nan,
                         k200_f5_mean=round(f5[m].mean(), 2), k200_f20_mean=round(f20[m].mean(), 2)))
    fast = pd.DataFrame(rows)
    return dict(asof=str(asof.date()), cell=cell, slow=slow, fast=fast, since=str(D.index.min().date()))


def reading(D: pd.DataFrame, T: dict, p7: pd.Series | None) -> dict:
    """마지막 날 읽기 — 숫자와 네 줄 문장."""
    r = D.iloc[-1]; d = D.index[-1]; s, f = int(r.slow), int(r.fast)
    c = T["cell"].set_index("cell").loc[r.cell]; sl = T["slow"].set_index("slow").loc[s]
    p7v = None if p7 is None or d not in p7.index or pd.isna(p7.loc[d]) else bool(p7.loc[d])
    prev = "" if pd.isna(r.slow_prev) else f", 직전 {label(int(r.slow_prev))}"
    lines = [
        f"느린 {label(s)} {int(r.slow_day)}일째 (확률 {r.slow_prob:.2f}{prev})",
        f"빠른 {label(f, C.FAST)} {int(r.fast_day)}일째 (확률 {r.fast_prob:.2f})",
        (f"이 칸({r.cell})에서 느린 상태가 5일 안에 바뀐 비율 {c.exit5:.0f}% · 20일 안 {c.exit20:.0f}%, 남은 날 중앙 {c.remain_med:.0f}일"
         f"{', 행선지 ' + c.dest if c.dest else ''} (기록 {c.days}일, {T['since']}~)") if c.days else f"이 칸({r.cell})은 기록에 처음 나온다",
        (f"통일장 ⑦ {'상승' if p7v else '아님' if p7v is False else '없음'} — {label(s)}에서 ⑦ 상승일 때 20일 뒤 코스피 200 "
         f"{sl.f20_p7_up:+.1f}% ({sl.n_p7_up}일), 아닐 때 {sl.f20_p7_dn:+.1f}% ({sl.n_p7_dn}일): "
         f"{'⑦ 을 믿을 만한 구간' if sl.p7_trust else '⑦ 의 차이가 작은 구간'}"),
    ]
    return dict(date=str(d.date()), slow=dict(state=s, name=SN[s - 1], day=int(r.slow_day), prob=float(r.slow_prob),
                                              prev=None if pd.isna(r.slow_prev) else int(r.slow_prev), model=r.slow_model),
                fast=dict(state=f, name=FN[f - 1], day=int(r.fast_day), prob=float(r.fast_prob), model=r.fast_model),
                cell={k: (None if pd.isna(v) else (v.item() if hasattr(v, "item") else v)) for k, v in c.items()} | {"cell": r.cell},
                p7=p7v, p7_trust=bool(sl.p7_trust), lines=lines)
