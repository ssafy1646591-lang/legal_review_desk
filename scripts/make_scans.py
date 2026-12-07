"""가상 '스캔' 요청서 만들기.   python scripts/make_scans.py

실제 업무에서는 요청서가 종이를 스캔한 PDF 로 들어온다. 그 상황을 재현하려고,
공개 서식(금융실명법 제4조 제2항의 기재 항목, 검찰사건사무규칙 별지 서식의
금융계좌추적용 영장 항목)을 참고해 표 양식으로 그린 뒤 스캔한 것처럼 기울이고 잡음을 넣는다.

- 내용은 data/samples 의 가상 요청서와 같다 → 정답(expected.json)을 그대로 쓸 수 있다.
- 실제 서식의 배치·문구와 다를 수 있다. 모든 장에 '가상 문서' 워터마크를 넣는다.
- 결과: data/scans/*.pdf (여러 장짜리 PDF), data/scans/expected.json
"""
import json
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "scans"
FONT = "/System/Library/Fonts/AppleSDGothicNeo.ttc"   # macOS 기본 한글 글꼴
W, H = 1240, 1754                                     # A4, 150dpi
M = 110                                               # 여백


def font(size, bold=False):
    return ImageFont.truetype(FONT, size, index=6 if bold else 0)   # ttc 안의 굵기 번호


class Page:
    def __init__(self):
        self.img = Image.new("RGB", (W, H), "white")
        self.d = ImageDraw.Draw(self.img)
        self.y = M

    def text(self, s, size=24, bold=False, x=M, center=False, gap=14):
        f = font(size, bold)
        if center:
            x = (W - self.d.textlength(s, font=f)) / 2
        self.d.text((x, self.y), s, font=f, fill="black")
        self.y += size + gap

    def wrap(self, s, size=24, width=W - 2 * M, x=M, gap=10):
        """긴 문장을 폭에 맞춰 줄바꿈."""
        f, line = font(size), ""
        for ch in s:
            if self.d.textlength(line + ch, font=f) > width:
                self.d.text((x, self.y), line, font=f, fill="black")
                self.y += size + gap
                line = ""
            line += ch
        if line:
            self.d.text((x, self.y), line, font=f, fill="black")
            self.y += size + gap

    def rule(self, thick=2):
        self.d.line([(M, self.y), (W - M, self.y)], fill="black", width=thick)
        self.y += 16

    def table(self, rows, label_w=290, size=23):
        """[(항목, 값)] 을 칸이 있는 표로 그린다. 값이 길면 칸 안에서 줄바꿈."""
        f, x0, x1, x2 = font(size), M, M + label_w, W - M
        top = self.y
        self.d.line([(x0, top), (x2, top)], fill="black", width=2)
        for label, value in rows:
            lines, line = [], ""
            for ch in str(value):
                if self.d.textlength(line + ch, font=f) > x2 - x1 - 30:
                    lines.append(line)
                    line = ""
                line += ch
            lines.append(line)
            h = max(1, len(lines)) * (size + 12) + 22
            self.d.rectangle([x0, self.y, x1, self.y + h], fill=(242, 242, 242))
            self.d.text((x0 + 14, self.y + 12), label, font=font(size, True), fill="black")
            for i, ln in enumerate(lines):
                self.d.text((x1 + 16, self.y + 12 + i * (size + 12)), ln, font=f, fill="black")
            self.y += h
            self.d.line([(x0, self.y), (x2, self.y)], fill="black", width=1)
        for x in (x0, x1, x2):
            self.d.line([(x, top), (x, self.y)], fill="black", width=2 if x != x1 else 1)
        self.d.line([(x0, self.y), (x2, self.y)], fill="black", width=2)
        self.y += 26

    def seal(self, label, x, y):
        """도장 자리. 실제 관인처럼 보이지 않게 '가상'을 크게 적는다."""
        self.d.ellipse([x, y, x + 96, y + 96], outline=(200, 40, 40), width=4)
        self.d.text((x + 22, y + 18), "가상", font=font(26, True), fill=(200, 40, 40))
        self.d.text((x + 24, y + 54), label, font=font(18), fill=(200, 40, 40))

    def finish(self, seed):
        """워터마크 + 스캔 효과(누런 종이, 잡음, 살짝 기울어짐, 흐림)."""
        wm = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dw = ImageDraw.Draw(wm)
        for i in range(3):
            dw.text((180, 420 + i * 480), "가상 문서 · 포트폴리오용", font=font(70, True), fill=(0, 0, 0, 22))
        wm = wm.rotate(28, center=(W / 2, H / 2))
        img = Image.alpha_composite(self.img.convert("RGBA"), wm).convert("L")

        rng = np.random.default_rng(seed)
        a = np.asarray(img).astype(np.float32)
        a = a * 0.93 + 10 + rng.normal(0, 9, a.shape)          # 종이 색과 잡음
        img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
        img = img.rotate(random.Random(seed).uniform(-0.9, 0.9), fillcolor=235, expand=False)
        img = img.filter(ImageFilter.GaussianBlur(0.6))
        return Image.merge("RGB", (img, img, img.point(lambda v: v * 0.96)))   # 살짝 누렇게


