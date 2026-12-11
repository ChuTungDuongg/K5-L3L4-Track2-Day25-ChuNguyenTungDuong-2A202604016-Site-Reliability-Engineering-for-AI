# Báo cáo Day 25: SRE cho dịch vụ LLM

Họ tên: Chu Nguyễn Tùng Dương · MSSV: 2A202604016

Máy đo: Intel Core i5-13500H, 12 lõi/16 luồng, Windows 11 Home Single Language 10.0.26100 và Python 3.13.9 AMD64 trong môi trường `.venv`.

Bản ghi CP4 gồm các phần A đến D từ những lượt đo đã lưu trước lần kiểm tra toàn bộ cuối. Các phần tiếp theo giữ chỗ để hoàn thiện ở checkpoint sau.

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

**B1. Bảng trước/sau theo từng hook**

Trong bảng, success dùng đơn vị %, p95 dùng ms, amp là số lượt gọi provider trên mỗi request. Hai dòng starter dùng cùng policy, chỉ khác lượt chạy; chênh lệch số đo chưa phải tác dụng của cải tiến.

| Thay đổi | errors: success / p95 / amp | outage: success / p95 / amp | ratelimit: success / p95 / amp |
|---|---|---|---|
| Starter lưu khi setup (`results/before/chaos.json`) | 76,81% / 166,3 / 1,0 | 0% / không có mẫu thành công / 1,0 | 83,95% / 173,3 / 1,0 |
| Starter người học chạy (`results/chaos.json`, 17:54:22 UTC+7) | 76,81% / 159,5 / 1,0 | 0% / không có mẫu thành công / 1,0 | 85,19% / 196,4 / 1,0 |
| Retry/backoff, tổng 2 lần gọi/model (`results/retry-1/chaos.json`) | 94,20% / 212,1 / 1,232 | 0% / không có mẫu thành công / 2,0 | 88,89% / 1.150,0 / 1,185 |
| Thêm fallback-small (`results/fallback-1/chaos.json`) | 100% / 165,0 / 1,290 | 100% / 167,2 / 3,0 | 93,83% / 2.156,9 / 1,506 |
| Thêm circuit breaker (`results/breaker-1/chaos.json`) | 100% / 174,5 / 1,290 | 100% / 109,8 / 1,203 | 86,42% / 1.151,5 / 1,222 |
| Sau thay đổi hook: _(điền)_ | Chưa đo: _(điền)_ | Chưa đo: _(điền)_ | Chưa đo: _(điền)_ |

Ở lượt starter người học chạy, `errors` có 53/69 request thành công và 16 lỗi 503; `outage` có 69/69 lỗi 503; `ratelimit` có 69/81 request thành công và 12 lỗi 429. `mean_attempts = 1.0`, `amplification = 1.0`, `fallback_share = 0.0` trong cả ba kịch bản. Nguồn: `results/chaos.json`.

Ở lượt retry đầu tiên, `errors` tăng lên 65/69 request thành công, đổi lại provider calls tăng từ 69 lên 85. Với `outage`, provider calls tăng từ 69 lên 138 nhưng success vẫn bằng 0: retry đã khuếch đại tải lên model đang sập. Với `ratelimit`, success tăng lên 72/81 nhưng chỉ 66/81 request vừa thành công vừa đạt TTFT, và p95 vượt mục tiêu 800 ms. `fallback_share` vẫn bằng 0. Nguồn: `results/retry-1/chaos.json`.

Sau khi bật fallback, `errors` đạt 69/69 request thành công với 89 lượt gọi provider và fallback share 7,25%. `outage` đạt 69/69 request thành công, tất cả dùng fallback, nhưng cần 207 lượt gọi provider: hai lần thử main-large rồi một lần gọi fallback cho mỗi request. `ratelimit` đạt 76/81 request thành công, chỉ 64/81 request đạt cả thành công và TTFT, với 122 lượt gọi provider. Nguồn: `results/fallback-1/chaos.json`.

