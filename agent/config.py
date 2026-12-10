"""Cấu hình chung: đường dẫn dữ liệu, hằng số nghiệp vụ, cấu hình model."""
from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
LOG_DIR = ROOT / "logs"

CATALOG_CSV = DATA_DIR / "danh-sach-san-pham.csv"
ORDERS_CSV = DATA_DIR / "don-hang-mau.csv"
POLICIES_JSON = DATA_DIR / "chinh-sach.json"

load_dotenv(ROOT / ".env")

# --- Câu từ chối: đề bài yêu cầu nói ĐÚNG nguyên văn, nên để hằng số, không để LLM tự viết.
REFUSAL = (
    "Tài liệu hiện tại không có thông tin về nội dung này, "
    "cần chuyển nhân viên phụ trách kiểm tra."
)
# LLM chỉ cần viết ký hiệu này; code thay bằng REFUSAL.
REFUSAL_MARKER = "[[TU_CHOI]]"

# --- Hằng số nghiệp vụ. Mỗi số đều có trong chính sách; tests/test_data.py kiểm tra điều đó.
SHIP_FEE_US = Decimal("6.95")            # POL-SHIP-01
FREE_SHIP_THRESHOLD = Decimal("75.00")   # POL-SHIP-01 (tiền hàng sau giảm giá, trước ship)
SHIP_FEE_INTL_MIN = Decimal("14.95")     # POL-SHIP-02
DISCOUNT_CODE = "WELCOME10"              # POL-DISC-01
DISCOUNT_RATE = Decimal("0.10")          # POL-DISC-01

CHANNELS = {
    "website": "Website",
    "etsy": "Etsy",
    "amazon": "Amazon",
    "facebook": "Facebook",
    "fb": "Facebook",
}
STATUSES = ("completed", "pending", "cancelled", "refunded")

# --- Model
# Mặc định dùng Flash-Lite: gói miễn phí của gemini-3.8-flash chỉ có 20 lượt gọi/ngày (đo ngày 10/12/2026),
# không đủ cho một ca làm việc. Key trả phí có thể đặt GEMINI_MODEL=gemini-3.8-flash.
DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_FALLBACK_MODELS = ("gemini-3.1-flash-lite", "gemini-3.8-flash")


def gemini_api_key() -> str:
    return (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()


def gemini_model() -> str:
    return (os.getenv("GEMINI_MODEL") or DEFAULT_MODEL).strip()


def gemini_fallback_models() -> tuple[str, ...]:
    raw = os.getenv("GEMINI_FALLBACK_MODELS")
    if raw is None:
        return DEFAULT_FALLBACK_MODELS
    return tuple(m.strip() for m in raw.split(",") if m.strip())
