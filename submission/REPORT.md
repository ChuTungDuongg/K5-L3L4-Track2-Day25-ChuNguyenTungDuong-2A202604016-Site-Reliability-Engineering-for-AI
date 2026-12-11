# Báo cáo Day 25: SRE cho dịch vụ LLM

Họ tên: Chu Nguyễn Tùng Dương · MSSV: 2A202604016

Máy đo: Intel Core i5-13500H, 12 lõi/16 luồng, Windows 11 Home Single Language 10.0.26100 và Python 3.13.9 AMD64 trong môi trường `.venv`.

Bản ghi CP1 gồm các phần A từ những lượt đo đã lưu trước lần kiểm tra toàn bộ cuối. Các phần tiếp theo giữ chỗ để hoàn thiện ở checkpoint sau.

Mọi số liệu dẫn kèm đường dẫn tệp trong `results/`.

## Phần A: SLI, SLO và baseline

**A1. SLI đã chọn và lý do tách TTFT/TPOT**

- SLI khả dụng là số request thành công chia tổng request. SLO là ít nhất 99% request thành công trong 30 ngày.
- SLI độ trễ là tỷ lệ request có TTFT không vượt 800 ms; mục tiêu latency yêu cầu ít nhất 95%. Báo cáo dùng thêm p95 TTFT để quan sát phần đuôi phân phối.
- TTFT đo thời gian từ lúc gửi request đến token đầu tiên, phản ánh thời gian người dùng phải chờ phản hồi. TPOT đo khoảng thời gian trung bình giữa các token tiếp theo, phản ánh tốc độ sinh. Gộp hai đại lượng thành một latency sẽ khó phân biệt chậm khởi đầu với chậm sinh nội dung.
- `good_rate` của harness là tỷ lệ request vừa thành công vừa có TTFT trong ngưỡng; khác với `success_rate` chỉ xét thành công.

Lượt baseline có 137 request, cả 137 trả HTTP 200, `success_rate = 1.0`, `good_rate = 1.0`; TTFT p95 là 184,5 ms và TPOT p95 là 9,11 ms/token. Harness báo `meets_slo = true`. Đây là kết quả thử tải baseline 15 giây, chưa chứng minh mức khả dụng của một hệ thống chạy thực tế trong 30 ngày. Nguồn: `results/baseline.json` và `results/baseline.requests.jsonl`.

**A2. p95 TTFT tính lại và đối chiếu**

Đọc từng dòng JSON trong `results/baseline.requests.jsonl`, lọc request có `status == 200` và TTFT hợp lệ, rồi sắp xếp TTFT tăng dần. Để khớp quy ước của harness, chỉ số lấy mẫu tính từ 0 là `min(n - 1, int(0.95 * n))`.

Có 137 mẫu hợp lệ nên chỉ số là 130, tức phần tử thứ 131. Giá trị tính lại là **184,5 ms**, khớp `ttft_ms.p95` trong `results/baseline.json`. Các thư viện dùng nội suy percentile có thể cho kết quả khác; cần ghi rõ quy ước khi so sánh.

**A3. Error budget 30 ngày**

Với SLO khả dụng 99%, phần lỗi cho phép là 1%:

```text
Tổng thời gian = 30 × 24 × 60 = 43.200 phút
Budget quy đổi theo thời gian = 43.200 × 0,01 = 432 phút
Tổng request ở 300 request/phút = 43.200 × 300 = 12.960.000
Budget request lỗi = 12.960.000 × 0,01 = 129.600 request
```

432 phút là cách quy đổi khi coi lưu lượng đều; SLO availability trong lab được đánh giá theo request. Mức availability 0,99 được ghi trong `results/baseline.json`; giả định 300 request/phút lấy từ đề bài.

## Phần B: Resilience dưới chaos

**B1.** Bảng trước/sau theo từng hook:

| Thay đổi | errors: success / p95 / amp | outage: success / p95 / amp | ratelimit: success / p95 / amp |
|---|---|---|---|
| starter (`results/before/chaos.json`) | _(điền)_ | _(điền)_ | _(điền)_ |
| _(điền)_ | _(điền)_ | _(điền)_ | _(điền)_ |

**B2.** Status được retry và lý do: _(điền)_

**B3.** Đánh đổi `retry-after` với TTFT ở `ratelimit`: _(điền)_

## Phần C: Công bằng giữa tenant và load shedding

**C1.** Cách chọn `tenant_rate_per_s`, `tenant_burst`: _(điền)_

**C2.** 503 sớm so với xếp hàng, số `shop`/`noisy` trước và sau: _(điền)_

**C3.** Token bucket khi có nhiều replica và bản production: _(điền)_

## Phần D: Capacity, đầu gối, Little's law

**D1.** Đầu gối trước và sau, goodput theo offered: _(điền)_

**D2.** Kiểm Little's law: _(điền)_

**D3.** Số replica cho 60 req/s và giả định: _(điền)_

## Phần E: Cảnh báo, runbook, postmortem

**E1.** Ngưỡng và % budget mỗi rule: _(điền)_

**E2.** Runbook cảnh báo page nhanh: _(điền)_

**E3.** Postmortem sự cố `fast_burn` (≤ 1 trang): _(điền)_

## Ghi chú dùng AI

OpenAI Codex hỗ trợ cài đặt môi trường, giải thích SLI/SLO và biên soạn bản nháp phần A. Các số đo được đối chiếu với tệp kết quả của harness. Baseline và các lượt thử từng bước do người học trực tiếp chạy, còn bộ `results/before/` do Codex chạy khi chuẩn bị môi trường.

Bản ghi này chỉ tổng hợp các phần đã nêu theo checkpoint, chưa khẳng định toàn bộ kết quả khớp policy cuối. Việc kiểm tra đồng nhất và hoàn thiện báo cáo sẽ thực hiện ở CP5.
