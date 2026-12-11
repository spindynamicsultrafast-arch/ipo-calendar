"""DART 공시 원문(태그 뗀 한 줄 텍스트)에서 공모주 숫자 읽기.

2026-12-11 3년치(2023~2026 상장 263종목, 리츠·인프라 제외) 검증: 38 기록과 대조해 남은 차이는 전부 38 쪽 오류
(HANDOVER.md 3장). 표 모양이 열 가지가 넘어서 전략 A~E 를 차례로 시도한다.
"""
import re

n = lambda s: float(s.replace(",", ""))
ymd = lambda y, m, d: f"{int(y):04d}-{int(m):02d}-{int(d):02d}"
D = r"(\d{4})\s?년\s?(\d{1,2})\s?월\s?(\d{1,2})\s?일"
NUMS = r"((?:[\d,.]+|-)(?: (?:[\d,.]+|-))+)"  # 공백으로 이어진 숫자/'-' 줄
TOTAL = r"(?:합계|계) "


def norm_t(t):
    """표기 정리: '27.5 : 1' -> 숫자만, '3건 / 1,506,000주' -> '3 1,506,000', '합 계'·'총 합' -> '합계'."""
    t = re.sub(r"\s?:\s?1(?![\d,.])", "", t)
    t = re.sub(r"([\d,]+)건\s?/\s?([\d,]+)주", r"\1 \2", t)
    return re.sub(r"총\s?합(?:\s?계)?|합\s계", "합계", t)


def ratio(t):
    """수요예측 참여내역 표 -> (기관경쟁률, 전체 신청수량 T)."""
    m = re.search(r"([\d,]+) 경쟁률\s?(?:\([^)]{0,6}\)|주\d\))?\s?" + NUMS, norm_t(t))
    return (n(m.group(2).split()[-1]), n(m.group(1))) if m else (None, None)


