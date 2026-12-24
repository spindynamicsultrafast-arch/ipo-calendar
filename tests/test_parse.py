"""상세 페이지 파서 회귀 체크. 실행: python tests/test_parse.py"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from collect import diff, parse_detail  # noqa: E402

r = parse_detail(open(os.path.join(HERE, "fixtures", "38_2334.html"), encoding="utf-8").read())
assert (r["sub_start"], r["sub_end"]) == ("2026-11-10", "2026-11-11"), r
assert (r["demand_start"], r["demand_end"]) == ("2026-11-02", "2026-11-06"), r
assert r["pay"] == r["refund"] == "2026-11-13", r
assert r["listing"] == "2026-11-20", r
assert r["price"] == 5700 and (r["band_low"], r["band_high"]) == (4700, 5700), r
assert r["inst_ratio"] == 1051.38 and r["lockup_pct"] == 4.16, r
assert r["retail_ratio"] == 1851.14, r
assert r["status"] == "확정", r
assert r["code"] == "271160", r
assert (r["deposit_pct"], r["min_shares"]) == (50, 10), r

assert diff({"1": {"name": "A", "refund": "2026-11-13"}}, {"1": {"name": "A", "refund": "2026-11-14"}}) \
    == ["A refund: 2026-11-13 -> 2026-11-14"]
print("ok")

import collect  # noqa: E402
from collect import grade  # noqa: E402
assert grade(r) == "B"  # 1051:1, 상단, 확약 4.16% < 5
assert grade({**r, "lockup_pct": 6.0}) == "A"
assert grade({**r, "price": 5000.0}) == "C"  # 밴드 안 (4700~5700)
assert grade({**r, "price": 4000.0, "listing": "2027-01-05"}) == "C+"  # 하단 4700 미만
assert grade({**r, "price": 4000.0, "listing": None}) == "C+"  # 상장일 미정
assert grade({**r, "price": 4000.0, "listing": collect.BACKTEST_END}) == "C+"  # 규칙을 만든 날 상장(제논)부터
assert grade({**r, "price": 4000.0, "listing": "2026-12-23"}) == "C"  # 그 전 상장: 안 고침
assert grade({**r, "inst_ratio": None}) is None
print("grade ok")

import collect  # noqa: E402
collect.dart = lambda *a, **k: {"status": "000", "group": [{"title": "일반사항", "list": [
    {"rcept_no": "1", "sbd": "2026년 11월 20일 ~ 2026년 11월 21일", "pymd": "2026년 11월 25일"}]}]}
x = {"name": "A", "sub_start": "2026-11-19", "sub_end": "2026-11-20", "pay": "2026-11-25"}
assert collect.dart_check(x, {"A": "c"}) == "dart_fixed:청약 38=2026-11-19~2026-11-20", x
assert (x["sub_start"], x["sub_end"], x["pay"]) == ("2026-11-20", "2026-11-21", "2026-11-25"), x
assert collect.dart_check(x, {"A": "c"}) == "ok"
print("dart ok")

y = {"name": "A", "sub_start": "2026-11-20", "sub_end": "2026-11-21", "pay": "2026-11-24", "refund": "2026-11-24"}
assert collect.dart_check(y, {"A": "c"}) == "dart_fixed:납입 38=2026-11-24", y
assert (y["pay"], y["refund"]) == ("2026-11-25", "2026-11-25"), y  # 환불일도 같이
collect.dart = lambda *a, **k: {"status": "000", "group": [{"title": "일반사항", "list": [
    {"rcept_no": "1", "sbd": "2026년 11월 20일", "pymd": "2026년 11월 25일"}]}]}
z = {"name": "A", "sub_start": "2026-11-20", "sub_end": "2026-11-21", "pay": "2026-11-25", "refund": "2026-11-25"}
assert collect.dart_check(z, {"A": "c"}) == "ok" and z["sub_end"] == "2026-11-21", z  # 날짜 하나면 안 건드림
print("dart edge ok")

import json  # noqa: E402
cur = json.load(open(collect.os.path.join(collect.DATA, "ipos.json"), encoding="utf-8"))
assert collect.dead_fields(cur, "2026-11-15") == [], collect.dead_fields(cur, "2026-11-15")  # 실데이터는 통과
broken = {no: {**r, "inst_ratio": None} for no, r in cur.items()}
assert collect.dead_fields(broken, "2026-11-15") == ["inst_ratio"]
one = dict(cur); k = next(no for no, r in cur.items() if r["price"]); one[k] = {**cur[k], "inst_ratio": None}
assert collect.dead_fields(one, "2026-11-15") == []  # 한 종목만 빈 건 정상
print("fields ok")

# 철회: 목록에서 사라진 종목은 철회신고서가 있을 때만 '철회' 로 남김
collect.dart = lambda *a, **k: {"status": "000", "list": [{"report_nm": "철회신고서"}]}
old = {"1": {"name": "A", "sub_end": "2026-11-19", "status": "예정"},   # 사라짐 + 철회신고서
       "2": {"name": "B", "sub_end": "2026-11-19", "status": "예정"},   # 사라졌지만 DART 에 없는 회사
       "3": {"name": "A", "sub_end": "2026-10-01", "status": "예정"},   # 오래돼서 빠진 것
       "4": {"name": "B", "sub_end": "2026-11-19", "status": "철회"},   # 이미 철회로 찍힘 -> 조회 없이 유지
       "5": {"name": "A", "sub_end": "2026-11-19", "status": "예정"}}   # 목록에 그대로 있음
new = {"5": {"name": "A", "sub_end": "2026-11-19", "status": "확정"}}
collect.carry_withdrawn(old, new, "2026-11-03", {"A": "c"})
assert {no: r["status"] for no, r in new.items()} == {"5": "확정", "1": "철회", "4": "철회"}, new
assert grade(new["1"]) == "철회"
print("withdrawn ok")

# 표본 밖 기록: 백테스트 이후 상장 + 등급 있는 것만
g = {"price": 10000.0, "band_high": 10000.0, "inst_ratio": 900.0, "lockup_pct": 6.0}
import datetime as _dt  # noqa: E402  날짜는 BACKTEST_END 기준 (기준일을 옮겨도 테스트가 따라감)
_d = lambda n: (_dt.date.fromisoformat(collect.BACKTEST_END) + _dt.timedelta(days=n)).isoformat()
md = collect.oos_md({"1": {**g, "name": "새것", "listing": _d(4), "ohlc": {"o": 15000, "c": 8000}},
                     "2": {**g, "name": "옛것", "listing": _d(0), "ohlc": {"o": 15000, "c": 8000}},
                     "3": {**g, "name": "장중", "listing": _d(6), "ohlc": None},
                     "4": {**g, "name": "할인", "listing": _d(5), "price": 8000.0, "band_low": 9000.0, "inst_ratio": 60.0, "ohlc": {"o": 16000, "c": 12000}}})
assert f"| {_d(4)} | 새것 | A | 900:1 | 6.00% | +50.0% | -20.0% |" in md and "| A | 1 | 0 | +50.0% | -20.0% |" in md, md
assert "| C+ | 1 | 0 | +100.0% | +50.0% |" in md, md
assert "옛것" not in md and "장중" not in md, md
print("oos ok")

# DART 누락 대조: 곧 청약하는 비상장사인데 목록에 없으면 경고. 상장사·스팩·아는 종목은 조용히
_soon = (collect.dt.date.today() + collect.dt.timedelta(days=5)).isoformat()
collect.dart = lambda path, corp_code, **k: {"status": "000", "list": [{"report_nm": "철회신고서"}] if corp_code == "gone" else [], "group": [
    {"title": "일반사항", "list": [{"rcept_no": "1", "corp_cls": "K" if corp_code == "listed" else "E", "corp_name": corp_code, "sbd": _soon}]},
    {"title": "증권의종류", "list": [{"slmthn": "주주배정" if corp_code == "rights" else "일반공모"}]}]}
collect.time.sleep = lambda s: None
w = collect.dart_missing({"아는것"}, {"아는것": "known", "새것": "new", "상장사": "listed", "무슨기업인수목적": "spac",
                                    "증자": "rights", "접음": "gone"})
assert len(w) == 1 and "new" in w[0], w
print("missing ok")

# 등급 입력값 대조: 38 숫자가 공시 본문에 있나
doc = ("확정공모가액 19,000원 기준 ... 수량 20,890,000 600,000 - 104,049,000 경쟁률 주2) 34.82 59.67 1.00 - 173.42 "
       "미확약 1 600,000 19,000 - - - 705 103,452,000 16,817 15일 확약 6개월 확약 9 587,000 19,375 합계 715 104,049,000")
ok = {"price": 19000.0, "inst_ratio": 173.42, "lockup_pct": 0.57}
assert collect.input_diffs(ok, doc) == [], collect.input_diffs(ok, doc)
assert collect.input_diffs({**ok, "price": 23000.0}, doc) == ["공모가"]
assert collect.input_diffs({**ok, "inst_ratio": 1173.42}, doc) == ["기관경쟁률"]  # 자릿수 하나 더 붙은 오타
assert collect.input_diffs({**ok, "lockup_pct": 5.7}, doc) == ["확약"]
print("inputs ok")

# 거래소 상장일 대조: 비었으면 채우고, 다르면 거래소 값 + 경고
kl = collect.kind_listing("<table><tr><td>가나다</td><td>2026-10-19</td><td>a ~ b</td><td>c ~ d</td><td>2026-12-15</td>"
                          "<td>-</td><td>-</td><td>&nbsp;2026-12-22</td><td>KB증권(주)</td></tr>"
                          "<tr><td>미정사</td><td>x</td><td>x</td><td>x</td><td>x</td><td>-</td><td>-</td><td>-</td><td>y</td></tr></table>")
assert kl == {"가나다": "2026-12-22"}, kl
rs = {"1": {"name": "가나다", "listing": None, "status": "확정"}, "2": {"name": "가나다", "listing": "2026-12-21", "status": "확정"},
      "3": {"name": "가나다", "listing": "2026-12-22", "status": "확정"}, "4": {"name": "딴회사", "listing": "2026-12-01", "status": "확정"}}
w = collect.kind_check(rs, kl, "2026-11-17")
assert [r["listing"] for r in rs.values()] == ["2026-12-22", "2026-12-22", "2026-12-22", "2026-12-01"], rs
assert len(w) == 1 and "2026-12-21" in w[0], w
# 거래소 약칭: 앞부분 일치 + 중복 없을 때만
kl2 = {"하나에어로": "2026-11-20", "에이": "2026-12-01"}
names = {"하나에어로다이내믹스", "에이비씨", "에이디이"}
assert collect.kind_key("하나에어로다이내믹스", kl2, names) == "하나에어로"
assert collect.kind_key("에이비씨", kl2, names) is None  # '에이' 로 시작하는 38 종목이 둘
assert collect.kind_key("딴회사", kl2, names) is None
# 거래소가 러너를 막을 때: 받은 표를 남기고, 못 받으면 남은 표, 3일 넘으면 실패
import tempfile
kp = os.path.join(tempfile.mkdtemp(), "kind.json")
assert collect.kind_fallback(kp, kl, "2026-11-30") == kl
assert collect.kind_fallback(kp, None, "2026-12-03") == kl  # 403 인데 PC 표도 없음 -> 남은 표
try:
    collect.kind_fallback(kp, None, "2026-12-04")
    raise SystemExit("묵은 표를 그냥 씀")
except ValueError:
    pass
print("kind ok")

# 38 에 아직 남은 철회: 상장 전 종목은 전부 DART 에 묻는다 (2026-11-26 에이엔에이치스트럭쳐)
_w, collect.withdrawn = collect.withdrawn, lambda rec, f: "철회" in rec["name"] or rec["name"] == "지난것"
_t = collect.dt.date.today()
_b = {"status": "예정", "price": None, "demand_end": (_t - collect.dt.timedelta(days=1)).isoformat(),
      "sub_end": (_t + collect.dt.timedelta(days=3)).isoformat()}
rs = {"1": {**_b, "name": "철회사"}, "2": {**_b, "name": "정상사"}, "3": {**_b, "name": "확정철회", "price": 1000.0}, "5": {**_b, "name": "지난것", "sub_end": "2026-01-01"},
      "4": {**_b, "name": "예측전철회", "demand_end": (_t + collect.dt.timedelta(days=1)).isoformat()}}
collect.carry_withdrawn({}, rs, _t.isoformat(), {})
assert {r["name"]: r["status"] for r in rs.values()} == {"철회사": "철회", "정상사": "예정", "확정철회": "철회", "예측전철회": "철회", "지난것": "예정"}, rs
collect.withdrawn = _w
print("listed withdrawn ok")

# 38 에 공모가 없을 때 DART 발행조건확정 본문에서 확정 공모가
_n, _d = collect.confirmed_nos, collect.dart_doc
collect.confirmed_nos = lambda rec, f: ["2"] if rec["name"] == "확정" else []
collect.dart_doc = lambda no: "1. 확정 공모가액 : 주당 12,500원 (희망 11,200원 ~ 13,600원)"
assert collect.dart_price({"name": "확정"}, {}) == 12500.0
assert collect.dart_price({"name": "미정"}, {}) is None
collect.confirmed_nos, collect.dart_doc = _n, _d
print("dart price ok")


# 38 에서 사라진 종목: DART 철회 -> 철회, 없음 -> '사라짐'+경고 (등급 없음)
_w = collect.withdrawn
collect.withdrawn = lambda rec, f: rec["name"] == "공시철회"
_t = collect.dt.date.today()
_e = (_t + collect.dt.timedelta(days=2)).isoformat()
_old = {str(i): {"name": n, "status": "예정", "sub_end": _e, "price": 1000.0, "inst_ratio": 900.0, "lockup_pct": 50.0,
                 "band_high": 1000.0, "source": "http://38/" + n}
        for i, n in enumerate(["공시철회", "모름"])}
rs = {}
ws = collect.carry_withdrawn(_old, rs, _t.isoformat(), {})
assert [rs[k]["status"] for k in "01"] == ["철회", "사라짐"], rs
assert collect.grade(rs["1"]) is None and collect.grade(rs["0"]) == "철회"
assert len(ws) == 1 and "모름" in ws[0] and "확인 필요" in ws[0], ws
collect.withdrawn = _w
print("vanished ok")

# 38 수요예측결과 표로 보완
_row = ("<tr><td><a href='./?o=v&amp;no={}&amp;l=&amp;page=1'>x</a></td><td>2026.11.20</td><td>13,000~16,500&nbsp;</td>"
        "<td>{}</td><td> 28,050 </td><td>{}</td><td>{}</td><td>신영증권</td></tr>")
_rr = collect.result_rows(_row.format(1, "16,500", "933.57:1", "1.78%") + _row.format(2, "7,000", "187.10", "-") + _row.format(3, "-", "", "-"))
assert _rr["1"] == {"price": 16500, "inst_ratio": 933.57, "lockup_pct": 1.78, "underwriter": "신영증권"}, _rr
assert _rr["2"]["inst_ratio"] == 187.1 and _rr["2"]["lockup_pct"] is None and _rr["3"]["price"] is None and _rr["3"]["inst_ratio"] is None
_e = dict.fromkeys(("price", "inst_ratio", "lockup_pct", "underwriter"), None)
_a = {**_e, "status": "예정", "underwriter": "KB증권"}
assert collect.fill_result(_a, _rr["1"]) == ["price", "inst_ratio", "lockup_pct"] and _a["status"] == "확정" and _a["underwriter"] == "KB증권"
_a = {**_e, "status": "철회"}
assert collect.fill_result(_a, _rr["1"]) == [] and _a["price"] is None
_a = {**_e, "status": "예정"}
assert collect.fill_result(_a, {}) == [] and _a["status"] == "예정"
print("result ok")
