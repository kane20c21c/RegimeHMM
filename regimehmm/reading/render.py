"""읽기 → 문장 (text) · 메일 (html). 문구·이름·순서의 정본은 SKILL.md — 여기를 고치면 SKILL.md 도 같이 고친다.
층 (케인 2026-12-11): Current(해류=느) + 수온 → Tide(조류=빠) + 표층 열기 → Barometer(기압계=옵션) → Helm(키=통일장의 방향 판정) + 전환 점검. 메일·문장에 ⑦ 을 쓰지 않는다 — Helm 이 그 이름이다 (케인 2026-12-11).
숫자 표기: 상승 #ef5350 · 하락 #1976D2 · 지수 소수점 둘째 · 변화율 첫째."""
from __future__ import annotations

import html
import re

UP, DN, GRAY = "#ef5350", "#1976D2", "#757575"
FRAME_TXT = {"상승": "롱+현금", "하락": "롱+숏"}
# 읽기 층 이름 (RegimeHMM 상태 번호 → 이름). RegimeHMM 의 한국어 상태 이름은 괄호로 같이 적는다.
CURRENT = {1: "Fast Rise", 2: "Strong Rise", 3: "Recovery", 4: "Slack", 5: "Ebb", 6: "Fast Fall"}
TIDE = {1: "Swell", 2: "Inflow", 3: "Outflow", 4: "Rip"}


def _md(d: str) -> str:
    return f"{int(d[5:7])}/{int(d[8:10])}"


def _few(z: dict) -> str:
    return " · 사례 적음" if z.get("few") else ""


def _pct(v) -> str:
    return "—" if v is None else f"{v:.0f}%"


def _agree_txt(z: dict) -> str:
    if z.get("zone") == "기록 없음":
        return "과거 기록 없음"
    return (f"과거 일치 {z['agree']:.1f}% ({z['days']}일, 20일 이상 든 해 {z['years']}개 중 {z['years_same']}개가 같은 쪽; "
            f"Helm 평균 {z['base']:.1f}%) → {z['zone']}{_few(z)}{_truth_txt(z)}")


def _truth_txt(z: dict) -> str:
    """그 칸의 실제(사후 정답) 방향 — Helm 판정과 무관한 조건부 비율 (케인 2026-12-15)."""
    return f" · 이 칸 실제 {z['truth_dir']} {z['truth_pct']:.0f}%" if z.get("truth_dir") else ""


def _flip_txt(z: dict) -> str:
    cat = {"느": lambda c: f"C{c[1:]}", "빠": lambda c: f"T{c[1:]}", "VK추세": lambda c: f"VK {c}"}.get(z["frame"], str)(z["cat"])
    if z.get("zone") == "기록 없음":
        return f"{cat}: 기록 없음"
    return f"{cat}에서 {z['n']}회 중 {z['whip']:.1f}% 되돌림 → {z['zone']}{_few(z)}"


