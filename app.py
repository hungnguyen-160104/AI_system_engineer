"""Giao diện web cho nhân viên bán hàng.  Chạy:  streamlit run app.py"""
from __future__ import annotations

import streamlit as st

from agent import config
from agent.core import KetQua, SalesAgent, ghi_log
from agent.data import DataStore, tong_hop_doanh_thu
from agent.llm import LLMError
from agent.tools import don_thanh_dict, tra_cuu_don_hang

st.set_page_config(page_title="Trợ lý bán hàng nội bộ", page_icon="🪧", layout="wide")

CAU_HOI_MAU = [
    "Biển tên gia đình size 18x24 giá bao nhiêu, bao lâu thì nhận được?",
    "Tôi nhập sai tên trên biển cá nhân hoá, đổi lại được không?",
    "Đơn của tôi (ORD-1016) đến đâu rồi?",
    "Mua 100 biển cho công ty có giảm giá sỉ không?",
    "Tôi muốn huỷ đơn vừa đặt 2 giờ trước.",
    "Có giao hoả tốc trong 24 giờ không?",
    "Khách mua 2 biển MS-001 size 12x18 dùng mã WELCOME10, tổng bao nhiêu?",
]


@st.cache_resource
def nap_du_lieu() -> DataStore:
    return DataStore.load()


def md(text: str) -> str:
    """Streamlit coi $...$ là công thức toán — thoát ký tự $ để số tiền hiển thị đúng."""
    return text.replace("$", "\\$")


store = nap_du_lieu()

# ------------------------------------------------------------------ Thanh bên
with st.sidebar:
    st.title("🪧 Trợ lý bán hàng")
    st.caption("Metal sign & sản phẩm POD — công cụ nội bộ")
    trang = st.radio("Chức năng", ["💬 Hỏi trợ lý", "📦 Tra đơn hàng", "🏷️ Sản phẩm", "📜 Chính sách",
                                   "🧹 Chất lượng dữ liệu"], label_visibility="collapsed")
    st.divider()

    api_key = config.gemini_api_key()
    if api_key:
        st.success("Đã có API key từ file .env", icon="🔑")
    else:
        api_key = st.text_input("Gemini API key", type="password",
                                help="Lấy tại aistudio.google.com/apikey. Key chỉ giữ trong phiên này, không lưu ra đĩa.")
        if not api_key:
            st.info("Chưa có key: vẫn dùng được các trang tra cứu, riêng **Hỏi trợ lý** cần key.")
    st.caption(f"Model: `{config.gemini_model()}`")

    if st.button("🗑️ Cuộc trò chuyện mới", width="stretch"):
        st.session_state.pop("tin_nhan", None)
        if "agent" in st.session_state:
            st.session_state.agent.lam_moi()
        st.rerun()


# ------------------------------------------------------------------ Trang: hỏi trợ lý
def hien_chi_tiet(kq: KetQua) -> None:
    with st.expander(f"Chi tiết tra cứu · {len(kq.cong_cu)} lần gọi công cụ · {kq.thoi_gian_giay}s"):
        if kq.vi_pham_con_lai:
            st.warning("Kiểm tra đầu ra: còn điểm chưa xác minh (đã ghi trong câu trả lời).")
        elif kq.da_viet_lai:
            st.info("Kiểm tra đầu ra: bản đầu chưa đạt (" + "; ".join(v.chi_tiet for v in kq.vi_pham_lan_dau)
                    + ") → đã tự viết lại và đạt.")
        else:
            st.success("Kiểm tra đầu ra: đạt — mọi mã và con số đều truy được về dữ liệu.")
        for c in kq.cong_cu:
            st.markdown(f"**Công cụ `{c['ten']}`** — tham số: `{c['tham_so']}`")
            st.json(c["ket_qua"], expanded=False)
        st.caption(f"Model {kq.model} · {kq.tokens_vao:,} token vào · {kq.tokens_ra:,} token ra")


