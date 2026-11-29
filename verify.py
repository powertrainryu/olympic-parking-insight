# -*- coding: utf-8 -*-
"""공개한 원본 파일에서 핵심 숫자를 build_data.py 와 별개 코드로 다시 세어 대조한다.
집계 단위를 섞지 않았는지 확인하는 것이 목적."""
import csv, json, collections, datetime as dt, statistics, pathlib
R = pathlib.Path(__file__).parent / "source-data"
D = json.load(open(pathlib.Path(__file__).parent / "data/data.json", encoding="utf-8"))
ok = fail = 0
def chk(name, got, want, unit=""):
    global ok, fail
    good = got == want
    ok, fail = ok + good, fail + (not good)
    print(f"  {'✓' if good else '✗'} {name:<42} {got}{unit}" + ("" if good else f"   ≠ data.json {want}{unit}"))

print("── 원본 파일 규모 (집계 단위가 다름에 주의) ────────────────")
inout = list(csv.DictReader(open(R/"inout_202407.csv", encoding="cp949", errors="replace")))
cong_all = list(csv.DictReader(open(R/"congestion.csv", encoding="cp949", errors="replace")))
link = list(csv.DictReader(open(R/"link_2025_parsed.csv", encoding="utf-8")))
evd  = list(csv.DictReader(open(R/"link_2025_eventdays.csv", encoding="utf-8")))
print(f"  입출차      {len(inout):,} 행  = 차량 1대의 1회 주차 (2024-07 한 달)")
print(f"  혼잡도      {len(cong_all):,} 행  = 구역 1곳의 1회 관측 (2025~2026)")
print(f"    이 중 2025년 {sum(1 for r in cong_all if r['등록일'].startswith('2025')):,} 행")
print(f"  연계 API    {len(link):,} 행  = 1시간 1칸 (2025 전체 8,760시간 중 응답분)")
print(f"  공연일      {len(evd):,} 행  = 날짜 1일")
print()

print("── 화면에 나오는 숫자 대조 ─────────────────────────────────")
# 공연일 / 1만+
chk("2025 공연일 수", len(evd), D["summary"]["showDays2025"], "일")
chk("관람객 1만 이상인 날", sum(1 for r in evd if int(r["aud"]) >= 10000), D["summary"]["bigDays2025"], "일")

# 공연일 목록(evd)은 연계 API 파싱본(link)의 일 단위 접기다. 그 파생이 재현되는지 본다.
dayaud = collections.defaultdict(int)
for r in link:
    if r["name"].strip() and int(r["aud"] or 0) > 0:
        dayaud[r["ts"][:10]] = max(dayaud[r["ts"][:10]], int(r["aud"]))
chk("공연일 목록 재현 — 날짜", len(set(dayaud) ^ {r["ts"] for r in evd}), 0, "일 차이")
chk("공연일 목록 재현 — 관람객수",
    sum(1 for r in evd if dayaud.get(r["ts"]) != int(r["aud"])), 0, "건 불일치")
print(f"    → 공연일 목록 {len(evd)}일은 파싱본 {len(link):,}행에서 그대로 다시 접힌다 (공연명 대표값만 별개)")

# 체류
pair = [r for r in inout if (r["입차일시"] or "").strip() and (r["출차일시"] or "").strip()]
st = []
for r in pair:
    d = (dt.datetime.strptime(r["출차일시"].strip(), "%Y-%m-%d %H:%M")
         - dt.datetime.strptime(r["입차일시"].strip(), "%Y-%m-%d %H:%M")).total_seconds()/60
    if 0 < d < 1440: st.append(d)
chk("체류 중앙값", round(statistics.median(st)), D["stay"]["medianMin"], "분")
chk("체류 표본", len(st), D["stay"]["n"], "건")
print(f"    (입출차 {len(inout):,}행 중 입·출차 시각이 모두 있고 0<체류<24h 인 {len(st):,}행만. "
      f"제외 {len(inout)-len(st):,}행)")