def lines(r: dict) -> list[tuple[int, str, str]]:
    """(들여쓰기 0/1, 머리말, 본문). 순서 = SKILL.md §3."""
    A = r["action"]; H = A["p7"]; out = []
    # 1. Current (+ 수온)
    if "slow" in r:
        s = r["slow"]; asof = "" if s["asof"] == r["date"] else f" ({_md(s['asof'])} 기준)"
        txt = f"C{s['state']} {CURRENT[s['state']]}({s['name']}) {s['day']}일째{asof}. 이 해류에서 Helm {H}: {_agree_txt(s['zone'])}"
        c = s.get("clock")
        if c and c.get("exit5") is not None:
            txt += (f". 시계: 이 칸에서 해류가 5일 안에 바뀐 비율 {c['exit5']:.0f}%, 20일 안 {c['exit20']:.0f}%, "
                    f"남은 날 중앙 {c['remain_med']:.0f}일, 행선지 {re.sub(r'느(\d)', r'C\1', c['dest'] or '')}")
        out.append((0, "Current", txt))
    else:
        out.append((0, "Current", "해류 상태 없음 (RegimeHMM 재료 확인)"))
    sp = r.get("spot")
    sp_asof = "" if not sp or sp["date"].strftime("%Y-%m-%d") == r["date"] else f" ({_md(sp['date'].strftime('%Y-%m-%d'))} 기준)"
    if sp:
        q = sp["temp_pct"]
        pct = "" if q is None else f", 직전 {sp['temp_n']}일 중 " + ("최저" if q <= 0 else "최고" if q >= 100 else
                                                                    f"하위 {q:.0f}%" if q <= 50 else f"상위 {100 - q:.0f}%")
        ch = "" if sp["temp_ch20"] is None else f", 20일 {sp['temp_ch20']:+.1f}"
        out.append((1, "수온", f"발열계 온도 {sp['temp']:.1f}{pct}{ch}{sp_asof} — 요동하는 종목이 얼마나 많은가 (묘사, 판정 없음)"))
    else:
        out.append((1, "수온", "발열계 온도일지 없음"))
    # 2. Tide (+ 표층 열기)
    if "fast" in r:
        f = r["fast"]; asof = "" if f["asof"] == r["date"] else f" ({_md(f['asof'])} 기준)"
        out.append((0, "Tide", f"T{f['state']} {TIDE[f['state']]}({f['name']}) {f['day']}일째{asof}. 이 조류에서 Helm {H}: {_agree_txt(f['zone'])}"))
    if sp and sp["heat"] is not None:
        out.append((1, "표층 열기", f"발열계 열량 {sp['heat']:.1f} {sp['heat_zone']}{sp_asof} — 지금 달아오르는가 (묘사, 판정 없음)"))
    # 3. Barometer
    if "fear" in r:
        g = r["fear"]; dvk = "" if g["dvk"] is None else f" ({g['dvk']:+.2f})"
        td = "" if g["trend_days"] is None else f" {g['trend_days']}일째"
        asof = "" if g["asof"] == r["date"] else f" ({_md(g['asof'])} 기준)"
        out.append((0, "Barometer", f"VK {g['vk']:.2f}{dvk}, 롤250 {_pct(g['vk_p250'])}, {g['trend']}{td}{asof}. "
                                    f"VK {g['trend']}에서 Helm {H}: {_agree_txt(g['zone'])}"))
        OPTN = {"스큐": "스큐(95/105)", "PCR": "PCR", "VRP": "VRP"}
        for o in g.get("opt", []):
            if o["judged"]:
                out.append((1, OPTN[o["frame"]], f"롤250 {_pct(o['pct'])} ({o['cat'] or '—'}). 이 구간에서 Helm {H}: {_agree_txt(o)}"))
        ex = " · ".join(f"{e['name']} {e['value']:.2f} ({_pct(e['p250'])})" for e in g["extra"] if e["value"] is not None)
        aux = " ".join(f"(보조) {OPTN[o['frame']]} {o['cat']}: {o['agree']:.1f}% → {o['zone']}{_few(o)}."
                       for o in g.get("opt", []) if not o["judged"] and o.get("agree") is not None)
        out.append((1, "옵션 자세", f"{g['struct']} · {ex} — 괄호는 롤250 백분위. (보조) 구조 {g['struct']}: "
                                    f"{g['struct_zone'].get('agree', float('nan')):.1f}% → {g['struct_zone']['zone']}{_few(g['struct_zone'])}. {aux}".rstrip()))
        out.append((1, "옵션 플래그", ", ".join(g["flags"]) if g["flags"] else "오늘 OptGauge 가 '평소와 다르다'고 표시한 지표 없음"))
    # 4. Helm (+ 전환 점검)
    flip = f", {_md(A['flip_date'].strftime('%Y-%m-%d'))} {A['prev']}→{H}" if A.get("flip_date") is not None else ""
    h_asof = A["date"].strftime("%Y-%m-%d")
    h_lbl = "" if h_asof == r["date"] else f" ({_md(h_asof)} 기준 — 그 뒤 확정 판정 없음)"
    out.append((0, "Helm", f"Helm {H} {A['p7_day']}일째{flip}{h_lbl} · 국면 {A['regime']} {A['regime_day']}일째 · "
                           f"코스피200 {A['k200']:.2f} ({A['k200_ret']:+.1f}%) → 장단현포트 틀 {FRAME_TXT[H]}"))
    if "flip" in r:
        fl = r["flip"]
        out.append((1, "전환 점검", f"{_md(fl['date'])} →{fl['to']} 전환 {fl['day']}일째. 같은 방향 전환 {fl['base']['n']}회 중 "
                                    f"10거래일 안 되돌림 {fl['base']['whip']:.1f}%. 전환일 " + " · ".join(_flip_txt(z) for z in fl["zones"])))
    return out


