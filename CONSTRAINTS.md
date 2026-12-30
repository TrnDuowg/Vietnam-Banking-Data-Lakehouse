# BẢN KHẾ ƯỚC RÀNG BUỘC KỸ THUẬT & CHẤT LƯỢNG (CONSTRAINTS.md)
## ĐỒ ÁN 2: HỆ THỐNG DATA LAKEHOUSE DỮ LIỆU CHỨNG KHOÁN NGÀNH NGÂN HÀNG VIỆT NAM

> **Mục đích:** Tài liệu này xác lập các **nguyên tắc bất biến (invariants)**, **ngưỡng chất lượng tối thiểu (quality thresholds)**, và **lệnh cấm kỵ (hard bans)** của dự án. Mọi thay đổi mã nguồn, pull request hoặc pipeline đều bắt buộc phải vượt qua các ràng buộc này trước khi được xem là hợp lệ. Thuật ngữ và định nghĩa chuẩn mực được quy chiếu trực tiếp từ [`GLOSSARY.md`](./GLOSSARY.md).

---

## 1. RÀNG BUỘC TOÁN HỌC & ĐỊNH LƯỢNG TÀI CHÍNH (FINANCIAL & QUANT CONSTRAINTS)

### 🔴 C1.1: Bất biến Đúng thời điểm (Point-in-Time Invariant - Zero Look-Ahead Bias)
* **Quy tắc:** Trong thuật toán As-Of Join giữa bảng nến thị trường và bảng tin tức / BCTC:
  $$\forall \text{ record } r \in \text{Gold Feature Store}: \quad t_{\text{disclosure}}(r) \le t_{\text{bar\_close}}(r)$$
* **Hành vi cấm:** Tuyệt đối không cho phép bất kỳ bản tin hoặc BCTC nào có thời gian công bố thực tế sau thời điểm đóng nến ($t_{\text{disclosure}} > t_{\text{bar\_close}}$) được ghép vào nến đó.
* **Cơ chế cưỡng chế (Enforcement):** Bắt buộc chạy bộ test tích hợp `tests/integration/test_asof_join_leakage.py` (tự động inject bản tin vi phạm để kiểm tra xem hệ thống có phát hiện và ném lỗi rò rỉ hay không).

### 🔴 C1.2: Tính Đúng đắn của Chỉ số Định lượng & Khung CAMELS (CAMELS & Features Integrity)
* **Quy tắc Hình học Nến Giá (Market Bar Geometry):**
  $$\forall \text{ bar } b: \quad \text{Low} \le \min(\text{Open}, \text{Close}) \le \max(\text{Open}, \text{Close}) \le \text{High} \quad \land \quad \text{Volume} \ge 0$$
* **Chỉ báo Kỹ thuật Cơ bản:**
  * **Log Return:** $r_t = \ln(P_t / P_{t-1})$ với điều kiện tiên quyết $P_t > 0, P_{t-1} > 0$.
  * **Rolling Volatility:** Độ lệch chuẩn cuốn chiếu 20 kỳ $\sigma_{20} \ge 0$.
  * **VWAP:** $\text{VWAP} = \frac{\sum P_i V_i}{\sum V_i}$, giá trị VWAP bắt buộc nằm trong khoảng $[\text{Low}, \text{High}]$ của phiên.
  * **Bollinger Bands:** Bất biến: $\text{Lower} \le \text{Middle} \le \text{Upper}$.
* **Khung Chỉ số CAMELS (Chuẩn CFA & SBV):**
  * **Năm hóa TTM:** Toàn bộ chỉ số hiệu quả P&L ($\text{ROE}, \text{ROA}, \text{NIM}$) bắt buộc dùng Lợi nhuận sau thuế dồn tích 4 quý gần nhất ($\text{TTM} = \sum_{i=0}^3 Q_{t-i}$).
  * **Mẫu số Bình quân:** Mẫu số Vốn chủ sở hữu và Tổng tài sản bắt buộc tính bằng trung bình cộng giữa đầu kỳ và cuối kỳ: $\frac{\text{Balance}_t + \text{Balance}_{t-1}}{2}$.
  * **Mẫu số Vốn Chủ Sở Hữu:** Bắt buộc $\text{Total Equity} = \text{BVPS} \times \text{Số CP lưu hành}$. Nghiêm cấm dùng Vốn điều lệ (Chartered Capital) làm mẫu số tính ROE.
  * **Tài sản sinh lời trong NIM:** Mẫu số NIM bắt buộc chỉ bao gồm tài sản sinh lãi (cho vay, tiền gửi TCTD, chứng khoán đầu tư); loại trừ tài sản cố định và chi phí dở dang.

