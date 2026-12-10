# Trợ lý bán hàng nội bộ — Metal Sign & POD (Đề A)

Agent giúp nhân viên bán hàng tra cứu sản phẩm, chính sách, đơn hàng; trả lời bằng câu văn tự nhiên như một chatbot để nhân viên dùng ngay khi trả lời khách. Chỉ trả lời từ catalog, chính sách và file đơn hàng được cấp; ngoài tài liệu thì trả đúng câu từ chối quy định.

## Chạy trong 3 lệnh

```bash
git clone https://github.com/hungnguyen-160104/AI_system_engineer.git && cd AI_system_engineer
pip install -r requirements.txt
streamlit run app.py
```

Cần Python 3.10+ và một Gemini API key (gói miễn phí là đủ): dán vào ô ở thanh bên, hoặc chép `.env.example` thành `.env` rồi điền. Lệnh khác: `python cli.py` (chat trong terminal), `python -m pytest` (52 kiểm thử, không cần key), `python eval/run_eval.py` (chấm với model thật). Máy có Node gọi tắt được bằng `npm run dev | cli | eval | test`. Chia sẻ link tạm: `cloudflared tunnel --url http://localhost:8501`.

## Kiến trúc

```
Câu hỏi ─► Gemini (prompt = quy tắc + catalog + chính sách nguyên văn) ◄─► công cụ: tra_cuu_don_hang, tinh_tien
        ─► code soát đầu ra ─► đạt: trả lời │ chưa đạt: viết lại 1 lần │ vẫn sai: gắn cảnh báo cho nhân viên
```

- **Không dùng RAG.** Dữ liệu chỉ 22 SKU + 10 chính sách (~5 nghìn token) nên đưa nguyên văn vào ngữ cảnh: không có lỗi truy hồi, model tự khớp "biển tên gia đình" với *Personalized Family Name Metal Sign*.
- **Số liệu do code tính.** Tra đơn và tính tiền (giá theo size, WELCOME10, miễn ship từ 75 USD sau giảm giá) là hàm tất định dùng `Decimal`.
- **Chống bịa bằng code** ([agent/guardrails.py](agent/guardrails.py)): câu từ chối là hằng số, code tự chèn đúng nguyên văn; mọi mã POL, SKU, mã đơn, số tiền, tỉ lệ %, khoảng ngày phải truy được về dữ liệu gốc hoặc kết quả công cụ; bắt cả lời hứa hẹn thay công ty.
- **Công cụ:** Python, Gemini `gemini-3.5-flash-lite` qua SDK `google-genai` (đổi bằng biến `GEMINI_MODEL`), Streamlit, pytest.

## Nạp dữ liệu

[agent/data.py](agent/data.py) đọc 2 file CSV và [data/chinh-sach.json](data/chinh-sach.json) (chính sách chép nguyên văn từ đề) mỗi lần khởi động; thay file là có dữ liệu mới. Đơn hàng được **chuẩn hoá và gắn cờ, không xoá**: cả 6 vấn đề dữ liệu của đề đều được phát hiện bằng quy tắc chung, không viết cứng mã đơn — xem [reports/bao-cao-du-lieu.md](reports/bao-cao-du-lieu.md).

## Minh chứng

[eval/ket-qua-eval.md](eval/ket-qua-eval.md) là log chạy với model thật: **16/16 ca đạt**, gồm FAQ-1 đến FAQ-5, 4 câu ngoài tài liệu (từ chối đúng nguyên văn) và 7 câu bẫy (thông tin một nửa, không suy rộng giữa SKU, dữ liệu bẩn).

## Chi phí vận hành ước tính mỗi tháng

Đo thật: trung bình khoảng 8.000 token vào + 80 token ra mỗi câu hỏi. Với 5 nhân viên × 80 câu/ngày × 26 ngày ≈ 10.400 câu/tháng, theo giá niêm yết của Google ngày 10/12/2026:

| Model | Giá vào / ra (USD mỗi 1 triệu token) | Mỗi tháng |
|---|---|---|
| `gemini-3.5-flash-lite` (mặc định) | 0,30 / 2,50 | ≈ 27 USD |
| `gemini-3.8-flash` (chưa đo đủ, ước tính) | 0,75 / 3,75; từ 01/01/2027 là 1,50 / 7,50 | ≈ 90 USD, sau đó ≈ 185 USD |

Demo chạy trong gói miễn phí. Hosting: Streamlit Community Cloud miễn phí hoặc VPS nhỏ 5–10 USD/tháng.

## Giới hạn còn tồn tại

- File đơn không có giờ đặt và trạng thái sản xuất, nên agent không tự xác nhận được huỷ đơn hay ngày giao — chỉ nêu điều kiện và nhắc nhân viên kiểm tra.
- Model bản lite trả lời không ổn định giữa các lần hỏi; phần bắt buộc (câu từ chối, mã POL, con số) đã được code bảo đảm, nhưng câu chữ vẫn cần nhân viên đọc lại trước khi gửi khách; câu hỏi tiếng Anh đôi khi vẫn được trả lời bằng tiếng Việt. Gói miễn phí của `gemini-3.8-flash` chỉ có 20 lượt gọi/ngày nên chưa dùng làm mặc định.
- Lớp soát đầu ra dựa trên mẫu văn bản: bắt được số và mã lạ, chưa bắt được lỗi ngữ nghĩa (giá đúng nhưng gán nhầm SKU).
- Đưa cả catalog vào prompt chỉ hợp với vài trăm SKU. Chưa có đăng nhập, phân quyền dù dữ liệu có email khách.
- Đề ghi 3 file đính kèm nhưng chỉ nhận được 2 file CSV; file chính sách được dựng lại từ nội dung đề.

---

*Bạn mất khoảng bao lâu để làm bài này?* — Khoảng 2 giờ.
