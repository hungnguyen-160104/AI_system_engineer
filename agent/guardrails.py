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
    r"đổi trả|hoàn tiền|(?:huỷ|hủy)\s*đơn|miễn (?:phí )?ship|phí ship|vận chuyển|WELCOME10|mã giảm giá|ngày làm việc",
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
        "\n\n---\n⚠️ **Kiểm tra tự động chưa xác minh được các điểm sau — vui lòng đối chiếu trước khi gửi khách:**\n"
        + "\n".join(f"- {v.chi_tiet}" for v in vi_pham)
    )
