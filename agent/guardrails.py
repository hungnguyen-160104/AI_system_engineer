"""Lớp kiểm tra đầu ra, chạy bằng code sau khi LLM trả lời.

Prompt chỉ là lời dặn; lớp này mới là chốt chặn: mọi mã POL, mã SKU, mã đơn, số tiền, tỉ lệ %,
khoảng ngày xuất hiện trong câu trả lời đều phải truy được về dữ liệu gốc hoặc kết quả công cụ.
Không truy được -> yêu cầu LLM viết lại; vẫn không được -> gắn cảnh báo cho nhân viên.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from . import config
from .data import DataStore

RE_POL = re.compile(r"POL-[A-Z]+-\d+")
RE_SKU = re.compile(r"\b(?:MS|POD)-\d{3}\b")
RE_ORD = re.compile(r"\bORD-\d+\b")
RE_SO = re.compile(r"\d+(?:\.\d+)?")
# Số tiền: mọi số có đúng 2 chữ số thập phân, hoặc số đứng cạnh ký hiệu tiền tệ.
RE_TIEN = re.compile(
    r"(?<![\w.,-])(\d{1,6}[.,]\d{2})(?![\d.]*\d)"
    r"|(?<![\w.,-])(\d{1,6}(?:[.,]\d{1,2})?)\s*(?:USD|usd|đô\b|\$)"
    r"|(?:\$|USD\s)\s*(\d{1,6}(?:[.,]\d{1,2})?)"
)
RE_PHAN_TRAM = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")
RE_KHOANG_NGAY = re.compile(
    r"(\d+)\s*(?:-|–|—|đến|tới|to)\s*(\d+)\s*(?:ngày|business days?|working days?|days?)", re.IGNORECASE)
RE_TU_CHOI_GAN_DUNG = re.compile(r"Tài liệu hiện tại không có thông tin về nội dung này[^.\n]*\.?", re.IGNORECASE)
# Nội dung thuộc phạm vi chính sách -> phải có mã POL đi kèm.
RE_CHU_DE_CHINH_SACH = re.compile(
    r"đổi trả|hoàn tiền|(?:huỷ|hủy)\s*đơn|miễn (?:phí )?ship|vận chuyển|WELCOME10|mã giảm giá|ngày làm việc",
    re.IGNORECASE)
# Câu trả lời tự thừa nhận nguồn thiếu thông tin -> bắt buộc phải có câu từ chối chuẩn.
RE_THUA_NHAN_THIEU = re.compile(
    r"(?:tài liệu|catalog|chính sách|dữ liệu|file đơn hàng)[^.\n]{0,60}?(?:không|chưa) (?:có|ghi|nêu|đề cập|tìm thấy)"
    r"|không tìm thấy|không có thông tin|không có trong (?:tài liệu|catalog|file)",
    re.IGNORECASE)
# Model đôi khi "trích dẫn" kiểu [CATALOG] hay [MS-002]; chỉ mã POL mới là trích dẫn hợp lệ.
RE_NGOAC_THUA = re.compile(r"\s*\[(?:CATALOG|canh_bao|thong_tin|(?:MS|POD)-\d{3})\]", re.IGNORECASE)
# Model bọc mã SKU kiểu [[SKU: POD-002]] / [SKU: POD-002] / [[POD-002]] -> giữ mã, bỏ ngoặc.
RE_SKU_BOC_NGOAC = re.compile(
    r"\[\[\s*(?:SKU:?\s*)?((?:MS|POD)-\d{3})\s*\]\]|\[\s*SKU:?\s*((?:MS|POD)-\d{3})\s*\]", re.IGNORECASE)
RE_TU_CHOI_NOI_DONG = re.compile(r"[ \t]*" + re.escape(config.REFUSAL) + r"(\.*)")
RE_DUOI_BO_LUNG = re.compile(r"(?:\s*(?:Lưu ý|Note)\s*:)?[\s,;:–—-]*\Z", re.IGNORECASE)
RE_DONG_RONG = re.compile(r"\s*(?:>\s*)*(?:[-*_]|⚠️)[-*_\s⚠️]*")   # dòng chỉ còn ký hiệu trang trí, hết nội dung
# Lời hứa hẹn thay công ty. Không bắt khi đứng sau "không/chưa" ("không cam kết ngày giao").
RE_HUA_HEN = re.compile(
    r"(?<!không )(?<!chưa )(?<!không thể )(?:cam kết|chắc chắn sẽ|đảm bảo sẽ)"
    r"|\b(?:chúng tôi|chúng mình|chúng em|bên em|bên mình|em|mình|nhân viên|shop|công ty) sẽ "
    r"(?:liên hệ|cập nhật|thông báo|phản hồi|gọi lại|báo lại|xử lý|hoàn tiền|giao|gửi lại)"
    r"|\bwe(?:'ll| will)\b",
    re.IGNORECASE)


@dataclass(frozen=True)
class Violation:
    loai: str
    chi_tiet: str


def _dec(s: str) -> Decimal | None:
    try:
        return Decimal(s.replace(",", "."))
    except InvalidOperation:
        return None


def chuan_hoa_tu_choi(text: str) -> str:
    """Thay ký hiệu (và mọi cách diễn đạt gần đúng) bằng ĐÚNG câu từ chối chuẩn."""
    text = (text or "").replace(config.REFUSAL_MARKER, config.REFUSAL)
    return RE_TU_CHOI_GAN_DUNG.sub(config.REFUSAL, text)


def hoan_thien(text: str, thieu_du_lieu: bool = False) -> str:
    """Chuẩn hoá câu trả lời của LLM bằng code, không phụ thuộc việc LLM có nghe lời hay không:
    câu từ chối đúng nguyên văn; và hễ câu trả lời thừa nhận nguồn thiếu thông tin (hoặc công cụ
    báo không tìm thấy — `thieu_du_lieu`) thì chắc chắn có câu từ chối chuẩn.
    """
    text = RE_SKU_BOC_NGOAC.sub(lambda m: (m.group(1) or m.group(2)).upper(), chuan_hoa_tu_choi(text))
    text = RE_NGOAC_THUA.sub("", text).strip()
    if not text or la_tu_choi_hoan_toan(text):
        return text
    text = bo_sung_ma_pol(text)
    if not (config.REFUSAL in text or thieu_du_lieu or RE_THUA_NHAN_THIEU.search(text)):
        return text

    # Gỡ mọi chỗ câu từ chối bị chèn giữa câu, dọn dấu câu thừa,
    # rồi đặt đúng MỘT lần thành đoạn riêng ở cuối câu trả lời.
    text = RE_TU_CHOI_NOI_DONG.sub(lambda m: "." if m.group(1) else "", text)   # giữ dấu chấm của câu chứa nó
    text = re.sub(r"[ \t]+(?:và|nên|vì vậy|do đó)?[ \t]*([.,;])", r"\1", text)   # liên từ bị bỏ lửng
    text = re.sub(r"\.{2,}", ".", text)
    text = "\n".join(d for d in text.split("\n") if not RE_DONG_RONG.fullmatch(d)).strip()
    # Mảnh câu bị bỏ lửng ở cuối sau khi gỡ câu từ chối: "…[POL-SHIP-02]," hoặc "… Lưu ý:".
    text = RE_DUOI_BO_LUNG.sub("", text)
    if not text:
        return config.REFUSAL
    if text[-1] not in ".!?…":
        text += "."
    return text + "\n\n" + config.REFUSAL


# Dữ kiện chỉ có ở đúng một chính sách -> code tự gắn mã nếu LLM quên (đề yêu cầu LUÔN kèm mã POL).
_NGAY = r"\s*ngày(?: làm việc)?"
TRICH_DAN_BAT_BUOC = [
    (re.compile(r"(?:2\s*[-–]\s*4|3\s*[-–]\s*5)" + _NGAY), "POL-PROD-01"),
    (re.compile(r"7\s*[-–]\s*12" + _NGAY), "POL-SHIP-01"),
    (re.compile(r"14\s*[-–]\s*21" + _NGAY), "POL-SHIP-02"),
]


def bo_sung_ma_pol(text: str) -> str:
    """Nêu thời gian sản xuất/vận chuyển mà thiếu mã thì gắn mã vào ngay sau chỗ nêu đầu tiên."""
    for mau, ma in TRICH_DAN_BAT_BUOC:
        if ma not in text:
            text = mau.sub(lambda m, ma=ma: f"{m.group(0)} [{ma}]", text, count=1)
    return text


def la_tu_choi_hoan_toan(text: str) -> bool:
    tran = re.sub(r"[\s*_>#`\"'«»-]+", " ", text or "").strip()
    return tran == config.REFUSAL


def so_trong(obj) -> set[Decimal]:
    """Gom mọi con số trong một cấu trúc dữ liệu (kết quả công cụ) hoặc một đoạn văn."""
    kq: set[Decimal] = set()
    if isinstance(obj, dict):
        for v in obj.values():
            kq |= so_trong(v)
    elif isinstance(obj, (list, tuple, set)):
        for v in obj:
            kq |= so_trong(v)
    elif isinstance(obj, bool) or obj is None:
        pass
    elif isinstance(obj, (int, float, Decimal)):
        kq.add(Decimal(str(obj)))
    elif isinstance(obj, str):
        for m in RE_SO.findall(obj.replace(",", ".")):
            d = _dec(m)
            if d is not None:
                kq.add(d)
    return kq


def _khoang_ngay(text: str) -> set[tuple[int, int]]:
    return {(int(a), int(b)) for a, b in RE_KHOANG_NGAY.findall(text)}


class Guardrails:
    def __init__(self, store: DataStore):
        self.store = store
        van_ban_cs = " ".join(p.noi_dung for p in store.policies.values())

        self.so_goc: set[Decimal] = so_trong(van_ban_cs)
        for sp in store.catalog.values():
            for v in sp.bien_the:
                self.so_goc |= {v.gia, v.gia - v.phu_thu, v.phu_thu}
            self.so_goc |= so_trong(sp.ghi_chu) | so_trong(sp.ca_nhan_hoa)

        self.phan_tram_goc = {d for d in (_dec(x) for x in RE_PHAN_TRAM.findall(van_ban_cs)) if d is not None}

        sx = _khoang_ngay(store.policies["POL-PROD-01"].noi_dung) if "POL-PROD-01" in store.policies else set()
        sx |= {k for sp in store.catalog.values() for k in _khoang_ngay(sp.thoi_gian_san_xuat)}
        ship = {k for ma, p in store.policies.items() if ma.startswith("POL-SHIP") for k in _khoang_ngay(p.noi_dung)}
        # Cho phép cộng "sản xuất + vận chuyển" để ước tính tổng thời gian (2-4 + 7-12 = 9-16).
        self.khoang_ngay_goc = _khoang_ngay(van_ban_cs) | sx | {(a + c, b + d) for a, b in sx for c, d in ship}

    def kiem_tra(self, tra_loi: str, cau_hoi: str, so_tu_cong_cu: set[Decimal]) -> list[Violation]:
        vp: list[Violation] = []
        if not (tra_loi or "").strip():
            return [Violation("TRA_LOI_RONG", "Câu trả lời rỗng.")]

        for ma in sorted(set(RE_POL.findall(tra_loi))):
            if ma not in self.store.policies:
                vp.append(Violation("MA_POL_KHONG_TON_TAI", f"Mã chính sách {ma} không có trong tài liệu."))

        cau_hoi_hoa = cau_hoi.upper()
        for sku in sorted(set(RE_SKU.findall(tra_loi))):
            if sku not in self.store.catalog and sku not in cau_hoi_hoa:
                vp.append(Violation("SKU_KHONG_TON_TAI", f"SKU {sku} không có trong catalog."))
        for ma in sorted(set(RE_ORD.findall(tra_loi))):
            if ma not in self.store.orders and ma not in cau_hoi_hoa:
                vp.append(Violation("MA_DON_KHONG_TON_TAI", f"Mã đơn {ma} không có trong file đơn hàng."))

        duoc_phep = self.so_goc | so_tu_cong_cu | so_trong(cau_hoi)
        for m in RE_TIEN.finditer(tra_loi):
            raw = next(g for g in m.groups() if g)
            d = _dec(raw)
            if d is not None and d not in duoc_phep:
                vp.append(Violation("SO_TIEN_KHONG_CO_NGUON",
                                    f"Số tiền {raw} không có trong catalog, chính sách hay kết quả công cụ."))

        pt_duoc_phep = self.phan_tram_goc | {d for d in (_dec(x) for x in RE_PHAN_TRAM.findall(cau_hoi)) if d is not None}
        for raw in sorted(set(RE_PHAN_TRAM.findall(tra_loi))):
            d = _dec(raw)
            if d is not None and d not in pt_duoc_phep:
                vp.append(Violation("PHAN_TRAM_KHONG_CO_NGUON", f"Tỉ lệ {raw}% không có trong chính sách."))

        for a, b in sorted(_khoang_ngay(tra_loi) - self.khoang_ngay_goc - _khoang_ngay(cau_hoi)):
            vp.append(Violation("KHOANG_NGAY_KHONG_CO_NGUON", f"Khoảng thời gian {a}-{b} ngày không có trong chính sách."))

        if (not la_tu_choi_hoan_toan(tra_loi) and RE_CHU_DE_CHINH_SACH.search(tra_loi)
                and not RE_POL.search(tra_loi)):
            vp.append(Violation("THIEU_MA_POL", "Có nội dung chính sách nhưng chưa trích mã [POL-...]."))

        m = RE_HUA_HEN.search(tra_loi)
        if m:
            vp.append(Violation("HUA_HEN_THAY_CONG_TY",
                                f"Có lời hứa hẹn thay công ty: “{m.group(0)}”. Chỉ nêu điều kiện theo chính sách "
                                f"và việc cần kiểm tra, không hứa hành động hay kết quả."))

        # Bỏ trùng, giữ thứ tự.
        return list(dict.fromkeys(vp))


def phan_hoi_viet_lai(vi_pham: list[Violation]) -> str:
    """Thông điệp gửi lại LLM khi câu trả lời chưa đạt."""
    return (
        "[KIỂM TRA TỰ ĐỘNG — không phải câu hỏi mới] Câu trả lời vừa rồi chưa đạt:\n"
        + "\n".join(f"- {v.chi_tiet}" for v in vi_pham)
        + "\nHãy viết lại TOÀN BỘ câu trả lời cho câu hỏi trước đó, sửa các điểm trên. Mọi con số phải lấy "
          "nguyên từ catalog, chính sách hoặc kết quả công cụ (cần tính thì gọi `tinh_tien`). "
          f"Phần nào nguồn không có thì dùng {config.REFUSAL_MARKER}, không ước lượng."
    )


def canh_bao_cho_nhan_vien(vi_pham: list[Violation]) -> str:
    return (
        "\n\n---\n⚠️ **Kiểm tra tự động chưa xác minh được các điểm sau — vui lòng đối chiếu trước khi dùng:**\n"
        + "\n".join(f"- {v.chi_tiet}" for v in vi_pham)
    )
