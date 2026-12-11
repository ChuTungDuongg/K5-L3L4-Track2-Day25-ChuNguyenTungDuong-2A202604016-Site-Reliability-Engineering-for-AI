# Báo cáo Day 25: SRE cho dịch vụ LLM

Họ tên: Chu Nguyễn Tùng Dương · MSSV: 2A202604016

Máy đo dùng Intel Core i5-13500H với 12 lõi và 16 luồng, Windows 11 Home Single Language 10.0.26100 và Python 3.13.9 AMD64 trong `.venv`.

Bộ kết quả cuối tại `results/` được sinh trong một lượt `lab.py all` với policy hash bắt đầu bằng `1989b00bb7d6`. Các thư mục con lưu những lần thử trước, vì vậy kết luận về cấu hình cuối chỉ dựa trên bộ kết quả gốc này.

## Phần A: SLI, SLO và baseline

**A1.** SLI khả dụng là tỷ lệ request thành công, với SLO 99% trong 30 ngày. SLI độ trễ theo dõi tỷ lệ request có TTFT không quá 800 ms, với mục tiêu ít nhất 95%. TTFT phản ánh thời gian chờ token đầu, còn TPOT phản ánh tốc độ sinh các token tiếp theo. Tách hai chỉ số giúp phân biệt chậm khởi đầu với chậm sinh phản hồi. `good_rate` của harness đếm request vừa thành công vừa đạt ngưỡng TTFT.

**A2.** Baseline có 137/137 request thành công, good rate 100%, TTFT p95 205,4 ms và TPOT p95 9,53 ms/token. Tính lại từ `results/baseline.requests.jsonl`, các TTFT của request HTTP 200 được sắp tăng dần. Quy ước của harness lấy chỉ số `min(n - 1, int(0.95 * n))`, tức chỉ số 130 với 137 mẫu. Phần tử thứ 131 bằng 205,4 ms, khớp `results/baseline.json`. Lượt thử 15 giây xác nhận baseline đạt mục tiêu trong mẫu đo, chưa chứng minh mức khả dụng thực tế của 30 ngày.

**A3.** Với phần lỗi cho phép 1%, budget quy đổi là `30 × 24 × 60 × 0,01 = 432` phút. Ở 300 request/phút, tổng lưu lượng là 12960000 request và budget lỗi là `12960000 × 0,01 = 129600` request. Phép quy đổi thời gian giả định tải đều, còn availability của lab tính theo request.

## Phần B: Resilience dưới chaos

**B1.** Các ô trình bày success theo %, TTFT p95 theo ms và amplification theo lượt gọi provider/request. Dấu “không có” nghĩa là không có request thành công để tính p95.

| Phiên bản | errors: success / p95 / amp | outage: success / p95 / amp | ratelimit: success / p95 / amp |
|---|---|---|---|
| Starter | 76,81 / 166,3 / 1 | 0 / không có / 1 | 83,95 / 173,3 / 1 |
| Retry | 94,20 / 212,1 / 1,232 | 0 / không có / 2 | 88,89 / 1150,0 / 1,185 |
| Fallback | 100 / 165,0 / 1,290 | 100 / 167,2 / 3 | 93,83 / 2156,9 / 1,506 |
| Breaker | 100 / 174,5 / 1,290 | 100 / 109,8 / 1,203 | 86,42 / 1151,5 / 1,222 |
| Ghép bucket 6/6 | 86,96 / 171,2 / 1,101 | 86,96 / 117,7 / 1,072 | 76,54 / 165,3 / 0,765 |
| Cấu hình cuối | 100 / 205,1 / 1,290 | 100 / 133,1 / 1,203 | 86,42 / 1149,1 / 1,198 |

Nguồn tương ứng là `results/before/chaos.json`, `results/retry-1/chaos.json`, `results/fallback-1/chaos.json`, `results/breaker-1/chaos.json`, `results/validation-initial/chaos.json` và `results/chaos.json`.

Retry cải thiện lỗi ngẫu nhiên nhưng nhân đôi số lần gọi model đang sập. Fallback phục hồi outage, còn breaker giảm số lần gọi thất bại lặp lại. Cấu hình cuối đạt các ngưỡng success và amplification của `errors`/`outage` trong lượt chạy này.

**B2.** Policy retry các status 429, 500, 502, 503 và 504, với tối đa hai lần gọi mỗi model. Backoff dùng full jitter, base 0,05 giây và trần jitter 0,20 giây. Khi có `retry-after`, thời gian yêu cầu được cộng vào phần chờ. Các lỗi 400/401/403 cần sửa request hoặc quyền truy cập nên không thử lại nguyên trạng. Breaker mở sau năm lần thất bại liên tiếp, chờ hai giây rồi nhận một request thăm dò. Khóa bảo vệ trạng thái, còn số thế hệ loại kết quả cũ đến muộn.

