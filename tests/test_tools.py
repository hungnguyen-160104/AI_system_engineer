"""Kiểm thử công cụ tra cứu đơn và tính tiền — chạy không cần API key."""
import pytest

from agent.data import DataStore
from agent.tools import goi_cong_cu, tinh_tien, tra_cuu_don_hang


@pytest.fixture(scope="module")
def store() -> DataStore:
    return DataStore.load()


# ------------------------------------------------------------ Tra cứu đơn

def test_faq3_don_pending(store):
    kq = tra_cuu_don_hang(store, ma_don="ord-1016")
    don = kq["don_hang"][0]
    assert don["trang_thai"] == "pending"
    assert don["san_pham"] == "Custom Photo Tote Bag"
    assert don["noi_dung_ca_nhan_hoa"] == "Ảnh biển"
    assert any("pending" in c for c in don["canh_bao"])
    assert "không được khẳng định ngày giao" in kq["gioi_han_du_lieu"]


def test_don_sai_tong_hien_ca_hai_so(store):
    don = tra_cuu_don_hang(store, ma_don="ORD-1019")["don_hang"][0]
    assert (don["tong_he_thong_ghi_usd"], don["tong_tinh_lai_usd"], don["tong_khop"]) == ("99.99", "46.90", False)


def test_tra_theo_email_ra_cap_nghi_trung(store):
    kq = tra_cuu_don_hang(store, email="wendy.lam@example.com")
    assert kq["so_don"] == 2
    assert all(any("nghi trùng" in c for c in d["canh_bao"]) for d in kq["don_hang"])


def test_khong_tim_thay_thi_khong_doan(store):
    assert tra_cuu_don_hang(store, ma_don="ORD-9999")["tim_thay"] is False
    assert tra_cuu_don_hang(store, email="la@example.com")["tim_thay"] is False
    assert "loi" in tra_cuu_don_hang(store)


# ------------------------------------------------------------ Tính tiền

def test_faq1_ms002_18x24(store):
    kq = tinh_tien(store, [{"sku": "MS-002", "bien_the": "18x24in"}])
    assert (kq["tien_hang_usd"], kq["phi_ship_usd"], kq["tong_cong_usd"]) == ("59.95", "6.95", "66.90")
    assert "POL-SHIP-01" in kq["ghi_chu_ship"]


def test_mien_ship_tinh_sau_giam_gia(store):
    # 2 × 39.95 = 79.90 (>= 75) nhưng dùng WELCOME10 còn 71.91 -> vẫn mất phí ship.
    kq = tinh_tien(store, [{"sku": "MS-001", "bien_the": "12x18", "so_luong": 2}], dung_ma_welcome10=True)
    assert (kq["giam_gia_usd"], kq["tien_hang_sau_giam_usd"], kq["phi_ship_usd"], kq["tong_cong_usd"]) == (
        "7.99", "71.91", "6.95", "78.86")
    # Không dùng mã thì được miễn ship.
    kq = tinh_tien(store, [{"sku": "MS-001", "bien_the": "12x18", "so_luong": 2}])
    assert (kq["phi_ship_usd"], kq["tong_cong_usd"]) == ("0.00", "79.90")


def test_khop_cac_don_co_giam_gia_trong_file(store):
    # ORD-1003: 59.95 - 6.00 + 6.95 = 60.90 ; ORD-1011: 85.90 - 8.59 = 77.31, miễn ship.
    assert tinh_tien(store, [{"sku": "MS-002", "bien_the": "18x24in"}], True)["tong_cong_usd"] == "60.90"
    assert tinh_tien(store, [{"sku": "MS-012", "bien_the": "12x18in", "so_luong": 2}], True)["tong_cong_usd"] == "77.31"


def test_nhieu_san_pham_mot_don_mot_phi_ship(store):
    kq = tinh_tien(store, [{"sku": "POD-001", "bien_the": "2XL"}, {"sku": "POD-003", "so_luong": 2}])
    assert kq["tien_hang_usd"] == "61.85"          # 27.95 + 2 × 16.95
    assert kq["phi_ship_usd"] == "6.95"
    assert "phụ thu" in kq["cac_dong"][0]["ghi_chu"]


def test_quoc_te_khong_tinh_tong(store):
    kq = tinh_tien(store, [{"sku": "MS-003", "bien_the": "8x12in"}], giao_quoc_te=True)
    assert kq["tong_cong_usd"] is None and "POL-SHIP-02" in kq["ghi_chu_ship"]


def test_khong_doan_gia_khi_sai_sku_hoac_size(store):
    assert "loi" in tinh_tien(store, [{"sku": "MS-999"}])
    assert "loi" in tinh_tien(store, [{"sku": "MS-002", "bien_the": "8x12in"}])
    assert "loi" in tinh_tien(store, [{"sku": "MS-002"}])              # nhiều size mà không nêu size
    assert "loi" in tinh_tien(store, [])


def test_goi_cong_cu_khong_nem_loi(store):
    assert "loi" in goi_cong_cu(store, "khong_ton_tai", {})
    assert "loi" in goi_cong_cu(store, "tinh_tien", {"san_pham": [{"sku": "MS-001", "bien_the": "8x12in", "so_luong": "x"}]})
    assert goi_cong_cu(store, "tra_cuu_don_hang", {"ma_don": "1001"})["tim_thay"] is True
