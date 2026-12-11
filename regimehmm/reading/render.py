"""읽기 → 문장 (text) · 메일 (html). 문구·이름·순서의 정본은 SKILL.md — 여기를 고치면 SKILL.md 도 같이 고친다.
층 (케인 2026-12-11): Current(해류=느) + 수온 → Tide(조류=빠) + 표층 열기 → Barometer(기압계=옵션) → Helm(키=통일장 ⑦) + 전환 점검.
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
            f"Helm 평균 {z['base']:.1f}%) → {z['zone']}{_few(z)}")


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
    out.append((0, "Helm", f"통일장 ⑦ {H} {A['p7_day']}일째{flip}{h_lbl} · 국면 {A['regime']} {A['regime_day']}일째 · "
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
    n.append(f"기준 통계 = {r['ref']['period'][0]}~{r['ref']['period'][1]} 사후 정답 대비 (Helm = ⑦ v1.0 · Current/Tide = RegimeHMM 기준 모델, "
             "모두 학습 구간 안 — 실제보다 좋게 나왔을 수 있다).")
    n.append("이 메일은 Helm(통일장 ⑦) 판정을 얼마나 믿을지 묘사할 뿐 방향을 예측하지 않는다. 액션은 Helm 이 정한다.")
    return n


def subject(r: dict, prefix: str) -> str:
    A = r["action"]
    cell = f" · C{r['slow']['state']}×T{r['fast']['state']}" if "slow" in r and "fast" in r else ""
    warn = " ⚠재료 늦음" if [k for k in r.get("stale", []) if k != "spot"] else ""
    return f"{prefix} {r['date']} Helm {A['p7']}{cell} — {r['headline']}{warn}"


def text(r: dict) -> str:
    out = [f"{r['date']} 시장 읽기 — Helm {r['action']['p7']} · {r['headline']}"]
    for lv, h, b in lines(r):
        out.append(("    └ " if lv else "■ ") + f"{h}: {b}")
    return "\n".join(out + [""] + notes(r))


def _color(s: str) -> str:
    s = html.escape(s)
    for w, c in (("상승", UP), ("하락", DN)):
        s = s.replace(f"Helm {w}", f'Helm <b style="color:{c}">{w}</b>').replace(f"⑦ {w}", f'⑦ <b style="color:{c}">{w}</b>')
    # 코스피200 등락률: 상승 빨강 · 하락 파랑
    return re.sub(r"코스피200 (\d+\.\d\d) \(([+-])(\d+\.\d)%\)",
                  lambda m: f'코스피200 {m.group(1)} (<span style="color:{UP if m.group(2) == "+" else DN}">{m.group(2)}{m.group(3)}%</span>)', s)


def to_html(r: dict) -> str:
    A = r["action"]; col = UP if A["p7"] == "상승" else DN
    rows = []
    for lv, h, b in lines(r):
        top = "border-top:1px solid #e0e0e0;" if lv == 0 else ""
        head = (f'<td style="{top}padding:7px 10px 3px;vertical-align:top;white-space:nowrap;font-weight:700">{html.escape(h)}</td>' if lv == 0 else
                f'<td style="padding:2px 10px 3px 22px;vertical-align:top;white-space:nowrap;color:{GRAY}">└ {html.escape(h)}</td>')
        body = f'<td style="{top}padding:{"7px" if lv == 0 else "2px"} 10px 3px;line-height:1.55;{"" if lv == 0 else f"color:#424242;font-size:13px"}">{_color(b)}</td>'
        rows.append(f"<tr>{head}{body}</tr>")
    foot = "".join(f'<li style="margin:2px 0">{html.escape(x)}</li>' for x in notes(r))
    return f"""<div style="font-family:-apple-system,'Apple SD Gothic Neo',sans-serif;font-size:14px;color:#212121;max-width:780px">
<div style="font-size:18px;font-weight:700;margin:4px 0 2px">{r['date']} 시장 읽기</div>
<div style="font-size:15px;margin:0 0 10px">Helm <b style="color:{col}">{A['p7']}</b> — {html.escape(r['headline'])}</div>
<table style="border-collapse:collapse;width:100%">{''.join(rows)}</table>
<ul style="font-size:12px;color:{GRAY};padding-left:18px;margin-top:12px">{foot}</ul>
<div style="font-size:11px;color:#9e9e9e">생성 {r['generated']} · RegimeHMM regimehmm.reading · 읽는 법 SKILL.md</div></div>"""