Sau khi thêm breaker, `errors` vẫn đạt 69/69 request thành công và 89 lượt gọi provider. Với `outage`, cả 69 request vẫn thành công qua fallback trong khi provider calls giảm từ 207 còn 83, amplification từ 3,0 còn 1,203 và p95 từ 167,2 còn 109,8 ms. Các ngưỡng success và amplification của `errors`/`outage` trong rubric đều đạt ở lượt này. Nguồn: `results/breaker-1/chaos.json`.

p95 chỉ tính trên request thành công. Vì vậy p95 thấp riêng lẻ không bù được tỷ lệ lỗi cao; `null` ở outage phản ánh không có mẫu thành công, không phải latency bằng 0. Việc đạt ngưỡng trong lượt đo này cần được kiểm tra lại với policy cuối trước khi nộp.

**B2. Status được retry và lý do**

Starter có `is_retryable` luôn trả `False` và chỉ gọi một lần/request. Trong lượt `retry-1`, policy cho phép thử lại các status 429, 500, 502, 503, 504; tổng số lần gọi tối đa mỗi model là 2. `backoff_delay` dùng full jitter với base 0,05 giây, trần jitter 0,20 giây và cộng thời gian `retry-after` khi có. Với chỉ một lần retry, khoảng jitter trước lần đó tối đa là 0,05 giây. Đây là tham số của lượt thử đầu, chưa phải cấu hình đã tối ưu. Nguồn đối chiếu policy: metadata của `results/retry-1/chaos.json` và bản `submission/policy.py` ở lượt đo này.

Hướng thiết kế cần thử nghiệm là phân biệt lỗi tạm thời với lỗi request hoặc quyền truy cập. 429 cần tôn trọng `retry-after` và phần deadline còn lại; 503/504 có thể có cơ hội phục hồi nhưng retry liên tục khi provider sập sẽ tăng tải. Lỗi 400/401/403 thường cần sửa đầu vào hoặc quyền truy cập, gửi lại nguyên request không giải quyết nguyên nhân. Retry cần đi cùng backoff, jitter và giới hạn số lần thử; outage cần xem xét breaker/fallback.

Kết quả cho thấy retry giúp xử lý một phần lỗi ngẫu nhiên nhưng không khắc phục được outage; fallback phục hồi outage và breaker giảm số lần gọi vào model đang sập. Breaker dùng khóa bảo vệ trạng thái, thời gian monotonic cho cooldown, một request thăm dò ở half-open và số thế hệ để bỏ kết quả request cũ đến muộn. Gateway kiểm tra `allow()` trước vòng retry, nên một request đã được nhận vẫn có thể gọi provider thêm lần nữa khi breaker vừa mở.

Bản đang thử giữ tập status retry ở trên cùng giới hạn hai lần gọi/model. Quyết định cuối sau khi đo admission control và chạy lại toàn bộ: _(điền)_.

**B3. Đánh đổi `retry-after` với TTFT**

Trong lượt starter mới, `ratelimit` đạt success 85,19%, p95 TTFT 196,4 ms và amp 1,0 (`results/chaos.json`). Provider có thể yêu cầu chờ ít nhất một giây; riêng thời gian chờ đó đã vượt mục tiêu TTFT 800 ms. Chờ để tăng success rate có thể làm giảm tỷ lệ request đạt latency SLO. Ngược lại, retry ngay khi chưa đủ quota có thể chỉ làm tăng amplification.

Lượt `retry-1` xác nhận đánh đổi này: success tăng từ 85,19% lên 88,89%, trong khi good rate giảm từ 85,19% xuống 81,48%; p95 tăng từ 196,4 lên 1.150,0 ms và amp tăng từ 1,0 lên 1,185. Có 72 request thành công nhưng chỉ 66 request đạt TTFT. Nguồn so sánh: `results/chaos.json` và `results/retry-1/chaos.json`.

