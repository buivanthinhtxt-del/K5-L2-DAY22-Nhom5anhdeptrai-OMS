# Báo cáo cá nhân Day 22 OMS

- **Họ tên**: Trần Thành Hùng
- **MSSV**: `2A202603247`
- **Vai trò**: Annotator (Người C)

## Phần việc phụ trách

- **OMS**: Rà soát prelabel trên 10 ảnh `d22_wb11`–`d22_wb20`; xử lý các nhãn `person`, `child_seat`, `item` và thuộc tính tương ứng theo seat map `zoe_rear_v1`.

## Đóng góp và kiểm chéo

- Bản annotation gồm 19 box: 6 `person`, 9 `child_seat` và 4 `item`.
- Các ca tiêu biểu: `d22_wb11` có người ở ghế S3 và S5; `d22_wb13` có `item` ở S5 và `child_seat` ở S3; `d22_wb19` có người ở S5 với thuộc tính dây an toàn `unknown`.
- Hai tệp ZIP không có review log hoặc bằng chứng về lượt kiểm chéo của thành viên khác, nên chưa thể xác nhận phần kiểm chéo.

## Bằng chứng

- Gói ảnh/prelabel: `3_Hun_OMS_wb11-20_Prelabel.zip`.
- Bản annotation: `hung_oms.zip` → `PersonC_2A202603247_oms.xml`, job 60, gồm `d22_wb11.jpg`–`d22_wb20.jpg`.
- Trong XML, các box có `source="file"` xuất hiện ở `d22_wb13.jpg`, `d22_wb16.jpg` và `d22_wb20.jpg`.