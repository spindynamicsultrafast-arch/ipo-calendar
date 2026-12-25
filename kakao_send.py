"""오늘 공모주 일정(+다음 일정)을 사진으로 찍어 카톡 PC 앱 채팅방에 보낸다.

사용:
  python kakao_send.py --shot             # 사진만 만들고 경로 출력 (안 보냄)
  python kakao_send.py --check            # 방엔 안 보내고 나와의 채팅 확인 알림만 (07:30 예약. 07:30 상장일 사진은 2026-12-24 에 없앰)
  python kakao_send.py                    # 사진 전송, A/B 상장 있는 날만 (손으로 돌릴 때) + 나와의 채팅 확인 알림
  python kakao_send.py --at9              # 사진 전송, 상장 없는 날의 A/B 청약·환불·정산 (08:30)
  python kakao_send.py --week             # 다음 주 월~금 미리보기 (일요일 예약용)
  python kakao_send.py --today            # 오늘 일정만, A/B 상장 있는 날만 (08:30 동시호가 매도 알림용)
  옵션: --to "방이름[;방이름]" (기본 .env 의 KAKAO_SELF = 나와의 채팅), --date 2026-11-16  (단톡방 이름에 쉼표가 있어 ; 로 나눔)

휴장일(주말·CLOSED)과 오늘 A/B 일정 없는 날은 안 보낸다. 아침 알림은 전부 08:30: 상장일은 사진 + 매도 안내 글, 나머지는 사진 한 번. 사진 = 오늘 + 그다음 가장 빠른 일정.
조건: PC 켜짐·잠금 해제, 카톡 PC 앱 로그인. 방 창이 없으면 메인 창 채팅 탭에서
이름 검색해 연다. 창·입력칸 포커스를 확인 못 하면 키를 안 누른다.
카톡은 WM_SETTEXT 로 넣은 글은 Enter 로 안 보낸다. 진짜 Ctrl+V·Enter 만 먹는다 (2026-11-12 확인).
"""
import ctypes
import datetime as dt
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from ctypes import wintypes as W

from PIL import Image, ImageChops

URL = "https://spindynamicsultrafast-arch.github.io/ipo-calendar/"
SHOW = {"A", "B"}  # 단체방에 보낼 등급. C+ 는 KAKAO_CPLUS 방에만 (사용자 결정 2026-12-24), C·대기는 안 보냄
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
# 주말 말고 증시 휴장일. 2027 은 우주항공청 월력요항(2026-06-29) 기준 + 연말 휴장(12/31) 추정.
# ponytail: 손으로 관리. 선거일·임시공휴일 등 기타 휴장은 거래소 공지 나면 여기 추가. 2028 은 2027 하반기에 추가
CLOSED = set("""
2026-12-25 2026-12-31
2027-01-01 2027-02-08 2027-02-09 2027-03-01 2027-05-03 2027-05-05 2027-05-13 2027-07-19
2027-08-16 2027-09-14 2027-09-15 2027-09-16 2027-10-04 2027-10-11 2027-12-27 2027-12-31
""".split())
u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32
k32.GlobalAlloc.restype = k32.GlobalLock.restype = ctypes.c_void_p
k32.GlobalLock.argtypes = k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
u32.SetClipboardData.argtypes = [W.UINT, ctypes.c_void_p]


HERE = os.path.dirname(os.path.abspath(__file__))
OPEN_DAYS = os.path.join(HERE, "open_days.json")  # KIS 휴장일조회 결과 사본 {"YYYYMMDD": 개장여부}
from collect import load_env  # noqa: E402  .env 읽기 (방 이름은 public 저장소에 안 올림)
load_env()
ALERT_TO = os.environ.get("KAKAO_SELF", "")  # 실패 알림 받을 방 (나와의 채팅)
KAKAO_EXE = r"C:\Program Files (x86)\Kakao\KakaoTalk\KakaoTalk.exe"


