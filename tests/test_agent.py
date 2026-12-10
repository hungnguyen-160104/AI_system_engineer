"""Kiểm thử lớp kiểm tra đầu ra và vòng điều khiển agent bằng LLM giả lập — không cần API key."""
from decimal import Decimal

import pytest

from agent import config
from agent.core import SalesAgent
from agent.data import DataStore
from agent.guardrails import Guardrails, chuan_hoa_tu_choi, la_tu_choi_hoan_toan
from agent.llm import Reply, ToolCall
from agent.prompts import build_system_prompt


@pytest.fixture(scope="module")
def store() -> DataStore:
    return DataStore.load()


@pytest.fixture(scope="module")
def g(store) -> Guardrails:
    return Guardrails(store)


def loai(vi_pham) -> set[str]:
    return {v.loai for v in vi_pham}


# ------------------------------------------------------------ Câu từ chối

def test_ky_hieu_duoc_thay_bang_dung_cau_chuan():
    assert chuan_hoa_tu_choi(config.REFUSAL_MARKER) == config.REFUSAL
    assert config.REFUSAL == ("Tài liệu hiện tại không có thông tin về nội dung này, "
                              "cần chuyển nhân viên phụ trách kiểm tra.")


def test_llm_tu_dien_dat_lai_van_bi_ep_ve_cau_chuan():
    sai = "Tài liệu hiện tại không có thông tin về nội dung này nên cần hỏi quản lý nhé."
    assert chuan_hoa_tu_choi(sai) == config.REFUSAL


def test_nhan_biet_tu_choi_hoan_toan():
    assert la_tu_choi_hoan_toan(f"**{config.REFUSAL}**")
    assert not la_tu_choi_hoan_toan(f"Phí ship tối thiểu 14.95 USD [POL-SHIP-02]. {config.REFUSAL}")


# ------------------------------------------------------------ Kiểm tra đầu ra

def test_cau_tra_loi_dung_faq1_khong_bi_bat_loi(g):
    tl = ("**Thông tin tra cứu**\n- MS-002 size 18x24in: 59.95 USD.\n"
          "- Sản xuất 2-4 ngày làm việc [POL-PROD-01], ship Mỹ 7-12 ngày làm việc [POL-SHIP-01], "
          "tổng ước tính 9–16 ngày làm việc.\n- Phí ship 6.95 USD vì tiền hàng dưới 75 USD [POL-SHIP-01].")
    assert g.kiem_tra(tl, "Biển tên gia đình size 18x24 giá bao nhiêu?", set()) == []


def test_bat_gia_si_bia(g):
    vp = g.kiem_tra("Mua 100 biển được chiết khấu 15%, còn 25.46 USD/biển [POL-DISC-01].",
                    "Mua 100 biển cho công ty có giảm giá sỉ không?", set())
    assert {"PHAN_TRAM_KHONG_CO_NGUON", "SO_TIEN_KHONG_CO_NGUON"} <= loai(vp)


def test_bat_ma_pol_sku_ma_don_khong_ton_tai(g):
    vp = g.kiem_tra("Theo [POL-WARRANTY-01], MS-099 và đơn ORD-7777 được bảo hành.", "bảo hành?", set())
    assert {"MA_POL_KHONG_TON_TAI", "SKU_KHONG_TON_TAI", "MA_DON_KHONG_TON_TAI"} <= loai(vp)


def test_ma_don_la_trong_cau_hoi_duoc_nhac_lai(g):
    assert g.kiem_tra("Không có đơn ORD-9999 trong file.", "đơn ord-9999 đâu rồi", set()) == []


def test_bat_thoi_gian_giao_bia(g):
    vp = g.kiem_tra("Giao hoả tốc 1-2 ngày [POL-SHIP-01].", "có giao nhanh không", set())
    assert "KHOANG_NGAY_KHONG_CO_NGUON" in loai(vp)


def test_so_tien_tu_cong_cu_duoc_chap_nhan(g):
    tl = "Tổng cộng 78.86 USD, đã gồm phí ship 6.95 USD [POL-SHIP-01]."
    assert "SO_TIEN_KHONG_CO_NGUON" in loai(g.kiem_tra(tl, "tính giúp", set()))
    assert g.kiem_tra(tl, "tính giúp", {Decimal("78.86")}) == []


def test_noi_ve_chinh_sach_ma_thieu_ma_pol(g):
    assert "THIEU_MA_POL" in loai(g.kiem_tra("Khách được hoàn tiền nếu hàng lỗi.", "đổi trả?", set()))