**B3.** Bản cuối giữ retry có giới hạn và tôn trọng `retry-after`, đồng thời chấp nhận rằng quota thấp có thể làm TTFT vượt mục tiêu. `ratelimit` đạt 70/81 request thành công nhưng chỉ 63/81 request đạt cả thành công và TTFT, với p95 1149,1 ms (`results/chaos.json`). Fallback dùng chung quota theo API key nên không tạo thêm quota. Gateway chỉ truyền tín hiệu thành công/thất bại cho breaker, khiến 429 cũng có thể góp phần mở breaker. Vì vậy kịch bản này chưa đạt toàn bộ SLO, dù các ngưỡng resilience chính đã đạt.

## Phần C: Công bằng giữa tenant và load shedding

**C1.** Bucket ban đầu ở rate 6 và burst 6 bảo vệ được shop, nhưng thấp hơn tải 8 request/giây của baseline/chaos. Khi chạy chung, baseline chỉ còn success 67,15% do 45 phản hồi 429 (`results/validation-initial/baseline.json`). Cấu hình cuối tăng rate lên 10 request/giây/tenant và burst lên 12 để tiếp nhận tải bình thường có dao động. Mỗi request lấy một token, refill dùng thời gian monotonic và cùng khóa với phép trừ token.

Tổng inflight được giới hạn mềm ở 12 để giảm hàng đợi khi nhiều tenant cùng tăng tải. Hook chỉ dùng số request đang xử lý, không đọc tên kịch bản. Đây là cấu hình đã kiểm tra trên bộ tải của lab, chưa được xác nhận cho mọi phân phối lưu lượng.

**C2.** Kết quả trước admission control lấy từ `results/fairness-before/fairness.json`, còn kết quả cuối lấy từ `results/fairness.json`.

| Mốc | Shop good rate | Shop p95, ms | Noisy good rate | Noisy p95, ms |
|---|---:|---:|---:|---:|
| Trước giới hạn tải | 11,11% | 11800,6 | 6,23% | 10808,0 |
| Cấu hình cuối | 94,44% | 355,0 | 34,43% | 443,8 |

Shop có 34/36 request tốt, đạt yêu cầu 90%. Noisy có 194 request bị quota từ chối, còn shedding trả 503 cho hai request shop và sáu request noisy. Việc từ chối sớm giữ độ trễ cho các request được xử lý, nhưng toàn bộ bài đo vẫn chỉ có 139/341 request thành công, tương đương 40,76%. Do đó mức bảo vệ shop đạt yêu cầu phần C trong khi availability trên toàn bộ tải spam vẫn thấp.

**C3.** Bucket trong RAM được nhân lên theo số replica gateway, nên không duy trì quota tổng nếu cân bằng tải qua nhiều replica. Production cần trạng thái chia sẻ và phép cập nhật nguyên tử, chẳng hạn Redis với Lua, cùng quy tắc xử lý khi hệ thống quota lỗi. Với LLM, quota còn cần xét token đầu vào và đầu ra vì chi phí mỗi request khác nhau.

## Phần D: Capacity, đầu gối, Little's law

**D1.** Bảng dùng `results/before/ramp.csv` và `results/ramp.csv` để so starter với toàn bộ policy cuối.

| Offered, request/s | Goodput starter | Goodput cuối | TTFT p95 cuối, ms | Good rate cuối |
|---:|---:|---:|---:|---:|
| 4 | 3,50 | 3,50 | 169,1 | 100% |
| 8 | 6,33 | 6,33 | 210,1 | 100% |
| 12 | 11,83 | 11,67 | 428,6 | 98,59% |
| 16 | 16,00 | 16,00 | 502,8 | 91,43% |
| 20 | 7,00 | 15,67 | 523,6 | 81,03% |
| 24 | 6,83 | 15,83 | 543,0 | 65,52% |
| 28 | 3,50 | 16,00 | 552,1 | 54,24% |

Ở bậc 28, goodput bằng `16 / 16 = 100%` mức cao nhất, vượt yêu cầu 80%. `first_step_below_slo_rps` bằng 12 vì một request lỗi làm good rate còn 70/71, dưới 99%, dù p95 vẫn thấp. Đây là mốc vi phạm SLI kết hợp, khác với vùng goodput đi ngang quanh 16 request/s.

Hai lượt cũ trong `results/bucket-1/ramp_meta.json` và `results/shed-1/ramp_meta.json` cùng ghi hash `a9bb08338ecb9`. Harness lấy hash cuối lượt và nạp policy theo từng bậc, nên chưa đủ bằng chứng quy chênh lệch hai lượt đó riêng cho shedding.

**D2.** Theo Little, `L = λ × W`. Với sáu slot và 32 output token, thời gian chiếm slot danh định là `0,120 + 31 × 0,008 = 0,368` giây, tương ứng capacity khoảng 16,30 request/giây. Từ `results/baseline.requests.jsonl`, `total_ms` trung bình là 416,869 ms, cho đại lượng gần đúng `6 / 0,416869 ≈ 14,39` request/giây. `total_ms` gồm cả HTTP, gateway và hàng đợi nên chưa phải phép đo trực tiếp thời gian chiếm slot. Các giá trị này giúp giải thích vùng goodput bão hòa.