Sau khi thêm fallback, success tăng tiếp lên 93,83% nhưng good rate giảm còn 79,01%; p95 là 2.156,9 ms và amp là 1,506 (`results/fallback-1/chaos.json`). Có 76 request thành công nhưng chỉ 64 request đạt TTFT. Quota ITPM của provider dùng chung theo API key giữa các model, nên fallback không tạo quota mới; đổi model sau khi retry còn có thể tiếp tục chờ quota.

Ở `breaker-1`, success là 86,42%, good rate 80,25%, p95 1.151,5 ms và amp 1,222: giảm tải và độ trễ so với fallback-only, nhưng vẫn vượt TTFT 800 ms và có ít request thành công hơn. Có 70/81 request thành công, 65/81 request đạt cả thành công và TTFT, 8 phản hồi 429 và 3 phản hồi 503. Nguồn: `results/breaker-1/chaos.json`.

Log `results/breaker-1/chaos-ratelimit.requests.jsonl` cho thấy ba phản hồi 503 có `reason = "breaker_open"` và `attempts = 0`: gateway từ chối khi breaker mở, không có bằng chứng model bị sập trong các request này. Gateway truyền cho breaker chỉ tín hiệu thành công/thất bại, nên 429 cũng bị tính như một lần thất bại. Đây là giới hạn cần lưu ý khi dùng breaker theo model cho sự cố quota theo key.

Trần jitter không giới hạn tổng thời gian chờ khi có `retry-after`. Bước tiếp theo là đo và thêm admission control theo tenant, rồi đánh giá lại đánh đổi availability/latency. Kết quả và quyết định cuối: _(điền)_.

## Phần C: Công bằng giữa tenant và load shedding

**C1. Cách chọn `tenant_rate_per_s`, `tenant_burst`**

Starter chưa giới hạn tenant hiệu quả vì `TokenBucket.allow()` luôn cho qua. Trong lượt `bucket-1`, bucket đã được triển khai với tốc độ nạp 6 request/giây/tenant và dung lượng 6 token, áp dụng cùng quy tắc cho mọi tenant. Bucket khởi tạo đầy, nạp theo thời gian monotonic, mỗi request lấy một token; refill và trừ token nằm trong cùng khóa để tránh nhiều thread tiêu vượt số token hiện có.

Đây là cấu hình thử đầu: rate 6 cao hơn tải trung bình 5 request/giây của shop trong đề; tổng giới hạn dài hạn của hai tenant là 12 request/giây, thấp hơn capacity main danh định khoảng 16,30 request/giây đã ước lượng ở D2. Burst 6 cho phép lượng tải dồn ngắn nhưng vẫn cần đo tác động lên hàng đợi. Tải Poisson có thể dồn nhiều request trong thời gian ngắn, nên rate lớn hơn trung bình không tự bảo đảm mọi request hợp lệ đều được nhận.

Kết quả `results/bucket-1/fairness.json` cho thấy shop đạt success/good rate 100% và p95 287,0 ms trong lượt thử. Với ba tenant, tổng rate có thể lên 18 request/giây, nên cần admission control tổng. Bản `shed-1` giữ rate/burst ở 6 và đặt `max_inflight = 12`; `should_shed` từ chối khi inflight không nhỏ hơn ngưỡng này. Đây là ngưỡng thử, chưa chứng minh tối ưu. Bộ đếm được đọc và tăng ở hai đoạn khóa riêng trong gateway, nên giới hạn là giới hạn mềm khi nhiều request đến đồng thời.

**C2. Từ chối sớm so với xếp hàng**

Bộ starter trong `results/before/fairness.json` cho kết quả:

| Tenant | Request | Success rate | Good rate | TTFT p95 (ms) | Mã lỗi |
|---|---:|---:|---:|---:|---|
| shop | 36 | 91,67% | 11,11% | 9.937,0 | 3 × 504 |
| noisy | 305 | 88,20% | 4,59% | 9.938,8 | 28 × 429; 8 × 504 |

Sau khi thêm resilience nhưng trước khi giới hạn tenant, lượt `results/fairness-before/fairness.json` cho kết quả:

