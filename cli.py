"""Chat với agent ngay trong terminal.

    python cli.py                       # chế độ hội thoại
    python cli.py "Đơn ORD-1016 đến đâu rồi?"   # hỏi một câu rồi thoát
"""
from __future__ import annotations

import sys

from agent.core import SalesAgent, ghi_log
from agent.llm import LLMError


def in_ket_qua(kq) -> None:
    print("\n" + kq.tra_loi)
    cong_cu = ", ".join(c["ten"] for c in kq.cong_cu) or "không"
    kiem_tra = "còn điểm chưa xác minh" if kq.vi_pham_con_lai else ("đạt sau khi viết lại" if kq.da_viet_lai else "đạt")
    print(f"\n  [công cụ: {cong_cu} · kiểm tra đầu ra: {kiem_tra} · "
          f"{kq.tokens_vao}+{kq.tokens_ra} token · {kq.thoi_gian_giay}s · {kq.model}]\n")


def main() -> int:
    for luong in (sys.stdout, sys.stderr):
        luong.reconfigure(encoding="utf-8")        # Windows console mặc định không phải UTF-8
    try:
        agent = SalesAgent.tao()
    except LLMError as e:
        print(f"Lỗi: {e}", file=sys.stderr)
        return 1

    if len(sys.argv) > 1:
        cau_hoi = [" ".join(sys.argv[1:])]
    else:
        print("Trợ lý bán hàng nội bộ — gõ câu hỏi, 'moi' để bắt đầu cuộc trò chuyện mới, 'thoat' để thoát.\n")
        cau_hoi = None

    while True:
        if cau_hoi is not None:
            if not cau_hoi:
                return 0
            q = cau_hoi.pop(0)
        else:
            try:
                q = input("Bạn: ").strip()
            except (EOFError, KeyboardInterrupt):
                return 0
            if q.lower() in ("thoat", "thoát", "exit", "quit"):
                return 0
            if q.lower() in ("moi", "mới"):
                agent.lam_moi()
                print("(đã bắt đầu cuộc trò chuyện mới)\n")
                continue
            if not q:
                continue
        try:
            kq = agent.hoi(q)
        except LLMError as e:
            print(f"Lỗi: {e}\n", file=sys.stderr)
            if cau_hoi is not None:
                return 1
            continue
        ghi_log(kq, nguon="cli")
        in_ket_qua(kq)


if __name__ == "__main__":
    sys.exit(main())
