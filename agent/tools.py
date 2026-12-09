"""Công cụ tất định mà LLM được gọi. Mọi con số về đơn hàng và tiền đều đi ra từ đây,
LLM không tự nhớ hay tự cộng trừ.
"""
from __future__ import annotations

from decimal import Decimal

from . import config
from .data import DataStore, Order, chuan_hoa_ma_don, tien

Y_NGHIA_TRANG_THAI = {
    "completed": "Đơn đã hoàn tất trên hệ thống. File không ghi ngày xuất xưởng hay ngày khách nhận hàng.",
    "pending": "Đơn đang chờ xử lý, chưa hoàn thành. Không được khẳng định ngày giao cụ thể.",
    "cancelled": "Đơn đã huỷ.",
    "refunded": "Đơn đã hoàn tiền.",
}

GIOI_HAN_DU_LIEU_DON = (
    "File đơn hàng chỉ có NGÀY đặt (không có giờ) và không ghi đơn đã vào sản xuất, đã xuất xưởng "
    "hay ngày giao. Vì vậy không được khẳng định ngày giao cụ thể và không được tự xác nhận "
    "huỷ đơn — nhân viên phải kiểm tra thời điểm đặt và tình trạng sản xuất trên hệ thống."
)

# Khai báo công cụ ở dạng JSON Schema thuần — không phụ thuộc nhà cung cấp LLM.
TOOL_DECLARATIONS = [
    {
        "name": "tra_cuu_don_hang",
        "description": (
            "Tra cứu đơn hàng trong file đơn hàng theo mã đơn (ví dụ ORD-1016) HOẶC theo email khách. "
            "Trả về trạng thái, sản phẩm, nội dung cá nhân hoá, tổng tiền (tổng hệ thống ghi và tổng "
            "tính lại) cùng các cảnh báo dữ liệu. Bắt buộc gọi mỗi khi câu hỏi nhắc tới một đơn cụ thể."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "ma_don": {"type": "string", "description": "Mã đơn, ví dụ 'ORD-1016'. Bỏ trống nếu tra theo email."},
                "email": {"type": "string", "description": "Email khách. Bỏ trống nếu tra theo mã đơn."},
            },
        },
    },
    {
        "name": "tinh_tien",
        "description": (
            "Tính tiền một đơn dự kiến theo đúng catalog và chính sách: tiền hàng, giảm giá WELCOME10, "
            "phí ship nội địa Mỹ, miễn ship từ 75 USD, tổng cộng. Bắt buộc gọi khi cần cộng tiền nhiều "
            "sản phẩm, áp mã giảm giá, hoặc xét miễn ship — không tự tính nhẩm."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "san_pham": {
                    "type": "array",
                    "description": "Danh sách dòng sản phẩm trong đơn.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "sku": {"type": "string", "description": "Mã SKU, ví dụ 'MS-002'."},
                            "bien_the": {"type": "string",
                                         "description": "Kích thước/size đúng như catalog, ví dụ '18x24in', 'XL'. "
                                                        "Bỏ trống nếu sản phẩm chỉ có một biến thể."},
                            "so_luong": {"type": "integer", "description": "Số lượng, mặc định 1."},
                        },
                        "required": ["sku"],
                    },
                },
                "dung_ma_welcome10": {"type": "boolean", "description": "Khách có dùng mã WELCOME10 không."},
                "giao_quoc_te": {"type": "boolean", "description": "true nếu giao ngoài nước Mỹ."},
            },
            "required": ["san_pham"],
        },
    },
]


def don_thanh_dict(o: Order) -> dict:
    return {
        "ma_don": o.ma_don,
        "ngay_dat": o.ngay_dat,
        "kenh": o.kenh,
        "ten_khach": o.ten_khach,
        "email": o.email,
        "sku": o.sku,
        "san_pham": o.san_pham,
        "so_luong": o.so_luong,
        "don_gia_usd": str(o.don_gia),
        "giam_gia_usd": str(o.giam_gia),
        "phi_ship_usd": str(o.phi_ship),
        "tong_he_thong_ghi_usd": str(o.tong_ghi),
        "tong_tinh_lai_usd": str(o.tong_tinh_lai),
        "tong_khop": o.tong_ghi == o.tong_tinh_lai,
        "trang_thai": o.trang_thai,
        "y_nghia_trang_thai": Y_NGHIA_TRANG_THAI.get(o.trang_thai, "Trạng thái không xác định."),
        "noi_dung_ca_nhan_hoa": o.noi_dung_ca_nhan_hoa or None,
        "ghi_chu_trong_file": o.ghi_chu or None,
        "canh_bao": [f.mo_ta for f in o.canh_bao],
        "da_chuan_hoa": [f.mo_ta for f in o.flags if f.muc != "canh_bao"],
    }


