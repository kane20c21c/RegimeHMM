"""RegimeHMM 설정 — 경로, 재료, 상태 수, 상태 이름.

경로는 하드코딩하지 않는다 (StoLab 절대 규칙 1): 저장소 루트 기준 형제 폴더, 환경변수가 있으면 그것.
"""
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
STOLAB_ROOT = PROJECT_ROOT.parent
LLV_ROOT = Path(os.environ.get("LONGLIVEVAULT_PATH") or STOLAB_ROOT / "LongLiveVault")
MF_ROOT = Path(os.environ.get("MAGICFORMULA_PATH") or STOLAB_ROOT / "MagicFormula")

DATA_DIR = PROJECT_ROOT / "data"          # git 추적: 동결 이력 (2026-11 까지)
MODEL_DIR = PROJECT_ROOT / "models"       # git 추적: 기준 모델(이름표)
OUT_DIR = Path(os.environ.get("REGIMEHMM_OUT") or PROJECT_ROOT / "output")   # git 밖: 매월 재학습 모델, 일별 산출

HISTORY_FILE = DATA_DIR / "bucket_daily_history.parquet"
# 이음새 (케인 2026-12-10): 이 날부터 LLV 패널, 그 전은 동결 이력.
# LLV 와이드버스가 '거래대금 상위 300 편입 · 3개월 연속 밖이면 편출' 규칙으로 모이기 시작한 달(2026-12-06~)이다.
# 그 전 패널은 옛 방식(연 1회 규칙·수동 편입)으로 모여 이 규칙과 다르므로 쓰지 않고,
# 같은 규칙을 연구 세트(시장 전체 2015~)에 적용해 만든 이력으로 읽는다 (tools/build_history.py).
SEAM = "2026-12-01"

# 와이드버스 규칙 (동결 이력을 만들 때만 쓴다 — LLV ticker_groups.build_top300 · widebus_review 와 같게)
#   매월 마지막 거래일 20일 평균 거래대금(종가 × KRX 거래량, 15일 이상) 상위 300 → 다음 달부터 편입
#   (우선주·스팩·관리 제외, 상장 60거래일 이상). 상위 300 밖이 3개월 연속이면 편출.
#   LLV 의 연 1회 규칙 명단·수동 편입 종목은 재현하지 않는다 (2026-12 실제 명단과 약 10% 차이).
TOP_N, TOP_WIN, TOP_MINP, TOP_MIN_AGE, WIDEBUS_OUT_MONTHS = 300, 20, 15, 60, 3

# 규모 구간: 와이드버스 안의 전월말 시총 순위(코스피·코스닥, 우선주·스팩·ETF 제외) 대형 1~50 · 중형 51~300 · 300위 밖 제외.
# Q = 300위 안의 코스닥 종목 ('와이드버스 코스닥').
CUT_L, CUT_M = 50, 300
RET_CLIP = 0.35

# 재료 (연구: Claude outputs/regime_hmm_20261209 의 wvc6 · wvf6q)
SLOW = dict(key="slow", K=6, cols=["wgap_L", "wgap_M", "breadth", "og_vk", "wfor20_L", "wfor20_M"],
            names=["대형 과열 급등", "강한 상승", "외국인 매수 회복", "보합", "중소형 약세", "하락"], short="느")
FAST = dict(key="fast", K=4, cols=["wr5z_L", "wr5z_Q", "breadth", "og_vk", "wfor5_L", "wfor5_Q"],
            names=["고변동 급등", "외국인 매수 상승", "약세", "급락"], short="빠")
MODELS = (SLOW, FAST)

N_SEEDS = 40                 # 비교용 새 학습의 시작점 수
REFIT = "warm"               # 재학습 방식: warm = 직전 모델에서 이어 학습 (상태 뜻 유지), best = 매번 시작점 40개 중 우도 1등
DIAG = True                  # 대각 공분산
TRAIN_START = "2016-01-01"   # 재료가 다 갖춰지는 첫날 이후만 쓰인다 (dropna)
CHAIN_START = os.environ.get("REGIMEHMM_CHAIN_START", "2026-12-11")  # 운영 첫 점검일 — 이 날부터 매월 이어 학습. 그 전 날은 기준 모델로 읽는다
REVIEW_AGREE = 90.0          # 재학습 모델이 직전 모델과 이 % 미만으로 일치하면 재검토 표시
REVIEW_DIST = 1.0            # 기준 이름표와의 거리가 이보다 크면 재검토 표시
FWD = 20                     # 지표의 앞날 수익 기간 (거래일)