| Tenant | Request | Success rate | Good rate | TTFT p95 (ms) | Mã lỗi |
|---|---:|---:|---:|---:|---|
| shop | 36 | 88,89% | 11,11% | 11.800,6 | 4 × 503 |
| noisy | 305 | 89,51% | 6,23% | 10.808,0 | 2 × 429; 30 × 503 |

Shop có 32 request thành công nhưng chỉ 4/36 request đạt cả thành công và TTFT. Mốc này dùng cùng phiên bản policy với `breaker-1`, nên phù hợp để so riêng tác dụng của token bucket và shedding.

Sau khi thêm token bucket, `results/bucket-1/fairness.json` ghi nhận:

| Tenant | Request | Success rate | Good rate | TTFT p95 (ms) | Mã lỗi |
|---|---:|---:|---:|---:|---|
| shop | 36 | 100% | 100% | 287,0 | Không có |
| noisy | 305 | 21,31% | 21,31% | 360,3 | 240 × 429 |

Shop tăng từ 4 lên 36 request đạt cả thành công và TTFT, p95 giảm từ 11.800,6 xuống 287,0 ms. Noisy có 65 request được xử lý thành công và 240 request bị giới hạn. Log `results/bucket-1/fairness.requests.jsonl` xác nhận cả 240 phản hồi 429 đều có `reason = "tenant_rate_limit"`, `attempts = 0`: gateway từ chối ngay tại quota tenant, không gọi provider cho các request này.

Toàn bộ bài đo chỉ có 101/341 request thành công, success rate 29,62%, vì harness vẫn tính các request bị giới hạn vào tổng số request. Kết quả đạt mục tiêu bảo vệ shop trong phần C, chưa thể coi là đạt availability 99% cho toàn bộ tải có tenant spam.

Mốc trước cho thấy retry, breaker và fallback chưa tạo được giới hạn tải theo tenant. Token bucket đã hạn chế tải noisy trước khi vào provider và bảo vệ request shop. Từ chối sớm request vượt khả năng xử lý có thể giữ capacity cho request còn lại, nhưng vẫn ảnh hưởng availability; cần đánh giá good rate, success rate và độ trễ cùng nhau.

Trong `results/shed-1/fairness.json`, shop vẫn đạt success/good rate 100%, p95 275,5 ms; noisy đạt 21,31%, p95 343,0 ms. Có 101 request thành công và 240 phản hồi 429. Đối chiếu `results/shed-1/fairness.requests.jsonl` cho thấy tất cả 429 là `tenant_rate_limit` và không có `reason = "shed"`. Vì vậy fairness xác nhận shop tiếp tục được bảo vệ sau khi thêm hook, nhưng không cung cấp bằng chứng shedding trực tiếp cải thiện kết quả ở lượt tải này. Chênh lệch p95 so với bucket-only có thể do dao động giữa các lượt chạy.

**C3. Token bucket khi có nhiều replica**

Nếu mỗi replica có bucket trong RAM riêng, một tenant có thể dùng nhiều bucket qua bộ cân bằng tải; tổng hạn mức có thể tăng theo số replica. Production cần giới hạn tổng bằng trạng thái dùng chung và thao tác nguyên tử, chẳng hạn Redis với Lua, hoặc cơ chế phân bổ quota giữa replica. Với LLM cần xét thêm token đầu vào/đầu ra vì các request có chi phí rất khác nhau. Cần xác định rõ cách xử lý khi dịch vụ quota không sẵn sàng.

## Phần D: Capacity, đầu gối, Little's law

**D1. Đầu gối và goodput theo offered**

Nguồn starter: `results/before/ramp.csv` và `results/before/ramp_meta.json`.

| Offered (request/s) | Goodput (request/s) | Good rate | TTFT p95 (ms) |
|---:|---:|---:|---:|
| 4 | 3,50 | 100% | 165,5 |
| 8 | 6,33 | 100% | 174,9 |
| 12 | 11,83 | 100% | 400,7 |
| 16 | 16,00 | 91,43% | 834,0 |
| 20 | 7,00 | 36,21% | 1.622,6 |
| 24 | 6,83 | 28,28% | 3.229,2 |
| 28 | 3,50 | 11,86% | 5.178,8 |

