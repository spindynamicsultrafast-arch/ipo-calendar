"""공모주 수집기 — DART 주 출처 판 (2026-12-11).

값은 전부 OpenDART(공시)에서 받는다. 38커뮤니케이션은 백업·검증용:
  - 매번 같이 읽어 같은 칸을 대조하고, 다르면 경고 (화면엔 DART 값)
  - DART 에 아직 없는 칸(상장일: 증권발행실적보고서가 상장 약 7일 전에야 나옴)만 38 값으로 채우고 표시
  - 38 이 깨지거나 막혀도 수집은 계속
KIND(거래소)는 쓰지 않는다. 상장일도 DART 증권발행실적보고서에 있다.

사용:
  python collect_dart.py                 # data/ipos.json, data/history.json, calendar.html 갱신
  python collect_dart.py --out DIR       # 시험 운전: DIR 에만 씀 (지금 시스템은 안 건드림)
"""
import datetime as dt
import gzip
import json
import os
import re
import shutil
import sys
import time
import zipfile

import collect as c  # 38 읽기(parse_detail 등)·DART 호출·등급·성적표는 기존 것을 그대로 씀
import dart_parse as P

HERE = os.path.dirname(os.path.abspath(__file__))
VIEW = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo="
LAT = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "에이 비 씨 디 이 에프 지 에이치 아이 제이 케이 엘 엠 엔 오 피 큐 알 에스 티 유 브이 더블유 엑스 와이 지".split()))
ALIAS = {"엔에이치": "NH", "케이비": "KB", "아이비케이": "IBK", "디비": "DB", "에스케이": "SK", "비엔케이": "BNK",
         "아이엠": "iM", "유진증권": "유진투자증권"}  # DART 인수인 이름 -> 흔히 쓰는 이름 (카톡 방 나누기가 이 이름으로 맞춤)


def ymd8(d):
    return d.strftime("%Y%m%d")


def keys(name):
    """이름 -> 비교용 키들 (지금 이름, 옛 이름). 영문은 한글 읽기로 (DART 'HD현대' vs 38 '에이치디현대')."""
    out = []
    for x in [name] + re.findall(r"\(구[.,]\s?([^)]+)\)", name):
        x = re.sub(r"\(.*?\)|주식회사|㈜|\s", "", x).upper()
        out.append("".join(LAT.get(ch, ch) for ch in x))
    return out


def same_name(a, b):
    ka, kb = keys(a), keys(b)
    return any(x == y or (min(len(x), len(y)) >= 2 and (x.startswith(y) or y.startswith(x))) for x in ka for y in kb)


def broker(x):
    x = re.sub(r"주식회사|\(주\)|㈜|\s", "", x)
    for k, v in ALIAS.items():
        x = x.replace(k, v)
    return x


def dart_ok(r, what):
    """DART 응답 점검. 000 정상, 013 결과 없음. 그 밖(키 무효·한도 초과)은 수집 실패로 멈춤 -> GitHub 실패 메일."""
    if r.get("status") not in ("000", "013"):
        sys.exit(f"DART 오류 ({what}): {r.get('status')} {r.get('message')}")
    return r


def filings(**q):
    out, page = [], 1
    while True:
        r = dart_ok(c.dart("list.json", page_no=page, page_count=100, **q), "list")
        out += r.get("list", [])
        if page >= int(r.get("total_page") or 1):
            return out
        page += 1


def universe(today, extra=()):
    """최근 180일 증권신고서(지분증권 C001, 해외기업 증권예탁증권 C005)를 낸 회사 corp_code -> 이름. DART 는 회사 지정 없이 3개월씩만 됨."""
    out = {}
    for lo, hi in ((today - dt.timedelta(days=178), today - dt.timedelta(days=89)), (today - dt.timedelta(days=89), today)):
        for ty in ("C001", "C005"):
            for x in filings(bgn_de=ymd8(lo), end_de=ymd8(hi), pblntf_detail_ty=ty):
                out.setdefault(x["corp_code"], x["corp_name"])
    for code, name in extra:
        out.setdefault(code, name)
    return out


