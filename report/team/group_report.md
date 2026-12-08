# Báo cáo nhóm Day 22 OMS — Nhom5anhdeptrai

## Seat map và bộ dữ liệu
- **Ca & gói đề:** L2 — Ca chiều (`class-b`), mã gói `class-b-student` (`d22_wb01.jpg`–`d22_wb20.jpg`, `960×640`).
- **Seat map áp dụng:** `zoe_rear_v1` (hàng ghế sau `S3` bên trái, `S5` bên phải).
- **Nguồn & giấy phép:** SVIRO (`zoe_RGB_wholeImage`), giấy phép `CC-BY-NC-SA-4.0`.

## Before/after và ca khó
- **Tổng hợp `before → after` (`reports/compare/compare.json`):**
  - `before`: `20` ảnh, `35` boxes, `9` poses, `0 ERROR`, `3 REVIEW` (`R_PENDING` ở `wb04`, `wb05`, `wb08`).
  - `after`: `20` ảnh, **`39` boxes** (`+4`), **`10` poses** (`+1`), **`0 ERROR`**, **`7 REVIEW`** (đều là cờ `R_PENDING` `can_review=true` hợp lệ cho 7 ca `age=child`).
- **Các bất đồng & ca khó đã xử lý từ đối chiếu pass-2 (`2A202604062`) và kiểm tra ảnh gốc:**
  1. `d22_wb13.jpg`: `before` bỏ sót box `person` (`age=child`, `seat=S3`, `belt=unknown`) và thiếu hoàn toàn skeleton Pose (`pose_required=true`, chỉ có `0` skeleton) → đã bổ sung đủ box + skeleton S3 (`vis=12, occ=5, out=0`) vào `exports/after/`.
  2. `d22_wb15.jpg` (S5), `d22_wb17.jpg` (S3): `before` thiếu box `person` (`age=child`) ngồi trong `child_seat` → đã bổ sung đầy đủ vào `exports/after/oms.xml`.
  3. `d22_wb20.jpg`: `before/oms.xml` thiếu box `person` (`age=child`, `seat=S5`) dù `before/pose.xml` đã có skeleton S5 → đã bổ sung box `person` S5 và cập nhật pose từ pass-2.
  4. `d22_wb08.jpg`: cập nhật pose từ pass-2 giúp giảm điểm `outside` và giữ đủ `vis+occ`.
- **Trường hợp Pose chưa đủ mốc visible:** `d22_wb09.jpg` (`S5`, `vis=6, occ=6, out=5`) vẫn đạt ngưỡng tối thiểu `≥ 6` điểm `visible` và có mốc đầu (`ID 1–5`).

## QC và quyết định bàn giao
- **Phiếu QC 4:** [qc/qc_form.csv](../../qc/qc_form.csv) (8/8 mục `yes`).
- **Nhật ký review:** [qc/review_log.csv](../../qc/review_log.csv) (ghi nhận đầy đủ 7 ca `confirmed`/`fixed`).
- **Quyết định bàn giao:** **Release** — `0 ERROR`, đủ `20/20` ảnh OMS và `8/8` ảnh Pose (`10` skeletons), khớp 100% `person`–`skeleton` theo ảnh và ghế, đã `strip-metadata` và pass `verify-submission`.

## Phân công và lệnh chạy lại
- **Phân công chi tiết:** xem [TEAM.md](../../TEAM.md).
- **Lệnh kiểm tra tái lập:**
```powershell
python -m oms_lab strip-metadata
python -m oms_lab normalize --input exports/before --out reports/before/normalized.json --manifest qc/pack_manifest.jsonl
python -m oms_lab check --input reports/before/normalized.json --out reports/before --config config/lab.yaml
python -m oms_lab normalize --input exports/after --out reports/after/normalized.json --manifest qc/pack_manifest.jsonl
python -m oms_lab check --input reports/after/normalized.json --out reports/after --config config/lab.yaml
python -m oms_lab compare --before reports/before --after reports/after --out reports/compare
python -m oms_lab verify-submission
```