# ------------------------------------------------------------ Vòng điều khiển agent

class PhienGia:
    """LLM giả lập: trả lần lượt các Reply đã soạn sẵn, ghi lại mọi thứ được gửi tới."""

    def __init__(self, *kich_ban: Reply):
        self.kich_ban = list(kich_ban)
        self.da_nhan: list = []
        self.da_huy = False

    def bat_dau_luot(self): ...
    def xoa_lich_su(self): ...

    def huy_luot(self):
        self.da_huy = True

    def _tiep(self, x):
        self.da_nhan.append(x)
        if not self.kich_ban:
            raise RuntimeError("hết kịch bản")
        return self.kich_ban.pop(0)

    def gui_cau_hoi(self, text):
        return self._tiep(text)

    def gui_ket_qua_cong_cu(self, ket_qua):
        return self._tiep(ket_qua)


def test_ngoai_tai_lieu_tra_dung_cau_tu_choi(store):
    agent = SalesAgent(store, PhienGia(Reply(text=config.REFUSAL_MARKER)))
    kq = agent.hoi("Mua 100 biển cho công ty có giảm giá sỉ không?")
    assert kq.tu_choi_hoan_toan and config.REFUSAL in kq.tra_loi
    assert "%" not in kq.tra_loi and not kq.da_viet_lai


def test_tra_don_goi_cong_cu_roi_tra_loi(store):
    phien = PhienGia(
        Reply(tool_calls=[ToolCall("tra_cuu_don_hang", {"ma_don": "ORD-1019"})]),
        Reply(text="**Thông tin tra cứu**\n- ORD-1019: completed, MS-006.\n"
                   "⚠️ Hệ thống ghi 99.99 USD, tính lại 46.90 USD."),
    )
    kq = SalesAgent(store, phien).hoi("Đơn ORD-1019 tổng bao nhiêu?")
    assert kq.cong_cu[0]["ket_qua"]["don_hang"][0]["tong_tinh_lai_usd"] == "46.90"
    assert phien.da_nhan[1][0][1]["tim_thay"] is True          # kết quả công cụ được gửi lại cho LLM
    assert kq.vi_pham_con_lai == [] and "99.99" in kq.tra_loi


def test_tra_loi_bia_bi_bat_va_duoc_viet_lai(store):
    phien = PhienGia(
        Reply(text="Mua sỉ được giảm 20% [POL-DISC-01]."),
        Reply(text=config.REFUSAL_MARKER),
    )
    kq = SalesAgent(store, phien).hoi("Có giá sỉ không?")
    assert kq.da_viet_lai and loai(kq.vi_pham_lan_dau) == {"PHAN_TRAM_KHONG_CO_NGUON"}
    assert "KIỂM TRA TỰ ĐỘNG" in phien.da_nhan[1]
    assert kq.tu_choi_hoan_toan and "20%" not in kq.tra_loi


def test_viet_lai_van_sai_thi_gan_canh_bao_cho_nhan_vien(store):
    phien = PhienGia(Reply(text="Giá sỉ 19.99 USD."), Reply(text="Giá sỉ 19.99 USD."))
    kq = SalesAgent(store, phien).hoi("Có giá sỉ không?")
    assert kq.vi_pham_con_lai and "Kiểm tra tự động chưa xác minh được" in kq.tra_loi


def test_loi_llm_giua_chung_thi_huy_luot(store):
    phien = PhienGia(Reply(tool_calls=[ToolCall("tra_cuu_don_hang", {"ma_don": "ORD-1001"})]))
    with pytest.raises(RuntimeError):
        SalesAgent(store, phien).hoi("ORD-1001?")
    assert phien.da_huy


# ------------------------------------------------------------ Prompt

def test_prompt_chua_du_du_lieu_goc(store):
    p = build_system_prompt(store)
    assert all(sku in p for sku in store.catalog) and all(ma in p for ma in store.policies)
    assert "18x24in = 59.95 USD" in p
    assert "2XL = 27.95 USD (đã gồm phụ thu 3.00 USD)" in p
    assert config.REFUSAL in p and config.REFUSAL_MARKER in p
    assert "{" not in p.replace(config.REFUSAL_MARKER, "")     # không còn placeholder chưa thay


# ------------------------------------------------------------ Bổ sung câu từ chối bằng code