def trang_hoi_tro_ly() -> None:
    st.header("Hỏi trợ lý")
    st.caption("Dán câu hỏi của khách hoặc hỏi trực tiếp. Trợ lý chỉ trả lời từ catalog, chính sách và file đơn hàng.")

    tin_nhan = st.session_state.setdefault("tin_nhan", [])
    if not tin_nhan:
        st.markdown("**Câu hỏi mẫu**")
        cot = st.columns(2)
        for i, q in enumerate(CAU_HOI_MAU):
            if cot[i % 2].button(q, key=f"mau{i}", width="stretch"):
                st.session_state.cau_hoi_cho = q
                st.rerun()

    for m in tin_nhan:
        with st.chat_message(m["vai"]):
            st.markdown(md(m["noi_dung"]))
            if m.get("kq"):
                hien_chi_tiet(m["kq"])

    cau_hoi = st.chat_input("Nhập câu hỏi…") or st.session_state.pop("cau_hoi_cho", None)
    if not cau_hoi:
        return
    with st.chat_message("user"):
        st.markdown(md(cau_hoi))
    tin_nhan.append({"vai": "user", "noi_dung": cau_hoi})

    with st.chat_message("assistant"):
        if not api_key:
            st.error("Chưa có Gemini API key. Điền key vào file `.env` hoặc ô ở thanh bên.")
            tin_nhan.pop()
            return
        try:
            if st.session_state.get("agent_key") != api_key:
                st.session_state.agent = SalesAgent.tao(store, api_key=api_key)
                st.session_state.agent_key = api_key
            with st.spinner("Đang tra cứu…"):
                kq = st.session_state.agent.hoi(cau_hoi)
        except LLMError as e:
            st.error(str(e))
            tin_nhan.pop()
            return
        ghi_log(kq, nguon="web")
        st.markdown(md(kq.tra_loi))
        hien_chi_tiet(kq)
        tin_nhan.append({"vai": "assistant", "noi_dung": kq.tra_loi, "kq": kq})


# ------------------------------------------------------------------ Trang: tra đơn (không cần AI)
def trang_tra_don() -> None:
    st.header("Tra đơn hàng")
    st.caption("Tra trực tiếp trong file đơn hàng, không qua AI — dùng được cả khi chưa có API key.")
    tu_khoa = st.text_input("Mã đơn hoặc email khách", placeholder="ORD-1016 hoặc wendy.lam@example.com").strip()
    if not tu_khoa:
        return
    kq = tra_cuu_don_hang(store, email=tu_khoa) if "@" in tu_khoa else tra_cuu_don_hang(store, ma_don=tu_khoa)
    if not kq.get("tim_thay"):
        st.error(f"Không có đơn nào khớp “{tu_khoa}” trong file đơn hàng.")
        return
    for d in kq["don_hang"]:
        with st.container(border=True):
            st.subheader(f"{d['ma_don']} · {d['trang_thai']}")
            st.caption(d["y_nghia_trang_thai"])
            a, b, c = st.columns(3)
            a.markdown(f"**Khách:** {d['ten_khach']}  \n**Email:** {d['email'] or '— (thiếu)'}  \n"
                       f"**Ngày đặt:** {d['ngay_dat']}  \n**Kênh:** {d['kenh']}")
            b.markdown(f"**Sản phẩm:** {d['sku']} — {d['san_pham']}  \n**Số lượng:** {d['so_luong']}  \n"
                       f"**Cá nhân hoá:** {d['noi_dung_ca_nhan_hoa'] or '—'}")
            c.markdown(f"**Đơn giá:** {d['don_gia_usd']} USD  \n**Giảm giá:** {d['giam_gia_usd']} USD  \n"
                       f"**Phí ship:** {d['phi_ship_usd']} USD  \n**Tổng tính lại:** {d['tong_tinh_lai_usd']} USD  \n"
                       f"**Tổng hệ thống ghi:** {d['tong_he_thong_ghi_usd']} USD")
            for cb in d["canh_bao"]:
                st.warning(cb, icon="⚠️")
            for cb in d["da_chuan_hoa"]:
                st.info(cb, icon="ℹ️")
    st.caption(kq["gioi_han_du_lieu"])


