# Báo cáo cá nhân Day 22 OMS

- **Họ tên**: Trần Nguyễn Phi Long
- **MSSV**: `2A202604058`
- **Vai trò**: Annotator (Người A)

## Phần việc phụ trách

- **OMS (5 ảnh trống, `prelabel=none`)**: Gán bounding box và đầy đủ thuộc tính (`seat`, `age`, `belt`, `can_review`, cờ `occluded`) trên 5 ảnh `d22_wb01.jpg`–`d22_wb05.jpg` (tổng cộng **8 box**: 6 `person` gồm 4 `adult` + 2 `child`, 2 `child_seat`, 0 `item`) → xuất tại `exports/personA/oms_personA_2A202604058.xml`.
- **Pose 17 keypoints (4 ảnh `pose_required=true`)**: Gán skeleton 17 điểm theo hệ tọa độ phía ảnh (ID 1 = mũi, chẵn 2–16 = phải ảnh, lẻ 3–17 = trái ảnh) gắn khóa `seat` tương ứng trên `d22_wb01.jpg`, `d22_wb03.jpg`, `d22_wb04.jpg`, `d22_wb05.jpg` (tổng cộng **5 skeleton**, 5/5 đạt `IN_SCOPE`) → xuất tại `exports/personA/pose_personA_2A202604058.xml`.

## Đóng góp và kiểm chéo

- **Xử lý điều kiện ánh sáng tối (`d22_wb01.jpg`, `d22_wb02.jpg`, `d22_wb03.jpg`)**: Ảnh render tối sâu ở vùng băng ghế và chân; đã soi ảnh tăng gamma kèm lưới tọa độ pixel để không bỏ sót chi tiết khuất bóng (bàn tay phải chìa ra ở `d22_wb01.jpg`, cánh tay vươn chéo phía sau tay người S5 ở `d22_wb03.jpg`) và xác nhận vệt sáng góc dưới trái `d22_wb02.jpg` là ánh nắng chiếu lên nệm ghế trống (không phải `item`).
- **Các ca khó đã giải quyết (bàn giao Reviewer Người E — Bùi Văn Thịnh kiểm duyệt và gộp vào `exports/before/`)**:
  1. **`d22_wb01.jpg` (`e8e680bd647e83b3-b1`)**: Người lớn tại `S3` trong vùng tối sâu không thấy dây an toàn vai trái lẫn điểm chốt trụ C bên trái → gán `belt=unknown` thay vì suy đoán `not_fastened`; cổ chân ngoài khung ảnh → đặt điểm `16`, `17` ở trạng thái `outside=1`.
  2. **`d22_wb03.jpg` (`736df97a23bc2eb4-b1`, `736df97a23bc2eb4-b2`)**: Hai người lớn tại `S3` và `S5`; tay phải-ảnh của `S3` vươn sang phải tới `x=502` và bị che phần cổ tay (`ID 10 = occluded`) sau cánh tay vươn ra trước camera của `S5` (bàn tay `S5` mở rộng sang trái tới `x=439`). Xác nhận người đội mũ mặc yếm ở `S3` là `adult` đồng bộ với mẫu demo `d22_d02.jpg`.
  3. **`d22_wb04.jpg` (`92258c17549c4aac-b1`, `92258c17549c4aac-b2`)**: Tách rạch ròi đỉnh ghế trẻ `child_seat` (`ytl=175`) khỏi tựa đầu cố định của xe Renault Zoe phía sau; gán `person` (`age=child`, `can_review=true`, `occluded=0`, `belt=not_fastened` vì dây đỏ trụ C treo thẳng chưa thắt và không có dây đai ngực).
  4. **`d22_wb05.jpg` (`34a27eb5dca8b327-b1`, `34a27eb5dca8b327-b2`)**: Trẻ sơ sinh nằm trong nôi (`child_seat` `S3`, `age=child`, `can_review=true`, `occluded=1` do tay cầm nôi chắn ngang vùng mắt–mũi và bàn chân chạm đáy khung `y=639`). Khi gán Pose (`34a27eb5dca8b327-p1`), đánh dấu 5 mốc đầu `ID 1–5` là `occluded` sau tay cầm (vẫn có căn cứ từ trán và cằm) kết hợp 12 mốc thân/tay/chân `visible` (`ID 6–17`) → đạt `IN_SCOPE`.