# 혼잡도 구간 (09~17시)
ev = {r["ts"]: int(r["aud"]) for r in evd}
def lab(a):
    return ("공연 없음" if a == 0 else "5천 명 미만" if a < 5000 else "5천~1만 명" if a < 10000
            else "1만~1.5만 명" if a < 15000 else "1.5만 명 이상")
day = collections.defaultdict(collections.Counter); dset = collections.defaultdict(set)
for r in cong_all:
    if not r["등록일"].startswith("2025"): continue
    if not (9 <= int(r["등록시간"][:2]) < 17): continue
    L = lab(ev.get(r["등록일"], 0)); day[L][r["혼잡도"]] += 1; dset[L].add(r["등록일"])
for b in D["buckets"]:
    c = day[b["label"]]; t = sum(c.values())
    chk(f"'{b['label']}' 만차 비율", round(c["만차"]/t*100), b["fullRate"], "%")
    chk(f"'{b['label']}' 관측/일수", f"{t}건 {len(dset[b['label']])}일", f"{b['n']}건 {b['days']}일")

# 구역
z = collections.defaultdict(collections.Counter)
for r in cong_all:
    if not r["등록일"].startswith("2025"): continue
    if ev.get(r["등록일"], 0) >= 10000 and 9 <= int(r["등록시간"][:2]) < 17:
        z[r["주차구역"]][r["혼잡도"]] += 1
zz = sorted(((k, round(c["만차"]/sum(c.values())*100), sum(c.values()))
             for k, c in z.items() if sum(c.values()) >= 10), key=lambda x: -x[1])
chk("구역 최고 만차", f"{zz[0][0]} {zz[0][1]}%", f"{D['zones'][0]['zone']} {D['zones'][0]['fullRate']}%")
chk("구역 최저 만차", f"{zz[-1][0]} {zz[-1][1]}%", f"{D['zones'][-1]['zone']} {D['zones'][-1]['fullRate']}%")
chk("구역 격차", zz[0][1]-zz[-1][1], D["summary"]["zoneGap"], "%p")

# 동시 관측 — 같은 날 같은 '분'에 여러 구역을 함께 쟀는가
sy = collections.defaultdict(dict)
for r in cong_all:
    if not r["등록일"].startswith("2025"): continue
    if ev.get(r["등록일"], 0) >= 10000 and 9 <= int(r["등록시간"][:2]) < 17:
        sy[(r["등록일"], r["등록시간"][:5])][r["주차구역"]] = r["혼잡도"]
mu = [v for v in sy.values() if len(v) >= 3]
mx = [v for v in mu if any(x == "만차" for x in v.values()) and any(x != "만차" for x in v.values())]
S = D["zoneSync"]
chk("3구역 이상 동시 관측 묶음", len(mu), S["multi"], "묶음")
chk("그중 만차·여유 공존", len(mx), S["mixed"], "묶음")
pr = [(v[S["hi"]], v[S["lo"]]) for v in sy.values() if S["hi"] in v and S["lo"] in v]
chk(f"{S['hi']}·{S['lo']} 동시 관측", len(pr), S["pairN"], "번")
print(f"    → 두 구역을 직접 짝지어 비교하기엔 {S['pairN']}번뿐. 49%p 는 짝비교가 아니라 같은 조건 집계값이다")

# 기관 홈페이지 참고표 — 원본 파일과 data.json 이 같은지
ref = [r for r in csv.DictReader(
         l for l in open(R/"zone_reference.csv", encoding="utf-8") if not l.startswith("#"))]
chk("공식 안내 참고표 행수", len(ref), len(D["zoneRef"]), "행")
chk("참고표 면수 합계", sum(int(r["spaces"]) for r in ref),
    sum(r["spaces"] for r in D["zoneRef"]), "면")