---

## 2. RÀNG BUỘC HIỆU NĂNG & ĐỘ TRỄ HỆ THỐNG (SYSTEM PERFORMANCE CONSTRAINTS)

### 🟡 C2.1: Ngưỡng trần Thời gian Phản hồi Phục vụ (Serving Latency Ceiling)
* **Quy tắc Kiến trúc Phân tách (Decoupled Serving Architecture):**
  * **FastAPI Serving Layer:** Truy vấn OLAP qua DuckDB Vectorized Client trên các bảng Parquet nén ZSTD với thời gian phản hồi API $< \mathbf{150ms}$ đối với các endpoint tổng hợp ngành (`/api/market/sector-pulse`, `/api/market/leaderboard`, `/api/macro/kpis`).
  * **Web Terminal SPA (React + Vite + TradingView Lightweight Charts + TanStack Virtual):** Render biểu đồ nến và tương tác dữ liệu duy trì mượt mà ở mức **60 FPS**, độ trễ tương tác UI $< \mathbf{300ms}$, và đạt chỉ số **Zero Cumulative Layout Shift (CLS = 0)**.
  * **Lệnh cấm kỵ:** Nghiêm cấm Frontend gọi trực tiếp I/O đĩa cứng hoặc thực thi các truy vấn nặng trực tiếp trên database mà không thông qua REST API đã được cache và rate-limit.

### 🟡 C2.2: Tối ưu hóa Bộ nhớ Phần cứng & Kiểm soát Khóa (Resource Envelope & Concurrency)
* **Quy tắc Tài nguyên Máy trạm Cục bộ:**
  * Cụm Docker Compose giới hạn trần tài nguyên: PySpark Local Mode $\le \mathbf{2GB}$ RAM driver; DuckDB in-memory limit $\le \mathbf{512MB}$; toàn bộ cụm Lakehouse duy trì $\approx \mathbf{3.5GB}$ RAM.
  * **Quản trị Khóa DuckDB (Zero Silent Fallback):** DuckDB hoạt động ở chế độ Zero-Copy Views trỏ Parquet. Đối với các tác vụ ghi/đồng bộ, áp dụng cơ chế Retry 5 lần với exponential backoff. Nghiêm cấm fallback âm thầm sang in-memory database làm mất dữ liệu.

---

## 3. RÀNG BUỘC QUẢN TRỊ DỮ LIỆU & LƯU TRỮ LAKEHOUSE (DATA GOVERNANCE CONSTRAINTS)

### 🔵 C3.1: Ngăn chặn Tuyệt đối Phình to Git & Lệnh Cấm Dữ Liệu Ảo (Zero Git Bloat & Zero-Synthetic Policy)
* **Quy tắc Vàng (Supreme Invariant):**
  * **0% Synthetic Data:** Nghiêm cấm tuyệt đối sử dụng các hàm toán học giả lập (`math.sin`, `math.cos`, `random`, `Faker`) để tự sinh dữ liệu nến giá, tin tức, chỉ số vĩ mô hay số liệu BCTC trong `src/` và `apps/`. Toàn bộ dữ liệu của 27 ngân hàng phải là dữ liệu thật 100% thu thập từ HOSE/HNX/UPCOM, SBV, WorldBank và BCTC gốc.
  * **Kiểm toán Pháp y 12 Tiêu chí:** Bắt buộc duy trì kết quả **0 vi phạm** khi chạy kiểm toán toàn diện `apps/data_pipelines/cli_13_forensic_lakehouse_audit.py`.
  * **Zero Git Bloat:** Toàn bộ dữ liệu vật lý được lưu tách biệt tại `storage/` (5 vùng Medallion Parquet nén ZSTD). Nghiêm cấm commit file Parquet, file PDF BCTC gốc, hoặc log checkpoint vào Git repository.
  * **Zero Plaintext Secrets:** Cấm commit file `.env` chứa mật khẩu thật lên Git. Sử dụng dynamic cryptographic token fallback cho API auth.

