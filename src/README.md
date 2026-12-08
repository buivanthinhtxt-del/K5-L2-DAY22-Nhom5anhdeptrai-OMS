---
status: ACTIVE_SSOT
ttl: permanent
owner: orchestrator
created: 2026-12-08
expires: never
---
# OMS Quality Harness (`src/oms_harness`)

Công cụ bonus hỗ trợ kiểm tra chất lượng (QC), trực quan hóa bằng chứng hình ảnh, đối chiếu hai lượt gán độc lập (`BEFORE` / `AFTER`) và tổng hợp bảng điều khiển cục bộ cho bài lab **Day 22 OMS**.

> **Nguyên tắc liêm chính:** Công cụ tách biệt hoàn toàn với checker chính thức (`oms_lab/`), **không** sửa nhãn tự động, **không** thay thế bước đối chiếu ảnh thật và xác nhận của thành viên/reviewer, và **không** gửi ảnh lớp ra dịch vụ bên ngoài.

---

## 1. Kiến trúc Pipeline

```text
CVAT 1.1 XML (file / thư mục)
  └─▶ parser.py          (defusedxml, chặn DTD/ENTITY, SHA-256 provenance)
        ├─▶ attributes.py    (schema, age/can_review, belt+occluded)
        ├─▶ geometry.py      (bbox bounds, duplicate IoU, oversized, tiny, edge truncation)
        ├─▶ seat_rules.py    (zoe_rear_v1 layout, dup seat + adult_holding_child, x-band advisory)
        ├─▶ pose_inspector.py(17 keypoints 1..17 image-side, scope, fake origin, side-swap, person box)
        └─▶ compare.py       (greedy IoU diff, class/attr/bbox/pose disagreements, review queue CSV)
              ├─▶ visualizer.py  (overlay OMS/Pose, gamma boost ảnh tối, crops, BEFORE/AFTER contact sheets)
              └─▶ dashboard.py   (Light-Mode Fluid HTML local dashboard)
```

Mọi phát hiện được phân loại chặt chẽ thành 3 mức:
- **`ERROR` (Priority 1):** Lỗi cứng vi phạm schema, tọa độ hoặc seat map (`not_present`).
- **`REVIEW` (Priority 2–3):** Nghi vấn cần reviewer mở ảnh xác minh (ví dụ: `R_CHILD_REVIEW_FLAG`, `R_DUP_SEAT`, `H_SEAT_BAND_MISMATCH`, `H_POSE_SIDE_SWAP`, `H_EDGE_TRUNC_UNFLAGGED`).
- **`INFO` (Priority 4):** Thống kê theo dõi (`I_EMPTY_CHILD_SEAT`, `I_PERSON_IN_CHILD_SEAT`).

---

## 2. Lệnh chạy lại (CLI)

Kích hoạt `.venv` từ gốc repo rồi chạy:

```powershell
# 1. Audit CVAT XML (1 file hoặc thư mục chứa oms.xml + pose.xml)
python -m src.oms_harness audit --input exports/after --manifest work/images.jsonl --config config/lab.yaml --out reports/harness/audit

# 2. Tạo ảnh overlay OMS/Pose + crop phóng to kiểm dây an toàn/vật nhỏ (--enhance-dark cho cabin SVIRO tối)
python -m src.oms_harness visualize --input exports/after --images-dir data/images --manifest work/images.jsonl --config config/lab.yaml --out reports/harness/visuals --enhance-dark

# 3. Đối chiếu BEFORE vs AFTER (hoặc 2 lượt gán độc lập) + tạo contact sheet song song
python -m src.oms_harness compare --before exports/before --after exports/after --images-dir data/images --manifest work/images.jsonl --config config/lab.yaml --out reports/harness/compare

# 4. Tạo HTML Dashboard cục bộ (Light Mode, Fluid Layout, không public ảnh lớp)
python -m src.oms_harness dashboard --audit-dir reports/harness/audit --compare-dir reports/harness/compare --visuals-dir reports/harness/visuals --out reports/harness/dashboard.html
```

### Chạy thử ngay trên dữ liệu demo được phép (`demo/checkpoints/`)