def notes(r: dict) -> list[str]:
    n = []
    if r.get("stale"):
        n.append("⚠ 재료 늦음: " + ", ".join(f"{k} {r['sources'][k]['last'] if r['sources'].get(k) else '없음'}" for k in r["stale"])
                 + (f" (기대 {r['expected']})" if r.get("expected") else ""))
    n.append(f"기준 통계 = {r['ref']['period'][0]}~{r['ref']['period'][1]} 사후 정답 대비 (Helm = 통일장 v1.0 동결본 · Current/Tide = RegimeHMM 기준 모델, "
             "모두 학습 구간 안 — 실제보다 좋게 나왔을 수 있다).")
    n.append("이 메일은 Helm 판정을 얼마나 믿을지 묘사할 뿐 방향을 예측하지 않는다. 액션은 Helm 이 정한다.")
    return n


BADGE_NOTE = ("배지 = 그 칸에서 Helm 판정이 과거에 맞은 정도 (받쳐 줌 ≥80% · 보통 · 의심 <60%, 테두리만 = 사례 적음이라 머리말에서 뺌). "
              "배지 옆 '실제 상승 93%' = Helm 판정과 상관없이 그 칸에 있던 날 중 사후 정답이 그 방향이었던 비율 (조건부 비율, 기준 통계 구간).")


def page_notes(r: dict) -> list[str]:
    """메일에서 뺀 주석 — OutPerformer 시장 읽기 페이지 하단에 싣는다 (json 의 page_notes)."""
    return [BADGE_NOTE] + [x for x in notes(r) if not x.startswith("⚠")]


def subject(r: dict, prefix: str) -> str:
    A = r["action"]
    cell = f" · C{r['slow']['state']}×T{r['fast']['state']}" if "slow" in r and "fast" in r else ""
    warn = " ⚠재료 늦음" if [k for k in r.get("stale", []) if k != "spot"] else ""
    return f"{prefix} {r['date']} Helm {A['p7']}{cell} — {r['headline']}{warn}"


def text(r: dict) -> str:
    out = [f"{r['date']} 종가 기준 R&O — Helm {r['action']['p7']} · {r['headline']}"]
    for lv, h, b in lines(r):
        out.append(("    └ " if lv else "■ ") + f"{h}: {b}")
    return "\n".join(out + [""] + notes(r))


def _color(s: str) -> str:
    s = html.escape(s)
    for w, c in (("상승", UP), ("하락", DN)):
        s = s.replace(f"Helm {w}", f'Helm <b style="color:{c}">{w}</b>')
    # 코스피200 등락률: 상승 빨강 · 하락 파랑
    return re.sub(r"코스피200 (\d+\.\d\d) \(([+-])(\d+\.\d)%\)",
                  lambda m: f'코스피200 {m.group(1)} (<span style="color:{UP if m.group(2) == "+" else DN}">{m.group(2)}{m.group(3)}%</span>)', s)


# ── 메일 HTML (2026-12-11 케인: 아침 브리핑 메일과 같은 틀 — 머리 배너 · 카드 · 구획 줄) ─────────────
# 2026-12-15 케인: 이름 R&O(Review & Outlook) · 머리 OutPerformer · Review&Outlook · "종가 기준" · 네 층 제목 크게 ·
#   배지 옆 그 칸의 실제 방향 · 배지 설명과 주석은 메일에서 빼 페이지 하단으로 (page_notes)
KO_WD = "월화수목금토일"
CARD = {"Current": "#0ea5e9", "Tide": "#22c55e", "Barometer": "#a855f7"}
ZONE_C = {"받쳐 줌": "#16a34a", "전환 단단함": "#16a34a", "보통": "#94a3b8", "의심": "#f59e0b", "헛전환 잦음": "#f59e0b",
          "기록 없음": "#cbd5e1", "값 없음": "#cbd5e1", "묘사": "#cbd5e1"}
