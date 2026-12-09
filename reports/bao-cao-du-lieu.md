# Báo cáo chất lượng dữ liệu đơn hàng

Nguồn: `data/don-hang-mau.csv` — 25 đơn. Sinh tự động bằng `python scripts/bao_cao_du_lieu.py`.

Nguyên tắc: chuẩn hoá và **gắn cờ**, không xoá, không sửa im lặng.

## Đơn cần nhân viên kiểm tra

| Đơn | Mã cờ | Mô tả |
|---|---|---|
| ORD-1009 | `NGAY_SAI_DINH_DANG` | Ngày gốc ghi '11/06/2026' (MM/DD/YYYY), đã chuẩn hoá thành 2026-11-06. |
| ORD-1009 | `THIEU_EMAIL` | Đơn thiếu email khách — không tra được theo email, cần bổ sung. |
| ORD-1016 | `DON_CHUA_HOAN_THANH` | Đơn đang pending — chưa hoàn thành, không tính vào doanh thu đã hoàn thành, không được khẳng định ngày giao cụ thể. |
| ORD-1019 | `SAI_TONG_TIEN` | Tổng hệ thống ghi 99.99 USD nhưng tính lại theo công thức (số lượng × đơn giá − giảm giá + phí ship) là 46.90 USD. |
| ORD-1021 | `MIEN_SHIP_DUOI_NGUONG` | Đơn ghi miễn ship nhưng tiền hàng sau giảm chỉ 42.95 USD, dưới ngưỡng miễn ship 75.00 USD [POL-SHIP-01] — cần kiểm tra. |
| ORD-1023 | `NGHI_TRUNG_DON` | Giống hệt đơn ORD-1024 (cùng khách, ngày, sản phẩm, số tiền) — nghi trùng đơn, cần nhân viên xác minh; hệ thống không tự xoá. |
| ORD-1024 | `NGHI_TRUNG_DON` | Giống hệt đơn ORD-1023 (cùng khách, ngày, sản phẩm, số tiền) — nghi trùng đơn, cần nhân viên xác minh; hệ thống không tự xoá. |

## Giá trị đã chuẩn hoá

| Đơn | Mã cờ | Mô tả |
|---|---|---|
| ORD-1004 | `KENH_DA_CHUAN_HOA` | Kênh gốc ghi 'facebook', đã chuẩn hoá thành 'Facebook'. |
| ORD-1008 | `KHONG_TINH_DOANH_THU` | Đơn cancelled — không tính vào doanh thu đã hoàn thành. |
| ORD-1010 | `KENH_DA_CHUAN_HOA` | Kênh gốc ghi 'FB', đã chuẩn hoá thành 'Facebook'. |
| ORD-1013 | `KHONG_TINH_DOANH_THU` | Đơn refunded — không tính vào doanh thu đã hoàn thành. |

## Doanh thu đã hoàn thành

- Chỉ tính đơn `completed`: **22 đơn**, dùng tổng tính lại theo công thức `quantity × unit_price_usd − discount_usd + shipping_fee_usd`.
- Doanh thu đã hoàn thành: **1133.06 USD**.
- Nếu cộng theo tổng hệ thống ghi sẽ ra 1186.15 USD — sai, do có đơn ghi nhầm tổng.
- Có thể đang đếm thừa 43.90 USD vì đơn nghi trùng; nếu xác minh đúng là trùng, doanh thu còn **1089.16 USD**.
- Không tính: ORD-1008 (cancelled), ORD-1013 (refunded), ORD-1016 (pending).

| Kênh | Doanh thu (USD) |
|---|---|
| Amazon | 136.65 |
| Etsy | 245.00 |
| Facebook | 168.05 |
| Website | 583.36 |