Bậc 16 request/s là bậc đầu `good_rate` dưới 0,99, đồng thời p95 đã vượt 800 ms. Sau đó goodput giảm mạnh dù offered tăng; vùng chuyển tiếp quan sát được nằm giữa bậc 12 và 16 request/s. `max_goodput_rps = 16.0` không có nghĩa bậc đó đạt SLO. Mỗi bậc chỉ được chạy trong thời gian ngắn và tải đến ngẫu nhiên, nên không coi các mức này là capacity production đã xác nhận.

Kết quả sau cải tiến, nguồn `results/shed-1/ramp.csv`:

| Offered (request/s) | Goodput (request/s) | Success/good rate | TTFT p95 (ms) |
|---:|---:|---:|---:|
| 4 | 3,50 | 100% | 167,7 |
| 8 | 6,33 | 100% | 175,1 |
| 12 | 11,83 | 100% | 384,8 |
| 16 | 16,50 | 94,29% | 428,3 |
| 20 | 16,17 | 83,62% | 491,0 |
| 24 | 16,50 | 68,28% | 490,7 |
| 28 | 16,67 | 56,50% | 489,1 |

Ở bậc 28, tỷ lệ `goodput / max_goodput = 16,67 / 16,67 = 100%`, đạt tiêu chí ít nhất 80%. So với starter ở cùng bậc, goodput tăng từ 3,50 lên 16,67 và p95 giảm từ 5.178,8 xuống 489,1 ms. Đây là kết quả của toàn bộ policy đã cải tiến, không tách riêng đóng góp của từng hook.

`first_step_below_slo_rps` vẫn bằng 16 (`results/shed-1/ramp_meta.json`) vì good rate ở bậc đó là 0,9429, dưới 0,99, dù p95 chỉ 428,3 ms. Từ chối tải vượt khả năng giúp giữ độ trễ của request thành công và goodput, nhưng success/good rate trên toàn bộ offered vẫn giảm. Không kết luận toàn bộ SLO đạt ở bậc 28 chỉ vì tiêu chí goodput của phần D đạt.

**Giới hạn của phép so sánh.** `results/bucket-1/ramp_meta.json` và `results/shed-1/ramp_meta.json` cùng ghi policy hash `a9bb08338ecb99ff4f0de2964df1df46551c0befb52b10781ddcf0dcf19130c0`, trong khi `bucket-1/fairness.json` có hash khác. Harness lấy hash khi kết thúc và nạp policy ở từng bậc; tên thư mục chưa đủ xác nhận lượt ramp đầu giữ bản bucket-only suốt quá trình. Vì vậy không dùng chênh lệch hai ramp gần nhất để khẳng định riêng tác dụng shedding. Mốc so trước/sau chính là starter trong `results/before/` với policy hiện tại trong `results/shed-1/`.

**D2. Kiểm Little's law**

Little's law là `L = λ × W`. Để ước lượng công suất của provider, dùng thời gian một decode slot bị chiếm, gồm cả chờ token đầu và sinh hết phản hồi.

Theo cấu hình mô phỏng `main-large` trong `vlab/provider.py`, có 6 slot, TTFT cơ sở 0,120 giây và khoảng cách token cơ sở 0,008 giây. Log baseline ghi 32 output token/request (`results/baseline.requests.jsonl`), nên ước lượng lý thuyết là:

```text
W danh định = 0,120 + (32 − 1) × 0,008 = 0,368 giây
Capacity danh định ≈ 6 / 0,368 ≈ 16,30 request/s
```