def docs_cache():
    cache = {}

    # 공시 원문은 접수번호별로 안 바뀜: 디스크에 남겨 GitHub(actions/cache)에서 매일 다시 받지 않음
    # (2026-12-11 첫 실행: 해외 러너에서 원문 받기가 PC 1분 대비 12~89분)
    os.makedirs(".doccache", exist_ok=True)

    def doc(no):
        if no not in cache:
            f = f".doccache/{no}.txt.gz"
            if os.path.exists(f):
                cache[no] = gzip.open(f, "rt", encoding="utf-8").read()
            else:
                try:
                    cache[no] = c.dart_doc(no)
                except zipfile.BadZipFile:  # 당일 접수 공시는 원문이 늦게 올라옴 (DART 014). 이번엔 건너뛰고 다음 실행에 받음
                    cache[no] = ""
                    return ""
                with gzip.open(f, "wt", encoding="utf-8") as w:
                    w.write(cache[no])
                time.sleep(0.2)
        return cache[no]
    return doc


def build(code, name, today, doc):
    """회사 하나 -> 기록 (공모주 아니면 None)."""
    if "스팩" in name or "기업인수목적" in name:  # 달력에 안 씀 (지금 시스템도 render 에서 뺌)
        return None
    e = dart_ok(c.dart("estkRs.json", corp_code=code, bgn_de=ymd8(today - dt.timedelta(days=365)),
                       end_de=ymd8(today + dt.timedelta(days=1))), "estkRs")
    grp = {g["title"]: g["list"] for g in e.get("group", [])}
    gen = max(grp.get("일반사항", []), key=lambda x: x["rcept_no"], default=None)
    kinds = grp.get("증권의종류", [])
    if kinds and not any("일반공모" in (k.get("slmthn") or "") for k in kinds):  # 주주배정·3자배정
        return None
    lst = filings(corp_code=code, bgn_de=ymd8(today - dt.timedelta(days=365)), end_de=ymd8(today), pblntf_ty="C")
    pick = lambda k: sorted((x["rcept_no"] for x in lst if k in x["report_nm"]), reverse=True)
    reg = sorted((x["rcept_no"] for x in lst if "증권신고서" in x["report_nm"] and "첨부" not in x["report_nm"]), reverse=True)  # [첨부추가]는 본문 아님
    conf, pros, perf = pick("발행조건확정"), pick("투자설명서"), pick("증권발행실적보고서")
    if not reg:
        return None
    if gen and gen.get("corp_cls") not in ("E", "N") and not (perf and P.listing(doc(perf[0]))):
        return None  # E 비상장·N 코넥스만. 상장사 유상증자는 뺌. corp_cls 는 지금 상태라 막 상장한 공모주는 K/Y -> 실적보고서 '상장일' 로 가림
    rec = {"name": name, "corp_code": code, "no": code, "source": VIEW + (perf or conf or pros or reg)[0]}
    main_docs = [doc(no) for no in (pros[:2] + reg[:1])]  # 최신 투자설명서·신고서: 희망가·수요예측·증거금
    if gen:
        sbd, pymd = c.dates_in(gen.get("sbd")), c.dates_in(gen.get("pymd"))
        rec["sub_start"], rec["sub_end"] = (sbd[0], sbd[-1]) if sbd else (None, None)
        rec["pay"] = pymd[0] if pymd else None
        last = gen["rcept_no"]
        uw = [(x.get("actsen") or "", broker(x["actnmn"])) for x in grp.get("인수인정보", []) if x["rcept_no"] == last]
        uw.sort(key=lambda a: (0 if "대표" in a[0] else 1 if "공동" in a[0] else 2))
        rec["underwriter"] = ",".join(dict.fromkeys(n for _, n in uw)) or None  # 대표 -> 공동 -> 인수단 순
    if not rec.get("sub_start"):  # 외국회사(증권예탁증권): API 항목이 빔 -> 원문
        for t in main_docs:
            (s0, s1), p = P.sub_pay(t)
            if s0:
                rec["sub_start"], rec["sub_end"], rec["pay"] = s0, s1, p
                break
    if not rec.get("underwriter"):
        rec["underwriter"] = ",".join(broker(u) for u in P.lead_managers(" ".join(main_docs[:1]))) or None
    if not rec.get("sub_end"):
        return None
    rec["refund"] = rec["pay"]  # 38 3년치 266종목 전부 환불일 = 납입일
    # 정정 신고서는 앞머리 '정정 전/후' 표에 옛 값이 먼저 나옴 (씨아이에스케미칼 2026-11: 5,400~6,800 -> 5,000~6,000) -> 가장 많이 나온 값
    rec["band_low"], rec["band_high"] = next((b for t in main_docs if (b := P.band(t))[0]), (None, None))
    ok = lambda v: v[1] < rec["sub_start"] and (dt.date.fromisoformat(rec["sub_start"]) - dt.date.fromisoformat(v[1])).days <= 20
    texts = main_docs + [doc(no) for no in conf[:1]]
    rec["demand_start"], rec["demand_end"] = next((v for t in texts for v in P.demand(t) if ok(v)), (None, None))
    rec["deposit_pct"] = next((v for t in main_docs if (v := P.deposit_pct(t))), None) or 50
    rec["min_shares"] = next((v for t in main_docs if (v := P.min_shares(t))), None) or 10
    rec["price"] = rec["inst_ratio"] = rec["lockup_pct"] = None
    if conf:
        cdocs = [doc(no) for no in conf] + [doc(no) for no in pros if no > conf[-1]]
        rec["price"] = next((v for t in cdocs if (v := P.price(t))), None)
        rec["inst_ratio"], rec["lockup_pct"] = P.inst_lockup(cdocs)
    rec["listing"] = rec["sector"] = rec["retail_ratio"] = None
    if perf:
        t = doc(perf[0])
        rec["listing"], rec["sector"], rec["retail_ratio"] = P.listing(t), P.sector(t), P.retail_ratio(t)
    wd = pick("철회신고서")
    rec["status"] = "철회" if wd and wd[0] > reg[0] else "확정" if rec["price"] else "예정"  # 철회 뒤 다시 낸 신고서가 있으면 살아 있음
    rec["dart"] = "ok"
    rec["fetched_at"] = dt.datetime.now().isoformat(timespec="seconds")
    return rec


