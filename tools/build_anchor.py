"""기준 모델(이름표) 만들기 (에어에서 한 번) — 케인과 이름을 정한 연구 모델을 models/anchor.json 으로 옮긴다.

연구 모델: Claude outputs/regime_hmm_20261209/sweep_wvc6.pkl (느린 6개) · sweep_wvf6q.pkl (빠른 4개),
          2015~2026-12 전 기간 학습, 시작점 40개 중 1등, 대각 공분산.
상태 번호 = 그 상태인 날의 코스피 200 일평균 수익이 높은 순 (실시간 필터 경로, 2016-05-18~) — 대시보드·읽기 틀과 같은 번호.

재학습한 모델은 상태 평균(원래 단위)이 이 기준과 가장 가까운 것끼리 짝지어 같은 번호·이름을 받는다 (states.align).
"""
import json
import pickle
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from regimehmm import config as C
from regimehmm.collect import index_close

RESEARCH = C.STOLAB_ROOT / "Claude outputs" / "regime_hmm_20261209"
SRC = {"slow": ("sweep_wvc6.pkl", C.SLOW), "fast": ("sweep_wvf6q.pkl", C.FAST)}


def build() -> dict:
    lk = np.log(index_close("KOSPI200")).diff()
    out = {"note": "상태 이름표. 연구 전 기간 모델(2026-12-10 케인 확정: 느린 6개 와이드버스 대형 1~50/중형 51~300, 빠른 4개 와이드버스 코스닥)"}
    for key, (fn, spec) in SRC.items():
        S = pickle.load(open(RESEARCH / fn, "rb")); K = spec["K"]; R = S["res"][K]; m = R["model"]
        assert list(S["cols"]) == spec["cols"], (S["cols"], spec["cols"])
        f = np.asarray(R["filt"]).argmax(1); ix = S["index"]; keep = ix >= "2016-05-18"
        r = lk.reindex(ix).to_numpy()
        order = np.argsort([-np.nanmean(r[keep & (f == k)]) for k in range(K)])   # order[새 번호-1] = 연구 모델의 상태
        mean, sd = S["mu"].to_numpy(), S["sd"].to_numpy()
        mu = m["mu"][order]
        out[key] = dict(cols=spec["cols"], K=K, names=spec["names"], train=[str(ix[0].date()), str(ix[-1].date())],
                        mean=mean.tolist(), sd=sd.tolist(), mu_raw=(mu * sd + mean).tolist(),
                        model=dict(pi=m["pi"][order].tolist(), A=m["A"][np.ix_(order, order)].tolist(), mu=mu.tolist(),
                                   cov=m["cov"][order].tolist(), ll=float(m["ll"])),
                        source=str(RESEARCH.name + "/" + fn))
    return out


if __name__ == "__main__":
    a = build()
    C.MODEL_DIR.mkdir(parents=True, exist_ok=True)
    (C.MODEL_DIR / "anchor.json").write_text(json.dumps(a, ensure_ascii=False, indent=1))
    for key in ("slow", "fast"):
        print(key, a[key]["train"], np.round(np.array(a[key]["mu_raw"]), 3).tolist())
