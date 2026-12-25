"""카톡 알림 로직 (Windows 전용, CI 에선 안 돎: kakao_send 가 PIL·windll 을 씀). python tests/test_kakao.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# 카톡 나누기: 상장일은 --today, 청약·환불·정산은 --at9 (상장 있는 날은 상장일 사진에 다 들어가 at9 사진 안 감). 둘 다 08:30
import kakao_send  # noqa: E402
_o, kakao_send.is_open = kakao_send.is_open, lambda d: d.weekday() < 5
_it = [{"grade": "A", "sub_start": "2026-12-01", "sub_end": "2026-12-02", "refund": "2026-12-04", "listing": "2026-12-10"},
       {"grade": "C", "sub_start": "2026-12-14", "sub_end": "2026-12-15", "refund": "2026-12-17", "listing": "2026-12-21"}]
_h = lambda d, at9: kakao_send.has_events(d, False, at9, _it)
assert kakao_send.settle("2026-12-10") == "2026-12-14" and kakao_send.settle("2026-12-11") == "2026-12-15"
assert _h("2026-12-10", False) and not _h("2026-12-10", True)
for _d in ("2026-12-01", "2026-12-04", "2026-12-14"):
    assert _h(_d, True) and not _h(_d, False), _d
assert not _h("2026-12-15", True) and not _h("2026-12-21", False)
_it.append({"grade": "B", "sub_start": "2026-12-10", "sub_end": "2026-12-11", "listing": None, "refund": None})
assert _h("2026-12-10", False) and not _h("2026-12-10", True)
kakao_send.is_open = _o

# 방 나누기: 주관·공동주관 중 하나라도 목록에 있으면 --to 방, 아니면 KAKAO_ALT 방
os.environ["KAKAO_BROKERS"], os.environ["KAKAO_ALT"], kakao_send.ALERT_TO = "NH,한국투자,KB,DB", "따로", "나"
_u = [{"name": n, "underwriter": n} for n in ("신영증권", "IBK투자증권", "NH투자증권", "신영증권,한국투자증권", "BNK투자증권, KB증권", "DB증권", "")]
_t = {r: [i["name"] for i in its] for r, its, _ in kakao_send.targets("가;나다", _u)}
assert _t["따로"] == ["신영증권", "IBK투자증권"], _t
assert _t["가"] == _t["나다"] == ["NH투자증권", "신영증권,한국투자증권", "BNK투자증권, KB증권", "DB증권", ""], _t
assert kakao_send.targets("나", _u) == [("나", _u, {"A", "B"})]
# C+ 는 KAKAO_CPLUS 방에만, 주관사 안 나눔. A·B 방엔 안 감
os.environ["KAKAO_CPLUS"] = "둘"
_c = {r: g for r, _, g in kakao_send.targets("가", _u)}
assert _c == {"가": {"A", "B"}, "따로": {"A", "B"}, "둘": {"C+"}}, _c
_cp = [{"name": "제논", "grade": "C+", "sub_start": "2026-12-14", "sub_end": "2026-12-15", "refund": "2026-12-17", "listing": "2026-12-24", "price": 8000}]
assert kakao_send.has_events("2026-12-24", items=_cp, show={"C+"}) and not kakao_send.has_events("2026-12-24", items=_cp)
assert kakao_send.sell_msg("2026-12-24", _cp, {"C+"}) and kakao_send.sell_msg("2026-12-24", _cp) is None
# 주간: C+ 일정이 있는 주만 C+ 방에 A·B 전부 + C+ 한 장, 같은 방의 따로 사진은 뺌
os.environ["KAKAO_CPLUS"] = "따로"
_w = lambda d: [(r, len(i), g) for r, i, g in kakao_send.targets("가", _u + _cp, d)]
assert _w("2026-12-20") == [("가", 6, {"A", "B"}), ("따로", 8, {"A", "B", "C+"})], _w("2026-12-20")
assert _w("2026-12-27") == _w(None) == [("가", 6, {"A", "B"}), ("따로", 2, {"A", "B"}), ("따로", 8, {"C+"})], _w(None)
del os.environ["KAKAO_CPLUS"]
# 한 방이 실패해도 다른 방엔 보냄
_sent, _argv = [], sys.argv
def _send(name, png, msg):
    if name == "가":
        sys.exit("가 실패")
    _sent.append(name)
kakao_send.page_items = lambda: [{"name": n, "underwriter": n, "grade": "B", "sub_start": "2026-12-02", "sub_end": "2026-12-02",
                                  "refund": None, "listing": None} for n in ("신영증권", "KB증권")]
kakao_send.send, kakao_send.shot, kakao_send.is_open = _send, lambda *a: "x.png", lambda d: True
sys.argv = ["x", "--to", "가", "--at9", "--date", "2026-12-02"]
try:
    kakao_send.main()
    raise AssertionError("실패를 삼킴")
except SystemExit as e:
    assert e.code == "가 실패" and _sent == ["따로"]
# 사진 찍다 예외(크롬 시간 초과 등)가 나도 다른 방엔 보냄
_sent.clear()
def _shot(d, c, only, show=None):
    if only[0]["name"] == "KB증권":
        raise TimeoutError("크롬")
kakao_send.shot = _shot
try:
    kakao_send.main()
    raise AssertionError("실패를 삼킴")
except SystemExit as e:
    assert "TimeoutError" in e.code and _sent == ["따로"]
sys.argv = _argv
print("kakao schedule ok")

# --check (07:30): 방엔 안 보냄
_n = []
kakao_send.send = lambda *a: _n.append(a)
sys.argv = ["x", "--to", "가", "--check", "--date", "2026-12-02"]
kakao_send.main()
assert not _n
print("check ok")