# ---------- 38 백업·검증 ----------

def read38(keep_from):
    """38 목록·상세 -> [기록]. 실패하면 None (수집은 계속)."""
    try:
        rows = c.list_rows(c.get(f"{c.BASE}/html/fund/index.htm?o=k"))
        out = []
        for no, name in rows:
            r = c.parse_detail(c.get(f"{c.BASE}/html/fund/?o=v&no={no}"))
            time.sleep(0.5)
            if r["sub_end"] and r["sub_end"] >= keep_from:
                out.append({**r, "name": name, "no38": no})
        return out if rows else None
    except Exception as e:  # noqa: BLE001
        print("38 읽기 실패:", e)
        return None


FILL = ("demand_start", "demand_end", "sub_start", "sub_end", "pay", "refund", "price", "band_low", "band_high",
        "inst_ratio", "lockup_pct", "retail_ratio", "underwriter")


def compare38(recs, r38s, today):
    """DART 기록과 38 을 짝지어 다른 칸 경고. DART 에 없는 칸(상장일)은 38 값으로 채움. -> 경고 문구들."""
    warns = []
    if r38s is None:
        return ["38 이 안 돼서 교차검증 실패 (수집은 DART 로 정상)"]
    eq = lambda a, b: a == b if not isinstance(a, float) or not isinstance(b, float) else abs(a - b) < 0.011
    used = set()
    for rec in recs.values():
        cand = [x for x in r38s if same_name(rec["name"], x["name"])]
        m = [x for x in cand if x["sub_start"] == rec["sub_start"]] or cand
        if len(m) != 1:
            continue
        x = m[0]
        used.add(x["no38"])
        if not rec.get("listing") and x.get("listing"):
            rec["listing"], rec["listing_src"] = x["listing"], "38"
        # DART 에 아직 없는 칸은 38 로 (없는 것보다 낫다). 예: 당일 확정 공시 원문이 늦게 올라옴, DART 가 막힘
        filled = [k for k in FILL if rec.get(k) is None and x.get(k) is not None]
        for k in filled:
            rec[k] = x[k]
        if rec["status"] == "철회":
            continue
        if rec.get("price") and rec["status"] == "예정":
            rec["status"] = "확정"
        if set(filled) & {"price", "inst_ratio", "lockup_pct"}:
            warns.append(f"{rec['name']}: DART 에 아직 없어 38 값으로 채움 ({', '.join(filled)})")
        diffs = []
        for k in ("sub_start", "sub_end", "pay", "listing", "price", "band_low", "band_high", "inst_ratio", "lockup_pct"):
            a, b = rec.get(k), x.get(k)
            if k == "listing" and rec.get("listing_src") == "38" or k in filled:
                continue
            if a is not None and b is not None and not eq(a, b):
                diffs.append(f"{k} DART {a} / 38 {b}")
        if rec.get("underwriter") and x.get("underwriter") and {broker(u) for u in rec["underwriter"].split(",")} < {broker(u) for u in x["underwriter"].split(",")}:
            diffs.append(f"주간사 DART {rec['underwriter']} / 38 {x['underwriter']}")
        if diffs:
            rec["dart"] = "38_diff:" + "; ".join(diffs)
            warns.append(f"{rec['name']}: 38 과 다름 ({'; '.join(diffs)}) — 원문 확인")
    for x in r38s:
        if x["no38"] not in used and "스팩" not in x["name"] and x["sub_end"] >= today.isoformat():
            recs["38-" + x["no38"]] = {**x, "no": "38-" + x["no38"], "source": f"{c.BASE}/html/fund/?o=v&no={x['no38']}"}
            warns.append(f"38 엔 있는데 DART 에서 못 찾음, 38 값으로 넣음: {x['name']} (청약 {x['sub_start']})")
    return warns


