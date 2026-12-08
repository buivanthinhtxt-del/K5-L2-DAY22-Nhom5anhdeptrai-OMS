# Báo cáo cá nhân Day 22 OMS

- **Họ tên**: Nguyễn Xuân Việt
- **MSSV**: `2A202604045`
- **Vai trò**: Annotator (Người B)

## Phần việc phụ trách

- **OMS**: Gán box và thuộc tính ghế trên ảnh trống `d22_wb06`–`d22_wb10`.
- **Pose**: Gán skeleton 17 điểm trên `d22_wb08`, `d22_wb09`, `d22_wb13`, `d22_wb20`.

## Đóng góp và kiểm chéo

### Gán lần đầu (CP2)

Gán trong hai task CVAT riêng: OMS `wb06`–`wb10` (5 ảnh) và Pose `wb08`, `wb09`, `wb13`, `wb20` (4 ảnh). Áp dụng seat map `zoe_rear_v1`: trái ảnh S3, giữa S4, phải ảnh S5; seat xác định theo chỗ hông/đế ghế.

| Ảnh | OMS | Pose | Ghi chú quyết định |
|---|---|---|---|
| `d22_wb06` | `child_seat` S3 | — | Ghế nâng có lưng, trống; vẫn gán theo guideline. |
| `d22_wb07` | `child_seat` S3 | — | Nôi sơ sinh quay ngược, không thấy em bé → không gán `person`. |
| `d22_wb08` | `child_seat` S3, `person` S3 (trẻ), `person` S5 | 2 skeleton (S3, S5) | Trẻ trên ghế trẻ → `age=child`, bật `can_review`. Không thấy dây chéo vai–hông trên cả hai người → `belt=not_fastened`. |
| `d22_wb09` | `child_seat` S3, `person` S5 | 1 skeleton (S5) | Người lớn cúi sang phải, bị cắt mép → `occluded=1`. Hông thuộc S5 dù vai lấn sang S4. |
| `d22_wb10` | `item` S3 | — | Ảnh rất tối, tăng sáng để xem. Túi xách trên S3. Vật tròn mờ ở S5 không đủ căn cứ là item → bỏ. |
| `d22_wb13` | (Người C sửa) | không vẽ | Trẻ sơ sinh chỉ thấy chân, không có mốc đầu ID 1–5 → ngoài scope pose. Giữ box OMS. |
| `d22_wb20` | (Người C sửa) | 1 skeleton (S5) | Trẻ trên ghế trẻ S5, đủ scope. |

Pose: ID theo phía ảnh (chẵn = phải ảnh, lẻ = trái ảnh, 1 = mũi). Điểm khuất có căn cứ đặt `occluded`; cổ chân/gối ra ngoài khung đặt `outside`, không để tọa độ giả visible.

### Kiểm chéo

- Báo Người C (Trần Thành Hùn): prelabel `wb13` thiếu `person` trẻ sơ sinh ở S3, `wb20` thiếu `person` trẻ ở S5. Skeleton `wb20` dùng `seat=S5`, cần khớp box person sau khi sửa.
- `wb08`, `wb13`, `wb20` có Người D (Phạm Phú Nguyên Hưng) gán pose độc lập; hai bản giữ riêng cho đến khi cả hai export, reviewer (Bùi Văn Thịnh) đối chiếu.
- Có dùng AI (Claude) để gợi ý box/keypoint nháp và chạy lệnh; toàn bộ nhãn đã được tôi mở trong CVAT, chỉnh và kiểm lại trên ảnh trước khi export.

## Bằng chứng

- Export CVAT for images 1.1 (đã bỏ `<meta>`): [`exports/personB/oms.xml`](../../exports/personB/oms.xml) (5 ảnh, 8 box) và [`exports\personB\pose.xml`](../../exports\personB\pose.xml) (4 ảnh, 4 skeleton), để trưởng nhóm gộp vào `exports/before/`.
- Checker trên phần của tôi:

  ```text
  python -m oms_lab normalize --input work/b_oms --manifest work/images.jsonl --out work/b_norm
  python -m oms_lab check --input work/b_norm --out reports/NguoiB --config config/lab.yaml
  ```

  Lượt đầu: 7 ảnh, 8 box, 4 pose, `n_error=0`, `n_review=2`:
  - `R_PENDING` — `d22_wb08.jpg`, `845c2db7baf30990-b1` (trẻ S3, `can_review` bật đúng chủ đích).
  - `R_CHILD_REVIEW_FLAG` — `d22_wb08.jpg`, `845c2db7baf30990-b2` (person S5): mở ảnh xác nhận là người lớn, nhãn `age=child` bị chọn nhầm → **fixed**, sửa thành `age=adult` trong CVAT và export lại.

  Sau khi sửa: `n_error=0`, `n_review=1` (chỉ còn `R_PENDING` của trẻ S3, đúng chủ đích).

