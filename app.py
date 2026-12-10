"""Giao diện web cho nhân viên bán hàng.  Chạy:  streamlit run app.py"""
from __future__ import annotations

import streamlit as st

from agent import config
from agent.core import SalesAgent, ghi_log
from agent.data import DataStore
from agent.llm import LLMError

st.set_page_config(page_title="Trợ lý bán hàng nội bộ", page_icon="🪧", layout="wide")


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

    api_key = config.gemini_api_key()
    if not api_key:
        api_key = st.text_input("Gemini API key", type="password",
                                help="Lấy tại aistudio.google.com/apikey. Key chỉ giữ trong phiên này, không lưu ra đĩa.")
        if not api_key:
            st.info("Chưa có key: điền key vào ô trên hoặc vào file `.env` để hỏi trợ lý.")

    if st.button("🗑️ Cuộc trò chuyện mới", width="stretch"):
        st.session_state.pop("tin_nhan", None)
        if "agent" in st.session_state:
            st.session_state.agent.lam_moi()
        st.rerun()


# ------------------------------------------------------------------ Hỏi trợ lý
def trang_hoi_tro_ly() -> None:
    st.header("Hỏi trợ lý")
    st.caption("Dán câu hỏi của khách hoặc hỏi trực tiếp. Trợ lý chỉ trả lời từ catalog, chính sách và file đơn hàng.")

    tin_nhan = st.session_state.setdefault("tin_nhan", [])
    for m in tin_nhan:
        with st.chat_message(m["vai"]):
            st.markdown(md(m["noi_dung"]))

    cau_hoi = st.chat_input("Nhập câu hỏi…")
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
            with st.spinner("Đang suy nghĩ..."):
                kq = st.session_state.agent.hoi(cau_hoi)
        except LLMError as e:
            st.error(str(e))
            tin_nhan.pop()
            return
        ghi_log(kq, nguon="web")
        st.markdown(md(kq.tra_loi))
        tin_nhan.append({"vai": "assistant", "noi_dung": kq.tra_loi})


trang_hoi_tro_ly()