- **Kiểm định 2 lớp trước bàn giao**: Chạy cả checker chính thức `oms_lab` và công cụ `src/oms_harness` của nhóm đều đạt **`0 ERROR`** (`2 REVIEW` duy nhất là `R_PENDING` từ cờ bắt buộc `can_review=true` của hai box trẻ ở `d22_wb04.jpg` và `d22_wb05.jpg`).
- **Minh bạch sử dụng AI (theo `RULES.md`)**: Sử dụng trợ lý AI để hỗ trợ tăng sáng vùng tối, vẽ lưới tọa độ/overlay kiểm chứng và chạy tự kiểm schema; toàn bộ box, thuộc tính và skeleton bàn giao đều đã được kiểm mắt trực tiếp trên ảnh overlay và bàn giao Reviewer Người E đối chiếu trước khi đưa vào `exports/after/`.

## Bằng chứng

- **Bản xuất CVAT 1.1 (đã loại `<meta>`, sẵn sàng import CVAT hoặc ghép vào `exports/before/`)**:
  - `exports/personA/oms_personA_2A202604058.xml` (`5` ảnh: `d22_wb01`–`d22_wb05`, `8` box)
  - `exports/personA/pose_personA_2A202604058.xml` (`4` ảnh: `d22_wb01`, `d22_wb03`, `d22_wb04`, `d22_wb05`, `5` skeleton)
- **Danh sách mã annotation đã chuẩn hóa (`work/personA_norm/`)**:
  - `d22_wb01.jpg`: `e8e680bd647e83b3-b1` (`person`, `S3`, `adult`, `belt=unknown`), `e8e680bd647e83b3-p1` (`10 visible`, `5 occluded`, `2 outside`)
  - `d22_wb02.jpg`: `ec4606aa0b22007a-b1` (`person`, `S5`, `adult`, `belt=not_fastened`)
  - `d22_wb03.jpg`: `736df97a23bc2eb4-b1` (`person`, `S3`, `adult`), `736df97a23bc2eb4-b2` (`person`, `S5`, `adult`), `736df97a23bc2eb4-p1` (`12 visible`, `3 occluded`, `2 outside`), `736df97a23bc2eb4-p2` (`13 visible`, `2 occluded`, `2 outside`)
  - `d22_wb04.jpg`: `92258c17549c4aac-b1` (`child_seat`, `S3`), `92258c17549c4aac-b2` (`person`, `S3`, `child`, `can_review=true`), `92258c17549c4aac-p1` (`15 visible`, `2 occluded`)
  - `d22_wb05.jpg`: `34a27eb5dca8b327-b1` (`child_seat`, `S3`), `34a27eb5dca8b327-b2` (`person`, `S3`, `child`, `can_review=true`), `34a27eb5dca8b327-p1` (`12 visible`, `5 occluded`)
- **Lệnh kiểm định đã chạy pass**:
  - `python -m pytest -q` → **40 passed** (33 test gốc + 7 test harness).
  - `python -m oms_lab normalize --input exports/personA --manifest work/images.jsonl --out work/personA_norm`
  - `python -m oms_lab check --input work/personA_norm --out reports/personA --config config/lab.yaml --fail-on-confirmed-errors` → `{"n_images": 5, "n_boxes": 8, "n_poses": 5, "n_error": 0, "n_review": 2}` (`R_PENDING` tại `92258c17549c4aac-b2` và `34a27eb5dca8b327-b2`).
  - `python -m src.oms_harness audit --input exports/personA --manifest work/images.jsonl --config config/lab.yaml --out reports/personA_harness/audit` → `ERROR=0, REVIEW=2, INFO=2` (`I_PERSON_IN_CHILD_SEAT` hợp lệ trên `wb04`, `wb05`).