def cells(tok, w):
    """행 토큰 -> 칸(w개씩) 수량 목록. 끝에 붙은 다음 행 이름 숫자('15일'의 15)는 버림."""
    tok = tok[:len(tok) // w * w]
    return [0 if c[1] == "-" else n(c[1]) for c in (tok[i:i + w] for i in range(0, len(tok), w))]


def col_total(q):
    """칸 수량들 -> 표 합계. 마지막 칸이 나머지 합이면 합계 칸, 아니면 다 더함."""
    return q[-1] if len(q) > 1 and abs(q[-1] - sum(q[:-1])) < 1 else sum(q)


def lockup(t, T):
    """확약% = (확약 표 합계 - 미확약) / 확약 표 합계. 정정 전·후가 같이 있으면 뒤쪽(정정 후).
    A: 합계 행에 T 가 있는 표의 미확약 행 최댓값 (칸 수 무관). 표 합계가 T 와 3% 안이면 표 자체 합계로 나눔
    B: 국내·해외 표가 나뉨 -> 표마다 미확약 합을 더함 (합계 행끼리 더해 T 가 되는지 확인)
    C: 미확약 행이 없는 옛 표 -> 6·3·1개월·15일 확약 행의 합계 칸을 더함
    D: 행 이름이 빠진 표 -> T 로 끝나는 숫자 덩어리를 6행으로 자름
    E: 요약표 '확약 신청내역 ... 합계 건수 수량'"""
    t = norm_t(t)
    nums = lambda s: [n(x) for x in s.split() if x != "-"]
    Ts = f"{int(T):,}"
    U, pairs, near = None, [], None
    for m in re.finditer(r"미확약 " + NUMS, t):
        s = re.compile(TOTAL + NUMS).search(t, m.end())
        if not s:
            continue
        if T in nums(s.group(1)):
            U = max(nums(m.group(1)), default=0)
        A = max(nums(s.group(1)), default=0)
        if A and abs(A - T) / T < 0.03:
            near = (max(nums(m.group(1)), default=0), A)
        pairs.append((m.group(1).split(), s.group(1).split()))
    if U is None and near and near[0] <= near[1]:
        return round((near[1] - near[0]) / near[1] * 100, 2)
    if U is None and len(pairs) >= 2:  # B
        for w in (3, 2):
            for i in range(len(pairs) - 1, 0, -1):
                (u1, a1), (u2, a2) = pairs[i - 1], pairs[i]
                if abs(col_total(cells(a1, w)) + col_total(cells(a2, w)) - T) < 1:
                    U = col_total(cells(u1, w)) + col_total(cells(u2, w))
                    break
            if U is not None:
                break
    if U is None:  # C
        lab = r"(?:6\s?개월|3\s?개월|1\s?개월|15\s?일|2\s?주)(?:\s?확약)? "
        for a in reversed(list(re.finditer(r"6\s?개월(?:\s?확약)? " + NUMS, t))):
            seg = t[max(0, a.start() - 1500):a.start() + 1500]
            seg = re.sub(r" (?=(?:6|3|1)\s?개월|15\s?일|2\s?주)", " |", seg)  # '- 3개월' 의 3 이 앞 행 숫자로 먹히지 않게
            if Ts not in seg:
                continue
            w = 3 if "신청가격" in t[max(0, a.start() - 400):a.start()] else 2
            rows = {}
            off = seg.find(t[a.start():a.start() + 3])
            for m in re.finditer("(" + lab + ")" + NUMS, seg):  # 라벨별로 6개월 행에서 가장 가까운 것
                k = re.sub(r"\s|확약", "", m.group(1))
                if k not in rows or abs(m.start() - off) < abs(rows[k][0] - off):
                    rows[k] = (m.start(), m.group(2).split())
            tot = re.compile(TOTAL + NUMS).search(seg, off)
            if len(rows) >= 3 and tot and T in nums(tot.group(1)):
                S = sum(cells(r, w)[-1] for _, r in rows.values() if cells(r, w))
                if S <= T:
                    return round(S / T * 100, 2)
    if U is None:  # D
        for m in re.finditer(NUMS, t):
            x = m.group(1).split()
            i = max((j for j in (len(x) - 1, len(x) - 2) if j >= 0 and x[j] == Ts), default=None)
            if i is not None and len(x) % 6 == 0 and len(x) >= 12:
                w = len(x) // 6
                U = 0 if x[i - w] == "-" else n(x[i - w])
    if U is None:  # E
        m = re.search(r"확약 신청내역.{0,300}?합계 [\d,]+ ([\d,]+)", t)
        if m and n(m.group(1)) <= T:
            return round(n(m.group(1)) / T * 100, 2)
    return round((T - U) / T * 100, 2) if U is not None and U <= T else None


def inst_lockup(texts):
    """발행조건확정 원문들(최신 먼저) -> (기관경쟁률, 확약%). 정정본에 경쟁률 표가 없을 수 있어
    T 는 표가 있는 문서에서, 확약은 최신 문서부터 (정정으로 확약이 바뀐 사례: 에스켐)."""
    inst = T = None
    for t in texts:
        inst, T = ratio(t)
        if T:
            break
    lock = next((x for t in texts if T and (x := lockup(t, T)) is not None), None)
    return inst, lock


def price(t):
    m = re.search(r"확정\s?공모가액[^0-9]{0,40}([\d,]+)\s?원", t) or re.search(r"확정가액\s?([\d,]+)\s?원", t)
    return n(m.group(1)) if m else None


def band(t):
    """'희망공모가액 ○원 ~ ○원' (어순이 '공모희망가액' 인 문서도 있음: 오픈놀). 가장 많이 나온 값.
    정정 신고서는 앞머리 '정정 전/후' 표에 옛 값이 먼저 나오지만 본문엔 새 값이 훨씬 많다 (씨아이에스케미칼 2026-11)."""
    from collections import Counter
    ms = re.findall(r"(?:희망\s?공모|공모\s?희망)\s?가액[^0-9]{0,60}?([\d,]+)\s?원\s?~\s?([\d,]+)\s?원", t)
    return tuple(map(n, Counter(ms).most_common(1)[0][0])) if ms else (None, None)


def demand(t):
    """수요예측 기간 후보들. '수요예측 일시' 표(실제 일정)를 먼저, 위험요소 문단의 '수요예측 예정일은'(정정 때 안 고쳐지기도 함)은 나중."""
    tail = D + r"[^~]{0,12}~\s?(?:(\d{4})\s?년\s?)?(?:(\d{1,2})\s?월\s?)?(\d{1,2})\s?일"
    out = []
    for lab in (r"(?:일시|기간|일정|접수기간)(?:\s?국내)?", r"(?:예정\s?일은?|은)"):  # 유가 대형은 '일시 국내 ...'
        for m in re.finditer(r"수요\s?예측\s?" + lab + r"\s?:?\s?" + tail, t):
            y, mo, d, y2, mo2, d2 = m.groups()
            out.append((ymd(y, mo, d), ymd(y2 or y, mo2 or mo, d2)))
    return out


def sub_pay(t):
    """외국회사(증권예탁증권)처럼 API 항목이 비면 원문 공모조건 표에서 -> ((청약 시작, 끝), 납입일)."""
    m = re.search(r"일반\s?(?:청약자|투자자)\s?개시일\s?" + D + r".{0,30}?종료일\s?" + D, t)
    p = re.search(r"납\s?입\s?기\s?일\s?" + D, t)
    return (ymd(*m.groups()[:3]), ymd(*m.groups()[3:])) if m else (None, None), (ymd(*p.groups()) if p else None)


def lead_managers(t):
    """외국회사: API 인수인정보가 비면 원문 '대표주관회사인 ○○증권'."""
    return sorted(set(re.findall(r"대표주관회사(?:인|는|로)?\s?([가-힣A-Za-z]+증권)", t)))


def deposit_pct(t):
    m = re.search(r"일반청약자\s?청약증거금은\s?청약금액의\s?(\d+)\s?%", t) or re.search(r"일반청약자\s?(\d+)\s?%", t)
    return n(m.group(1)) if m else None


def min_shares(t):
    m = re.search(r"청약주식수\s?청약단위\s?([\d,]+)\s?주\s?이상", t)
    return n(m.group(1)) if m else None


def listing(t):
    """증권발행실적보고서 '상장일(매매개시일) 2026년 11월 11일(예정)'. 신고서·투자설명서엔 상장일이 없다
    (공모 끝난 뒤 거래소가 정함). 3년치 263종목 중 261 일치, 보고서는 보통 상장 7일 전에 나옴."""
    m = re.search(r"(?:상장일|매매\s?개시일)[^0-9]{0,20}(\d{4})\s?[년.]\s?(\d{1,2})\s?[월.]\s?(\d{1,2})", t)
    return ymd(*m.groups()) if m else None


def sector(t):
    """증권발행실적보고서 '업종구분' (KSIC 중분류 수준)."""
    m = re.search(r"업종구분\s+\S+\s+\S+\s+(.{2,60}?)\s+(?:2\.|Ⅱ)", t)
    return m.group(1) if m else None


RETAIL_ROW = r"일반\s?(?:투자자|청약자|합계)(?:\s?\([^)]*\))?\s?((?:[\d,.]+|-)(?: (?:[\d,.]+|-)){8,11})"


def retail_ratio(t):
    """증권발행실적보고서 일반청약자 행: 청약수량 / 최종 배정수량. 금액 칸은 증거금(50%)인 문서가 많아 안 씀."""
    m = re.search(RETAIL_ROW, t)
    if not m:
        return None
    x = [n(v) if v != "-" else 0 for v in m.group(1).split()]
    # 칸: 0 최초수량 1 비율 | 2 건수 3 청약수량 4 금액 5 비율 | 6 건수 7 최종수량 8 금액 9 비율
    q = x[2] if x[2] > x[3] else x[3]  # 건수 > 수량 이면 칸이 한 칸 밀린 문서(이지스)
    final = x[7] if len(x) >= 10 else x[-3]
    final = max(final, x[0])  # 미달이면 최종 < 최초 (넥스틸). 우리사주 이월이면 최종 > 최초 (유가)
    return round(q / final, 2) if final else None
