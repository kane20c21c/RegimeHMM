"""기준 모델을 와이드버스 브레드스로 옮기기 (에어에서 한 번, 2026-12-11 케인 채택).

브레드스를 전 종목(KRX 등락 수)에서 와이드버스 개별 종목으로 바꾼 재료(collect.features)로,
지금 models/anchor.json 에서 **이어 학습**(states.fit_at mode='warm')해 같은 번호·이름을 유지한 새 기준 모델을 쓴다.
처음부터 학습(시작점 40개 1등)은 빠른 모델의 상태 뜻이 바뀌어(이어 학습과 51% 일치) 쓰지 않는다 — 비교값만 출력.

  python3 tools/build_history.py        # 먼저: 동결 이력에 와이드버스 breadth_ratio 넣기
  python3 tools/refit_anchor_wide.py     # 기준 모델 갱신 + 옛/새 상태 일치율 출력

결과 (2026-12-11, 재료 ~2026-12-09): 옛 기준(전 종목 브레드스) 대비 날마다 상태 일치 느 94.4% · 빠 90.2%,
이어 학습 vs 처음부터 학습 느 95.8% · 빠 51.0%.
"""
import json
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from regimehmm import collect as K, config as C, states as S  # noqa: E402


def old_features(F: pd.DataFrame) -> pd.DataFrame:
    """비교용: 같은 재료에 브레드스만 전 종목 KRX 확정치로."""
    if str(C.LLV_ROOT) not in sys.path:
        sys.path.insert(0, str(C.LLV_ROOT))
    from stolab_data import market_breadth as mb
    krx = mb.ratio_series(mb.load_breadth(K._llv_path("data", "market_breadth.parquet")), mb.SOURCE_KRX, mb.KRX_PHASE)
    Fo = F.copy(); Fo["breadth"] = K.breadth_value(krx).reindex(F.index)
    return Fo


def main():
    F = K.features(); Fo = old_features(F); end = F.index[-1]
    a = S.anchor(); new = json.loads(json.dumps(a))
    with Pool(8) as pool:
        for spec in C.MODELS:
            k = spec["key"]; am = S.anchor_model(spec)
            m = S.fit_at(F, spec, end, prev=am, pool=pool, mode="warm")
            po = S.probs(Fo, am, end).idxmax(axis=1); pw = S.probs(F, m, end).idxmax(axis=1)
            j = pd.concat([po, pw], axis=1).dropna().loc["2016-05-18":]
            print(f"{k}: 옛·새 일치 {(j.iloc[:, 0] == j.iloc[:, 1]).mean() * 100:.1f}% ({len(j)}일) · "
                  f"이어 학습 vs 처음부터 {m['agree_random']}% · 우도 {m['ll']:.1f} vs {m['ll_best_random']:.1f} · 짝 거리 {m['match_dist']}")
            mu, sd, mean = np.array(m["mu"]), np.array(m["sd"]), np.array(m["mean"])
            new[k].update(train=m["train"], mean=m["mean"], sd=m["sd"], mu_raw=(mu * sd + mean).tolist(),
                          model=dict(pi=m["pi"], A=m["A"], mu=m["mu"], cov=m["cov"], ll=float(m["ll"])),
                          source=f"tools/refit_anchor_wide.py (이어 학습, 직전 = {a[k]['source']})")
    new["note"] = a["note"] + " · 2026-12-11 케인: 브레드스를 와이드버스로 바꾸고 직전 기준 모델에서 이어 학습 (상태 뜻·이름 유지)"
    (C.MODEL_DIR / "anchor.json").write_text(json.dumps(new, ensure_ascii=False, indent=1))
    print("→", C.MODEL_DIR / "anchor.json")


if __name__ == "__main__":
    main()
