"""In báo cáo chất lượng dữ liệu đơn hàng và ghi ra reports/bao-cao-du-lieu.md.

    python scripts/bao_cao_du_lieu.py      (không cần API key)
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.data import CANH_BAO, DataStore, tong_hop_doanh_thu  # noqa: E402


def tao_bao_cao(store: DataStore) -> str:
    dong = ["# Báo cáo chất lượng dữ liệu đơn hàng", "",
            f"Nguồn: `data/don-hang-mau.csv` — {len(store.orders)} đơn. "
            "Sinh tự động bằng `python scripts/bao_cao_du_lieu.py`.", "",
            "Nguyên tắc: chuẩn hoá và **gắn cờ**, không xoá, không sửa im lặng.", "",
            "## Đơn cần nhân viên kiểm tra", "", "| Đơn | Mã cờ | Mô tả |", "|---|---|---|"]
    for o in store.orders.values():
        for f in o.flags:
            if f.muc == CANH_BAO:
                dong.append(f"| {o.ma_don} | `{f.ma}` | {f.mo_ta} |")
    dong += ["", "## Giá trị đã chuẩn hoá", "", "| Đơn | Mã cờ | Mô tả |", "|---|---|---|"]
    for o in store.orders.values():
        for f in o.flags:
            if f.muc != CANH_BAO:
                dong.append(f"| {o.ma_don} | `{f.ma}` | {f.mo_ta} |")

    dt = tong_hop_doanh_thu(store.orders)
    dong += ["", "## Doanh thu đã hoàn thành", "",
             f"- Chỉ tính đơn `completed`: **{dt['so_don_hoan_thanh']} đơn**, dùng tổng tính lại theo công thức "
             f"`quantity × unit_price_usd − discount_usd + shipping_fee_usd`.",
             f"- Doanh thu đã hoàn thành: **{dt['doanh_thu_hoan_thanh']} USD**.",
             f"- Nếu cộng theo tổng hệ thống ghi sẽ ra {dt['doanh_thu_theo_tong_ghi']} USD — sai, do có đơn ghi nhầm tổng.",
             f"- Có thể đang đếm thừa {dt['co_the_dem_thua_do_trung']} USD vì đơn nghi trùng; nếu xác minh đúng là trùng, "
             f"doanh thu còn **{dt['doanh_thu_neu_loai_don_trung']} USD**.",
             "- Không tính: " + ", ".join(f"{m} ({t})" for m, t in dt["don_khong_tinh"].items()) + ".",
             "", "| Kênh | Doanh thu (USD) |", "|---|---|"]
    dong += [f"| {k} | {v} |" for k, v in dt["theo_kenh"].items()]
    return "\n".join(dong) + "\n"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    bao_cao = tao_bao_cao(DataStore.load())
    out = ROOT / "reports" / "bao-cao-du-lieu.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text(bao_cao, encoding="utf-8", newline="\n")
    print(bao_cao)
    print(f"Đã ghi {out.relative_to(ROOT)}")