# ------------------------------------------------------------------ Trang: sản phẩm, chính sách
def trang_san_pham() -> None:
    st.header("Catalog sản phẩm")
    loc = st.text_input("Lọc theo SKU hoặc tên", placeholder="MS-002, hoodie, mug…").strip().lower()
    hang = [{
        "SKU": p.sku, "Sản phẩm": p.ten, "Loại": p.loai,
        "Giá theo kích thước/size (USD)": " · ".join(f"{v.ten}: {v.gia}" for v in p.bien_the),
        "Chất liệu / in": p.chat_lieu_in, "Sản xuất": p.thoi_gian_san_xuat,
        "Cá nhân hoá": p.ca_nhan_hoa, "Ghi chú": p.ghi_chu,
    } for p in store.catalog.values() if loc in f"{p.sku} {p.ten} {p.loai}".lower()]
    st.dataframe(hang, width="stretch", hide_index=True)
    st.caption(f"{len(hang)}/{len(store.catalog)} SKU")


def trang_chinh_sach() -> None:
    st.header("Chính sách bán hàng")
    for p in store.policies.values():
        with st.expander(f"**{p.ma}** — {p.chu_de}", expanded=True):
            st.write(md(p.noi_dung))
    st.subheader("Chủ đề tài liệu KHÔNG có")
    st.caption(f"Gặp các chủ đề này, câu trả lời đúng duy nhất là: “{config.REFUSAL}”")
    for c in store.chu_de_khong_co:
        st.markdown(f"- {c}")


# ------------------------------------------------------------------ Trang: chất lượng dữ liệu
def trang_chat_luong() -> None:
    st.header("Chất lượng dữ liệu đơn hàng")
    st.caption("Đơn có vấn đề được gắn cờ để nhân viên kiểm tra — hệ thống không tự xoá hay sửa im lặng.")
    hang = [{"Mã đơn": o.ma_don, "Mức": "⚠️ Cần kiểm tra" if f.muc == "canh_bao" else "ℹ️ Đã chuẩn hoá",
             "Mã cờ": f.ma, "Mô tả": f.mo_ta}
            for o in store.orders.values() for f in o.flags]
    st.dataframe(hang, width="stretch", hide_index=True)

    dt = tong_hop_doanh_thu(store.orders)
    st.subheader("Doanh thu đã hoàn thành")
    a, b, c = st.columns(3)
    a.metric("Đơn completed", dt["so_don_hoan_thanh"])
    b.metric("Doanh thu (tổng tính lại)", f"{dt['doanh_thu_hoan_thanh']} USD")
    c.metric("Nếu loại đơn nghi trùng", f"{dt['doanh_thu_neu_loai_don_trung']} USD",
             delta=f"-{dt['co_the_dem_thua_do_trung']} USD", delta_color="off")
    st.caption(f"Nếu cộng theo tổng hệ thống ghi sẽ ra {dt['doanh_thu_theo_tong_ghi']} USD — sai do đơn ghi nhầm tổng. "
               f"Không tính: " + ", ".join(f"{m} ({t})" for m, t in dt["don_khong_tinh"].items()) + ".")
    st.dataframe([{"Kênh": k, "Doanh thu (USD)": str(v)} for k, v in dt["theo_kenh"].items()], hide_index=True)


{"💬 Hỏi trợ lý": trang_hoi_tro_ly, "📦 Tra đơn hàng": trang_tra_don, "🏷️ Sản phẩm": trang_san_pham,
 "📜 Chính sách": trang_chinh_sach, "🧹 Chất lượng dữ liệu": trang_chat_luong}[trang]()