def sync_open_days():
    """overnight-kis VM 의 KIS 개장일 캐시(약 45~96일치)를 읽기 전용으로 받아 둔다. 일요일 --week 때 한 번."""
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "kis",
                        "cat overnight-kis/app/data/open_days.json"], capture_output=True, timeout=60)
    cal = json.loads(r.stdout.decode("utf-8"))  # 실패하면 여기서 던짐 → 실패 알림
    with open(OPEN_DAYS, "w", encoding="utf-8") as f:
        json.dump(cal, f)


def update_holi():
    """calendar.html 정산일 계산용 휴장일(HOLI)을 KIS 달력 + CLOSED 로 채우고, 바뀌면 커밋·푸시. 일요일 --week 때."""
    git = lambda *a: subprocess.run(["git", "-C", HERE, *a], check=True, capture_output=True, timeout=120)
    if subprocess.run(["git", "-C", HERE, "status", "--porcelain"], capture_output=True, text=True).stdout.strip():
        raise RuntimeError("작업 트리에 안 올린 변경 있음, 휴장일 푸시 건너뜀")
    git("pull", "-q", "--rebase")  # 봇이 매일 calendar.html(ipo-data)을 커밋함. 최신 위에 고친다
    with open(OPEN_DAYS, encoding="utf-8") as f:
        kis = {f"{k[:4]}-{k[4:6]}-{k[6:]}": v for k, v in json.load(f).items()}
    path = os.path.join(HERE, "calendar.html")
    with open(path, encoding="utf-8") as f:
        html = f.read()
    m = re.search(r"const HOLI = new Set\(\[(.*?)\]\);", html, re.S)
    old = set(re.findall(r"'(\d{4}-\d\d-\d\d)'", m.group(1)))
    new = {d for d in old | CLOSED if d not in kis} | {d for d, v in kis.items() if not v and dt.date.fromisoformat(d).weekday() < 5}
    if new == old:
        return
    days = sorted(new)
    body = ",\n    ".join(",".join(f"'{d}'" for d in days[i:i + 10]) for i in range(0, len(days), 10))
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(html[:m.start(1)] + body + html[m.end(1):])
    git("commit", "-q", "-m", "calendar: update market holidays from KIS", "--", "calendar.html")
    git("push", "-q")
    log(f"휴장일 갱신: +{sorted(new - old)} -{sorted(old - new)}")


def is_open(d):
    """KIS 달력이 그 날을 덮으면 그걸 믿고, 아니면 주말 + 손 목록(CLOSED)."""
    try:
        with open(OPEN_DAYS, encoding="utf-8") as f:
            v = json.load(f).get(d.strftime("%Y%m%d"))
        if v is not None:
            return v
    except (OSError, ValueError):
        pass
    return d.weekday() < 5 and d.isoformat() not in CLOSED


def page_data():
    html = urllib.request.urlopen(f"{URL}?t={int(time.time())}", timeout=20).read().decode("utf-8")
    return json.loads(re.search(r'<script id="ipo-data" type="application/json">(.*?)</script>', html, re.S)
                      .group(1).replace("<\\/", "</"))


def page_items():
    return page_data()["items"]


def warnings(day, data=None, now=None):
    """나와의 채팅으로 보낼 확인 거리: 수집이 멈췄나, DART 와 어긋나나, 오늘 청약인데 등급이 없나."""
    data = data or page_data()
    out = list(data.get("warnings") or [])
    age = ((now or dt.datetime.now()) - dt.datetime.fromisoformat(data["generated_at"])).total_seconds() / 3600
    if age > 36:  # 하루치 수집을 통째로 놓침
        out.append(f"달력 데이터가 {age:.0f}시간 전 것 (수집 실패?)")
    wait = [it for it in data["items"]
            if not it.get("grade") and it.get("sub_start") and it["sub_start"] <= day <= it["sub_end"]]
    if nop := [it["name"] for it in wait if not it.get("price")]:  # 청약 당일 공모가 없음 = 정상일 수 없음
        out.append("오늘 청약인데 공모가 없음 (철회 또는 수집 오류, 확인 필요): " + ", ".join(nop))
    if pend := [it["name"] for it in wait if it.get("price")]:
        out.append("오늘 청약인데 평가 전: " + ", ".join(pend))
    return out