```powershell
python -m src.oms_harness audit --input demo/checkpoints/D2_with_errors.xml --manifest data/manifests/images.jsonl --config config/lab.yaml --out reports/demo_harness/d2_audit
python -m src.oms_harness audit --input demo/checkpoints/D3_corrected.xml --manifest data/manifests/images.jsonl --config config/lab.yaml --out reports/demo_harness/d3_audit
python -m src.oms_harness visualize --input demo/checkpoints/D2_with_errors.xml --images-dir data/images --manifest data/manifests/images.jsonl --config config/lab.yaml --out reports/demo_harness/d2_visuals --enhance-dark
python -m src.oms_harness compare --before demo/checkpoints/D2_with_errors.xml --after demo/checkpoints/D3_corrected.xml --images-dir data/images --manifest data/manifests/images.jsonl --config config/lab.yaml --out reports/demo_harness/compare
python -m src.oms_harness dashboard --audit-dir reports/demo_harness/d3_audit --compare-dir reports/demo_harness/compare --visuals-dir reports/demo_harness/d2_visuals --out reports/demo_harness/dashboard.html
```

---

## 3. Kiểm thử tự động (Unit & Integration Tests)

```powershell
python -m pytest -q
```

Bao gồm `tests/test_oms_harness.py` kiểm tra toàn bộ các nhóm rule (`geometry`, `seat_rules`, `attributes`, `pose_inspector`, `compare`, `parser` bảo mật chống XXE/DTD) và luồng CLI end-to-end, cùng các ngoại lệ hợp lệ (`person` + `child_seat` chồng lấp không báo duplicate; `adult_holding_child` giữ cả 2 box; `H_SEAT_BAND_MISMATCH` và `H_POSE_SIDE_SWAP` chỉ là `REVIEW`).

---

## 4. Benchmark trên dữ liệu Demo (`D2_with_errors.xml` → `D3_corrected.xml`)

| Chỉ số | `D2_with_errors.xml` | `D3_corrected.xml` | Thay đổi |
|---|---:|---:|---:|
| Số ảnh | 6 | 6 | 0 |
| Tổng số box | 8 | 10 | +2 (bổ sung person S5 trên `d22_d01` & child S3 trên `d22_d05`) |
| `ERROR` (cứng) | 1 (`E_SEAT_LAYOUT` S1 trên `d22_d01`) | 0 | -1 |
| `REVIEW` (cần soát ảnh) | 2 | 2 | 0 (`R_PENDING` trên box `child` có `can_review=true`) |
| `INFO` | 4 | 4 | 0 |
| Bất đồng phát hiện bởi `compare` | — | — | **3** (`+2` added boxes, `1` attr change `seat: S1→S3, belt: fastened→unknown`) |

---

## 5. Giới hạn & False Positive có thể gặp

1. **Không phát hiện được đối tượng bị bỏ sót hoàn toàn (False Negative):** Giống checker chính thức, harness chỉ kiểm tra các box/skeleton có mặt trong XML; việc phát hiện thiếu `person` hoặc `child_seat` bắt buộc phải do reviewer đối chiếu trực tiếp trên ảnh/overlay (đặc biệt bật `--enhance-dark` trên các ảnh cabin tối).
2. **False Positive ở mức `REVIEW`:**
   - `H_EDGE_TRUNC_UNFLAGGED`: Một box nằm sát mép ảnh (`<= 2px`) nhưng vật thể thực tế vẫn trọn vẹn trong khung sẽ phát cảnh báo `REVIEW` — reviewer xác nhận và giữ nguyên nếu đúng.
   - `H_SEAT_BAND_MISMATCH`: Người ngồi nghiêng thân sang ghế bên cạnh (hông vẫn ở ghế gốc) có thể kích hoạt cảnh báo tâm box — quy tắc gốc ưu tiên vị trí tiếp xúc hông.
   - `H_POSE_SIDE_SWAP`: Người khoanh tay hoặc bắt chéo chân có thể làm cổ tay/cổ chân phải nằm bên trái điểm trái — chỉ là `REVIEW`, không phải lỗi cứng.
3. **Không chấm điểm C2 thay Coach:** Không có gold riêng của ca (`private/<class>/gold`), nên quyết định `Release / Hold / Rework` hiển thị trên dashboard chỉ mang tính sơ bộ cục bộ.