known = {z for r in ref for z in r["zones"].split("\u00b7")}
missing = sorted({z["zone"] for z in D["zones"]} - known)
chk("안내에 없는 구역", ",".join(missing), "P10,P8,P9")   # 화면에 그렇게 적었다
hi_zone = D["zones"][0]["zone"]
chk("가장 많이 찬 구역이 안내 밖인가", hi_zone not in known, True)
print(f"    → 혼잡도 데이터의 구역 중 공식 주차 안내에 없는 곳: {', '.join(missing)}")

# 출차 상한
o5 = collections.Counter()
for r in inout:
    o = (r["출차일시"] or "").strip()
    if o:
        t = dt.datetime.strptime(o, "%Y-%m-%d %H:%M"); o5[t.replace(minute=t.minute//5*5)] += 1
best = []; gaps = 0
for d in ["2024-07-12","2024-07-13","2024-07-14","2024-07-20","2024-07-21","2024-07-27","2024-07-28"]:
    bb = sorted((t, c) for t, c in o5.items() if t.strftime("%Y-%m-%d") == d)
    v = [c for _, c in bb]; ts = [t for t, _ in bb]
    # 출차 0대인 5분 칸은 원본에 행이 없다. 연속된 30분 창만 센다.
    win = [sum(v[i:i+6])/6 for i in range(len(v)-5)
           if (ts[i+5] - ts[i]).total_seconds() == 25*60]
    best.append((round(max(win)/5, 1), d))
    gaps += sum(1 for a, b2 in zip(ts, ts[1:]) if (b2 - a).total_seconds() != 300)
best.sort(reverse=True)
chk("출차 처리율 상한 (30분 지속)", best[0][0], D["exit"]["observedCapPerMin"], " 대/분")
print(f"    5분 칸이 끊긴 곳 {gaps}군데 — 전부 새벽이고 그 칸은 출차 0대라 행이 없다. "
      f"연속된 30분 창만 써서 센 값이다")
chk("상한 수준에 닿은 날", sum(1 for v, _ in best if v >= best[0][0]*0.95), D["capDays"]["atCap"], "일")
chk("7월 공연일", len(best), D["capDays"]["eventDays"], "일")
print(f"    1위 {best[0][1]} {best[0][0]}/분 · 2위 {best[1][1]} {best[1][0]}/분 — 연이은 이틀이라 서로 독립이라고 보지 않는다")
print(f"    나머지 5일은 {', '.join(str(v) for v, _ in best[2:])} 대/분")

# 출차 파도 — 상한 절반 이상이 끊기지 않고 이어진 가장 긴 구간을 따로 센다
for g in D["exit"]["surge"]:
    d = g["date"]
    b = sorted((t, c) for t, c in o5.items() if t.strftime("%Y-%m-%d") == d and t.hour >= 17)
    thr, runs, cur = D["exit"]["observedCapPerMin"] * 2.5, [], []
    for t, c in b:
        if c >= thr:
            if cur and (t - cur[-1][0]).total_seconds() > 300: runs.append(cur); cur = []
            cur.append((t, c))
        elif cur:
            runs.append(cur); cur = []
    if cur: runs.append(cur)
    run = max(runs, key=len)
    chk(f"{d} 몰린 시간", len(run) * 5, g["minutes"], "분")
    chk(f"{d} 그동안 나간 차", sum(c for _, c in run), g["cars"], "대")
    chk(f"{d} 몰리기 시작", run[0][0].strftime("%H:%M"), g["from"])
print("    파도가 끝난 뒤 30분은 " + " · ".join(f"{g['afterPerMin']}대/분" for g in D["exit"]["surge"])
      + f" — 상한 {D['exit']['observedCapPerMin']}대/분보다 한참 아래다 (대기열 자체는 재지 않았다)")

print(f"\n{'─'*60}\n  통과 {ok} / 불일치 {fail}")
json.dump({"checks": ok + fail, "passed": ok, "failed": fail},
          open(pathlib.Path(__file__).parent / "data/verify.json", "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
raise SystemExit(1 if fail else 0)