HEAD_C = {"Helm 판정을 받쳐 주는 자리": "#16a34a", "Helm 판정을 조금 받쳐 주는 자리": "#16a34a", "틀끼리 엇갈리는 자리": "#a855f7",
          "Helm 판정이 약한 자리": "#f59e0b", "Helm 판정에 더할 말이 적은 자리": "#94a3b8"}
E = html.escape


def _ymd(d: str) -> str:
    from datetime import date
    y, m, dd = int(d[:4]), int(d[5:7]), int(d[8:10])
    return f"{m:02d}.{dd:02d} ({KO_WD[date(y, m, dd).weekday()]})"


def _signed(v: float, fmt: str, unit: str = "") -> str:
    c = UP if v > 0 else DN if v < 0 else GRAY
    return f'<span style="color:{c};font-variant-numeric:tabular-nums;">{v:{fmt}}{unit}</span>'


def _pill(zone: str, few: bool = False, color: str | None = None) -> str:
    c = color or ZONE_C.get(zone, "#94a3b8")
    if few:   # 사례 적음 = 테두리만 (머리말 집계에서 빠지는 칸)
        return (f'<span style="display:inline-block;white-space:nowrap;border:1px solid {c};color:{c};padding:1px 8px;'
                f'border-radius:10px;font-size:11px;font-weight:600;">{E(zone)} · 사례 적음</span>')
    return (f'<span style="display:inline-block;white-space:nowrap;background:{c};color:#fff;padding:1px 8px;'
            f'border-radius:10px;font-size:11px;font-weight:600;">{E(zone)}</span>')


def _truth(z: dict) -> str:
    """배지 옆: 그 칸의 실제(사후 정답) 방향 — '실제 상승 93%'."""
    if not z.get("truth_dir"):
        return ""
    c = UP if z["truth_dir"] == "상승" else DN
    return (f'<span style="display:inline-block;white-space:nowrap;font-size:11px;font-weight:700;color:{c};margin:0 4px;">'
            f'실제 {z["truth_dir"]} {z["truth_pct"]:.0f}%</span>')


def _badge(z: dict) -> str:
    return _pill(z["zone"], z.get("few")) + _truth(z)


def _agree_line(z: dict) -> str:
    if z.get("zone") in ("기록 없음", "값 없음") or z.get("agree") is None:
        return "과거 기록 없음"
    d = z["agree"] - z["base"]
    return (f'Helm 이 맞은 비율 <b>{z["agree"]:.1f}%</b> (평균 {z["base"]:.1f}%, {_signed(d, "+.1f", "%p")}) · '
            f'{z["days"]}일 · 20일 이상 든 해 {z["years"]}개 중 {z["years_same"]}개 같은 쪽')


def _row(title: str, right: str, detail: str = "", sub: bool = False) -> str:
    t = (f'<span style="color:#94a3b8;">└</span> {title}' if sub else title)
    fs = "13px" if sub else "14px"; fw = "600" if not sub else "500"
    det = f'<div style="margin-top:3px;font-size:12px;color:#64748b;line-height:1.55;">{detail}</div>' if detail else ""
    return (f'<div style="padding:9px 0;border-bottom:1px solid #f1f5f9;{"padding-left:14px;" if sub else ""}">'
            f'<div style="font-size:{fs};font-weight:{fw};color:#334155;line-height:1.5;">{title if not sub else t}'
            f'<span style="float:right;margin-left:8px;">{right}</span></div>{det}</div>')


def _section(title: str, body: str) -> str:
    return (f'<div style="padding:18px 24px;border-top:1px solid #f1f5f9;">'
            f'<div style="font-size:11px;font-weight:700;letter-spacing:1.5px;color:#94a3b8;margin-bottom:6px;">━ {title}</div>{body}</div>')


