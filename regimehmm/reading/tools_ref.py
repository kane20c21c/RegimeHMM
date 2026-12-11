"""기준 통계와 매일 읽기가 같은 정의를 쓰도록 둔 공용 함수 (tools/build_reading_ref.py 도 이것을 쓴다)."""
import numpy as np
import pandas as pd


def trailing_pct(s: pd.Series, w=250, mp=120) -> pd.Series:
    """그날 값이 직전 w 거래일(그날 제외) 중 몇 % 보다 큰가 — 인과적."""
    return s.rolling(w + 1, min_periods=mp + 1).apply(lambda x: (x[:-1] < x[-1]).mean() * 100 if np.isfinite(x[-1]) else np.nan, raw=True)


def tercile(p: pd.Series) -> pd.Series:
    """롤250 백분위 → 저 (≤33.3) · 중 · 고 (≥66.7)."""
    return pd.cut(p, [-1, 33.3, 66.7, 101], labels=["저", "중", "고"]).astype(object).where(p.notna())