def floor_px(price):
    """상장일 하한가 = 공모가 60%, 호가 단위로 올림 (calendar.html floorPx 와 같은 계산)."""
    x = int(price) * 6  # 하한가의 10배 (정수 계산)
    t = next(u for lim, u in ((20000, 1), (50000, 5), (200000, 10), (500000, 50), (2000000, 100), (5000000, 500), (float("inf"), 1000)) if x < lim)
    return -(-x // (10 * t)) * t


def ours(it, brokers):
    """주관·공동주관·인수단(38 주간사 칸에 다 들어옴) 중 하나라도 brokers(이름 앞부분)에 드나. 주관사를 모르면 단체방이 놓치지 않게 True."""
    return not it.get("underwriter") or any(u.strip().startswith(tuple(brokers)) for u in (it.get("underwriter") or "").split(","))


def targets(to, items, week_of=None):
    """[(방, 그 방에 보낼 종목, 등급)]. A·B: 주관사가 KAKAO_BROKERS 에 있으면 --to 방들, 아니면 KAKAO_ALT 방.
    C+: KAKAO_CPLUS 방들에 전부 (주관사 안 나눔). 방·증권사 이름은 .env 에 (public 저장소에 안 올림).
    week_of(주간 미리보기의 기준일): 다음 주에 C+ 일정이 있으면 C+ 방엔 A·B 전부와 C+ 를 한 장에 (사용자 결정 2026-12-25).
    나와의 채팅으로 시험할 땐 안 나눔."""
    if to == ALERT_TO:
        return [(to, items, SHOW)]
    cplus = [(r.strip(), items, {"C+"}) for r in os.environ.get("KAKAO_CPLUS", "").split(";") if r.strip()]
    brokers = [b.strip() for b in os.environ.get("KAKAO_BROKERS", "").split(",") if b.strip()]
    alt = os.environ.get("KAKAO_ALT")
    if not brokers or not alt:  # 빠진 채 보내면 전부 엉뚱한 방으로 감
        sys.exit(".env 에 KAKAO_BROKERS 나 KAKAO_ALT 가 없음. 안 보냄")
    mine = [it for it in items if ours(it, brokers)]
    rest = [(alt, [it for it in items if not ours(it, brokers)], SHOW)]
    if week_of and has_events(week_of, week=True, items=items, show={"C+"}):
        cplus = [(r, its, SHOW | g) for r, its, g in cplus]
        rest = [t for t in rest if t[0] not in {r for r, _, _ in cplus}]  # 합친 사진에 이미 들어감
    return [(r, mine, SHOW) for r in to.split(";")] + rest + cplus


def sell_msg(day, items=None, show=SHOW):
    """08:30 알림 글. 오늘 show 등급 상장이 없으면 None."""
    its = [it for it in (page_items() if items is None else items) if it.get("grade") in show and it.get("listing") == day and it.get("price")]
    if not its:
        return None
    rows = [f"{it['name']} · {', '.join(u.strip() for u in (it.get('underwriter') or '').split(','))}\r\n"
            f"시간  8:30 ~ 8:55\r\n"
            f"주문  지정가(보통)\r\n"
            f"가격  {floor_px(it['price']):,}원 (하한가)\r\n"
            f"수량  전량" for it in its]
    return "\r\n\r\n".join(["[오늘 상장 매도]", *rows,
                            "9시에 시초가로 체결됩니다.\r\n9시 지나 체결 확인하고,\r\n안 됐으면 시장가로 매도하세요."])


def settle(listing):
    """정산일 = 상장일 + 2영업일 (calendar.html settle() 과 같은 규칙)."""
    d, n = dt.date.fromisoformat(listing), 0
    while n < 2:
        d += dt.timedelta(days=1)
        n += is_open(d)
    return d.isoformat()


def has_events(day, week=False, at9=False, items=None, show=SHOW):
    """보낼 일정이 있나 (A/B 만). 기본: 오늘 상장. at9: 상장 없는 날의 청약·환불·정산 (08:30 예약).
    week: 다음 주 월~금 청약·환불·상장."""
    items = items if items is not None else page_items()
    days = [day]
    if week:
        mon = dt.date.fromisoformat(day)
        mon += dt.timedelta(days=7 - mon.weekday())
        days = [(mon + dt.timedelta(days=i)).isoformat() for i in range(5)]
    sub = lambda it, d: it.get("sub_start") and it["sub_start"] <= d <= it["sub_end"]
    ab = [it for it in items if it.get("grade") in show]
    if week:
        return any(d in (it.get("refund"), it.get("listing")) or sub(it, d) for it in ab for d in days)
    listing = any(it.get("listing") == day for it in ab)
    if not at9:
        return listing
    return not listing and any(day == it.get("refund") or sub(it, day)
                               or (it.get("listing") and settle(it["listing"]) == day) for it in ab)


def shot(day, card=1, only=None, show=SHOW):
    """헤드리스 크롬으로 ?card=1|today|week 화면을 찍고 배경 여백을 잘라 PNG 경로를 돌려준다."""
    out = os.path.join(tempfile.gettempdir(), f"ipo_{day}.png")
    # 나눠 보낼 때 그 방 종목만 (달력의 ?only=). 지난 지 2주 넘은 건 사진에 안 나오니 주소에서 뺌
    old = (dt.date.fromisoformat(day) - dt.timedelta(days=14)).isoformat()
    q = "" if only is None else "&only=" + urllib.parse.quote("|".join(
        it["name"] for it in only if (it.get("listing") or it.get("sub_end") or "9") >= old))
    subprocess.run([CHROME, "--headless=new", "--hide-scrollbars", "--force-device-scale-factor=2",
                    "--window-size=600,1600", f"--screenshot={out}", f"{URL}?card={card}&day={day}{q}&g={urllib.parse.quote('|'.join(sorted(show)))}&t={int(time.time())}"],
                   check=True, capture_output=True, timeout=60)
    img = Image.open(out).convert("RGB")
    bg = Image.new("RGB", img.size, img.getpixel((2, 2)))
    l, t, r, b = ImageChops.difference(img, bg).getbbox()
    pad = 36
    img.crop((max(0, l - pad), max(0, t - pad), min(img.width, r + pad), min(img.height, b + pad))).save(out)
    return out


def clip_set(fmt, data):
    h = k32.GlobalAlloc(0x2, len(data))
    ctypes.memmove(k32.GlobalLock(h), data, len(data))
    k32.GlobalUnlock(h)
    for _ in range(10):  # 다른 앱이 클립보드를 잡고 있으면 잠깐 기다림
        if u32.OpenClipboard(None):
            break
        time.sleep(0.2)
    else:  # 못 열고 넘어가면 Ctrl+V 가 옛 클립보드(앞서 보낸 사진)를 붙임: 글 대신 사진이 또 감
        sys.exit("클립보드를 못 엶. 안 붙임")
    u32.EmptyClipboard()
    u32.SetClipboardData(fmt, h)
    u32.CloseClipboard()


def clip_image(path):
    buf = io.BytesIO()
    Image.open(path).convert("RGB").save(buf, "BMP")
    clip_set(8, buf.getvalue()[14:])  # CF_DIB = BMP 파일 헤더 14바이트 뺀 것


class GUI(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("flags", W.DWORD), ("active", W.HWND), ("focus", W.HWND),
                ("capture", W.HWND), ("menu", W.HWND), ("move", W.HWND), ("caret", W.HWND), ("rc", W.RECT)]


def focus(hwnd, target=None):
    """창을 앞으로, 입력칸에 커서. 둘 다 확인되면 True. (Alt 키 꼼수는 다른 창 메뉴를 열어서 안 씀)"""
    cur = k32.GetCurrentThreadId()
    fgt = u32.GetWindowThreadProcessId(u32.GetForegroundWindow(), None)
    kt = u32.GetWindowThreadProcessId(hwnd, None)
    u32.AttachThreadInput(cur, fgt, True); u32.AttachThreadInput(cur, kt, True)
    u32.ShowWindow(hwnd, 9); u32.BringWindowToTop(hwnd); u32.SetForegroundWindow(hwnd)
    if target:
        u32.SetFocus(target)
    u32.AttachThreadInput(cur, kt, False); u32.AttachThreadInput(cur, fgt, False)
    time.sleep(0.7)
    g = GUI(cbSize=ctypes.sizeof(GUI))
    u32.GetGUIThreadInfo(kt, ctypes.byref(g))
    return u32.GetForegroundWindow() == hwnd and (target is None or g.focus == target)


def pid(hwnd):
    p = W.DWORD()
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
    return p.value


def key(*vks):
    # 카톡이 앞이 아니면 안 누름: 2026-12-01 카톡 재시작 중 키가 Chrome 으로 들어감. 방 이름·사진이 엉뚱한 데 붙고 Enter 까지 갈 수 있음
    main = u32.FindWindowW(None, "카카오톡")
    if not main or pid(u32.GetForegroundWindow()) != pid(main):
        sys.exit("카톡 창이 앞이 아님. 키 안 누름")
    ext = lambda v: 1 if v in (0x23, 0x24) else 0  # Home·End 는 확장키 표시가 없으면 숫자패드로 먹어 Shift+End 선택이 안 됨 (2026-12-01)
    for v in vks:
        u32.keybd_event(v, 0, ext(v), 0)
    for v in reversed(vks):
        u32.keybd_event(v, 0, 2 | ext(v), 0)
    time.sleep(0.5)


def open_room(name, tries=2):
    """방 창을 연다. 검색이 가끔 헛나가서(2026-12-01) 한 번 더 찾는다. 보내기 전이라 다시 해도 중복 전송 없음."""
    hwnd = u32.FindWindowW(None, name)
    if not hwnd:
        main = u32.FindWindowW(None, "카카오톡")
        # 숨은 창은 억지로 띄우지 않고 exe 로 되살림
        ok = bool(main) and bool(u32.IsWindowVisible(main)) and focus(main)
        if not ok and os.path.exists(KAKAO_EXE):
            # 꺼져 있거나 트레이에 숨어 있으면 exe 를 다시 실행 (이미 떠 있으면 창이 다시 나옴). 자동 로그인 켜져 있어야 함
            # 창이 뜬 직후엔 앞으로 못 가져와서, 될 때까지 다시 시도 (2026-11-27 재부팅 뒤 실패, 1분 넘게 걸림)
            subprocess.Popen([KAKAO_EXE])
            for _ in range(60):
                time.sleep(3)
                main = u32.FindWindowW(None, "카카오톡")
                if main and u32.IsWindowVisible(main) and focus(main):
                    time.sleep(10)  # 막 켜면 채팅 목록 로딩 전에 검색하면 방을 못 찾음 (2026-11-27)
                    # 켜지는 동안의 로그인 창도 제목이 '카카오톡'. 그새 진짜 창으로 바뀌므로 다시 찾음
                    main = u32.FindWindowW(None, "카카오톡")
                    ok = bool(main) and bool(u32.IsWindowVisible(main)) and focus(main)
                    if ok:
                        break
        if not ok:
            sys.exit("카카오톡 메인 창을 앞으로 못 띄움. 키 안 누름")
        # 채팅 탭 클릭 → Ctrl+F 방 이름 검색 → 첫 결과 Enter. 엉뚱한 방이 열려도 아래 제목 확인에서 멈춤
        # (친구 탭 검색엔 나와의 채팅이 안 나오고, Ctrl+2 는 탭 전환 안 됨. 2026-11-13 확인)
        # ponytail: 채팅 탭 아이콘 위치 고정값(창 왼쪽 위 기준, DPI 비인식 좌표). 카톡 화면 바뀌면 다시 잼
        r = W.RECT()
        u32.GetWindowRect(main, ctypes.byref(r))
        if u32.GetForegroundWindow() != main:
            sys.exit("카톡 창이 앞이 아님. 클릭 안 함")
        u32.SetCursorPos(r.left + 31, r.top + 116)
        u32.mouse_event(2, 0, 0, 0, 0); u32.mouse_event(4, 0, 0, 0, 0)
        time.sleep(1)
        key(0x11, 0x46)
        key(0x24); key(0x10, 0x23)  # Home, Shift+End: 남은 검색어 선택 (Ctrl+A 는 카톡에서 친구 추가라 안 씀)
        clip_set(13, (name + "\0").encode("utf-16-le"))
        key(0x11, 0x56)
        time.sleep(1.2)
        key(0x0D)
        for _ in range(20):  # 창이 뜰 때까지 최대 10초
            time.sleep(0.5)
            if u32.FindWindowW(None, name):
                break
        if focus(main):  # 못 앞으로 가져왔는데 Esc 를 누르면 방금 연 방이 닫힘
            key(0x1B)  # 검색어 지우기 (빈 검색칸에서 Esc 는 메인 창을 숨김)
        hwnd = u32.FindWindowW(None, name)
    edit = hwnd and u32.FindWindowExW(hwnd, None, "RICHEDIT50W", None)
    if not edit and tries > 1:
        return open_room(name, tries - 1)
    if not edit:
        sys.exit(f"'{name}' 채팅방 창이 없음. 안 보냄")
    return hwnd, edit


def main():
    args = sys.argv[1:]
    opt = lambda k, d: args[args.index(k) + 1] if k in args else d
    to, day = opt("--to", ALERT_TO), opt("--date", dt.date.today().isoformat())
    if "--check" in args:  # 07:30: 방엔 안 보냄. 파일 맨 아래의 확인 알림만 돎
        return
    week = "--week" in args  # 일요일 다음 주 미리보기 (휴장일 검사 안 함)
    if week and "--shot" not in args:
        try:
            sync_open_days()  # 주 1회 휴장일 갱신
            update_holi()  # 달력 정산일용 휴장일 반영
        except Exception as e:  # noqa: BLE001 VM 장애로 주간 브리핑까지 막지 않음 (주간은 휴장일 검사 안 함, 지난 캐시·CLOSED 로 버팀)
            log(f"휴장일 동기화 실패, 계속 보냄 | {e!r}")
            alert(f"[공모주] 휴장일 정보 갱신 안 됨 (정산일이 틀릴 수 있음) | {e!r}"[:300])
    if not week and not is_open(dt.date.fromisoformat(day)):  # 휴장일(주말·공휴일·기타)은 안 보냄
        print(f"{day}: 휴장일, 안 보냄")
        return
    today = "--today" in args  # 08:30 알림: A/B 상장이 있는 날만, 사진 뒤에 매도 안내 글
    errs = []
    # 예약 작업 두 개가 겹쳐 돌 수 있음 (--today 와 --at9 둘 다 08:30): 사진 파일·클립보드·카톡 창이 안 섞이게 하나씩 (프로세스가 끝나면 풀림)
    if "--shot" not in args:
        if k32.WaitForSingleObject(W.HANDLE(k32.CreateMutexW(None, False, "ipo_kakao_send")), 200000) not in (0, 0x80):  # 0x80 = 앞 작업이 풀지 않고 죽음, 잠금은 넘어옴
            sys.exit("다른 알림 전송이 안 끝남. 안 보냄")  # 예약 작업은 5분에 강제 종료라 그 전에 알림
    for name, items, show in targets(to, page_items(), day if week else None):
        msg = sell_msg(day, items, show) if today else None
        if not (msg if today else has_events(day, week, "--at9" in args, items, show)):
            print(f"{name}: {day} 보낼 일정 없음, 안 보냄")
            continue
        try:
            png = shot(day, "week" if week else "today" if today else 1, None if to == ALERT_TO else items, show)
            print(f"{name} 사진:", png)
            if msg:
                print(msg)
            if "--shot" not in args:
                send(name, png, msg)
        except (Exception, SystemExit) as e:  # 한 방이 안 돼도 다른 방엔 보냄 (sys.exit 은 Exception 이 아님)
            errs.append(str(e.code) if isinstance(e, SystemExit) else f"{name}: {type(e).__name__}: {e}")
    if errs:
        sys.exit(" / ".join(errs))


def send(name, png, msg):
    hwnd, edit = open_room(name)
    if not focus(hwnd, edit):
        sys.exit(f"'{name}' 입력칸에 커서를 못 놓음. 안 보냄")
    clip_image(png)
    key(0x11, 0x56)  # Ctrl+V: 사진 보내기 확인 창이 뜸
    time.sleep(1.5)
    key(0x0D)  # 확인 창에서 전송
    time.sleep(1.5)
    if msg:
        if not focus(hwnd, edit):
            sys.exit(f"'{name}' 사진은 보냈고 글은 못 보냄 (입력칸 커서)")
        clip_set(13, (msg + "\0").encode("utf-16-le"))
        key(0x11, 0x56)
        key(0x0D)
        time.sleep(1)
    print(f"{name}: 전송함")
    log(f"전송 {' '.join(sys.argv[1:])} | {name}: 사진" + (" + 글" if msg else ""))  # 키를 끝까지 눌렀다는 기록 (도착 확인은 아님). 예약 실행은 화면 출력이 안 남음


def log(msg):
    with open(os.path.join(HERE, "kakao_send.log"), "a", encoding="utf-8") as f:
        print(f"{dt.datetime.now():%Y-%m-%d %H:%M} {msg}", file=f)


def alert(msg):
    """실패를 나와의 채팅에 한 줄로. 화면이 잠겨 있으면 이것도 못 보냄 (로그에는 남음)."""
    hwnd, edit = open_room(ALERT_TO)
    if not focus(hwnd, edit):
        return
    clip_set(13, (msg + chr(0)).encode("utf-16-le"))
    key(0x11, 0x56)
    key(0x0D)


if __name__ == "__main__":
    try:
        main()
    except BaseException as e:  # sys.exit("이유") 와 예외 모두 실패. 정상 종료(return)는 여기 안 옴
        if isinstance(e, SystemExit) and not isinstance(e.code, str):
            raise
        why = e.code if isinstance(e, SystemExit) else f"{type(e).__name__}: {e}"
        log("실패 " + " ".join(sys.argv[1:]) + " | " + why)
        if "--shot" not in sys.argv:
            try:
                alert(f"[공모주 알림 실패] {why}")
            except BaseException as e2:  # noqa: BLE001 알림 실패는 로그만
                log(f"알림도 실패 | {e2}")
        raise
    # 07:30 실행 때만: 놓친 게 없는지 확인 거리를 나와의 채팅에 (가족 단톡방엔 안 감)
    # ponytail: 풀릴 때까지 매일 아침 같은 경고가 옴. 귀찮아지면 본 경고를 파일에 적어 한 번만
    if not {"--shot", "--week", "--today", "--at9"} & set(sys.argv):
        try:
            a = sys.argv
            day = a[a.index("--date") + 1] if "--date" in a else dt.date.today().isoformat()
            ws = warnings(day) if is_open(dt.date.fromisoformat(day)) else []
            if ws:
                log("확인 | " + " / ".join(ws))
                alert("[공모주 확인]\r\n" + "\r\n".join(ws))
        except BaseException as e:  # noqa: BLE001
            log(f"확인 알림 실패 | {e!r}")