def request_form(org, doc_no, date, rows, head, seal_label):
    """금융거래정보 제공 요구서 (금융실명법 제4조 제2항 기재 항목)."""
    p = Page()
    p.text(f"문서번호  {doc_no}", size=21)
    p.text("수    신  가상은행 금융거래정보 제공 담당부서", size=21)
    p.text(f"발    신  {org}", size=21, gap=40)
    p.text("금융거래정보 제공 요구서", size=44, bold=True, center=True, gap=40)
    p.table(rows)
    p.y += 10
    p.wrap("「금융실명거래 및 비밀보장에 관한 법률」 제4조에 따라 위와 같이 거래정보등의 제공을 요구합니다.", size=23)
    p.y += 30
    p.text(date, size=26, center=True, gap=50)
    p.text(head, size=34, bold=True, center=True)
    p.seal(seal_label, W / 2 + 190, p.y - 80)
    return p


def warrant(court, case_no, crime, rows, issued, valid_until):
    """압수·수색·검증 영장 (금융계좌추적용) 사본."""
    p = Page()
    p.d.rectangle([W - M - 120, M - 10, W - M, M + 40], outline="black", width=2)
    p.d.text((W - M - 92, M - 2), "사  본", font=font(26, True), fill="black")
    p.y += 50
    p.text("압수 · 수색 · 검증 영장", size=44, bold=True, center=True, gap=8)
    p.text("(금융계좌추적용)", size=26, center=True, gap=40)
    p.table([("사건번호", case_no), ("죄    명", crime)] + rows)
    p.wrap("위 사건에 관하여 아래와 같이 압수·수색·검증을 한다. 유효기간이 지나면 집행에 착수하지 못하며 "
           "영장을 반환하여야 한다.", size=23)
    p.y += 20
    p.text(f"유효기간  {valid_until}까지", size=26, bold=True, gap=30)
    p.text(issued, size=26, center=True, gap=40)
    p.text(f"{court}", size=30, bold=True, center=True)
    p.text("판사   ○ ○ ○", size=30, center=True)
    p.seal("판사", W / 2 + 160, p.y - 90)
    return p


def letter(org, date, title, paras, footer_head, contact):
    """일반 공문 (협조 요청)."""
    p = Page()
    p.text(org, size=40, bold=True, center=True, gap=20)
    p.rule(3)
    p.text("수신  가상은행장", size=24)
    p.text(f"제목  {title}", size=24, bold=True, gap=30)
    for s in paras:
        p.wrap(s, size=24)
        p.y += 8
    p.y += 50
    p.text(date, size=26, center=True, gap=40)
    p.text(footer_head, size=34, bold=True, center=True)
    p.seal("경찰서장", W / 2 + 170, p.y - 80)
    p.y += 80
    p.rule(1)
    p.text(contact, size=20)
    return p