def test_thua_nhan_thieu_thong_tin_thi_tu_chen_cau_tu_choi():
    from agent.guardrails import hoan_thien
    tl = ("**Thông tin tra cứu**\n- Phí tối thiểu 14.95 USD [POL-SHIP-02].\n"
          "- Tài liệu hiện tại không có bảng phí chi tiết cho Canada.\n\n**Gợi ý trả lời khách**\n> Phí từ 14.95 USD.")
    kq = hoan_thien(tl)
    assert config.REFUSAL in kq
    assert kq.index(config.REFUSAL) < kq.index("**Gợi ý trả lời khách**")     # nằm trong phần cho nhân viên
    assert hoan_thien(kq) == kq                                               # không chèn hai lần


def test_cau_tra_loi_du_thong_tin_khong_bi_chen_cau_tu_choi():
    from agent.guardrails import hoan_thien
    tl = "**Thông tin tra cứu**\n- MS-003: mẫu cố định, không cá nhân hoá [CATALOG]. File không ghi ngày giao."
    kq = hoan_thien(tl)
    assert config.REFUSAL not in kq and "[CATALOG]" not in kq


def test_don_khong_tim_thay_luon_co_cau_tu_choi(store):
    phien = PhienGia(
        Reply(tool_calls=[ToolCall("tra_cuu_don_hang", {"ma_don": "ORD-9999"})]),
        Reply(text="**Thông tin tra cứu**\n- Mã đơn ORD-9999 chưa thấy.\n\n**Gợi ý trả lời khách**\n> Bạn kiểm tra lại mã đơn nhé."),
    )
    kq = SalesAgent(store, phien).hoi("Đơn ORD-9999 tới đâu rồi?")
    assert config.REFUSAL in kq.tra_loi and not kq.tu_choi_hoan_toan


def test_cau_tu_choi_chen_giua_cau_duoc_don_ve_mot_dong_rieng():
    from agent.guardrails import hoan_thien
    tl = ("**Thông tin tra cứu**\n- Phí tối thiểu 14.95 USD [POL-SHIP-02].\n"
          f"⚠️ Không có bảng phí theo nước (như Canada) {config.REFUSAL_MARKER}.\n\n"
          f"**Gợi ý trả lời khách**\n> Phí chính xác phụ thuộc khu vực {config.REFUSAL_MARKER}. Khách chịu thuế nhập khẩu.")
    kq = hoan_thien(tl)
    truoc, sau = kq.split("**Gợi ý trả lời khách**")
    assert kq.count(config.REFUSAL) == 1 and f"- ⚠️ {config.REFUSAL}" in truoc
    assert config.REFUSAL not in sau and "khu vực. Khách chịu" in sau        # đoạn gửi khách sạch
    assert ".." not in kq


def test_bat_loi_hua_hen_thay_cong_ty(g):
    def co_hua(tl):
        return "HUA_HEN_THAY_CONG_TY" in loai(g.kiem_tra(tl, "?", set()))
    assert co_hua("Nhân viên sẽ liên hệ lại với bạn sớm nhất.")
    assert co_hua("We will keep you updated as soon as your order moves forward.")
    assert co_hua("Shop cam kết giao trước Giáng sinh.")
    assert not co_hua("Không cam kết ngày giao cụ thể; nhân viên cần kiểm tra tình trạng sản xuất.")
    assert not co_hua("Nếu file mờ, bộ phận sản xuất sẽ email yêu cầu gửi lại [POL-FILE-01].")


def test_code_tu_gan_ma_pol_cho_thoi_gian_san_xuat_va_van_chuyen(store):
    from agent.guardrails import TRICH_DAN_BAT_BUOC, hoan_thien
    assert all(ma in store.policies for _, ma in TRICH_DAN_BAT_BUOC)
    tl = ("**Thông tin tra cứu**\n- Thời gian sản xuất: 2-4 ngày làm việc\n"
          "- Vận chuyển: 7–12 ngày làm việc sau khi xuất xưởng [POL-SHIP-01]\n\n"
          "**Gợi ý trả lời khách**\n> Sản xuất 2-4 ngày làm việc, vận chuyển 7-12 ngày làm việc.")
    kq = hoan_thien(tl)
    assert "2-4 ngày làm việc [POL-PROD-01]" in kq
    assert kq.count("POL-SHIP-01") == 1                                  # đã có thì không gắn thêm
    assert "[POL" not in kq.split("**Gợi ý trả lời khách**")[1]          # không đụng vào đoạn gửi khách
