"""④ 전달 — 소비자(통합 설계 쪽)가 읽는 파일을 쓴다. 형식은 SCHEMA.md 가 정본이고, 바꾸면 schema_version 을 올린다.

output/
  states_daily.parquet   날마다 한 줄: 느린·빠른 상태(시점 기록), 확률, 며칠째, 칸, 코스피 200·코스닥 150 종가, 통일장 ⑦
  cell_stats.csv         칸 24개 표 (asof 기준)
  slow_stats.csv         느린 상태 표 (+ ⑦ 신뢰)
  fast_stats.csv         빠른 상태 표
  model_log.csv          점검일마다 재학습 기록 (우도, 시작점, 이름 짝 거리, 직전 모델과 일치율)
  latest.json            마지막 날 읽기 (숫자 + 네 줄 문장) + 재료 날짜 + 다음 점검일
  models/{slow|fast}_{점검일}.json   재학습 모델 (states.py 가 쓴다)
"""
import json
import os
from datetime import datetime, timedelta, timezone

import pandas as pd

from . import config as C

SCHEMA_VERSION = 1
KST = timezone(timedelta(hours=9))


def _atomic(path, write):
    tmp = path.with_name(path.name + ".tmp")
    write(tmp); os.replace(tmp, path)


def write_all(D: pd.DataFrame, T: dict, R: dict, log: pd.DataFrame, meta: dict) -> dict:
    out = C.OUT_DIR; out.mkdir(parents=True, exist_ok=True)
    _atomic(out / "states_daily.parquet", lambda p: D.to_parquet(p))
    for k in ("cell", "slow", "fast"):
        _atomic(out / f"{k}_stats.csv", lambda p, k=k: T[k].to_csv(p, index=False, encoding="utf-8-sig"))
    _atomic(out / "model_log.csv", lambda p: log.to_csv(p, index=False, encoding="utf-8-sig"))
    latest = dict(schema_version=SCHEMA_VERSION, generated_at=datetime.now(KST).isoformat(timespec="seconds"),
                  stats_asof=T["asof"], stats_since=T["since"], **R, **meta)
    _atomic(out / "latest.json", lambda p: p.write_text(json.dumps(latest, ensure_ascii=False, indent=1, default=str)))
    return latest