def _layer(name: str, sub: str, color: str, body: str) -> str:
    """네 층 구획 — 제목을 크게, 층 색 막대로 구분 (케인 2026-12-15)."""
    return (f'<div style="padding:20px 24px 14px;border-top:6px solid #f1f5f9;">'
            f'<div style="border-left:5px solid {color};padding-left:10px;margin-bottom:8px;line-height:1.2;">'
            f'<span style="font-size:20px;font-weight:800;letter-spacing:1.5px;color:{color};">{name}</span>'
            f'<span style="font-size:13px;font-weight:600;color:#64748b;margin-left:8px;">{sub}</span></div>{body}</div>')


def _card(label: str, color: str, big: str, sub: str, pill: str) -> str:
    return (f'<td style="width:50%;padding:6px;vertical-align:top;">'
            f'<div style="background:{color}14;border:1px solid {color}44;border-radius:12px;padding:12px 10px;text-align:center;">'
            f'<div style="font-size:11px;font-weight:600;color:#64748b;letter-spacing:.5px;">{label}</div>'
            f'<div style="font-size:22px;font-weight:700;color:#0f172a;margin-top:4px;">{big}</div>'
            f'<div style="font-size:12px;color:#475569;margin-top:2px;">{sub}</div>'
            f'<div style="margin-top:6px;">{pill}</div></div></td>')


