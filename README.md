# Trợ lý bán hàng nội bộ — Metal Sign & POD (Đề A)

Agent giúp nhân viên bán hàng tra cứu sản phẩm, chính sách, đơn hàng và soạn sẵn câu trả lời gửi khách. Agent chỉ trả lời từ catalog, chính sách và file đơn hàng được cấp; ngoài tài liệu thì trả đúng câu từ chối quy định.

## Chạy trong 3 lệnh

```bash
git clone https://github.com/hungnguyen-160104/AI_system_engineer.git && cd AI_system_engineer
pip install -r requirements.txt
streamlit run app.py
```

Cần Python 3.10+ và một Gemini API key (gói miễn phí là đủ): dán vào ô ở thanh bên, hoặc chép `.env.example` thành `.env` rồi điền. Chạy trong terminal: `python cli.py`. Kiểm thử không cần key: `python -m pytest`.

## Kiến trúc

```
Câu hỏi ─► Gemini (system prompt = 10 quy tắc + catalog + chính sách nguyên văn)
              │  gọi công cụ khi cần            ▲ kết quả
              ▼                                 │
        tra_cuu_don_hang · tinh_tien  (code thuần, số liệu chính xác tuyệt đối)
              │
              ▼
        Kiểm tra đầu ra bằng code ─► đạt: trả lời │ chưa đạt: viết lại 1 lần │ vẫn sai: gắn cảnh báo
```

- **Không dùng RAG/vector DB.** Dữ liệu chỉ có 22 SKU và 10 chính sách (~5 nghìn token) nên đưa nguyên văn vào ngữ cảnh: không có lỗi truy hồi, và model tự khớp được "biển tên gia đình" với *Personalized Family Name Metal Sign*.
- **Số liệu do code tính, không do model.** Tra đơn và tính tiền (giá theo size, WELCOME10, miễn ship từ 75 USD tính sau giảm giá) là hàm tất định, dùng `Decimal`.
- **Chống bịa ba lớp** ([agent/guardrails.py](agent/guardrails.py)): (1) quy tắc trong prompt; (2) câu từ chối là hằng số — model chỉ viết ký hiệu, code thay bằng đúng nguyên văn; (3) sau khi model trả lời, code soát mọi mã POL, SKU, mã đơn, số tiền, tỉ lệ %, khoảng ngày — cái nào không truy được về dữ liệu gốc hay kết quả công cụ thì bắt viết lại.

**Công cụ:** Python, Gemini `gemini-3.8-flash` qua SDK `google-genai` (dự phòng `gemini-3.5-flash-lite`, đổi bằng biến `GEMINI_MODEL`), Streamlit, pytest.

## Nạp dữ liệu

[agent/data.py](agent/data.py) đọc 2 file CSV và [data/chinh-sach.json](data/chinh-sach.json) (10 chính sách chép nguyên văn từ đề) mỗi lần khởi động; thay file là có dữ liệu mới, không cần bước index. Đơn hàng được **chuẩn hoá và gắn cờ, không xoá, không sửa im lặng**. Cả 6 vấn đề dữ liệu của đề đều được phát hiện bằng quy tắc chung (không viết cứng mã đơn): ngày sai định dạng + thiếu email (ORD-1009), kênh `facebook`/`FB` (ORD-1004, 1010), sai tổng tiền (ORD-1019), nghi trùng đơn (ORD-1023/1024), miễn ship dưới ngưỡng (ORD-1021), đơn pending không tính doanh thu (ORD-1016). Chi tiết: [reports/bao-cao-du-lieu.md](reports/bao-cao-du-lieu.md).

## Minh chứng

- `python eval/run_eval.py` chạy FAQ-1 đến FAQ-5, 4 câu ngoài tài liệu và 7 câu bẫy, tự chấm theo các ý bắt buộc của đề và ghi toàn bộ hỏi–đáp ra [eval/ket-qua-eval.md](eval/ket-qua-eval.md).
- 45 kiểm thử tự động cho dữ liệu, công cụ, lớp kiểm tra đầu ra và vòng điều khiển agent (dùng LLM giả lập).

## Chi phí vận hành ước tính mỗi tháng

Giả định 5 nhân viên × 80 câu/ngày × 26 ngày ≈ 10.400 câu/tháng; mỗi câu ≈ 11 nghìn token vào + 0,7 nghìn token ra (trung bình 2 lượt gọi model). Giá niêm yết của Google ngày 09/12/2026:

| Model | Giá vào / ra (USD mỗi 1 triệu token) | Ước tính mỗi tháng |
|---|---|---|
| `gemini-3.8-flash` (mặc định) | 0,75 / 3,75 đến 31/12/2026; 1,50 / 7,50 từ 01/01/2027 | ≈ 115 USD, sau đó ≈ 225 USD |
| `gemini-3.5-flash-lite` | 0,30 / 2,50 | ≈ 55 USD |

Chạy thử và demo nằm trong gói miễn phí của Gemini. Hosting: Streamlit Community Cloud miễn phí, hoặc một VPS nhỏ khoảng 5–10 USD/tháng. Số token thật mỗi câu được `eval/run_eval.py` in ra để hiệu chỉnh lại ước tính.

## Giới hạn còn tồn tại

- File đơn chỉ có ngày đặt, không có giờ và không có trạng thái sản xuất, nên agent không tự xác nhận được việc huỷ đơn hay ngày giao — chỉ nêu điều kiện và nhắc nhân viên kiểm tra.
- Lớp kiểm tra đầu ra dựa trên mẫu văn bản: bắt được số và mã lạ, chưa bắt được lỗi ngữ nghĩa (ví dụ giá đúng nhưng gán nhầm SKU, hay câu chữ mang ý hứa hẹn).
- Đưa cả catalog vào prompt chỉ hợp với vài trăm SKU; lớn hơn cần chuyển sang truy hồi. Mỗi đơn trong file chỉ có một dòng sản phẩm.
- Chưa có đăng nhập và phân quyền cho nhân viên dù dữ liệu đơn có email khách. Phụ thuộc dịch vụ Gemini; câu trả lời của model có thể khác nhau giữa các lần hỏi.
- Đề ghi có 3 file đính kèm nhưng chỉ nhận được 2 file CSV; file chính sách được dựng lại từ nội dung đề.

---

*Bạn mất khoảng bao lâu để làm bài này?* — _(ứng viên điền)_
