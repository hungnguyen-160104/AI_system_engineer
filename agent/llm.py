"""Kết nối Gemini. Phần còn lại của agent chỉ biết giao diện `Reply` / `ToolCall`,
nên đổi nhà cung cấp LLM chỉ cần viết lại file này (và kiểm thử dùng phiên giả lập).
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field

from . import config


class LLMError(RuntimeError):
    """Lỗi đã được diễn giải để hiển thị thẳng cho người dùng."""


@dataclass
class ToolCall:
    ten: str
    tham_so: dict
    id: str | None = None


@dataclass
class Reply:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tokens_vao: int = 0
    tokens_ra: int = 0
    model: str = ""


def _sang_schema_gemini(schema: dict) -> dict:
    """JSON Schema thuần -> dạng Gemini (tên kiểu viết hoa)."""
    out = {}
    for k, v in schema.items():
        if k == "type":
            out[k] = str(v).upper()
        elif k == "properties":
            out[k] = {ten: _sang_schema_gemini(s) for ten, s in v.items()}
        elif k == "items":
            out[k] = _sang_schema_gemini(v)
        else:
            out[k] = v
    return out


class GeminiSession:
    """Một phiên hội thoại nhiều lượt với Gemini, tự quản lý lịch sử."""

    MAX_LUOT = 8          # số lượt hỏi gần nhất được giữ trong ngữ cảnh
    SO_LAN_THU = 4        # thử lại khi quá tải / hết hạn mức tạm thời
    CHO_TOI_DA_GIAY = 60  # phải chờ lâu hơn mức này thì coi là hết hạn mức ngày, không chờ nữa

    def __init__(self, system_prompt: str, tool_declarations: list[dict], *,
                 api_key: str | None = None, model: str | None = None,
                 fallback_models: tuple[str, ...] | None = None):
        from google import genai
        from google.genai import types

        api_key = (api_key or config.gemini_api_key()).strip()
        if not api_key:
            raise LLMError("Chưa có GEMINI_API_KEY. Điền key vào file .env (xem .env.example) "
                           "hoặc nhập ở thanh bên của ứng dụng.")
        self._types = types
        self._client = genai.Client(api_key=api_key)
        self.model = model or config.gemini_model()
        self._du_phong = list(fallback_models if fallback_models is not None else config.gemini_fallback_models())

        cfg = dict(
            system_instruction=system_prompt,
            tools=[types.Tool(function_declarations=[
                types.FunctionDeclaration(name=d["name"], description=d["description"],
                                          parameters=_sang_schema_gemini(d["parameters"]))
                for d in tool_declarations])],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        # Gemini 3 khuyến nghị giữ temperature mặc định; chỉ đặt khi người dùng chủ động cấu hình.
        if os.getenv("GEMINI_TEMPERATURE"):
            cfg["temperature"] = float(os.environ["GEMINI_TEMPERATURE"])
        self._config = types.GenerateContentConfig(**cfg)

        self._contents: list = []
        self._moc_luot: list[int] = []     # vị trí bắt đầu của từng lượt hỏi trong _contents

    # ------------------------------------------------------------ API cho agent

    def bat_dau_luot(self) -> None:
        """Đánh dấu bắt đầu một câu hỏi mới của người dùng và cắt bớt lịch sử cũ."""
        while len(self._moc_luot) >= self.MAX_LUOT:
            cat = self._moc_luot[1]
            self._contents = self._contents[cat:]
            self._moc_luot = [m - cat for m in self._moc_luot[1:]]
        self._moc_luot.append(len(self._contents))

    def gui_cau_hoi(self, text: str) -> Reply:
        t = self._types
        self._contents.append(t.Content(role="user", parts=[t.Part(text=text)]))
        return self._goi()

    def gui_ket_qua_cong_cu(self, ket_qua: list[tuple[ToolCall, dict]]) -> Reply:
        t = self._types
        parts = [t.Part(function_response=t.FunctionResponse(name=tc.ten, id=tc.id, response=kq))
                 for tc, kq in ket_qua]
        self._contents.append(t.Content(role="user", parts=parts))
        return self._goi()

    def huy_luot(self) -> None:
        """Lượt hiện tại bị lỗi giữa chừng -> bỏ hẳn để lịch sử không còn lời gọi công cụ dang dở."""
        if self._moc_luot:
            self._contents = self._contents[:self._moc_luot.pop()]

    def xoa_lich_su(self) -> None:
        self._contents, self._moc_luot = [], []

    # ------------------------------------------------------------ Nội bộ

    def _goi(self) -> Reply:
        from google.genai import errors

        loi_cuoi: Exception | None = None
        for lan in range(self.SO_LAN_THU):
            try:
                resp = self._client.models.generate_content(
                    model=self.model, contents=self._contents, config=self._config)
            except errors.APIError as e:
                loi_cuoi = e
                ma = getattr(e, "code", None)
                if ma == 404 and self._du_phong:           # model không còn/không có -> thử model dự phòng
                    self.model = self._du_phong.pop(0)
                    continue
                if ma == 429:
                    cho = self._giay_can_cho(e)
                    if cho is not None and cho > self.CHO_TOI_DA_GIAY:
                        # Hết hạn mức theo NGÀY: chờ vô ích -> chuyển model dự phòng, hết thì báo ngay.
                        if self._du_phong:
                            self.model = self._du_phong.pop(0)
                            continue
                        raise LLMError(self._dien_giai_loi(e)) from e
                    if lan < self.SO_LAN_THU - 1:          # hết hạn mức theo PHÚT: chờ đúng thời gian được báo
                        time.sleep((cho or 2 ** lan * 3) + 1)
                        continue
                if ma in (500, 502, 503, 504) and lan < self.SO_LAN_THU - 1:
                    time.sleep(min(2 ** lan * 3, 30))
                    continue
                raise LLMError(self._dien_giai_loi(e)) from e

            reply = self._doc(resp)
            if reply is None:                              # phản hồi rỗng/hỏng -> thử lại
                loi_cuoi = LLMError("Gemini trả về phản hồi rỗng.")
                continue
            return reply
        raise LLMError(f"Không gọi được Gemini sau {self.SO_LAN_THU} lần thử: {loi_cuoi}")

    def _doc(self, resp) -> Reply | None:
        ung_vien = (resp.candidates or [None])[0]
        content = getattr(ung_vien, "content", None)
        parts = getattr(content, "parts", None) or []
        if not parts:
            return None
        self._contents.append(content)     # giữ nguyên content gốc (kèm thought signature) cho lượt sau

        text, calls = [], []
        for p in parts:
            if getattr(p, "function_call", None):
                fc = p.function_call
                calls.append(ToolCall(ten=fc.name, tham_so=dict(fc.args or {}), id=getattr(fc, "id", None)))
            elif getattr(p, "text", None) and not getattr(p, "thought", False):
                text.append(p.text)
        um = getattr(resp, "usage_metadata", None)
        vao = getattr(um, "prompt_token_count", 0) or 0
        ra = (getattr(um, "candidates_token_count", 0) or 0) + (getattr(um, "thoughts_token_count", 0) or 0)
        return Reply(text="".join(text).strip(), tool_calls=calls, tokens_vao=vao, tokens_ra=ra, model=self.model)

    @staticmethod
    def _giay_can_cho(e) -> float | None:
        """Số giây Gemini bảo phải chờ (RetryInfo.retryDelay); None nếu lỗi không nói."""
        try:
            for d in (getattr(e, "details", None) or {}).get("error", {}).get("details", []):
                if "retryDelay" in d:
                    return float(str(d["retryDelay"]).rstrip("s"))
        except (AttributeError, TypeError, ValueError):
            pass
        return None

    @classmethod
    def _dien_giai_loi(cls, e) -> str:
        ma = getattr(e, "code", None)
        chi_tiet = str(getattr(e, "message", "") or e)
        if ma in (400, 401, 403) and "API key" in chi_tiet or "API_KEY" in chi_tiet:
            return "GEMINI_API_KEY không hợp lệ hoặc chưa được cấp quyền. Kiểm tra lại key trong file .env."
        if ma == 429:
            if (cls._giay_can_cho(e) or 0) > cls.CHO_TOI_DA_GIAY:
                return ("Đã dùng hết hạn mức gọi Gemini trong ngày của key này (429). Đổi GEMINI_MODEL sang model "
                        "khác, dùng key khác, hoặc bật thanh toán cho key để có hạn mức cao hơn.")
            return "Đã chạm hạn mức gọi Gemini (429). Chờ khoảng một phút rồi hỏi lại, hoặc dùng key có hạn mức cao hơn."
        if ma == 404:
            return f"Không tìm thấy model. Đặt GEMINI_MODEL trong .env thành một model đang được hỗ trợ. Chi tiết: {chi_tiet}"
        return f"Lỗi khi gọi Gemini ({ma}): {chi_tiet}"
