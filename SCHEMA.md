# RegimeHMM 전달 형식 (schema_version 1)

쓰는 쪽은 이 문서만 보고 읽는다. 열을 바꾸거나 뜻을 바꾸면 `deliver.SCHEMA_VERSION` 을 올리고 여기에 적는다.
파일은 모두 `output/` (환경변수 `REGIMEHMM_OUT` 로 바꿀 수 있다). 날짜는 거래일, 값은 그날 종가·확정치까지의 정보만 쓴 것이다.

## states_daily.parquet — 날마다 한 줄 (2015-11-20~)

인덱스 `date`. 운영 첫 점검일(2026-12-11) 전의 날은 **고른 모델(기준 모델)** 로 읽은 것이다 (`*_model` = `anchor`, 학습 구간 안).
그 뒤는 **시점 기록**: 그날 쓰던 모델(직전 점검일 모델)의 실시간 필터 결과이고, 새 모델이 나와도 지난 줄은 바뀌지 않는다.

| 열 | 형 | 뜻 |
|---|---|---|
| `slow` | Int64 | 느린 상태 1~6 (1 대형 과열 급등 · 2 강한 상승 · 3 외국인 매수 회복 · 4 보합 · 5 중소형 약세 · 6 하락) |
| `slow_name` | str | 느린 상태 이름 |
| `slow_prob` | float | 그 상태의 필터 확률 (0~1) |
| `p_slow_1` … `p_slow_6` | float | 상태별 필터 확률 (합 1) |
| `slow_model` | str | 쓴 모델: `anchor`(고른 모델) 또는 점검일 (YYYY-MM-DD) |
| `slow_day` | int | 지금 느린 구간 며칠째 (1부터, 시점 기록 경로 기준) |
| `slow_prev` | Int64 | 직전 느린 구간의 상태 (첫 구간은 결측) |
| `fast`, `fast_name`, `fast_prob`, `p_fast_1` … `p_fast_4`, `fast_model`, `fast_day`, `fast_prev` | | 빠른 상태 1~4 (1 고변동 급등 · 2 외국인 매수 상승 · 3 약세 · 4 급락), 뜻은 느린 쪽과 같다 |
| `cell` | str | `느{slow}×빠{fast}` |
| `k200`, `kq150` | float | 코스피 200 · 코스닥 150 종가 (LLV) |
| `p7` | boolean | 통일장 ⑦ (MagicFormula regime_history, 유효 구간 밖은 결측) — 참고용으로 붙인 것이고 상태 계산에는 쓰지 않는다 |

## cell_stats.csv — 칸 24개 (stats_asof 기준, states_daily 전 구간)

| 열 | 뜻 |
|---|---|
| `slow`, `fast`, `cell` | 칸 |
| `days`, `share` | 그 칸이었던 날 수, 비율 % |
| `episodes` | 그 칸이 이어진 덩어리 수 |
| `exit5`, `exit20` | 그 칸인 날 중 느린 상태가 5일·20일 안에 바뀐 비율 % (`n_exit5`, `n_exit20` = 결과를 아는 날 수) |
| `remain_med` | 느린 상태가 바뀌기까지 남은 날 중앙 (끝난 구간만) |
| `dest` | 그 칸 덩어리가 든 느린 구간이 끝난 뒤 간 곳 (`느5:5` = 느5로 5번) |
| `k200_f20_mean`, `k200_f20_med`, `k200_f20_up` | 20거래일 뒤 코스피 200 수익 평균·중앙 %, 오른 비율 % |
| `kq150_f20_mean`, `n_f20` | 코스닥 150 20일 뒤 수익 평균 %, 결과를 아는 날 수 |

## slow_stats.csv — 느린 상태 6개

`days`, `share`, `spells`(구간 수), `len_med`(끝난 구간 길이 중앙), `dest`(끝난 뒤 간 곳), `k200_f20_mean`, `kq150_f20_mean`,
`p7_up_share`(⑦ 이 있는 날 중 상승 비율 %), `f20_p7_up` / `n_p7_up`(⑦ 상승인 날의 20일 뒤 코스피 200 평균 %, 날 수), `f20_p7_dn` / `n_p7_dn`(⑦ 아닌 날),
`p7_gap` = 두 평균의 차, `p7_trust` = 차이 2%p 이상이고 양쪽 다 30일 이상 (그 느린 상태에서 ⑦ 이 갈라 주는 힘이 있다).

## fast_stats.csv — 빠른 상태 4개

`days`, `share`, `runs`, `len_med`, `k200_f5_mean`, `k200_f20_mean`.

## model_log.csv — 재학습 기록

운영 점검일마다 한 줄 (첫 줄은 2026-12-11 뒤에 생긴다).
`key`(slow/fast), `check_date`, `train_from`, `n`(학습 일수), `mode`(`warm` = 직전 모델에서 이어 학습), `ll`(로그우도),
`ll_best_random` · `agree_random`(같은 날 시작점 40개로 새로 학습한 1등의 우도, 그것과의 상태 일치율 % — 이어 학습이 다른 해답에 머물고 있는지 보는 값),
`match_dist_max`(기준 이름표와의 거리 최대), `agree_prev`(직전 모델과 상태 일치율 %), `review`(직전 모델과 90% 미만 일치 또는 거리 1 초과 → 사람이 볼 것).

## latest.json — 마지막 날 읽기

```text
schema_version, generated_at(KST), stats_asof, stats_since, date,
slow {state, name, day, prob, prev, model}, fast {state, name, day, prob, model},
cell {cell_stats 의 그 칸 한 줄}, p7 (true/false/null), p7_trust,
lines [네 줄 문장], sources {재료별 마지막 날}, models {slow, fast: 쓰는 모델}, next_check_date,
review [최근 재검토 표시된 재학습, 없으면 빈 목록], history_note, runtime_sec
```

## models/{slow|fast}_{점검일}.json — 재학습 모델

`cols`, `mean`, `sd`(표준화), `pi`, `A`, `mu`, `cov`(표준화 눈금, 상태 순서 = 기준 번호), `train`, `n`, `ll`, `start`, `match_dist`.