# ---------- 성적표 (상장 첫날 시가·종가) ----------

def seed_history(path, today):
    """처음 한 번: 기존 data/history.json(38 번호 키)을 corp_code 키로 옮김. 종목코드로 잇는다."""
    old = json.load(open(os.path.join(c.DATA, "history.json"), encoding="utf-8"))
    import io
    import urllib.request
    import zipfile
    raw = urllib.request.urlopen("https://opendart.fss.or.kr/api/corpCode.xml?crtfc_key=" + os.environ["DART_API_KEY"], timeout=120).read()
    x = zipfile.ZipFile(io.BytesIO(raw))
    x = x.read(x.namelist()[0]).decode("utf-8")
    by_stock = {s: cc for cc, s in re.findall(r"<corp_code>(\d+)</corp_code>.*?<stock_code>\s*(\w*)\s*</stock_code>", x, flags=re.S) if s}
    out = {}
    for r in old.values():
        cc = by_stock.get(r.get("code") or "")
        if cc:
            out[cc] = {**r, "no": cc, "corp_code": cc}
        else:
            print("성적표 옮기기: 종목코드로 못 찾음", r["name"], r.get("code"))
    json.dump(out, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return out


def update_history(path, recs, today):
    """상장한 종목: 첫날 봉(장 끝난 뒤) 받아 성적표 장부에 넣음. 한 번 받으면 다시 안 받음 (수정주가 금지)."""
    hist = json.load(open(path, encoding="utf-8"))
    done = (dt.datetime.now(dt.timezone(dt.timedelta(hours=9))) - dt.timedelta(hours=16)).date().isoformat()
    for code, rec in recs.items():
        if rec["status"] == "철회" or not rec.get("listing") or rec["listing"] > done or hist.get(code, {}).get("ohlc"):
            continue
        try:  # 38 로 넣은 종목(38-...)·DART 막힘은 건너뜀, 다음 수집 때 다시
            stock = "" if code.startswith("38-") else (c.dart("company.json", corp_code=code).get("stock_code") or "").strip()
            o = stock and c.ohlc(stock, rec["listing"])
        except Exception as e:  # noqa: BLE001
            print("첫날 가격 못 받음:", rec["name"], e)
            continue
        if o:
            hist[code] = {**rec, "code": stock, "ohlc": o}
    json.dump(hist, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return {k: r for k, r in hist.items() if (r.get("listing") or "").startswith(str(today.year))}


def mark_postponed(old, recs):
    """청약일이 뒤로 밀리면 처음 청약일을 postponed_from 에 남김 (달력이 옛 날짜에 '연기' 표시).
    없으면 정정신고서로 밀린 종목이 이번 주에서 그냥 사라져 수집 오류와 구분이 안 됨 (2026-12-16 피지티)."""
    for k, r in recs.items():
        o = old.get(k, {})
        pf = o.get("postponed_from") or o.get("sub_start")
        if pf and pf < r["sub_start"] and r.get("status") != "철회":
            r["postponed_from"] = pf


def render(recs, warnings, path):
    """calendar.html 의 <script id="ipo-data"> 블록 교체 (collect.render 와 같은 모양, 출력 위치만 지정)."""
    keys = ("name", "sub_start", "sub_end", "refund", "listing", "price", "band_low", "band_high",
            "inst_ratio", "lockup_pct", "retail_ratio", "underwriter", "sector", "dart", "source", "ohlc", "deposit_pct", "min_shares", "postponed_from")
    items = [{**{k: r.get(k) for k in keys}, "grade": c.grade(r),
              **({"refund": None, "listing": None} if r.get("status") == "철회" else {})}
             for r in sorted(recs.values(), key=lambda r: r["sub_start"]) if "스팩" not in r["name"]]
    blob = json.dumps({"generated_at": dt.datetime.now().isoformat(timespec="minutes"), "items": items,
                       "warnings": list(warnings)}, ensure_ascii=False).replace("</", "<\\/")
    html = open(path, encoding="utf-8").read()
    html = re.sub(r'(<script id="ipo-data" type="application/json">).*?(</script>)',
                  lambda m: m.group(1) + blob + m.group(2), html, count=1, flags=re.S)
    open(path, "w", encoding="utf-8").write(html)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    c.load_env()
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else None
    data = out or c.DATA
    os.makedirs(data, exist_ok=True)
    cal = os.path.join(out, "calendar.html") if out else os.path.join(HERE, "calendar.html")
    if out:
        shutil.copy(os.path.join(HERE, "calendar.html"), cal)
    today = dt.date.today()
    keep_from = (today - dt.timedelta(days=14)).isoformat()
    path = os.path.join(data, "ipos.json")
    old = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}

    doc = docs_cache()
    recs, dart_down = {}, None
    try:
        uni = universe(today, [(k, r["name"]) for k, r in old.items() if r.get("corp_code") == k])
    except (Exception, SystemExit) as e:  # noqa: BLE001 DART 가 막힘: 지난 DART 기록 + 38 로 채움 (없는 것보다 낫다)
        dart_down = str(e)
        uni = {}
        recs = {k: r for k, r in old.items() if r["sub_end"] >= keep_from and not k.startswith("38-")}
    for code, name in uni.items():
        try:
            r = build(code, name, today, doc)
        except SystemExit:
            raise
        except Exception as e:  # noqa: BLE001 한 회사 원문이 안 열려도 나머지는 감. 지난 기록이 있으면 그걸로
            print("DART 실패:", name, e)
            r = old.get(code)
        if r and r["sub_end"] >= keep_from:
            recs[code] = r
    r38s = read38(keep_from)
    if not recs and not dart_down:
        sys.exit("DART 에서 공모주를 하나도 못 찾음 (목록 조회 이상 의심)")
    if dart_down and r38s is None:  # 둘 다 막힘: 지난 값 그대로 두고 경고만
        warns = [f"DART 도 38 도 안 돼서 교차검증 실패, 지난 값 유지 ({dart_down[:80]})"]
    elif dart_down:
        warns = [f"DART 가 안 돼서 38 로 우회해서 가져옴, 교차검증 실패 ({dart_down[:80]})"] + compare38(recs, r38s, today)
    else:
        warns = compare38(recs, r38s, today)
    if r38s is None:  # 38 이 막힘: 지난번 38 로 채운 칸(상장일 등)은 그대로 둠
        for k, r in recs.items():
            for f in FILL + ("listing", "listing_src"):
                if r.get(f) is None and old.get(k, {}).get(f) is not None:
                    r[f] = old[k][f]
    for r in recs.values():  # 값 자체 점검
        if r["status"] == "철회":
            continue
        if r.get("lockup_pct") is not None and not 0 <= r["lockup_pct"] <= 100:
            warns.append(f"{r['name']}: 확약 {r['lockup_pct']}% 범위 밖 — 파서 확인")
        if r.get("price") and r.get("band_low") and not r["band_low"] * 0.5 <= r["price"] <= r["band_high"] * 1.5:
            warns.append(f"{r['name']}: 공모가 {r['price']:,.0f} 가 희망가 {r['band_low']:,.0f}~{r['band_high']:,.0f} 와 동떨어짐 — 파서 확인")
        seq = [r.get(k) for k in ("demand_end", "sub_start", "sub_end", "pay", "listing") if r.get(k)]
        if seq != sorted(seq):
            warns.append(f"{r['name']}: 날짜 순서 이상 {seq}")
        if r.get("price") and r.get("inst_ratio") is None and r["sub_start"] <= (today + dt.timedelta(days=1)).isoformat():
            warns.append(f"{r['name']}: 공모가는 확정인데 기관경쟁률·확약을 원문에서 못 읽음 — 파서 확인")

    mark_postponed(old, recs)
    changes = c.diff(old, recs)
    json.dump(recs, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if changes:
        with open(os.path.join(data, "changes.log"), "a", encoding="utf-8") as fp:
            for x in changes:
                fp.write(f"{dt.datetime.now():%Y-%m-%d %H:%M} {x}\n")
    hpath = os.path.join(data, "history_dart.json")
    if not os.path.exists(hpath):
        seed_history(hpath, today)
    hist = update_history(hpath, recs, today)
    open(os.path.join(data, "out_of_sample.md"), "w", encoding="utf-8").write(c.oos_md(hist))
    for k, r in recs.items():
        r["ohlc"] = hist.get(k, {}).get("ohlc")
    render({**hist, **recs}, warns, cal)

    s = lambda v: "-" if v is None else v
    for r in sorted(recs.values(), key=lambda r: r["sub_start"]):
        print(f"{r['sub_start']}~{r['sub_end'][5:]} 환불 {s(r['refund'])} 상장 {s(r['listing'])}{'(38)' if r.get('listing_src') else ''} "
              f"[{r['status']}] {r['name']} 기관 {s(r['inst_ratio'])}:1 확약 {s(r['lockup_pct'])}% 등급 {c.grade(r)}")
    print(f"\n{len(recs)}종목, 변경 {len(changes)}건")
    for w in warns:
        print(" !", w)


if __name__ == "__main__":
    main()