### 🔵 C3.2: Quản trị Bảng Đa phương thức & Đồng bộ Kép (Dual-Store Parity & Lineage)
* **Quy tắc:**
  * **Two-Tier Metadata Envelope:** 100% dữ liệu tầng Bronze Ingestion phải được đóng dấu UUID v5, SHA-256 Checksum, Ingest Timestamp, và Business metadata.
  * **Quarantine Isolation:** Dữ liệu lỗi (nến vi phạm hình học, tin tức rác, tài liệu sai định dạng) bắt buộc phải chuyển vào schema `quarantine`, không được xóa và không được để rò rỉ lên tầng Silver/Gold.
  * **Dual-Store Parity:** Đảm bảo tính nhất quán 100% số lượng bản ghi giữa SQLite Operational DB và DuckDB Analytical Views.

---

## 4. RÀNG BUỘC KIỂM THỬ, AN TOÀN & CHẤT LƯỢNG MÃ NGUỒN (CODE QUALITY CONSTRAINTS)

* **Anti-Gaming TDD Suite:** 100% các bài test trong `tests/` (**469 tests collected**) bắt buộc phải PASS (`pytest -v tests/`).
* **Lệnh Cấm Lách Luật Kiểm Thử (No Test / Linter Suppression):**
  * Nghiêm cấm xóa, skip (`@pytest.mark.skip`, `it.skip`), hoặc comment bỏ assertion để gượng ép qua pipeline.
  * Nghiêm cấm sử dụng `# type: ignore`, `@ts-ignore`, `@ts-nocheck`, hoặc `eslint-disable`.
* **Chính Sách Không Tự Ý Xóa Dữ Liệu (Zero-Unapproved-Deletion):** Nghiêm cấm tự ý chạy các lệnh xóa file, xóa thư mục hoặc drop database khi chưa xuất trình bản Kế hoạch xóa (Deletion Plan) và được người dùng xác nhận bằng tin nhắn.
* **Chuẩn Phản Hồi Lỗi API (RFC 7807 Problem Details):** 100% các mã lỗi HTTP ($4\text{xx}, 5\text{xx}$) trả về từ FastAPI Serving Engine bắt buộc phải tuân thủ chuẩn RFC 7807 với các trường: `type`, `title`, `status`, `detail`, `instance`, `timestamp`.
* **Code Formatting & Clean Code:** 100% mã nguồn Python tuân thủ `ruff` (PEP8); mã TypeScript tuân thủ ESLint/Oxlint; tuyệt đối thanh lọc mọi vết suy luận tạm bợ (CoT reasoning traces) khỏi mã nguồn sản phẩm.

---

## 5. RÀNG BUỘC NGÔN NGỮ GIAO DIỆN & TRẢI NGHIỆM NGƯỜI MỚI (UI COPY & HUMANIZER LAW)

* **Chuẩn hóa qua `/humanizer`:** 100% câu chữ hiển thị trên giao diện người dùng (tiêu đề, nút bấm, mô tả, tooltip, empty state, thông báo lỗi) phải được viết và rà soát theo skill `humanizer` — tự nhiên, rõ ý, không văn phong AI máy móc (cấm tương phản sáo rỗng *"Không chỉ X mà còn Y"*, cấm nhồi 3 cụm từ song song vô nghĩa, cấm câu chốt lên gân, cấm ghép nhãn `•` nhồi thuật ngữ vào một dòng).
* **Nguyên tắc 2 tầng cho thuật ngữ chuyên ngành (Progressive Disclosure):**
  * **Tầng bề mặt (Tiêu đề, nút, tóm tắt, nhãn điều hướng):** Dùng tiếng Việt đời thường, dễ hiểu ngay cả với người mới làm quen tài chính/chứng khoán.
  * **Tầng chi tiết (Tooltip, Modal giải thích, chú thích kỹ thuật):** Giữ nguyên tên thuật ngữ và công thức chuẩn học thuật (`Hansen SPA`, `FDR q-value`, `CSCV PBO`, `Diebold-Mariano`, `CAMELS`, `CAR[-2,+2]`, `JdK RRG`) đi kèm 1 câu giải thích bình dân ngay bên cạnh.
* **Giới hạn độ dài Placeholder (`SPEC_17`):** Mọi placeholder thanh tìm kiếm nhanh (`BankCommandPalette`) khi thu gọn phải `<= 20` ký tự và không lặp lại gợi ý phím tắt `Ctrl+K`.
