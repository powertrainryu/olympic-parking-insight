# -*- coding: utf-8 -*-
"""공공데이터 원본 → web/data/data.json  (경진대회 제출용 재현 스크립트)
원본은 research/ 에 내려둔 공공데이터포털 파일. 인코딩은 전부 CP949.
"""
import csv, collections, json, datetime as dt, statistics, pathlib, sys

ROOT = pathlib.Path(__file__).parent
SRC  = ROOT / "source-data"
OUT  = ROOT / "data" / "data.json"
ENC  = "cp949"
EVENT_2407 = ["2024-07-12","2024-07-13","2024-07-14","2024-07-20","2024-07-21","2024-07-27","2024-07-28"]

def read(name, enc=ENC):
    return list(csv.DictReader(open(SRC/name, encoding=enc, errors="replace")))

# ── 1. 입출차(2024-07) ─────────────────────────────────────────
out5 = collections.Counter(); out15 = collections.Counter(); stay = []
with open(SRC/"inout_202407.csv", encoding=ENC, errors="replace") as f:
    for r in csv.DictReader(f):
        i, o = (r["입차일시"] or "").strip(), (r["출차일시"] or "").strip()
        if o:
            t = dt.datetime.strptime(o, "%Y-%m-%d %H:%M")
            out5[t.replace(minute=t.minute//5*5)]  += 1
            out15[t.replace(minute=t.minute//15*15)] += 1
        if i and o:
            d = (dt.datetime.strptime(o,"%Y-%m-%d %H:%M") - dt.datetime.strptime(i,"%Y-%m-%d %H:%M")).total_seconds()/60
            if 0 < d < 1440: stay.append(d)

def mean_curve(days, counter, step):
    acc = collections.defaultdict(list)
    for t, c in counter.items():
        if t.strftime("%Y-%m-%d") in days: acc[t.strftime("%H:%M")].append(c)
    return {k: round(statistics.mean(v)*60/step, 1) for k, v in sorted(acc.items())}   # 대/시간 환산

allday  = {(dt.date(2024,7,1)+dt.timedelta(d)).isoformat() for d in range(31)}
weekday = {d for d in allday if dt.date.fromisoformat(d).weekday() < 5} - set(EVENT_2407)

# 30분 지속 처리율(=상한 근거)
plateau = []
for d in EVENT_2407:
    b = sorted((t,c) for t,c in out5.items() if t.strftime("%Y-%m-%d")==d)
    v = [c for _,c in b]; ts = [t for t,_ in b]
    if len(v) < 6: continue
    # 출차 0대인 5분 칸은 원본에 행이 없어 빠진다. 창이 실제로 연속된 30분일 때만 센다.
    win = [(sum(v[i:i+6])/6, ts[i]) for i in range(len(v)-5)
           if (ts[i+5] - ts[i]).total_seconds() == 25*60]
    if not win: continue
    top = max(win, key=lambda x: x[0])
    plateau.append({"date": d, "perMin": round(top[0]/5, 1), "from": top[1].strftime("%H:%M"),
                    "max5": max(v), "maxPerMin": round(max(v)/5, 1)})
plateau.sort(key=lambda x: -x["perMin"])
cap = plateau[0]["perMin"]

# 최대 두 날의 5분 곡선(상한이 두 번 재현된 증거)
def raw5(d):
    return {t.strftime("%H:%M"): c for t, c in sorted(out5.items()) if t.strftime("%Y-%m-%d")==d and t.hour >= 17}
peak_curves = {p["date"]: raw5(p["date"]) for p in plateau[:2]}

# 출차 '파도' — 상한의 절반(분당 12.5대) 이상이 끊기지 않고 이어진 가장 긴 구간.
# 몇 분 동안 몰리고, 몇 대가 나가고, 그 뒤엔 얼마나 한산해지는지를 관측에서 직접 센다.
SURGE_THR = cap * 5 * 0.5          # 5분 칸 기준
surge, surge_curves = [], {}
for p in plateau[:2]:
    d = p["date"]
    b = sorted((t, c) for t, c in out5.items() if t.strftime("%Y-%m-%d") == d and t.hour >= 17)
    runs, cur = [], []
    for t, c in b:
        if c >= SURGE_THR:
            if cur and (t - cur[-1][0]).total_seconds() > 300: runs.append(cur); cur = []
            cur.append((t, c))
        elif cur:
            runs.append(cur); cur = []
    if cur: runs.append(cur)
    run = max(runs, key=len)
    st, en = run[0][0], run[-1][0] + dt.timedelta(minutes=5)
    cars, mins = sum(c for _, c in run), len(run) * 5
    after = [c for t, c in b if en <= t < en + dt.timedelta(minutes=30)]
    AFTER_SLOTS = 6   # 빠진 5분 칸은 출차 0대다. 있는 칸 수로 나누면 과대평가된다
    surge.append({"date": d, "from": st.strftime("%H:%M"), "to": en.strftime("%H:%M"),
                  "minutes": mins, "cars": cars, "perMin": round(cars / mins, 1),
                  "afterPerMin": round(sum(after) / AFTER_SLOTS / 5, 1) if after else None})
    surge_curves[d] = {str(int((t - st).total_seconds() // 60)): c for t, c in b
                       if -20 <= (t - st).total_seconds() // 60 <= 70}
surge.sort(key=lambda x: x["date"], reverse=True)


# 공연일 퇴장 물결: 평일 같은 시각 평균을 기준선으로 초과분을 센다
wd_base = collections.defaultdict(list)
for t, c in out5.items():
    if t.strftime("%Y-%m-%d") in weekday: wd_base[t.strftime("%H:%M")].append(c)
wd_base = {k: statistics.mean(v) for k, v in wd_base.items()}

# 상한 근처 기준은 모든 공연일에 같은 값을 쓴다(관측 최대의 70%)
GLOBAL_THR = max(c for t, c in out5.items() if t.strftime("%Y-%m-%d") in EVENT_2407) * 0.7
waves = []
for d in EVENT_2407:
    b = sorted((t, c) for t, c in out5.items() if t.strftime("%Y-%m-%d") == d and t.hour >= 11)
    if not b: continue
    mx = max(c for _, c in b); thr = GLOBAL_THR
    hot = [(t, c) for t, c in b if c >= thr]
    # 가장 긴 '연속' 구간만 쓴다 (떨어진 두 봉우리를 한 구간으로 붙이지 않기)
    runs, cur = [], []
    for t, c in b:
        if c >= thr:
            if cur and (t - cur[-1]).total_seconds() > 300: runs.append(cur); cur = []
            cur.append(t)
        elif cur:
            runs.append(cur); cur = []
    if cur: runs.append(cur)
    run = max(runs, key=len) if runs else []
    span = (run[0].strftime("%H:%M"), (run[-1] + dt.timedelta(minutes=5)).strftime("%H:%M"),
            len(run)*5) if run else ("-", "-", 0)
    excess = sum(max(0, c - wd_base.get(t.strftime("%H:%M"), 0)) for t, c in b if t.hour >= 17)
    waves.append({"date": d,
                  "dow": ["월","화","수","목","금","토","일"][dt.date.fromisoformat(d).weekday()],
                  "from": span[0], "to": span[1],
                  "max5": mx, "maxPerMin": round(mx/5, 1),
                  "minutesAtCap": span[2], "excess": round(excess)})
waves.sort(key=lambda x: -x["excess"])

# ── 2. 관람객수(2025 연계 API) × 주차장 혼잡도(2025) ──────────
ev = {r["ts"]: int(r["aud"]) for r in csv.DictReader(open(SRC/"link_2025_eventdays.csv", encoding="utf-8"))}
nm = {r["ts"]: r["name"]     for r in csv.DictReader(open(SRC/"link_2025_eventdays.csv", encoding="utf-8"))}
cong = [r for r in read("congestion.csv") if r["등록일"].startswith("2025")]

BUCKETS = [(0,0,"공연 없음"), (1,4999,"5천 명 미만"), (5000,9999,"5천~1만 명"),
           (10000,14999,"1만~1.5만 명"), (15000,10**9,"1.5만 명 이상")]
WINDOW = (9, 17)   # 관측이 몰려 있는 시간대. 이 밖은 집단별 편향이 커서 뺀다

def bucket(a):
    for lo, hi, lab in BUCKETS:
        if lo <= a <= hi: return lab
    return BUCKETS[-1][2]

def tally(rows, only_window):
    bk = collections.defaultdict(collections.Counter); dd = collections.defaultdict(set)
    for r in rows:
        h = int(r["등록시간"][:2])
        if only_window and not (WINDOW[0] <= h < WINDOW[1]): continue
        lab = bucket(ev.get(r["등록일"], 0))
        bk[lab][r["혼잡도"]] += 1; dd[lab].add(r["등록일"])
    out = []
    for _,_,lab in BUCKETS:
        c = bk[lab]; t = sum(c.values())
        if t: out.append({"label":lab, "days":len(dd[lab]), "n":t, "full":c["만차"],
                          "busy":c["혼잡"], "free":c["원활"], "fullRate":round(c["만차"]/t*100)})
    return out

buckets     = tally(cong, True)    # 본문에서 쓰는 값 (시각 통제)
bucketsAll  = tally(cong, False)   # 통제 전 — 방법 설명용으로 같이 싣는다

# 관측 시각 분포: 왜 통제가 필요한지 보여 준다
hours = collections.defaultdict(collections.Counter)
for r in cong:
    g = "1만+" if ev.get(r["등록일"],0) >= 10000 else ("공연" if ev.get(r["등록일"],0) else "공연 없음")
    hours[g][int(r["등록시간"][:2])] += 1
hourMix = {g: {str(h): c[h] for h in sorted(c)} for g, c in hours.items()}

zone = collections.defaultdict(collections.Counter)
for r in cong:
    h = int(r["등록시간"][:2])
    if ev.get(r["등록일"], 0) >= 10000 and WINDOW[0] <= h < WINDOW[1]:
        zone[r["주차구역"]][r["혼잡도"]] += 1
zones = sorted(({"zone":z, "n":sum(c.values()), "fullRate":round(c["만차"]/sum(c.values())*100)}
                for z,c in zone.items() if sum(c.values()) >= 10), key=lambda x: -x["fullRate"])

# 같은 날 같은 '분'에 여러 구역을 함께 관측한 묶음 — 편중이 동시에 있었는지 직접 확인한다
sync = collections.defaultdict(dict)
for r in cong:
    h = int(r["등록시간"][:2])
    if ev.get(r["등록일"], 0) >= 10000 and WINDOW[0] <= h < WINDOW[1]:
        sync[(r["등록일"], r["등록시간"][:5])][r["주차구역"]] = r["혼잡도"]
multi = [v for v in sync.values() if len(v) >= 3]
mixed = [v for v in multi if any(x == "만차" for x in v.values())
                         and any(x != "만차" for x in v.values())]
_hi, _lo = zones[0]["zone"], zones[-1]["zone"]
pairs = [(v[_hi], v[_lo]) for v in sync.values() if _hi in v and _lo in v]
zoneSync = {"batches": len(sync), "multi": len(multi), "mixed": len(mixed),
            "mixedRate": round(len(mixed)/len(multi)*100) if multi else 0,
            "hi": _hi, "lo": _lo, "pairN": len(pairs),
            "pairHi": sum(1 for a,b in pairs if a=="만차" and b!="만차"),
            "pairLo": sum(1 for a,b in pairs if a!="만차" and b=="만차")}

# 상한에 실제로 닿은 날이 몇 날인가 (7월 공연일 전체 대비)
capDays = {"eventDays": len(plateau),
           "atCap": sum(1 for p in plateau if p["perMin"] >= cap*0.95),
           "rest": [p["perMin"] for p in plateau[2:]]}

days = sorted(({"date":d,"aud":a,"name":nm[d]} for d,a in ev.items()), key=lambda x: x["date"])
month = collections.Counter(); big = collections.Counter()
for d in days:
    month[d["date"][:7]] += 1
    if d["aud"] >= 10000: big[d["date"][:7]] += 1

# 기관 홈페이지 '목적지별 주차장 안내' — 공공데이터 개방분이 아니라 참고자료다
zone_ref = [r for r in csv.DictReader(
              l for l in open(SRC/"zone_reference.csv", encoding="utf-8") if not l.startswith("#"))]
for r in zone_ref: r["spaces"] = int(r["spaces"])
ref_zones = {z for r in zone_ref for z in r["zones"].split("\u00b7")}

data = {
  "meta": {"built": dt.date.today().isoformat(),
    "sources": [
      {"name":"차량 입출차 정보","org":"한국체육산업개발","period":"2024-07","rows":"215,528"},
      {"name":"주차장 혼잡도","org":"한국체육산업개발","period":"2025","rows":"669"},
      {"name":"차량입출차·공연·날씨 연계 정보","org":"한국체육산업개발","period":"2025","rows":"7,803"},
      {"name":"주차 월별 이용현황","org":"한국체육산업개발","period":"2023~2025","rows":"72"}]},
  "exit": {"eventCurve": mean_curve(set(EVENT_2407), out15, 15),
           "weekdayCurve": mean_curve(weekday, out15, 15),
           "observedCapPerMin": cap, "plateau": plateau, "peakCurves": peak_curves,
           "surge": surge, "surgeCurves": surge_curves},
  "waves": waves,
  "stay": {"medianMin": round(statistics.median(stay)), "n": len(stay)},
  "buckets": buckets, "bucketsAll": bucketsAll, "hourMix": hourMix,
  "zones": zones, "zoneSync": zoneSync, "surge": "출차가 몰리는 구간은 상한의 절반(분당 12.5대) 이상이 끊기지 않고 이어진 "
             "가장 긴 구간으로 정했다. 그 구간의 길이·대수·평균 속도와, 끝난 뒤 30분의 속도를 원본에서 직접 셌다",
    "capDays": capDays, "days": days,
  "method": {
    "unit": "혼잡도 '관측 1건'. 일수나 시간으로 가중하지 않았다",
    "label": "만차/혼잡/원활은 기관이 원본 데이터에 직접 붙인 라벨이다. 다시 판정하지 않았다",
    "window": f"{WINDOW[0]}~{WINDOW[1]}시 관측만 썼다. 전체 669건 중 이 창에 {sum(b['n'] for b in buckets)}건",
    "why": "저녁 관측은 집단별 비중이 크게 달라(작은 공연일일수록 저녁 비중이 높음) 통제하지 않으면 작은 공연의 만차율이 낮게 나온다",
    "missing": "혼잡도·등록시각 결측 0건. 보간하지 않았다",
    "zoneMin": "구역별 집계는 관측 10건 이상인 구역만",
    "sync": f"구역 간 격차는 같은 조건(1만+ 날·9~17시)에서 구역별로 모아 센 값이지, "
            f"두 구역을 같은 순간에 짝지어 비교한 값이 아니다. "
            f"다만 같은 날 같은 분에 3개 구역 이상을 함께 관측한 {zoneSync['multi']}묶음 중 "
            f"{zoneSync['mixed']}묶음({zoneSync['mixedRate']}%)에서 만차인 구역과 그렇지 않은 구역이 함께 있었다. "
            f"{zoneSync['hi']}와 {zoneSync['lo']}가 같은 분에 함께 찍힌 경우는 {zoneSync['pairN']}번뿐이라 "
            f"두 구역의 직접 짝비교는 표본이 부족하다",
    "capDays": f"상한 {cap}대/분에 닿은 날은 2024년 7월 공연일 {capDays['eventDays']}일 중 "
               f"{capDays['atCap']}일이다. 나머지는 {', '.join(str(v) for v in capDays['rest'])}대/분. "
               f"그 두 날({plateau[0]['date']}, {plateau[1]['date']})은 연이은 이틀이라 서로 독립된 사례로 보지 않는다",
    "congYear": "혼잡도 원본 699행 중 2025년 669행만 썼다. 2026년 30행은 8월까지뿐이라 구간별 비교에 쓰지 않았다",
    "excess": "'평일 대비 초과'는 공연일 17시 이후 실제 출차량에서 같은 시각 평일 평균을 뺀 값의 합이다. 대기열 길이가 아니라 더 나간 차의 수다",
    "cap": "'출차 처리율 상한'은 반복 관측된 상한값이지 설비의 물리적 최대치가 아니다. 정산·신호·진출입 동선이 함께 작용한 결과다",
  },
  "zoneRef": zone_ref,
  "monthly": [{"month":m, "shows":month[m], "big":big[m]} for m in sorted(month)],
  "summary": {"showDays2025": len(days),
              "bigDays2025": sum(1 for d in days if d["aud"] >= 10000),
              "audMedian": int(statistics.median(d["aud"] for d in days)),
              "audMax": max(d["aud"] for d in days),
              "zoneGap": zones[0]["fullRate"] - zones[-1]["fullRate"],
              "noShowRate": buckets[0]["fullRate"],
              "showRateLo": min(b["fullRate"] for b in buckets[1:]),
              "showRateHi": max(b["fullRate"] for b in buckets[1:])},
}
OUT.parent.mkdir(parents=True, exist_ok=True)
json.dump(data, open(OUT,"w",encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"✓ {OUT}  {OUT.stat().st_size:,} bytes")
print(f"  출구 상한 {cap} 대/분 (30분 지속, {plateau[0]['date']})  2위 {plateau[1]['perMin']} ({plateau[1]['date']})")
print("  물결:", [(w["date"], w["excess"], str(w["minutesAtCap"])+"분") for w in waves[:3]])
print("  시각통제 후:", [(b["label"], str(b["fullRate"])+"%", b["n"]) for b in buckets])
print(f"  구역 격차 {data['summary']['zoneGap']}%p   공연일 {len(days)}일 / 1만명+ {data['summary']['bigDays2025']}일")
