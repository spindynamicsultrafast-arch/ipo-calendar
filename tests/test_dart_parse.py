"""dart_parse 회귀 체크 (원문 모양을 줄인 문장들). 3년치 실제 원문 검증은 HANDOVER.md 3장."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import dart_parse as P

# 수요예측 참여내역: '... 전체 수량 T 경쟁률 ... 마지막 = 기관경쟁률'
t = "구분 합계 수량 1,000,000 경쟁률 120.5 : 1 300.2 : 1 812.34 : 1"
assert P.ratio(t) == (812.34, 1000000.0), P.ratio(t)

# 확약 A형: 합계 행에 T, 미확약 행 수량 -> (T - U) / T
t2 = t + " 의무보유확약 6개월 1 20,000 3개월 2 30,000 미확약 50 950,000 합계 53 1,000,000"
assert P.inst_lockup([t2]) == (812.34, 5.0), P.inst_lockup([t2])

# 정정 신고서: 앞머리 정정 전 값보다 본문에 많이 나온 새 값 (씨아이에스케미칼)
t3 = "정정 전 희망공모가액 5,400원 ~ 6,800원 정정 후 희망공모가액 5,000원 ~ 6,000원 본문 희망공모가액 5,000원 ~ 6,000원"
assert P.band(t3) == (5000.0, 6000.0), P.band(t3)
assert P.band("공모희망가액인 11,000원 ~ 13,500원") == (11000.0, 13500.0)

# 수요예측 일정: 표의 '일시' 가 위험요소의 '예정일은' 보다 먼저
t4 = "수요예측 예정일은 2026년 10월 1일 ~ 10월 2일 수요예측 일시 국내 2026년 10월 18일(금) ~ 10월 24일(목)"
assert P.demand(t4)[0] == ("2026-10-18", "2026-10-24"), P.demand(t4)

# 증권발행실적보고서: 상장일, 업종
t5 = "상장구분 기업규모 업종구분 코스닥 중소기업 연구개발업 2. 발행 개요 ... 3. 상장일(매매개시일) 2026년 11월 11일(예정)"
assert P.listing(t5) == "2026-11-11" and P.sector(t5) == "연구개발업", (P.listing(t5), P.sector(t5))

assert P.min_shares("청약주식수 청약단위 20주 이상 ~ 100주 이하 20주") == 20

# 연기: 처음 청약일을 남기고 계속 이어받음. 다시 당겨져 원래 날짜가 되면 지움, 철회면 안 남김
import collect_dart as D
old = {"a": {"sub_start": "2026-12-17"}, "b": {"sub_start": "2027-01-26", "postponed_from": "2026-12-17"},
       "c": {"sub_start": "2027-01-26", "postponed_from": "2026-12-17"}, "d": {"sub_start": "2026-12-17"}}
new = {"a": {"sub_start": "2027-01-26"}, "b": {"sub_start": "2027-01-26"}, "c": {"sub_start": "2026-12-17"},
       "d": {"sub_start": "2027-01-26", "status": "철회"}, "e": {"sub_start": "2027-01-26"}}
D.mark_postponed(old, new)
assert {k: v.get("postponed_from") for k, v in new.items()} == {"a": "2026-12-17", "b": "2026-12-17", "c": None, "d": None, "e": None}
print("ok")