**D3.** Bậc cao nhất đã đo đạt cả success ít nhất 99% và p95 không quá 800 ms là offered 8, với goodput 6,33. Ước lượng thận trọng cho 60 request/giây là `ceil(60 / 6,33) = 10` cặp gateway/provider. Giả định tài nguyên độc lập và cân bằng đều, mỗi cặp nhận khoảng 6 request/giây. Đây chưa phải số replica tối thiểu hoặc kết quả benchmark đa replica. Cần kiểm tra quota tổng, phân phối tải, độ dài phản hồi và khả năng chịu mất replica trước khi triển khai.

## Phần E: Cảnh báo, runbook, postmortem

**E1.** Bộ rule dùng cả cửa sổ dài và ngắn để xác nhận mức tiêu budget đáng kể trong khi sự cố vẫn diễn ra. Tham số khởi đầu dựa trên [Google SRE Workbook](https://sre.google/workbook/alerting-on-slos/).

| Rule | Severity | Cửa sổ dài/ngắn, phút | Burn rate | Budget quy đổi |
|---|---|---:|---:|---:|
| page-fast | page | 60 / 5 | 14,4 | 2% |
| page-slow | page | 360 / 30 | 6 | 5% |
| ticket-sustained | ticket | 4320 / 360 | 1 | 10% |

Với lưu lượng đều, `budget (%) = burn × long_window_min / 43200 × 100`, nên ba dòng tương ứng 2%, 5% và 10%. Budget thực tế lấy từ replay vì tải ngày và đêm khác nhau. So với 5 noise pages của `results/alerts-before/alerts.json`, bộ cuối trong `results/alerts.json` có noise pages bằng 0, page fast/slow sau 34/273 phút, ticket chronic sau 2200 phút và không page chronic hoặc blip.

**E2.** Khi có page, thực hiện runbook sau:

1. Xác nhận rule, burn của hai cửa sổ, success rate, good rate và TTFT p95 để đánh giá ảnh hưởng.
2. Lọc log theo `correlation_id`, `tenant`, `model`, rồi xem `status`, `reason`, `attempts` và `total_ms`. Phân biệt quota gateway, quota provider, `breaker_open` và `shed`.
3. Kiểm tra fallback nếu model lỗi, giới hạn retry nếu amplification tăng, hoặc điều chỉnh quota/admission control khi tải dồn. Ghi lại thời điểm và cấu hình mỗi thay đổi.
4. Kiểm tra `/healthz`, `/readyz` và request thử, sau đó theo dõi lại các chỉ số theo tenant. Chuyển xử lý cho người phụ trách gateway/provider nếu không phục hồi hoặc ảnh hưởng lan rộng.
5. Đóng sự cố khi chỉ số trở lại mục tiêu và cảnh báo hết qua các cửa sổ quan sát. Lưu timeline cùng action item. Các thao tác giảm thiểu cần được kiểm tra ở môi trường triển khai.

**E3.** Replay `fast_burn` chèn tỷ lệ lỗi mục tiêu 25% trong 60 phút và tiêu hao 4,66% error budget theo cách tính harness (`results/alerts.json`). Injection bắt đầu ở phút 7800, rule page ở phút 7834 và khoảng lỗi kết thúc ở phút 7860. Đây là timeline mô phỏng, chưa có thử nghiệm can thiệp lên gateway trong incident này.

Nguyên nhân xác nhận được là fault injection. Bộ rule phát hiện chậm hơn starter nhưng loại page cho blip, giảm nhiễu xuống 0 và chuyển chronic sang ticket. Giới hạn còn lại là chưa kiểm tra thao tác giảm thiểu trong runtime. Chu Nguyễn Tùng Dương phụ trách đối chiếu kết quả và hash trước khi nộp CP5. Trước khi triển khai, cần thử runbook, fallback và cơ chế gộp các page cùng incident.

## Ghi chú dùng AI

OpenAI Codex hỗ trợ cài môi trường, đề xuất và hoàn thiện code, chạy kiểm tra, phân tích số đo và viết báo cáo. Skill `humanizer-viet-academic` được dùng để sửa văn phong, giữ nguyên dữ liệu và nguồn. Người học đã chạy các lượt thử từng bước, còn Codex chạy toàn bộ với policy cuối và kiểm tra hash, tệp frozen cùng p95 tính lại.

Các kiểm tra đo lường, hash và cấu trúc cuối đạt 11/11 tiêu chí. Bộ pytest gốc có ba test đạt và hai test thất bại vì còn giả định starter: outage phải trả 503, còn replay phải page blip và tạo nhiễu. Policy cuối trả thành công qua fallback và loại các cảnh báo đó, nên hai assertion không còn khớp hành vi mới. Bộ pytest gốc vẫn chưa đạt toàn bộ, còn tests và CI được giữ nguyên.

Bộ kiểm tra `python -m labkit` báo “Sẵn sàng nộp.” với kết quả khớp policy hiện tại. Cả tám tệp frozen còn nguyên và báo cáo không còn ô trống.
