"""Nạp và làm sạch dữ liệu: catalog, chính sách, đơn hàng.

Nguyên tắc với đơn hàng: CHUẨN HOÁ và GẮN CỜ, không xoá, không sửa im lặng.
Mọi phát hiện đều theo quy tắc chung (không viết cứng mã đơn), nên vẫn đúng khi file có thêm đơn.
"""
from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

from . import config

CENT = Decimal("0.01")


def tien(x) -> Decimal:
    """Chuyển về Decimal 2 chữ số, làm tròn kiểu kế toán (0.005 -> 0.01)."""
    return Decimal(str(x).strip()).quantize(CENT, rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------- Catalog

@dataclass(frozen=True)
class Variant:
    ten: str                      # ví dụ "18x24in", "2XL", "11oz"
    gia: Decimal                  # giá bán cuối cùng (đã gồm phụ thu nếu có)
    phu_thu: Decimal = Decimal("0.00")


def _khoa_bien_the(s: str) -> str:
    """Chuẩn hoá tên biến thể để so khớp: '18 x 24 in' == '18x24in' == '18X24'."""
    k = (s or "").lower().replace("×", "x").replace('"', "")
    k = re.sub(r"\s+", "", k)
    k = re.sub(r"(inch|in)$", "", k)
    return {"xxl": "2xl"}.get(k, k)


@dataclass
class Product:
    sku: str
    ten: str
    loai: str
    bien_the: list[Variant]
    chat_lieu_in: str
    thoi_gian_san_xuat: str
    ca_nhan_hoa: str
    ghi_chu: str

    @property
    def co_ca_nhan_hoa(self) -> bool:
        return self.ca_nhan_hoa.strip().lower().startswith("có")

    def tim_bien_the(self, ten: str | None) -> Variant | None:
        """Tìm biến thể theo tên. Sản phẩm chỉ có 1 biến thể thì không cần nêu tên."""
        if len(self.bien_the) == 1 and not (ten or "").strip():
            return self.bien_the[0]
        khoa = _khoa_bien_the(ten or "")
        for v in self.bien_the:
            if _khoa_bien_the(v.ten) == khoa:
                return v
        if len(self.bien_the) == 1 and khoa and khoa in _khoa_bien_the(self.bien_the[0].ten):
            return self.bien_the[0]          # "38x41cm" khớp "One size 38x41cm"
        return None

    def bien_the_tu_ten_don(self, ten_san_pham_trong_don: str) -> Variant | None:
        """Đơn hàng ghi biến thể trong tên: 'Custom Photo T-Shirt 2XL' -> biến thể 2XL."""
        if len(self.bien_the) == 1:
            return self.bien_the[0]
        phan_du = ten_san_pham_trong_don
        if phan_du.lower().startswith(self.ten.lower()):
            phan_du = phan_du[len(self.ten):]
        for tu in phan_du.split():
            v = self.tim_bien_the(tu)
            if v:
                return v
        return None


def _tach_bien_the(kich_thuoc: str, gia: str, ghi_chu: str) -> list[Variant]:
    ds_gia = [tien(g) for g in gia.split("/")]
    kich_thuoc = kich_thuoc.strip()
    if len(ds_gia) > 1:                                   # "8x12in / 12x18in" + "24.95 / 34.95"
        ds_ten = [t.strip() for t in kich_thuoc.split(" / ")]
        if len(ds_ten) != len(ds_gia):
            raise ValueError(f"Số biến thể và số giá không khớp: {kich_thuoc!r} vs {gia!r}")
    elif re.fullmatch(r"\w+(/\w+)+", kich_thuoc):          # "S/M/L/XL/2XL" + một giá chung
        ds_ten = kich_thuoc.split("/")
        ds_gia = ds_gia * len(ds_ten)
    else:                                                 # "11oz", "One size 38x41cm"
        ds_ten = [kich_thuoc]

    # Phụ thu theo size, chỉ áp dụng khi catalog ghi rõ (hiện chỉ POD-001 size 2XL).
    phu_thu: dict[str, Decimal] = {}
    for m in re.finditer(r"Size (\w+) phụ thu \+?([\d.]+\d) USD", ghi_chu):
        phu_thu[_khoa_bien_the(m.group(1))] = tien(m.group(2))

    return [
        Variant(ten=t, gia=g + phu_thu.get(_khoa_bien_the(t), Decimal("0.00")),
                phu_thu=phu_thu.get(_khoa_bien_the(t), Decimal("0.00")))
        for t, g in zip(ds_ten, ds_gia)
    ]


def load_catalog(path: Path = config.CATALOG_CSV) -> dict[str, Product]:
    catalog: dict[str, Product] = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            sku = r["sku"].strip().upper()
            catalog[sku] = Product(
                sku=sku,
                ten=r["ten_san_pham"].strip(),
                loai=r["loai"].strip(),
                bien_the=_tach_bien_the(r["kich_thuoc_bien_the"], r["gia_ban_usd"], r["ghi_chu"]),
                chat_lieu_in=r["chat_lieu_in"].strip(),
                thoi_gian_san_xuat=r["thoi_gian_san_xuat"].strip(),
                ca_nhan_hoa=r["ca_nhan_hoa"].strip(),
                ghi_chu=r["ghi_chu"].strip(),
            )
    return catalog


# ---------------------------------------------------------------- Chính sách

@dataclass(frozen=True)
class Policy:
    ma: str
    chu_de: str
    noi_dung: str


def load_policies(path: Path = config.POLICIES_JSON) -> tuple[dict[str, Policy], list[str]]:
    """Trả về (chính sách theo mã, danh sách chủ đề cố ý không có trong tài liệu)."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    policies = {p["ma"]: Policy(p["ma"], p["chu_de"], p["noi_dung"]) for p in raw["chinh_sach"]}
    return policies, list(raw.get("chu_de_khong_co_trong_tai_lieu", []))


# ---------------------------------------------------------------- Đơn hàng

CANH_BAO = "canh_bao"     # cần nhân viên kiểm tra
THONG_TIN = "thong_tin"   # đã chuẩn hoá / lưu ý, không phải lỗi


@dataclass(frozen=True)
class Flag:
    ma: str
    muc: str
    mo_ta: str


@dataclass
class Order:
    ma_don: str
    ngay_dat: str                 # ISO YYYY-MM-DD nếu đọc được
    kenh: str
    ten_khach: str
    email: str | None
    sku: str
    san_pham: str
    so_luong: int
    don_gia: Decimal
    giam_gia: Decimal
    phi_ship: Decimal
    tong_ghi: Decimal             # tổng tiền như hệ thống ghi
    trang_thai: str
    noi_dung_ca_nhan_hoa: str
    ghi_chu: str
    flags: list[Flag] = field(default_factory=list)

    @property
    def tien_hang_sau_giam(self) -> Decimal:
        return tien(self.so_luong * self.don_gia - self.giam_gia)

    @property
    def tong_tinh_lai(self) -> Decimal:
        """quantity × unit_price_usd − discount_usd + shipping_fee_usd"""
        return tien(self.tien_hang_sau_giam + self.phi_ship)

    @property
    def canh_bao(self) -> list[Flag]:
        return [f for f in self.flags if f.muc == CANH_BAO]


def _chuan_hoa_ngay(raw: str) -> tuple[str, Flag | None]:
    raw = raw.strip()
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date().isoformat(), None
    except ValueError:
        pass
    try:
        iso = datetime.strptime(raw, "%m/%d/%Y").date().isoformat()
        return iso, Flag("NGAY_SAI_DINH_DANG", CANH_BAO,
                         f"Ngày gốc ghi '{raw}' (MM/DD/YYYY), đã chuẩn hoá thành {iso}.")
    except ValueError:
        return raw, Flag("NGAY_KHONG_DOC_DUOC", CANH_BAO, f"Không đọc được ngày '{raw}'.")


def _chuan_hoa_kenh(raw: str) -> tuple[str, Flag | None]:
    raw = raw.strip()
    chuan = config.CHANNELS.get(raw.lower())
    if chuan is None:
        return raw, Flag("KENH_KHONG_XAC_DINH", CANH_BAO, f"Kênh bán '{raw}' không nằm trong 4 kênh chuẩn.")
    if chuan != raw:
        return chuan, Flag("KENH_DA_CHUAN_HOA", THONG_TIN, f"Kênh gốc ghi '{raw}', đã chuẩn hoá thành '{chuan}'.")
    return chuan, None


def load_orders(path: Path = config.ORDERS_CSV, catalog: dict[str, Product] | None = None) -> dict[str, Order]:
    orders: dict[str, Order] = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            flags: list[Flag] = []

            ngay, fl = _chuan_hoa_ngay(r["order_date"])
            if fl:
                flags.append(fl)
            kenh, fl = _chuan_hoa_kenh(r["channel"])
            if fl:
                flags.append(fl)

            email = r["customer_email"].strip().lower() or None
            if email is None:
                flags.append(Flag("THIEU_EMAIL", CANH_BAO,
                                  "Đơn thiếu email khách — không tra được theo email, cần bổ sung."))
            elif not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                flags.append(Flag("EMAIL_SAI_DINH_DANG", CANH_BAO, f"Email '{email}' sai định dạng."))

            try:
                o = Order(
                    ma_don=r["order_id"].strip().upper(),
                    ngay_dat=ngay,
                    kenh=kenh,
                    ten_khach=r["customer_name"].strip(),
                    email=email,
                    sku=r["sku"].strip().upper(),
                    san_pham=r["product_name"].strip(),
                    so_luong=int(r["quantity"]),
                    don_gia=tien(r["unit_price_usd"]),
                    giam_gia=tien(r["discount_usd"] or 0),
                    phi_ship=tien(r["shipping_fee_usd"] or 0),
                    tong_ghi=tien(r["total_stated_usd"]),
                    trang_thai=r["status"].strip().lower(),
                    noi_dung_ca_nhan_hoa=r["personalization_text"].strip(),
                    ghi_chu=r["note"].strip(),
                    flags=flags,
                )
            except (ValueError, InvalidOperation) as e:
                raise ValueError(f"Dòng đơn {r.get('order_id')!r} có số liệu không đọc được: {e}") from e

            if o.ma_don in orders:
                o.flags.append(Flag("TRUNG_MA_DON", CANH_BAO, f"Mã đơn {o.ma_don} xuất hiện nhiều lần trong file."))
                o.ma_don = f"{o.ma_don}#2"
            _kiem_tra_don(o, catalog)
            orders[o.ma_don] = o

    _gan_co_trung_don(orders)
    return orders


def _kiem_tra_don(o: Order, catalog: dict[str, Product] | None) -> None:
    add = o.flags.append

    # (3) Tổng tiền hệ thống ghi phải khớp công thức.
    if o.tong_ghi != o.tong_tinh_lai:
        add(Flag("SAI_TONG_TIEN", CANH_BAO,
                 f"Tổng hệ thống ghi {o.tong_ghi} USD nhưng tính lại theo công thức "
                 f"(số lượng × đơn giá − giảm giá + phí ship) là {o.tong_tinh_lai} USD."))

    # (5) Phí ship so với ngưỡng miễn ship [POL-SHIP-01].
    du_mien_ship = o.tien_hang_sau_giam >= config.FREE_SHIP_THRESHOLD
    if o.phi_ship == 0 and not du_mien_ship:
        add(Flag("MIEN_SHIP_DUOI_NGUONG", CANH_BAO,
                 f"Đơn ghi miễn ship nhưng tiền hàng sau giảm chỉ {o.tien_hang_sau_giam} USD, "
                 f"dưới ngưỡng miễn ship {config.FREE_SHIP_THRESHOLD} USD [POL-SHIP-01] — cần kiểm tra."))
    elif o.phi_ship > 0 and du_mien_ship:
        add(Flag("THU_SHIP_DU_DIEU_KIEN_MIEN", CANH_BAO,
                 f"Tiền hàng sau giảm {o.tien_hang_sau_giam} USD đạt ngưỡng miễn ship "
                 f"nhưng đơn vẫn ghi phí ship {o.phi_ship} USD [POL-SHIP-01] — cần kiểm tra."))
    elif o.phi_ship not in (Decimal("0.00"), config.SHIP_FEE_US):
        add(Flag("PHI_SHIP_KHAC_MUC_NOI_DIA", CANH_BAO,
                 f"Phí ship {o.phi_ship} USD khác mức nội địa Mỹ {config.SHIP_FEE_US} USD — "
                 f"cần kiểm tra (có thể là đơn quốc tế)."))

    # (6) Trạng thái.
    if o.trang_thai == "pending":
        add(Flag("DON_CHUA_HOAN_THANH", CANH_BAO,
                 "Đơn đang pending — chưa hoàn thành, không tính vào doanh thu đã hoàn thành, "
                 "không được khẳng định ngày giao cụ thể."))
    elif o.trang_thai in ("cancelled", "refunded"):
        add(Flag("KHONG_TINH_DOANH_THU", THONG_TIN,
                 f"Đơn {o.trang_thai} — không tính vào doanh thu đã hoàn thành."))
    elif o.trang_thai not in config.STATUSES:
        add(Flag("TRANG_THAI_LA", CANH_BAO, f"Trạng thái '{o.trang_thai}' không nằm trong danh sách chuẩn."))

    # Giảm giá: tài liệu chỉ có mã WELCOME10 = 10% tiền hàng [POL-DISC-01].
    if o.giam_gia > 0:
        ky_vong = tien(o.so_luong * o.don_gia * config.DISCOUNT_RATE)
        if o.giam_gia != ky_vong:
            add(Flag("GIAM_GIA_BAT_THUONG", CANH_BAO,
                     f"Giảm giá {o.giam_gia} USD không khớp mức 10% của {config.DISCOUNT_CODE} "
                     f"({ky_vong} USD) [POL-DISC-01] — cần kiểm tra."))

    # Đối chiếu với catalog.
    if catalog is not None:
        sp = catalog.get(o.sku)
        if sp is None:
            add(Flag("SKU_KHONG_CO_TRONG_CATALOG", CANH_BAO, f"SKU {o.sku} không có trong catalog."))
        else:
            bt = sp.bien_the_tu_ten_don(o.san_pham)
            gia_hop_le = {bt.gia} if bt else {v.gia for v in sp.bien_the}
            if o.don_gia not in gia_hop_le:
                add(Flag("DON_GIA_KHONG_KHOP_CATALOG", CANH_BAO,
                         f"Đơn giá {o.don_gia} USD không khớp giá catalog của {o.sku} "
                         f"({', '.join(str(g) for g in sorted(gia_hop_le))} USD)."))


def _gan_co_trung_don(orders: dict[str, Order]) -> None:
    """(4) Hai đơn khác mã nhưng giống hệt mọi thông tin -> nghi trùng. Chỉ gắn cờ, KHÔNG xoá."""
    nhom: dict[tuple, list[Order]] = {}
    for o in orders.values():
        khoa = (o.ngay_dat, o.ten_khach.lower(), o.email, o.sku, o.san_pham.lower(), o.so_luong,
                o.don_gia, o.giam_gia, o.phi_ship, o.noi_dung_ca_nhan_hoa.lower())
        nhom.setdefault(khoa, []).append(o)
    for ds in nhom.values():
        if len(ds) > 1:
            for o in ds:
                khac = ", ".join(x.ma_don for x in ds if x is not o)
                o.flags.append(Flag("NGHI_TRUNG_DON", CANH_BAO,
                                    f"Giống hệt đơn {khac} (cùng khách, ngày, sản phẩm, số tiền) — "
                                    f"nghi trùng đơn, cần nhân viên xác minh; hệ thống không tự xoá."))


# ---------------------------------------------------------------- Kho dữ liệu

@dataclass
class DataStore:
    catalog: dict[str, Product]
    policies: dict[str, Policy]
    chu_de_khong_co: list[str]
    orders: dict[str, Order]

    @classmethod
    def load(cls) -> "DataStore":
        catalog = load_catalog()
        policies, chu_de_khong_co = load_policies()
        return cls(catalog, policies, chu_de_khong_co, load_orders(catalog=catalog))

    def tim_don_theo_ma(self, ma: str) -> Order | None:
        return self.orders.get(chuan_hoa_ma_don(ma))

    def tim_don_theo_email(self, email: str) -> list[Order]:
        email = (email or "").strip().lower()
        return [o for o in self.orders.values() if email and o.email == email]


def chuan_hoa_ma_don(ma: str) -> str:
    """'ord1016', '1016', ' ORD-1016 ' -> 'ORD-1016'."""
    s = (ma or "").strip().upper()
    m = re.fullmatch(r"(?:ORD)?[-\s]?(\d+)", s)
    return f"ORD-{m.group(1)}" if m else s


def tong_hop_doanh_thu(orders: dict[str, Order]) -> dict:
    """Doanh thu đã hoàn thành: chỉ đơn completed, dùng tổng TÍNH LẠI (không tin tổng ghi sai)."""
    hoan_thanh = [o for o in orders.values() if o.trang_thai == "completed"]
    nghi_trung = [o for o in hoan_thanh if any(f.ma == "NGHI_TRUNG_DON" for f in o.flags)]
    # Nếu xác minh đúng là trùng thì mỗi nhóm chỉ giữ 1 đơn -> phần doanh thu "có thể bị đếm thừa".
    da_thay: set[tuple] = set()
    dem_thua = Decimal("0.00")
    for o in nghi_trung:
        khoa = (o.ngay_dat, o.email, o.sku, o.san_pham, o.tong_tinh_lai)
        if khoa in da_thay:
            dem_thua += o.tong_tinh_lai
        da_thay.add(khoa)
    tong = sum((o.tong_tinh_lai for o in hoan_thanh), Decimal("0.00"))
    theo_kenh: dict[str, Decimal] = {}
    for o in hoan_thanh:
        theo_kenh[o.kenh] = theo_kenh.get(o.kenh, Decimal("0.00")) + o.tong_tinh_lai
    return {
        "so_don_hoan_thanh": len(hoan_thanh),
        "doanh_thu_hoan_thanh": tong,
        "doanh_thu_theo_tong_ghi": sum((o.tong_ghi for o in hoan_thanh), Decimal("0.00")),
        "co_the_dem_thua_do_trung": dem_thua,
        "doanh_thu_neu_loai_don_trung": tong - dem_thua,
        "theo_kenh": dict(sorted(theo_kenh.items())),
        "don_khong_tinh": {o.ma_don: o.trang_thai for o in orders.values() if o.trang_thai != "completed"},
    }
