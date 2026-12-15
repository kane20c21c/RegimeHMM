# RegimeHMM — 느린 6개 · 빠른 4개 시장 상태

와이드버스 재료로 시장 상태를 두 속도로 나누고, 상태를 읽는 지표를 날마다 만든다.
쓰는 쪽(통일장과 묶는 설계)은 따로 정한다. 여기서는 **계산과 전달까지만** 한다.

| | 느린 6개 | 빠른 4개 |
|---|---|---|
| 재료 | 대형·중형 200일선 괴리, 와이드버스 브레드스, VK, 대형·중형 외국인 20일 순매수 | 대형·와이드버스 코스닥 5일 수익(변동성 단위), 와이드버스 브레드스, VK, 대형·코스닥 외국인 5일 순매수 |
| 상태 | 1 대형 과열 급등 · 2 강한 상승 · 3 외국인 매수 회복 · 4 보합 · 5 중소형 약세 · 6 하락 | 1 고변동 급등 · 2 외국인 매수 상승 · 3 약세 · 4 급락 |

- 대형 = **와이드버스 안의** 전월말 시총 1~50위, 중형 = 51~300위, 와이드버스 코스닥 = 300위 안의 코스닥 (우선주·스팩·ETF 제외)
- 와이드버스 = 매월 거래대금 상위 300 편입, 3개월 연속 밖이면 편출 (LLV 규칙, 2026-12-06~).
  2026-11 까지는 같은 규칙을 연구 세트에 적용해 만든 동결 이력, 2026-12 부터는 LLV 패널 (이음새 = `config.SEAM`).
  고른 모델은 시장 전체 시총 순위 재료로 학습했지만, 이 재료에 그대로 적용해도 상태가 느린 93.3% · 빠른 97.1% 같다 (2026-12-10 대조).
  LLV 패널을 2023 부터 쓰지 않는 이유: 그 전 패널은 옛 방식(연 1회 규칙·수동 편입)으로 모여 규칙 명단의 37~72% 만 담고 있다.
- 결정 경위: 2026-12-10 케인 (느린 4개는 특징을 뭉갠다 → 6개, 빠른 쪽은 와이드버스 코스닥, 월 1회 재학습 · 유니버스 조정과 같은 날)
- 연구 기록: `Claude outputs/regime_hmm_20261209/` (운영 코드는 이 폴더를 읽지 않는다)

## 모듈

| | 파일 | 하는 일 |
|---|---|---|
| ① 수집 | `regimehmm/collect.py` | LLV 패널(2026-12~) + 동결 이력(`data/`, ~2026-11)으로 규모 집계·와이드버스 브레드스, LLV VK·지수 → 재료 표 |
| ② 상태 | `regimehmm/states.py`, `hmm.py` | 고른 모델(`models/anchor.json`)에서 출발해 점검일마다 이어 학습, 이름 짝짓기, 실시간 필터, 시점 기록 |
| ③ 지표 | `regimehmm/indicators.py` | 며칠째, 칸(느×빠) 시계·행선지, ⑦ 신뢰, 네 줄 읽기 |
| ④ 전달 | `regimehmm/deliver.py` | `output/` 에 파일 쓰기 — 형식은 [SCHEMA.md](SCHEMA.md) |

## 실행

```bash
python3 -m regimehmm update
```

- 재료가 모두 확정된 마지막 날까지 계산한다. 와이드버스 브레드스·VK 는 LLV 08:01 아침 단계에서 들어오고, ⑦ 신뢰 줄은 통일장 08:08 확정 판정(재료 대기, 마감 08:55)을 쓴다.
  운영에서는 시장 읽기 메일 잡(`python3 -m regimehmm.reading mail --scheduled`)이 필요할 때 update 를 직접 돌린다.
- **브레드스는 와이드버스 개별 종목** (2026-12-11 케인: 예측 대상은 전 시장이 아니라 유니버스의 변화 — 통일장 v1.1 과 같은 이유).
  ~2026-11 = 동결 이력의 `breadth_ratio` (규모 집계와 같은 명단, `tools/build_history.py`), 2026-12~ = LLV market_breadth `Source=WIDE`.
  기준 모델은 옛(전 종목) 기준에서 이어 학습해 옮겼다 (`tools/refit_anchor_wide.py` — 날마다 상태 일치 느 94.4% · 빠 90.2%).
- 멱등: 이미 학습한 점검일 모델은 다시 만들지 않는다.
- 재학습: 매월 옵션 만기가 든 주의 금요일(LLV `ticker_groups` 점검일) 종가까지로, **직전 모델에서 이어 학습** → 다음 거래일부터 사용.
  첫 점검일은 2026-12-11 (그 전 날은 고른 모델로 읽는다). 같은 날 시작점 40개로 새로 학습한 것과 비교해 `model_log.csv` 에 남기고,
  직전 모델과 90% 미만으로 일치하면 `review` 로 표시한다 (자동으로 갈아타지 않는다).
  이유: 매번 새로 학습하면 빠른 모델의 상태 뜻이 2026-05·11 에 바뀌었고(직전과 54% 일치), 이어 학습은 매달 90~99% 일치했다 (2026-12-10 시험).
- `--asof YYYY-MM-DD` : 그날까지의 재료로만 계산 (재현·검사, 파일은 쓰지 않는다).

## 한 번만 하는 일 (에어)

```bash
python3 tools/build_history.py     # 연구 세트 + 와이드버스 규칙 → data/bucket_daily_history.parquet (동결 이력)
python3 tools/build_anchor.py      # 연구 모델 → models/anchor.json (상태 이름표)
```

## R&O 메일 (옛 시장 읽기, `regimehmm/reading/`)

- `python3 -m regimehmm.reading mail --scheduled` — 매일 아침 `[R&O]` 메일 (Review & Outlook, 2026-12-15 개명). 문구 정본 = `regimehmm/reading/SKILL.md`.
- 같은 잡이 `output/reading/<날짜>.html`·`.json`(page_notes 포함)·`series.parquet`(유니버스 동일가중 지수 + C·T·Helm)를 남기고,
  OutPerformer(8501) 시장 읽기 페이지가 읽는다. 시계열만 다시: `python3 -m regimehmm.reading series`.
- 상태 설명(페이지용) = `regimehmm/reading/states_guide.toml` — 기준 모델 재료 평균. 재학습으로 상태 뜻이 바뀌면 같이 고친다.

## 경로

형제 폴더 자동 탐색 (`LongLiveVault`, `MagicFormula`). 바꾸려면 `LONGLIVEVAULT_PATH`, `MAGICFORMULA_PATH`, `REGIMEHMM_OUT`.

## 검사

```bash
python3 tests/smoke_test.py
```