def to_html(r: dict) -> str:
    A = r["action"]; H = A["p7"]; col = UP if H == "상승" else DN
    asof = lambda d: "" if d == r["date"] else f' <span style="color:#94a3b8;">({_md(d)} 기준)</span>'  # noqa: E731
    hd = r["headline"]; hc = HEAD_C.get(hd, "#94a3b8")
    # 머리 배너
    head = (f'<div style="background:linear-gradient(135deg,#0f172a 0%,#1e3a5f 100%);background-color:#0f172a;padding:22px 24px 18px;">'
            f'<div style="font-size:11px;color:#94a3b8;letter-spacing:1.5px;">OutPerformer · Review&amp;Outlook</div>'
            f'<div style="font-size:22px;font-weight:700;color:#fff;margin-top:4px;">🧭 {_ymd(r["date"])} 종가 기준</div>'
            f'<div style="margin-top:8px;">'
            f'<span style="display:inline-block;background:{col}22;border:1px solid {col}88;color:{col};border-radius:20px;padding:3px 12px;'
            f'font-size:12px;font-weight:700;margin:0 6px 4px 0;">Helm {H} · {FRAME_TXT[H]}</span>'
            f'<span style="display:inline-block;background:{hc}22;border:1px solid {hc}88;color:{hc};border-radius:20px;padding:3px 12px;'
            f'font-size:12px;font-weight:600;margin:0 0 4px;">{E(hd)}</span></div></div>')
    warn = ""
    late = [k for k in r.get("stale", []) if k != "spot"]
    if late:
        warn = (f'<div style="background:#fef3c7;color:#92400e;font-size:12px;padding:8px 24px;">⚠ 재료 늦음 — '
                + E(", ".join(f"{k} {r['sources'][k]['last'] if r['sources'].get(k) else '없음'}" for k in late))
                + (f" (기대 {r['expected']})" if r.get("expected") else "") + "</div>")
    # 네 층 카드
    cards = []
    if "slow" in r:
        s = r["slow"]; cards.append(_card("CURRENT · 해류", CARD["Current"], f"C{s['state']}", f"{CURRENT[s['state']]} · {E(s['name'])} {s['day']}일째",
                                          _badge(s["zone"])))
    if "fast" in r:
        f = r["fast"]; cards.append(_card("TIDE · 조류", CARD["Tide"], f"T{f['state']}", f"{TIDE[f['state']]} · {E(f['name'])} {f['day']}일째",
                                          _badge(f["zone"])))
    if "fear" in r:
        g = r["fear"]; dv = "" if g["dvk"] is None else " " + _signed(g["dvk"], "+.2f")
        cards.append(_card("BAROMETER · 기압계", CARD["Barometer"], f"VK {g['vk']:.2f}", f"{g['trend']} {g['trend_days'] or ''}일째{dv}",
                           _badge(g["zone"])))
    cards.append(_card("HELM · 키", col, f'<span style="color:{col};">{H}</span>', f"{A['p7_day']}일째 · {FRAME_TXT[H]}",
                       f'<span style="font-size:12px;color:#475569;">코스피200 {A["k200"]:.2f} {_signed(A["k200_ret"], "+.1f", "%")}</span>'))
    grid = "".join(f"<tr>{''.join(cards[i:i + 2])}</tr>" for i in range(0, len(cards), 2))
    top = _section(f"네 층 한눈에 · {_ymd(r['date'])} 종가 기준",
                   f'<table role="presentation" style="width:100%;border-collapse:collapse;table-layout:fixed;">{grid}</table>')
    secs = []
    # Current
    if "slow" in r:
        s = r["slow"]; b = _row(f"C{s['state']} {CURRENT[s['state']]} ({E(s['name'])}) {s['day']}일째{asof(s['asof'])}",
                                _badge(s["zone"]), _agree_line(s["zone"]))
        c = s.get("clock")
        if c and c.get("exit5") is not None:
            b += _row("시계", "", f"이 칸({E(re.sub(r'느(\d)', r'C\1', re.sub(r'빠(\d)', r'T\1', c.get('cell') or '')))})에서 해류가 5일 안에 바뀐 비율 "
                                f"<b>{c['exit5']:.0f}%</b> · 20일 안 {c['exit20']:.0f}% · 남은 날 중앙 {c['remain_med']:.0f}일 · "
                                f"행선지 {E(re.sub(r'느(\d)', r'C\1', c['dest'] or ''))}", sub=True)
        sp = r.get("spot")
        if sp:
            q = sp["temp_pct"]; d = sp["date"].strftime("%Y-%m-%d") if hasattr(sp["date"], "strftime") else str(sp["date"])[:10]
            rk = "" if q is None else f" · 직전 {sp['temp_n']}일 중 " + ("최저" if q <= 0 else "최고" if q >= 100 else f"하위 {q:.0f}%" if q <= 50 else f"상위 {100 - q:.0f}%")
            ch = "" if sp["temp_ch20"] is None else " · 20일 " + _signed(sp["temp_ch20"], "+.1f")
            b += _row(f"수온 {sp['temp']:.1f}{asof(d)}", _pill("묘사"), f"발열계 온도{rk}{ch} — 요동하는 종목이 얼마나 많은가", sub=True)
        secs.append(_layer("CURRENT", "해류 · 몇 달 흐름", CARD["Current"], b))
    # Tide
    if "fast" in r:
        f = r["fast"]; b = _row(f"T{f['state']} {TIDE[f['state']]} ({E(f['name'])}) {f['day']}일째{asof(f['asof'])}",
                                _badge(f["zone"]), _agree_line(f["zone"]))
        sp = r.get("spot")
        if sp and sp.get("heat") is not None:
            d = sp["date"].strftime("%Y-%m-%d") if hasattr(sp["date"], "strftime") else str(sp["date"])[:10]
            b += _row(f"표층 열기 {sp['heat']:.1f} {E(sp['heat_zone'])}{asof(d)}", _pill("묘사"), "발열계 열량 — 지금 달아오르는가 (≥60 달아오름 · ≤40 식음)", sub=True)
        secs.append(_layer("TIDE", "조류 · 며칠~2주", CARD["Tide"], b))
    # Barometer
    if "fear" in r:
        g = r["fear"]; dv = "" if g["dvk"] is None else " (" + _signed(g["dvk"], "+.2f") + ")"
        b = _row(f"VK {g['vk']:.2f}{dv} · {g['trend']} {g['trend_days'] or ''}일째{asof(g['asof'])}", _badge(g["zone"]),
                 f"롤250 {_pct(g['vk_p250'])} · " + _agree_line(g["zone"]))
        OPTN = {"스큐": "스큐(95/105)", "PCR": "PCR", "VRP": "VRP"}
        for o in g.get("opt", []):
            if o["judged"]:
                b += _row(f"{OPTN[o['frame']]} {o['cat'] or '—'} · 롤250 {_pct(o['pct'])}", _badge(o), _agree_line(o), sub=True)
        chips = "".join(f'<span style="display:inline-block;margin:2px 10px 2px 0;white-space:nowrap;">{E(e["name"])} '
                        f'<b style="color:#334155;">{e["value"]:.2f}</b> <span style="color:#94a3b8;">({_pct(e["p250"])})</span></span>'
                        for e in g["extra"] if e["value"] is not None)
        sz = g["struct_zone"]
        b += _row(f"옵션 자세 · {E(g['struct'])}", "", chips + f'<div style="color:#94a3b8;">괄호 = 롤250 백분위 · (보조) 구조 {E(g["struct"])} '
                  f'{sz.get("agree", float("nan")):.1f}% → {E(sz["zone"])}{" · 사례 적음" if sz.get("few") else ""}</div>', sub=True)
        b += _row("옵션 플래그", "", E(", ".join(g["flags"])) if g["flags"] else "오늘 OptGauge 가 '평소와 다르다'고 표시한 지표 없음", sub=True)
        secs.append(_layer("BAROMETER", "기압계 · 옵션", CARD["Barometer"], b))
    # Helm
    flip = f" · {_md(A['flip_date'].strftime('%Y-%m-%d'))} {A['prev']}→{H}" if A.get("flip_date") is not None else ""
    h_asof = A["date"].strftime("%Y-%m-%d")
    hl = "" if h_asof == r["date"] else f' <span style="color:#b45309;">({_md(h_asof)} 기준 — 그 뒤 확정 판정 없음)</span>'
    b = _row(f'Helm <span style="color:{col};">{H}</span> {A["p7_day"]}일째{hl}',
             f'<span style="display:inline-block;background:{col};color:#fff;padding:1px 8px;border-radius:10px;font-size:11px;font-weight:700;">'
             f'{FRAME_TXT[H]}</span>',
             f"국면 {E(A['regime'])} {A['regime_day']}일째{flip} · 코스피200 {A['k200']:.2f} ({_signed(A['k200_ret'], '+.1f', '%')})")
    if "flip" in r:
        fl = r["flip"]
        b += _row(f"전환 점검 · {_md(fl['date'])} →{fl['to']} {fl['day']}일째", "",
                  f"같은 방향 전환 {fl['base']['n']}회 중 10거래일 안 되돌림 {fl['base']['whip']:.1f}% (아래는 전환일 칸별)", sub=True)
        for z in fl["zones"]:
            cat = {"느": lambda c: f"C{c[1:]}", "빠": lambda c: f"T{c[1:]}", "VK추세": lambda c: f"VK {c}"}.get(z["frame"], str)(z["cat"])
            det = "기록 없음" if z.get("zone") == "기록 없음" else f"{z['n']}회 중 {z['whip']:.1f}% 되돌림"
            b += _row(f'전환일 {E(cat)} <span style="font-weight:400;color:#64748b;">· {det}</span>', _pill(z["zone"], z.get("few")), sub=True)
    secs.append(_layer("HELM", "키 · 액션은 여기서 정한다", col, b))
    return f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"></head>
<body style="margin:0;padding:24px 12px;background:#f1f5f9;font-family:-apple-system,'Apple SD Gothic Neo','Malgun Gothic',sans-serif;color:#1e293b;font-size:14px;">
<div style="max-width:620px;margin:0 auto;background:#fff;border-radius:16px;box-shadow:0 4px 24px rgba(0,0,0,0.09);overflow:hidden;">
{head}{warn}{top}{''.join(secs)}
<div style="background:#f8fafc;padding:12px 24px;font-size:11px;color:#94a3b8;text-align:center;border-top:1px solid #e2e8f0;margin-top:10px;">
생성 {r['generated']} &nbsp;|&nbsp; RegimeHMM regimehmm.reading &nbsp;|&nbsp; 배지 설명·주석은 OutPerformer 시장 읽기 페이지</div>
</div></body></html>"""
