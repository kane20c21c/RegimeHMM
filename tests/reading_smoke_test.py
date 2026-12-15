"""R&O(시장 읽기) 스모크 — 지금 재료로 여섯 줄이 나오고, 발송 조건이 시각·재료에 맞게 움직이는지 본다 (메일은 보내지 않는다).

  python3 tests/reading_smoke_test.py
"""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from regimehmm.reading import __main__ as M, render, today as T  # noqa: E402


def main():
    r = T.build()
    L = render.lines(r)
    heads = [h for _, h, _ in L]
    assert [h for lv, h, _ in L if lv == 0] == ["Current", "Tide", "Barometer", "Helm"], heads
    assert ("flip" in r) == ("전환 점검" in heads)
    assert r["headline"] in {"Helm 판정을 받쳐 주는 자리", "Helm 판정을 조금 받쳐 주는 자리", "틀끼리 엇갈리는 자리",
                             "Helm 판정이 약한 자리", "Helm 판정에 더할 말이 적은 자리"}
    html = render.to_html(r); assert "Review&amp;Outlook" in html and "종가 기준" in html and ("#ef5350" in html or "#1976D2" in html)
    # 2026-12-15 케인: 배지 옆 그 칸의 실제 방향, 배지 설명·주석은 메일에서 빼 페이지로
    assert "실제 상승" in html or "실제 하락" in html
    assert "배지 = " not in html and "기준 통계 = " not in html
    pn = render.page_notes(r); assert pn[0].startswith("배지 = ") and any(x.startswith("기준 통계 = ") for x in pn)
    for z in (r["slow"]["zone"], r["fast"]["zone"]):
        assert z["truth_dir"] in ("상승", "하락") and 50 <= z["truth_pct"] <= 100
    assert render.subject(r, T.SETTINGS["send"]["subject_prefix"]).startswith("[R&O] ")
    # 케인 2026-12-11: ⑦ 은 이름으로 쓰지 않는다 — Helm
    assert "⑦" not in html and "⑦" not in render.text(r) and "⑦" not in render.subject(r, "[R&O]")
    for bad in ("오를 것", "내릴 것", "매수 기회", "반등 신호"):
        assert bad not in render.text(r), bad
    # ⑦ 이 읽는 날보다 늦으면 늦은 재료로 잡고 Helm 줄에 기준일을 밝힌다 (2026-12-11 미니 첫 실행 사례)
    if r["action"]["date"].strftime("%Y-%m-%d") < r["date"]:
        assert "p7" in r["stale"] and "기준 — 그 뒤 확정 판정 없음" in render.text(r)
    # 지난날 재현: --asof 는 그날까지만 읽는다
    r2 = T.build(asof="2026-11-28")
    assert r2["date"] <= "2026-11-28" and r2["action"]["p7"] in ("상승", "하락")
    # 발송 조건 (2026-12-11 금, 거래일)
    log = lambda *_: None  # noqa: E731
    ready = dict(r, ready=True, stale=[]); late = dict(r, ready=False, stale=["hmm"])
    D = lambda hm: datetime(2026, 12, 11, *map(int, hm.split(":")))  # noqa: E731
    sa, dl = T.SETTINGS["send"]["send_at"], T.SETTINGS["send"]["deadline"]
    sent_marker = M.OUT / "sent_2026-12-11"
    if not sent_marker.exists():
        assert not M.should_send(D("07:00"), ready, log)          # send_at 전
        assert M.should_send(D(sa), ready, log)                   # send_at, 재료 다 옴
        assert not M.should_send(D(sa), late, log)                # send_at, 재료 늦음 → 기다림
        assert M.should_send(D(dl), late, log)                    # deadline → 늦은 채로 보냄
        assert not M.should_send(D("12:30"), ready, log)          # window_end 뒤
    assert not M.should_send(datetime(2026, 12, 12, 9, 0), ready, log)   # 토요일
    # 페이지 그래프 시계열 (2026-12-15): 유니버스 동일가중 지수 + C·T·Helm — 쓰지 않고 만들기만
    from regimehmm.reading import series as SR
    t = SR.build()
    assert {"ew_idx", "ew_ret", "uni_n", "slow", "fast", "helm"} <= set(t.columns) and abs(t.ew_idx.iloc[0] - 100) < 1e-9
    assert t.uni_n.dropna().between(150, 450).all() and t.ew_ret.abs().max() < 35
    print("reading smoke OK —", render.subject(r, "[R&O]"))


if __name__ == "__main__":
    main()
