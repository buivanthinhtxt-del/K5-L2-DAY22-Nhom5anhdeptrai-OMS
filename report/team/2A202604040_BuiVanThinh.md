# Báo cáo cá nhân Day 22 OMS

- **Họ tên**: Bùi Văn Thịnh
- **MSSV**: `2A202604040`
- **Vai trò**: Trưởng nhóm / Reviewer (Người E)

## Phần việc phụ trách

- Quản lý repo fork `K5-L2-DAY22-Nhom5anhdeptrai-OMS`, cài đặt môi trường & gói đề `class-b-student` (`d22_wb01`–`d22_wb20`).
- Thiết lập cấu trúc thư mục nộp (`exports/before`, `exports/after`, `qc/`), phân công 5 thành viên trong `TEAM.md`.
- Gộp file XML của Người A (`wb01–wb05`), Người B (`wb06–wb10`, Pose `wb08, 09, 13, 20`) và Người C (`wb11–wb20`) thành `exports/before/{oms,pose}.xml`.
- Đối chiếu với bản gán độc lập pass-2 của Người D (`2A202604062`), kiểm tra từng ảnh gốc và hoàn thiện `exports/after/{oms,pose}.xml`, `qc/qc_form.csv`, `qc/review_log.csv`, `report/team/group_report.md`.

## Đóng góp và kiểm chéo

- Phát hiện và xử lý **4 box `person` (`age=child`) bị sót** trên cụm prelabel của Người C (`d22_wb13.jpg` S3, `d22_wb15.jpg` S5, `d22_wb17.jpg` S3, `d22_wb20.jpg` S5).
- Phát hiện và sửa lỗi **thiếu hoàn toàn skeleton Pose trên `d22_wb13.jpg`** (`before/pose.xml` trống 0/1) và **lệch OMS–Pose trên `d22_wb20.jpg`** (Pose có `S5` nhưng OMS thiếu `person` `S5`).
- Bật đúng cờ `can_review=true` cho toàn bộ 7 ca `age=child` để xử lý dứt điểm `R_CHILD_REVIEW_FLAG`.

## Bằng chứng

- `exports/before/{oms,pose}.xml` (`20` ảnh, `35` boxes, `9` poses, `0 ERROR`, `3 REVIEW`).
- `exports/after/{oms,pose}.xml` (`20` ảnh, `39` boxes, `10` poses, `0 ERROR`, `7 REVIEW` chỉ còn `R_PENDING` hợp lệ trên `child`).
- `reports/compare/compare.json`, `qc/qc_form.csv`, `qc/review_log.csv`, và kết quả `python -m oms_lab verify-submission`.
