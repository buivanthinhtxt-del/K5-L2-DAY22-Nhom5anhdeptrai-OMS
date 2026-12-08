# Báo cáo cá nhân Day 22 OMS

- **Họ tên**: Phạm Phú Nguyên Hưng
- **MSSV**: `2A202604062`
- **Vai trò**: Annotator độc lập (Người D) & Phát triển công cụ Bonus (`src/oms_harness`)

## Phần việc phụ trách

1. **OMS (độc lập lần 2 — blind từ ảnh gốc, không mở XML lượt 1):** 5 ảnh `d22_wb08.jpg`, `d22_wb11.jpg`, `d22_wb13.jpg`, `d22_wb15.jpg`, `d22_wb17.jpg` → xuất tại `exports/independent_pass2/oms_pass2_2A202604062.xml`.
2. **Pose 17 keypoints (độc lập lần 2 — blind từ ảnh gốc):** 3 ảnh `d22_wb08.jpg`, `d22_wb13.jpg`, `d22_wb20.jpg` → xuất tại `exports/independent_pass2/pose_pass2_2A202604062.xml`.
3. **Công cụ Bonus — OMS Quality Harness (`src/oms_harness/`):** Xây dựng bộ công cụ kiểm tra chất lượng XML, hình học, seat map, thuộc tính, Pose 17, đối chiếu BEFORE/AFTER, vẽ overlay tăng sáng cabin tối (`--enhance-dark`), sinh dashboard HTML cục bộ và viết bộ unit/E2E tests (`tests/test_oms_harness.py`).

## Đóng góp và kiểm chéo

- **Bản gán độc lập lần 2 (bàn giao cho Reviewer Người E — Bùi Văn Thịnh đối chiếu):**
  - Tổng cộng **14 box OMS** (8 `person` gồm 4 `adult` + 4 `child`, 5 `child_seat`, 1 `item`) trên 5 ảnh và **4 skeleton Pose 17** (`IN_SCOPE` 4/4) trên 3 ảnh; tất cả qua `oms_lab check --fail-on-confirmed-errors` và `src.oms_harness audit` với **0 ERROR**.
  - **Các ca khó đã giải quyết & ghi chú cho Reviewer:**
    - `d22_wb13.jpg` (S3): Trẻ sơ sinh nằm ngược trong nôi (`child_seat` S3 + `person` `age=child`, `can_review=true`, `belt=unknown` vì không thấy dây chéo vai–hông của xe; Pose 17 giữ đúng quy ước ID chẵn = phải ảnh, ID lẻ = trái ảnh theo tư thế nằm ngược). S5 có vật thể hộp xám (`item`, `seat=S5`).
    - `d22_wb17.jpg`: Ghế trẻ em ở S5 **trống hoàn toàn** vẫn được gán `child_seat` (`seat=S5`) theo guideline; S3 có `child_seat` + `person` (`age=child`, `can_review=true`).
    - `d22_wb08.jpg` & `d22_wb20.jpg`: Xác minh toàn bộ dây an toàn màu đỏ đang treo dọc cột C là chưa thắt (`belt=not_fastened`), bật `can_review=true` cho mọi box trẻ em, đặt `outside=1` cho cổ chân bị cắt khung (ID 16–17 trên người lớn S5 ở `d22_wb08.jpg`).
- **Hỗ trợ kiểm chéo cho cả nhóm bằng OMS Quality Harness:**
  - Chạy kiểm tra baseline trên `data/prelabels/work_noisy.xml` (ca chiều `class-b`): ngoài 3 `ERROR` (`E_SEAT_LAYOUT` S1 ở `d22_wb11`, 2× `E_SCHEMA` thiếu `belt` ở `d22_wb12` và `d22_wb19`), công cụ phát hiện thêm `H_DUP_BOX_SAME_CLASS` (**IoU = 0.959** giữa 2 box `person` trên S3 ở `d22_wb14` — xác nhận box trùng lặp) và cảnh báo **8 `I_EMPTY_CHILD_SEAT`** (0 box `child` trong `work_noisy.xml`) giúp Người C và Reviewer tránh lỗi bỏ sót trẻ em.
- **Minh bạch sử dụng AI (theo `RULES.md`):** Sử dụng trợ lý AI để hỗ trợ lập trình công cụ bonus `src/oms_harness/`, viết test và tạo script vẽ overlay kiểm tra trực quan; toàn bộ nhãn bàn giao và overlay đều được kiểm tra đối chiếu trực tiếp trên ảnh gốc và gửi Reviewer Người E chốt trước khi đưa vào `exports/after/`.

## Bằng chứng

- **Bản gán độc lập lần 2 (CVAT 1.1, đã loại `<meta>`):**
  - `exports/independent_pass2/oms_pass2_2A202604062.xml` (5 ảnh: `d22_wb08`, `d22_wb11`, `d22_wb13`, `d22_wb15`, `d22_wb17`; 14 boxes; `ERROR=0`, `REVIEW=4` chỉ gồm 4 cờ `R_PENDING` của `can_review=true` trên trẻ em).
  - `exports/independent_pass2/pose_pass2_2A202604062.xml` (3 ảnh: `d22_wb08`, `d22_wb13`, `d22_wb20`; 4 skeletons; 4/4 `IN_SCOPE`; `ERROR=0`).
- **Công cụ Bonus & Kiểm thử:**
  - `src/oms_harness/` (`audit`, `visualize --enhance-dark`, `compare`, `dashboard`), `src/README.md`, `tests/test_oms_harness.py`.
  - Lệnh kiểm tra đã chạy pass:
    - `python -m pytest -q` → **40 passed** (33 test gốc + 7 test harness).
    - `python -m oms_lab normalize --input exports/independent_pass2 --manifest work/images.jsonl --out work/pass2`
    - `python -m oms_lab check --input work/pass2 --out reports/pass2_official --config config/lab.yaml --fail-on-confirmed-errors` → `n_images=6, n_boxes=14, n_poses=4, n_error=0, n_review=4`.
    - `python -m src.oms_harness audit --input exports/independent_pass2 --manifest work/images.jsonl --config config/lab.yaml --out reports/pass2_harness/audit` → `ERROR=0, REVIEW=4, INFO=5`.
