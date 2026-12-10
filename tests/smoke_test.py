"""스모크 테스트 — 운영 경로(LLV·MF 산출물만)로 끝까지 돌고, 시점 기록이 뒤에서 바뀌지 않는지 본다.

  python3 tests/smoke_test.py
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from regimehmm import __main__ as M, config as C, deliver  # noqa: E402

SCHEMA_COLS = ["slow", "slow_prob", *[f"p_slow_{k}" for k in range(1, 7)], "slow_model", "fast", "fast_prob",
               *[f"p_fast_{k}" for k in range(1, 5)], "fast_model", "slow_name", "slow_day", "slow_prev",
               "fast_name", "fast_day", "fast_prev", "cell", "k200", "kq150", "p7"]


def main():
    r = M.run(log=lambda *_: None)
    D, L = r["daily"], r["latest"]
    assert list(D.columns) == SCHEMA_COLS, D.columns.tolist()
    assert D.index.is_monotonic_increasing and not D.index.duplicated().any()
    assert D.slow.between(1, 6).all() and D.fast.between(1, 4).all()
    for tag, K in (("slow", 6), ("fast", 4)):
        s = D[[f"p_{tag}_{k}" for k in range(1, K + 1)]].sum(1)
        assert np.allclose(s, 1, atol=1e-3), f"{tag} 확률 합"
    out = C.OUT_DIR
    for f in ("states_daily.parquet", "cell_stats.csv", "slow_stats.csv", "fast_stats.csv", "model_log.csv", "latest.json"):
        assert (out / f).exists(), f
    j = json.loads((out / "latest.json").read_text())
    assert j["schema_version"] == deliver.SCHEMA_VERSION and len(j["lines"]) == 4 and j["date"] == str(D.index[-1].date())
    assert len(r["tables"]["cell"]) == 24
    # 시점 기록: 한 달 전까지로 계산한 상태가 지금 계산한 그 구간과 같아야 한다
    cut = D.index[-25]
    r2 = M.run(asof=cut, write=False, log=lambda *_: None)
    a, b = r2["daily"], D.loc[:cut]
    same = (a[["slow", "fast", "slow_model", "fast_model"]] == b[["slow", "fast", "slow_model", "fast_model"]]).all().all()
    assert same and np.allclose(a.p_slow_6, b.p_slow_6, atol=1e-6), "시점 기록이 뒤 재료로 바뀌었다"
    print(f"OK — {D.index[0].date()}~{D.index[-1].date()} {len(D)}일, 모델 {L['models']}, 다음 점검일 {L['next_check_date']}")
    print("\n".join(L["lines"]))


if __name__ == "__main__":
    main()