Tính từ log baseline hiện tại, `total_ms` trung bình là 403,234 ms. Nếu dùng làm đại lượng gần đúng cho thời gian phục vụ, capacity tương ứng khoảng `6 / 0,403234 = 14,88 request/s`. Tuy nhiên `total_ms` còn gồm thời gian hàng đợi, HTTP và xử lý gateway; đây không phải phép đo trực tiếp thời gian chiếm slot. Hai ước lượng nằm gần vùng ramp bắt đầu suy giảm, nhưng chưa đủ để xác nhận chính xác capacity đạt SLO.

**D3. Ước lượng replica cho 60 request/s**

Trong các bậc starter đã đo, bậc offered 12 request/s đạt success 100%, good rate 100% và p95 400,7 ms; goodput quan sát là 11,83 request/s (`results/before/ramp.csv`). Nếu lấy mức goodput này làm cơ sở thận trọng thì số provider replica sơ bộ là `ceil(60 / 11,83) = 6`.

Ước lượng giả định các provider có tài nguyên độc lập, chia tải đều, phân phối request tương tự bài đo và gateway không trở thành nút thắt. Đây chưa phải bằng chứng hệ thống 6 replica giữ được SLO ở 60 request/s. Cần đo lâu hơn, xác định phần công suất dự phòng và đánh giá trường hợp mất replica. Số replica gateway cần benchmark riêng; không suy ra từ số slot provider.

Với policy sau cải tiến, bậc 12 vẫn có success/good rate 100% và goodput 11,83, p95 giảm còn 384,8 ms (`results/shed-1/ramp.csv`). Theo cách ước lượng thận trọng ở trên, số provider sơ bộ vẫn là 6. Peak 16,67 ở offered 28 không được dùng làm capacity đạt SLO vì success tại đó chỉ 56,5%. Mỗi bậc chỉ phát tải sáu giây và harness tính completion trên khoảng phát tải đó, nên peak ngắn hạn không thay thế benchmark tải ổn định.

Phương án ước lượng ban đầu là 6 cặp gateway/provider độc lập, tương ứng 6 gateway và 6 provider. Nếu cân bằng đều, mỗi cặp nhận khoảng 10 request/giây, thấp hơn goodput 11,83 đã quan sát ở bậc đạt SLO; nếu ba tenant chia tải đều thì mỗi tenant gửi khoảng 3,33 request/giây/cặp, dưới rate 6 của bucket cục bộ. Đây là phép tính theo giả định, chưa phải kết quả thử hệ thống đa replica hay số gateway tối thiểu.

Nếu chỉ tăng provider nhưng giữ một gateway với bucket hiện tại, ba tenant có tổng hạn mức dài hạn 18 request/giây tại gateway. Vì vậy cần xác định quota tổng và cách phân phối quota khi scale; dùng bucket cục bộ ở nhiều replica sẽ thay đổi hạn mức tổng như đã nêu ở C3. Trước khi triển khai thực tế cần kiểm tra tài nguyên độc lập, phân phối tải, độ dài phản hồi, quota provider và trường hợp mất một replica; số 6 ở đây chưa bảo đảm yêu cầu chịu mất replica.

## Phần E: Cảnh báo, runbook, postmortem

**E1.** Ngưỡng và % budget mỗi rule: _(điền)_

**E2.** Runbook cảnh báo page nhanh: _(điền)_

**E3.** Postmortem sự cố `fast_burn` (≤ 1 trang): _(điền)_

## Ghi chú dùng AI

OpenAI Codex hỗ trợ cài đặt môi trường, giải thích SLI/SLO và biên soạn bản nháp phần A, gợi ý code retry/backoff, circuit breaker và hướng dẫn bật fallback, gợi ý token bucket, shedding và phân tích fairness, phân tích capacity, goodput và các giả định về replica. Các số đo được đối chiếu với tệp kết quả của harness. Baseline và các lượt thử từng bước do người học trực tiếp chạy, còn bộ `results/before/` do Codex chạy khi chuẩn bị môi trường.

Bản ghi này chỉ tổng hợp các phần đã nêu theo checkpoint, chưa khẳng định toàn bộ kết quả khớp policy cuối. Việc kiểm tra đồng nhất và hoàn thiện báo cáo sẽ thực hiện ở CP5.