def tra_cuu_don_hang(store: DataStore, ma_don: str | None = None, email: str | None = None) -> dict:
    ma_don = (ma_don or "").strip()
    email = (email or "").strip()
    if not ma_don and not email:
        return {"loi": "Cần mã đơn hoặc email khách để tra cứu. Hãy hỏi lại nhân viên."}

    if ma_don:
        o = store.tim_don_theo_ma(ma_don)
        ds = [o] if o else []
        tieu_chi = f"mã đơn {chuan_hoa_ma_don(ma_don)}"
    else:
        ds = store.tim_don_theo_email(email)
        tieu_chi = f"email {email.lower()}"

    if not ds:
        return {
            "tim_thay": False,
            "thong_bao": f"Không có đơn nào khớp {tieu_chi} trong file đơn hàng. "
                         f"Không được đoán thông tin đơn — dùng câu từ chối chuẩn.",
        }
    return {
        "tim_thay": True,
        "tieu_chi": tieu_chi,
        "so_don": len(ds),
        "don_hang": [don_thanh_dict(o) for o in ds],
        "gioi_han_du_lieu": GIOI_HAN_DU_LIEU_DON,
    }


def tinh_tien(store: DataStore, san_pham: list[dict] | None = None,
              dung_ma_welcome10: bool = False, giao_quoc_te: bool = False) -> dict:
    if not san_pham:
        return {"loi": "Chưa có sản phẩm nào để tính tiền."}

    dong, tien_hang = [], Decimal("0.00")
    for item in san_pham:
        sku = str(item.get("sku", "")).strip().upper()
        sp = store.catalog.get(sku)
        if sp is None:
            return {"loi": f"SKU '{sku}' không có trong catalog. Không được đoán giá."}
        bt = sp.tim_bien_the(item.get("bien_the"))
        if bt is None:
            return {"loi": f"{sku} không có biến thể '{item.get('bien_the')}'. "
                           f"Catalog chỉ có: {', '.join(v.ten for v in sp.bien_the)}. Không được đoán giá."}
        try:
            sl = int(item.get("so_luong") or 1)
        except (TypeError, ValueError):
            return {"loi": f"Số lượng '{item.get('so_luong')}' không hợp lệ."}
        if sl < 1:
            return {"loi": "Số lượng phải từ 1 trở lên."}
        thanh_tien = tien(bt.gia * sl)
        tien_hang += thanh_tien
        dong.append({
            "sku": sku, "ten": sp.ten, "bien_the": bt.ten, "so_luong": sl,
            "don_gia_usd": str(bt.gia), "thanh_tien_usd": str(thanh_tien),
            **({"ghi_chu": f"Đơn giá đã gồm phụ thu {bt.phu_thu} USD cho size {bt.ten}."} if bt.phu_thu else {}),
        })

    giam = tien(tien_hang * config.DISCOUNT_RATE) if dung_ma_welcome10 else Decimal("0.00")
    sau_giam = tien_hang - giam
    kq = {
        "cac_dong": dong,
        "tien_hang_usd": str(tien_hang),
        "giam_gia_usd": str(giam),
        "tien_hang_sau_giam_usd": str(sau_giam),
    }
    if dung_ma_welcome10:
        kq["ghi_chu_giam_gia"] = ("WELCOME10 giảm 10% tiền hàng, 1 lần/khách, không cộng dồn, không áp dụng "
                                  "cho phí ship [POL-DISC-01]. Nhân viên cần kiểm tra khách chưa từng dùng mã.")

    if giao_quoc_te:
        kq.update({
            "phi_ship_usd": None,
            "tong_cong_usd": None,
            "ghi_chu_ship": (f"Giao quốc tế: phí ship tính theo khu vực, tối thiểu {config.SHIP_FEE_INTL_MIN} USD; "
                             f"tài liệu KHÔNG có bảng phí theo từng quốc gia [POL-SHIP-02] nên không tính được "
                             f"phí ship và tổng cộng chính xác — phần này phải dùng câu từ chối chuẩn."),
        })
        return kq

    mien_ship = sau_giam >= config.FREE_SHIP_THRESHOLD
    ship = Decimal("0.00") if mien_ship else config.SHIP_FEE_US
    kq.update({
        "phi_ship_usd": str(ship),
        "tong_cong_usd": str(sau_giam + ship),
        "ghi_chu_ship": (
            f"Miễn phí ship vì tiền hàng sau giảm {sau_giam} USD đạt ngưỡng {config.FREE_SHIP_THRESHOLD} USD [POL-SHIP-01]."
            if mien_ship else
            f"Phí ship nội địa Mỹ {config.SHIP_FEE_US} USD/đơn vì tiền hàng sau giảm {sau_giam} USD "
            f"dưới ngưỡng miễn ship {config.FREE_SHIP_THRESHOLD} USD [POL-SHIP-01]."
        ),
    })
    return kq


def goi_cong_cu(store: DataStore, ten: str, tham_so: dict | None) -> dict:
    """Điểm vào duy nhất cho agent. Không bao giờ ném lỗi ra ngoài — lỗi trả về dạng dữ liệu."""
    tham_so = dict(tham_so or {})
    try:
        if ten == "tra_cuu_don_hang":
            return tra_cuu_don_hang(store, tham_so.get("ma_don"), tham_so.get("email"))
        if ten == "tinh_tien":
            return tinh_tien(store, tham_so.get("san_pham"), bool(tham_so.get("dung_ma_welcome10")),
                             bool(tham_so.get("giao_quoc_te")))
        return {"loi": f"Không có công cụ tên '{ten}'."}
    except Exception as e:  # noqa: BLE001 — công cụ lỗi thì báo cho LLM, không làm sập phiên chat
        return {"loi": f"Công cụ {ten} gặp lỗi: {type(e).__name__}: {e}"}
