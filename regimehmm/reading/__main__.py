"""R&O(Review & Outlook, 옛 이름 시장 읽기) — python3 -m regimehmm.reading [show|mail|series] [--asof YYYY-MM-DD] [--dry-run] [--scheduled] [--force]

show        : 그날 읽기를 글로 출력 (파일·메일 없음)
mail        : 읽기를 계산해 output/reading/ 에 json·html·series.parquet 를 쓰고 메일을 보낸다
series      : 페이지 그래프용 시계열(output/reading/series.parquet)만 다시 만든다
  --dry-run   : 보내지 않고 파일만 쓴다
  --scheduled : launchd 용 (5분마다 깨움). 거래일 · settings.toml 의 send_at 이후 · 오늘 안 보냈을 때만,
                느빠(states_daily)가 기대일보다 늦거나 ⑦ 표가 더 새로우면 먼저 `regimehmm update` 를 돌리고,
                확정 재료(⑦·느빠·옵션)가 기대일까지 다 왔으면 바로, 아니면 deadline 에 보낸다. 아니면 조용히 끝낸다.
                → 재료가 다 모인 뒤 첫 5분 눈금에 나간다 (따로 update 배치를 두지 않는다).
  --force     : 조건 무시하고 보낸다 (같은 날 다시 보내기)
"""
from __future__ import annotations

import argparse
import json
import os
import smtplib
import subprocess
import sys
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from .. import config as C
from . import render, today as T

OUT = C.OUT_DIR / "reading"


def _hm(s: str) -> tuple[int, int]:
    h, m = s.split(":"); return int(h), int(m)


def should_send(now: datetime, r: dict | None, log) -> bool:
    cfg = T.SETTINGS["send"]; hm = (now.hour, now.minute)
    if now.weekday() >= 5 or T.is_trading_day(now.date()) is False:
        log("휴장일 — 보내지 않음"); return False
    if hm < _hm(cfg["send_at"]) or hm >= _hm(cfg["window_end"]):
        return False
    if (OUT / f"sent_{now:%Y-%m-%d}").exists():
        return False
    if r is None:
        return False
    if r["ready"]:
        return True
    if hm >= _hm(cfg["deadline"]):
        log(f"deadline {cfg['deadline']} 지남 — 늦은 재료 {r['stale']} 표시하고 보냄"); return True
    log(f"재료 기다리는 중: {r['stale']}"); return False


def refresh_states(log) -> None:
    """느빠가 기대일에 못 미치거나 ⑦ 표가 states_daily 보다 새로우면 regimehmm update 를 돌린다 (멱등, 평소 몇 초)."""
    T.load_env(); exp = T.expected_date()
    st, p7 = T.STATES_FILE, T.P7_FILE
    if exp is None or not st.exists():
        need = True
    else:
        import pandas as pd
        last = pd.read_parquet(st, columns=["slow"]).index.max()
        need = pd.Timestamp(last) < pd.Timestamp(exp) or (p7.exists() and p7.stat().st_mtime > st.stat().st_mtime)
    if not need:
        return
    r = subprocess.run([sys.executable, "-m", "regimehmm", "update"], cwd=C.PROJECT_ROOT,
                       capture_output=True, text=True, timeout=1800)
    tail = (r.stdout.strip().splitlines() or [""])[0]
    log(f"regimehmm update (exit {r.returncode}) {tail}" + (f" · {r.stderr.strip().splitlines()[-1]}" if r.returncode and r.stderr.strip() else ""))


def send(subject: str, body_html: str, body_text: str, log) -> bool:
    T.load_env()
    user, pw = os.getenv("GMAIL_USER", ""), os.getenv("GMAIL_APP_PW", "")
    to = [a.strip() for a in os.getenv("ALERT_EMAIL", "").split(",") if a.strip()]
    if not (user and pw and to):
        log("⚠ GMAIL_USER/GMAIL_APP_PW/ALERT_EMAIL 미설정 — 발송 생략"); return False
    msg = MIMEMultipart("alternative"); msg["Subject"] = subject; msg["From"] = user; msg["To"] = ", ".join(to)
    msg.attach(MIMEText(body_text, "plain", "utf-8")); msg.attach(MIMEText(body_html, "html", "utf-8"))
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(user, pw); s.sendmail(user, to, msg.as_string())
    log(f"메일 발송 완료 → {len(to)}명"); return True


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m regimehmm.reading")
    ap.add_argument("cmd", nargs="?", default="show", choices=["show", "mail", "series"])
    ap.add_argument("--asof"); ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--scheduled", action="store_true"); ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    log = lambda s: print(f"[{datetime.now():%H:%M:%S}] {s}", flush=True)  # noqa: E731
    if a.cmd == "series":
        from . import series
        log(f"시계열 → {series.write(a.asof)}"); return 0
    now = datetime.now()
    if a.cmd == "mail" and a.scheduled and not a.force:
        # 창 밖이면 재료를 읽기 전에 끝낸다 (5분마다 깨므로 가볍게)
        cfg = T.SETTINGS["send"]; hm = (now.hour, now.minute)
        if now.weekday() >= 5 or hm < _hm(cfg["send_at"]) or hm >= _hm(cfg["window_end"]) or (OUT / f"sent_{now:%Y-%m-%d}").exists():
            return 0
        refresh_states(log)
    r = T.build(asof=a.asof)
    if a.cmd == "show":
        print(render.text(r)); return 0
    if a.scheduled and not a.force and not should_send(now, r, log):
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    r["page_notes"] = render.page_notes(r)      # 메일에서 뺀 주석 → OutPerformer 페이지 하단 (2026-12-15)
    (OUT / f"{r['date']}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1, default=str))
    (OUT / f"{r['date']}.html").write_text(render.to_html(r))
    subj = render.subject(r, T.SETTINGS["send"]["subject_prefix"])
    log(f"{subj}  → {OUT / (r['date'] + '.html')}")
    try:   # 페이지 그래프용 시계열 (유니버스 동일가중 지수 + C·T·Helm) — 실패해도 메일은 보낸다
        from . import series
        log(f"시계열 → {series.write(r['date'])}")
    except Exception as e:  # noqa: BLE001
        log(f"⚠ 시계열 생성 실패: {e!r}")
    if a.dry_run:
        return 0
    ok = send(subj, render.to_html(r), render.text(r), log)
    if ok and not a.asof:
        (OUT / f"sent_{now:%Y-%m-%d}").write_text(r["date"])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
