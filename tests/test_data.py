"""Kiểm thử lớp dữ liệu — chạy không cần API key."""
from decimal import Decimal

import pytest

from agent import config
from agent.data import CANH_BAO, DataStore, chuan_hoa_ma_don, tong_hop_doanh_thu


@pytest.fixture(scope="module")
def store() -> DataStore:
    return DataStore.load()


def ma_co(order) -> set[str]:
    return {f.ma for f in order.flags}


# ------------------------------------------------------------ Catalog

def test_catalog_du_22_sku(store):
    assert len(store.catalog) == 22
    assert sum(s.startswith("MS-") for s in store.catalog) == 12
    assert sum(s.startswith("POD-") for s in store.catalog) == 10


def test_gia_theo_tung_kich_thuoc(store):
    ms002 = store.catalog["MS-002"]
    assert [(v.ten, v.gia) for v in ms002.bien_the] == [
        ("12x18in", Decimal("44.95")), ("18x24in", Decimal("59.95")), ("24x36in", Decimal("84.95"))]
    assert ms002.tim_bien_the("18x24").gia == Decimal("59.95")
    assert ms002.tim_bien_the("18 X 24 in").gia == Decimal("59.95")
    assert ms002.tim_bien_the("8x12") is None          # size không có trong catalog -> không đoán giá


def test_phu_thu_2xl_chi_ap_dung_pod001(store):
    assert store.catalog["POD-001"].tim_bien_the("2XL").gia == Decimal("27.95")
    assert store.catalog["POD-001"].tim_bien_the("L").gia == Decimal("24.95")
    for sku in ("POD-002", "POD-004", "POD-007", "POD-008", "POD-009"):
        assert store.catalog[sku].tim_bien_the("2XL").phu_thu == 0


def test_san_pham_mot_bien_the(store):
    assert store.catalog["POD-003"].tim_bien_the(None).gia == Decimal("16.95")
    assert store.catalog["POD-005"].tim_bien_the("38x41cm").gia == Decimal("21.95")


def test_mau_co_dinh_khong_ca_nhan_hoa(store):
    co_dinh = {s for s, p in store.catalog.items() if not p.co_ca_nhan_hoa}
    assert co_dinh == {"MS-003", "MS-007", "MS-010"}


# ------------------------------------------------------------ Chính sách

def test_du_10_chinh_sach_va_4_chu_de_trong(store):
    assert len(store.policies) == 10
    assert len(store.chu_de_khong_co) == 4


def test_hang_so_nghiep_vu_khop_van_ban_chinh_sach(store):
    """Hằng số trong code phải xuất hiện trong chính sách — tránh code và tài liệu lệch nhau."""
    assert str(config.SHIP_FEE_US) in store.policies["POL-SHIP-01"].noi_dung
    assert str(config.FREE_SHIP_THRESHOLD) in store.policies["POL-SHIP-01"].noi_dung
    assert str(config.SHIP_FEE_INTL_MIN) in store.policies["POL-SHIP-02"].noi_dung
    assert config.DISCOUNT_CODE in store.policies["POL-DISC-01"].noi_dung
    assert "10%" in store.policies["POL-DISC-01"].noi_dung


# ------------------------------------------------------------ Đơn hàng: 6 vấn đề cố ý

def test_du_25_don(store):
    assert len(store.orders) == 25


def test_vd1_ngay_sai_dinh_dang_va_thieu_email(store):
    o = store.orders["ORD-1009"]
    assert o.ngay_dat == "2026-11-06"
    assert o.email is None
    assert {"NGAY_SAI_DINH_DANG", "THIEU_EMAIL"} <= ma_co(o)


def test_vd2_chuan_hoa_kenh_facebook(store):
    for ma in ("ORD-1004", "ORD-1010", "ORD-1025"):
        assert store.orders[ma].kenh == "Facebook"
    assert "KENH_DA_CHUAN_HOA" in ma_co(store.orders["ORD-1004"])
    assert "KENH_DA_CHUAN_HOA" in ma_co(store.orders["ORD-1010"])
    assert {o.kenh for o in store.orders.values()} == {"Website", "Etsy", "Amazon", "Facebook"}


def test_vd3_sai_tong_tien(store):
    o = store.orders["ORD-1019"]
    assert o.tong_ghi == Decimal("99.99")
    assert o.tong_tinh_lai == Decimal("46.90")
    assert "SAI_TONG_TIEN" in ma_co(o)


def test_vd4_nghi_trung_don_van_giu_ca_hai(store):
    assert "ORD-1023" in store.orders and "ORD-1024" in store.orders      # không xoá
    assert "NGHI_TRUNG_DON" in ma_co(store.orders["ORD-1023"])
    assert "NGHI_TRUNG_DON" in ma_co(store.orders["ORD-1024"])


def test_vd5_mien_ship_duoi_nguong(store):
    assert "MIEN_SHIP_DUOI_NGUONG" in ma_co(store.orders["ORD-1021"])
    assert "MIEN_SHIP_DUOI_NGUONG" not in ma_co(store.orders["ORD-1011"])  # 77.31 >= 75: miễn ship đúng


def test_vd6_pending_khong_tinh_doanh_thu(store):
    assert "DON_CHUA_HOAN_THANH" in ma_co(store.orders["ORD-1016"])
    dt = tong_hop_doanh_thu(store.orders)
    assert set(dt["don_khong_tinh"]) == {"ORD-1008", "ORD-1013", "ORD-1016"}
    assert dt["so_don_hoan_thanh"] == 22


def test_khong_co_canh_bao_nao_ngoai_6_van_de(store):
    """Đề nói file có ĐÚNG 6 vấn đề — bộ kiểm tra không được báo thừa."""
    co_canh_bao = {ma: {f.ma for f in o.canh_bao} for ma, o in store.orders.items() if o.canh_bao}
    assert co_canh_bao == {
        "ORD-1009": {"NGAY_SAI_DINH_DANG", "THIEU_EMAIL"},
        "ORD-1016": {"DON_CHUA_HOAN_THANH"},
        "ORD-1019": {"SAI_TONG_TIEN"},
        "ORD-1021": {"MIEN_SHIP_DUOI_NGUONG"},
        "ORD-1023": {"NGHI_TRUNG_DON"},
        "ORD-1024": {"NGHI_TRUNG_DON"},
    }
    assert all(f.muc == CANH_BAO for o in store.orders.values() for f in o.canh_bao)


def test_doanh_thu_dung_tong_tinh_lai(store):
    dt = tong_hop_doanh_thu(store.orders)
    # Tổng ghi bị đội lên đúng bằng phần sai của ORD-1019 (99.99 - 46.90).
    assert dt["doanh_thu_theo_tong_ghi"] - dt["doanh_thu_hoan_thanh"] == Decimal("53.09")
    assert dt["co_the_dem_thua_do_trung"] == Decimal("43.90")


# ------------------------------------------------------------ Tra cứu

def test_chuan_hoa_ma_don():
    assert chuan_hoa_ma_don(" ord-1016 ") == "ORD-1016"
    assert chuan_hoa_ma_don("ORD1016") == "ORD-1016"
    assert chuan_hoa_ma_don("1016") == "ORD-1016"


def test_tra_theo_email(store):
    assert [o.ma_don for o in store.tim_don_theo_email("Wendy.Lam@example.com ")] == ["ORD-1023", "ORD-1024"]
    assert store.tim_don_theo_email("") == []
    assert store.tim_don_theo_email("khong.co@example.com") == []