DOCS = {
    "S01_영장_정상": [
        request_form("○○경찰서 수사과", "수사과-2026-1183", "2026. 11. 10.", [
            ("명의인 인적사항", "김가상  (900101-1******)"),
            ("요구 대상 거래기간", "2026. 1. 1. ~ 2026. 6. 30."),
            ("요구의 법적 근거", "형사소송법 제215조, 금융실명거래 및 비밀보장에 관한 법률 제4조 제1항 제1호"),
            ("사용 목적", "사기 피의사건 수사"),
            ("요구하는 거래정보등의 내용", "위 기간 명의인 명의 전 계좌의 입출금 거래내역 및 상대 계좌 정보"),
            ("담당자", "수사과  경위  이담당  (02-000-0000)"),
            ("책임자", "수사과장  경감  박책임"),
        ], "○○경찰서장", "경찰서장"),
        warrant("서울○○지방법원", "2026고단0000 (가상)", "사기", [
            ("피 의 자", "김가상  (900101-1******)"),
            ("계좌명의인", "피의자 본인"),
            ("거래기간", "2026. 1. 1. ~ 2026. 6. 30."),
            ("압수할 물건", "피의자 명의 계좌의 2026. 1. 1.부터 2026. 6. 30.까지의 거래내역"),
        ], "2026. 11. 3.", "2026. 11. 17."),
    ],
    "S02_경찰_협조공문": [
        letter("○ ○ 경 찰 서", "2026. 11. 20.", "수사 협조 요청", [
            "1. 귀 기관의 무궁한 발전을 기원합니다.",
            "2. 당서에서 수사 중인 보이스피싱 사건과 관련하여 아래 명의인의 계좌 거래내역이 긴급히 필요하오니 "
            "협조하여 주시기 바랍니다.",
            "    - 명의인: 이예시 (850315)",
            "    - 기간: 2026. 9. 1. ~ 2026. 10. 31.",
            "    - 요청 내용: 입출금 내역 일체",
            "3. 근거: 경찰관 직무집행법 제8조(사실의 확인 등)",
        ], "○○경찰서장", "담당: 형사과 경사 정담당 (02-000-0000)  /  형사과장 경정 한과장"),
    ],
    "S03_영장_유효기간만료": [
        request_form("○○지방검찰청", "형제-2026-0425", "2026. 11. 25.", [
            ("명의인 인적사항", "박샘플  (생년월일 1978. 4. 22.)"),
            ("요구 대상 거래기간", "2025. 7. 1. ~ 2025. 12. 31."),
            ("요구의 법적 근거", "형사소송법 제215조, 금융실명법 제4조 제1항 제1호"),
            ("사용 목적", "횡령 피의사건 수사"),
            ("요구하는 거래정보등의 내용", "명의인 명의 계좌 거래내역 (입출금, 이체 상대방)"),
            ("담당자", "수사관  오수사 (6급)"),
            ("책임자", "검사  윤검사"),
        ], "○○지방검찰청 검사장", "검사장"),
        warrant("서울○○지방법원", "2026고합0000 (가상)", "업무상횡령", [
            ("피 의 자", "박샘플"),
            ("계좌명의인", "피의자 본인"),
            ("거래기간", "2025. 7. 1. ~ 2025. 12. 31."),
            ("압수할 물건", "피의자 명의 계좌의 2025. 7. 1. ~ 2025. 12. 31. 거래내역"),
        ], "2026. 11. 4.", "2026. 11. 18."),
    ],
    "S04_세무서_책임자누락": [
        request_form("○○세무서 체납징세과", "체납-2026-2207", "2026. 11. 18.", [
            ("명의인 인적사항", "최다름  (주민등록번호 앞자리 720909)"),
            ("요구 대상 거래기간", "2026. 1. 1. ~ 2026. 10. 31."),
            ("요구의 법적 근거", "국세징수법 제9조, 금융실명법 제4조 제1항 제2호"),
            ("사용 목적", "체납자 재산조회 (체납액 6천만원)"),
            ("요구하는 거래정보등의 내용", "예금 잔액 및 입출금 거래내역"),
            ("담당자", "체납징세과  조사관  송담당 (7급)"),
            ("책임자", ""),
        ], "○○세무서장", "세무서장"),
    ],
    "S06_영장_범위초과": [
        request_form("○○경찰청 금융범죄수사대", "금수대-2026-0911", "2026. 11. 27.", [
            ("명의인 인적사항", "한가짜  (생년월일 95. 2. 14.)"),
            ("요구 대상 거래기간", "2025. 10. 1. ~ 2026. 9. 30."),
            ("요구의 법적 근거", "형사소송법 제215조, 금융실명법 제4조 제1항 제1호"),
            ("사용 목적", "전자금융거래법 위반 피의사건 수사"),
            ("요구하는 거래정보등의 내용", "명의 계좌 거래내역 및 접속 IP 기록"),
            ("담당자", "경위  서담당"),
            ("책임자", "경정  노책임"),
        ], "○○경찰청장", "경찰청장"),
        warrant("서울○○지방법원", "2026고단0000 (가상)", "전자금융거래법위반", [
            ("피 의 자", "한가짜"),
            ("계좌명의인", "피의자 본인"),
            ("거래기간", "2026. 1. 1. ~ 2026. 6. 30."),
            ("압수할 물건", "피의자 명의 계좌의 2026. 1. 1.부터 2026. 6. 30.까지 거래내역"),
        ], "2026. 11. 20.", "2026. 12. 4."),
    ],
    "S08_영장_통보유예": [
        request_form("○○지방검찰청 강력부", "강력-2026-0317", "2026. 11. 26.", [
            ("명의인 인적사항", "서허구  (880808-1******)"),
            ("요구 대상 거래기간", "2026. 4. 1. ~ 2026. 9. 30."),
            ("요구의 법적 근거", "형사소송법 제215조, 금융실명법 제4조 제1항 제1호"),
            ("사용 목적", "마약류관리법 위반 피의사건 수사"),
            ("요구하는 거래정보등의 내용", "입출금 내역 및 거래 상대방 인적사항"),
            ("담당자", "수사관  백수사 (7급)"),
            ("책임자", "부장검사  남부장"),
            ("통보유예 요청", "명의인에게 통보할 경우 증거 인멸 및 공범 도주 우려가 명백하므로 "
                         "금융실명법 제4조의2 제2항 제2호에 따라 6개월간 통보 유예를 요청함"),
        ], "○○지방검찰청 검사장", "검사장"),
        warrant("서울○○지방법원", "2026고합0000 (가상)", "마약류관리법위반", [
            ("피 의 자", "서허구  (880808-1******)"),
            ("계좌명의인", "피의자 본인"),
            ("거래기간", "2026. 4. 1. ~ 2026. 9. 30."),
            ("압수할 물건", "피의자 명의 계좌의 2026. 4. 1. ~ 2026. 9. 30. 거래내역"),
        ], "2026. 11. 20.", "2026. 12. 10."),
    ],
}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    expected = json.loads((ROOT / "data" / "samples" / "expected.json").read_text(encoding="utf-8"))
    out_expected = {}
    for n, (name, pages) in enumerate(DOCS.items()):
        imgs = [p.finish(seed=n * 10 + i) for i, p in enumerate(pages)]
        imgs[0].save(OUT / f"{name}.pdf", save_all=True, append_images=imgs[1:], resolution=150)
        for i, im in enumerate(imgs, 1):       # 화면의 '원본 보기'에 쓰는 쪽별 이미지
            im.save(OUT / f"{name}_p{i}.png")
        source = name[1:]                # S01_… → 01_… (같은 내용의 텍스트 요청서)
        out_expected[name] = expected[source]
        print(f"{name}.pdf  ({len(imgs)}쪽)")
    (OUT / "expected.json").write_text(json.dumps(out_expected, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
