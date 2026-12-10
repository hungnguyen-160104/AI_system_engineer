"""Vòng điều khiển của agent: hỏi LLM -> chạy công cụ -> kiểm tra đầu ra -> viết lại nếu cần."""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Protocol

from . import config
from .data import DataStore
from .guardrails import (Guardrails, Violation, canh_bao_cho_nhan_vien, hoan_thien,
                         la_tu_choi_hoan_toan, phan_hoi_viet_lai, so_trong)
from .llm import Reply, ToolCall
from .prompts import build_system_prompt
from .tools import TOOL_DECLARATIONS, goi_cong_cu

# Câu gợi ý gửi khách khi tài liệu không có thông tin: cố định, không hứa hẹn gì.
GOI_Y_KHI_TU_CHOI = (
    "Dạ, nội dung này hiện em chưa có thông tin chính xác trong tài liệu. "
    "Em xin phép chuyển nhân viên phụ trách kiểm tra lại giúp anh/chị ạ."
)
LOI_KHONG_TAO_DUOC = "Không tạo được câu trả lời cho câu hỏi này. Vui lòng hỏi lại hoặc diễn đạt cụ thể hơn."


class Session(Protocol):
    def bat_dau_luot(self) -> None: ...
    def gui_cau_hoi(self, text: str) -> Reply: ...
    def gui_ket_qua_cong_cu(self, ket_qua: list[tuple[ToolCall, dict]]) -> Reply: ...
    def huy_luot(self) -> None: ...
    def xoa_lich_su(self) -> None: ...


@dataclass
class KetQua:
    cau_hoi: str
    tra_loi: str
    tu_choi_hoan_toan: bool = False
    cong_cu: list[dict] = field(default_factory=list)       # [{ten, tham_so, ket_qua}]
    vi_pham_lan_dau: list[Violation] = field(default_factory=list)
    vi_pham_con_lai: list[Violation] = field(default_factory=list)
    da_viet_lai: bool = False
    tokens_vao: int = 0
    tokens_ra: int = 0
    model: str = ""
    thoi_gian_giay: float = 0.0


class SalesAgent:
    MAX_BUOC_CONG_CU = 6

    def __init__(self, store: DataStore, session: Session):
        self.store = store
        self.session = session
        self.guardrails = Guardrails(store)
        # Số đã xuất hiện trong kết quả công cụ của cả phiên — câu hỏi nối tiếp được nhắc lại.
        self._so_tu_cong_cu: set[Decimal] = set()

    @classmethod
    def tao(cls, store: DataStore | None = None, **gemini_kwargs) -> "SalesAgent":
        from .llm import GeminiSession
        store = store or DataStore.load()
        return cls(store, GeminiSession(build_system_prompt(store), TOOL_DECLARATIONS, **gemini_kwargs))

    def lam_moi(self) -> None:
        self.session.xoa_lich_su()
        self._so_tu_cong_cu.clear()

    def hoi(self, cau_hoi: str) -> KetQua:
        t0 = time.time()
        kq = KetQua(cau_hoi=cau_hoi, tra_loi="")
        self.session.bat_dau_luot()
        try:
            tra_loi = self._mot_vong(self.session.gui_cau_hoi(cau_hoi), kq)
            vi_pham = self.guardrails.kiem_tra(tra_loi, cau_hoi, self._so_tu_cong_cu)
            kq.vi_pham_lan_dau = vi_pham

            if vi_pham:                               # cho LLM đúng một cơ hội sửa
                kq.da_viet_lai = True
                tra_loi = self._mot_vong(self.session.gui_cau_hoi(phan_hoi_viet_lai(vi_pham)), kq)
                vi_pham = self.guardrails.kiem_tra(tra_loi, cau_hoi, self._so_tu_cong_cu)
            kq.vi_pham_con_lai = vi_pham
        except Exception:
            self.session.huy_luot()                   # không để lại lượt dang dở trong lịch sử
            raise

        if not tra_loi.strip():
            kq.tra_loi = LOI_KHONG_TAO_DUOC
        elif la_tu_choi_hoan_toan(tra_loi):
            kq.tu_choi_hoan_toan = True
            kq.tra_loi = f"**{config.REFUSAL}**\n\n**Gợi ý trả lời khách**\n> {GOI_Y_KHI_TU_CHOI}"
        else:
            kq.tra_loi = tra_loi + (canh_bao_cho_nhan_vien(vi_pham) if vi_pham else "")

        kq.thoi_gian_giay = round(time.time() - t0, 2)
        return kq

    def _mot_vong(self, reply: Reply, kq: KetQua) -> str:
        """Chạy công cụ cho tới khi LLM trả lời bằng văn bản."""
        for _ in range(self.MAX_BUOC_CONG_CU):
            self._cong_don(reply, kq)
            if not reply.tool_calls:
                return self._hoan_thien(reply.text, kq)
            ket_qua = []
            for tc in reply.tool_calls:
                out = goi_cong_cu(self.store, tc.ten, tc.tham_so)
                self._so_tu_cong_cu |= so_trong(out)
                kq.cong_cu.append({"ten": tc.ten, "tham_so": tc.tham_so, "ket_qua": out})
                ket_qua.append((tc, out))
            reply = self.session.gui_ket_qua_cong_cu(ket_qua)
        self._cong_don(reply, kq)
        return self._hoan_thien(reply.text, kq) if not reply.tool_calls else ""

    @staticmethod
    def _hoan_thien(text: str, kq: KetQua) -> str:
        khong_thay = any(c["ket_qua"].get("tim_thay") is False for c in kq.cong_cu)
        return hoan_thien(text, thieu_du_lieu=khong_thay)

    @staticmethod
    def _cong_don(reply: Reply, kq: KetQua) -> None:
        kq.tokens_vao += reply.tokens_vao
        kq.tokens_ra += reply.tokens_ra
        kq.model = reply.model or kq.model


def ghi_log(kq: KetQua, nguon: str = "app") -> None:
    """Ghi từng lượt hỏi-đáp ra logs/chat_log.jsonl để truy vết (thư mục logs/ không đưa lên git)."""
    try:
        config.LOG_DIR.mkdir(exist_ok=True)
        dong = {"thoi_diem": datetime.now().isoformat(timespec="seconds"), "nguon": nguon, **asdict(kq)}
        with open(config.LOG_DIR / "chat_log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(dong, ensure_ascii=False, default=str) + "\n")
    except OSError:
        pass          # không ghi được log thì vẫn phải trả lời nhân viên
