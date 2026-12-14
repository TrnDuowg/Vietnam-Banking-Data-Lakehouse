# Vietnam Banking Data Lakehouse — Canonical Glossary & Domain Model
## Đồ Án 2: Hệ Thống Data Lakehouse Dữ Liệu Chứng Khoán Ngành Ngân Hàng Việt Nam

> **Mục đích:** Tài liệu này là nguồn sự thật duy nhất (Single Source of Truth) xác lập hệ thống thuật ngữ chính thống (Ubiquitous Language), các định nghĩa bản thể (Domain Entities), và công thức tài chính chuẩn mực ($\LaTeX$) theo chuẩn CFA Institute, Ngân hàng Nhà nước Việt Nam (SBV), và Marcos López de Prado. Toàn bộ mã nguồn, cơ sở dữ liệu, dashboard và tài liệu báo cáo đồ án bắt buộc phải tuân thủ nghiêm ngặt các danh xưng này.

---

### Nguyên Tắc Sử Dụng Từ Điển
1. **Canonical Term:** Danh xưng chuẩn mực, duy nhất được phép sử dụng trong mã nguồn (`src/`, `apps/`), cơ sở dữ liệu (`DuckDB`, `SQLite`, `Parquet`), và văn bản học thuật.
2. **_Avoid_:** Các từ đồng nghĩa, tiếng lóng (slang), hoặc thuật ngữ mơ hồ bị nghiêm cấm sử dụng để tránh gây hiểu sai lệch giữa các phân hệ.
3. **Định nghĩa Bản thể (What It Is):** Giải thích súc tích bản chất sự vật trong 1–2 câu, kèm công thức toán học tường minh; tuyệt đối không sa đà vào chi tiết triển khai code (How It Is Coded).

---

## Context 1: Nghiệp Vụ Ngân Hàng & Kế Toán NHNN (Banking & SBV Accounting)

**State-Owned Commercial Bank (SOCB / Big 4)**:
Nhóm 4 ngân hàng thương mại có vốn nhà nước chi phối hoặc thuộc sở hữu nhà nước (VCB, BID, CTG, và Agribank), giữ vai trò nòng cốt điều tiết thanh khoản và cung ứng tín dụng cho toàn nền kinh tế.
_Avoid_: Ngân hàng Nhà nước (dễ nhầm với Ngân hàng Trung ương SBV), Bank Tier 1 (dễ nhầm với Vốn cấp 1 Basel II), Ngân hàng chính sách.

**Top Private Joint-Stock Commercial Bank**:
Nhóm các ngân hàng thương mại cổ phần tư nhân quy mô lớn với tổng tài sản vượt ngưỡng 400.000 tỷ VNĐ và mạng lưới giao dịch toàn quốc (ACB, TCB, MBB, VPB, HDB, SHB, VIB, LPB).
_Avoid_: Ngân hàng tư nhân (dễ nhầm với dịch vụ Private Banking dành cho khách hàng cá nhân giàu có), Ngân hàng ngoài quốc doanh.

**Mid-Small Joint-Stock Commercial Bank**:
Nhóm các ngân hàng thương mại cổ phần quy mô vừa và nhỏ có tổng tài sản dưới 400.000 tỷ VNĐ, tập trung vào thị trường bán lẻ, nông thôn hoặc thị trường ngách địa phương (MSB, OCB, TPB, EIB, STB, VBB, BAB, NAB, BVB, ABB, PGB, SGB, NVB, KLB, BAP).
_Avoid_: Ngân hàng yếu kém, Ngân hàng cấp 3.

**SBV Chart of Accounts (SBV COA)**:
Hệ thống tài khoản kế toán áp dụng cho các Tổ chức Tín dụng Việt Nam được ban hành theo Quyết định 479/2004/QĐ-NHNN và Thông tư 10/2014/TT-NHNN, gồm 9 loại tài khoản bảng cân đối và loại tài khoản ngoài bảng.
_Avoid_: Bảng cân đối doanh nghiệp thông thường, COA Bộ Tài chính (TT 200).

**Audited Annual Report**:
Báo cáo tài chính cả năm đã được kiểm toán độc lập bởi một trong 4 hãng kiểm toán lớn (Big 4: PwC, EY, KPMG, Deloitte), có giá trị pháp lý cao nhất và được gắn mã kỹ thuật chuẩn là `fiscal_period: "Q0"` trong lakehouse.
_Avoid_: Báo cáo Quý 4 (Quý 4 chỉ là quý 3 tháng cuối năm chưa kiểm toán năm), Báo cáo quý 0 (chỉ là mã kỹ thuật nội bộ, không dùng trong văn bản nghiệp vụ), Báo cáo thường niên (Annual Report chung, dễ lẫn với ấn phẩm PR).

**Interim Quarterly Report**:
Báo cáo tài chính quý (Q1, Q2, Q3) được lập nội bộ theo từng kỳ 3 tháng hoặc có soát xét bán niên (Q2), phản ánh diễn biến kinh doanh gần nhất của ngân hàng.
_Avoid_: BCTC định kỳ, Báo cáo nhanh.

**Chartered Capital vs Total Equity**:
- **Chartered Capital (Vốn điều lệ):** Số vốn ghi trên Điều lệ ngân hàng, tính bằng: $\text{Vốn điều lệ} = \text{Số lượng cổ phiếu lưu hành} \times 10.000 \text{ VNĐ}$ (Mệnh giá).
- **Total Equity (Tổng vốn chủ sở hữu):** Giá trị tài sản ròng thực tế của cổ đông, tính bằng: $\text{Vốn CSH} = \text{BVPS} \times \text{Số lượng cổ phiếu} = \text{Vốn điều lệ} + \text{Thặng dư vốn} + \text{Các quỹ dự trữ} + \text{Lợi nhuận chưa phân phối}$.
_Avoid_: Dùng Vốn điều lệ làm mẫu số tính ROE (sai lệch nghiêm trọng hiệu quả sinh lời).

**Total Assets vs Earning Assets**:
- **Total Assets (Tổng tài sản):** Toàn bộ tài sản có của ngân hàng tại một thời điểm trên Bảng cân đối kế toán.
- **Earning Assets (Tài sản sinh lời):** Chỉ bao gồm các tài sản trực tiếp mang lại thu nhập lãi: Tiền gửi tại NHNN, Tiền gửi tại các TCTD khác, Cho vay khách hàng, và Chứng khoán đầu tư; loại trừ tài sản cố định, tài sản dở dang và các khoản phải thu.
_Avoid_: Lấy Tổng tài sản làm mẫu số tính NIM.

---

## Context 2: Khung Chỉ Số Đánh Giá Ngân Hàng CAMELS (CAMELS Rating Framework)

**CAMELS Framework**:
Hệ thống tiêu chuẩn quốc tế toàn diện để xếp hạng độ lành mạnh và an toàn vi mô của một tổ chức tín dụng, bao gồm 6 trụ cột: Capital Adequacy (C), Asset Quality (A), Management Efficiency (M), Earnings Quality (E), Liquidity (L), và Sensitivity to Market Risk (S).
_Avoid_: Đánh giá tài chính doanh nghiệp thông thường, Xếp hạng tín nhiệm trái phiếu.

**Equity Ratio (C — Capital Adequacy)**:
Tỷ lệ an toàn vốn tự tài trợ cơ bản, đo lường tỷ trọng nguồn vốn thuộc sở hữu của cổ đông so với tổng quy mô bảng cân đối:
$$\text{Equity Ratio} = \frac{\text{Tổng vốn chủ sở hữu}}{\text{Tổng tài sản}} \times 100\%$$
_Avoid_: Vốn CSH chia cho Tổng dư nợ, CAR (CAR là tỷ lệ an toàn vốn tính trên Tổng tài sản có rủi ro RWA theo Basel II/TT41, không phải tỷ lệ vốn đơn giản).

**Non-Performing Loans Ratio (A — Asset Quality / NPL)**:
Tỷ lệ nợ xấu trên tổng dư nợ tín dụng, phản ánh rủi ro tín dụng theo Thông tư 11/2021/TT-NHNN bao gồm nợ dưới tiêu chuẩn (Nhóm 3), nợ nghi ngờ (Nhóm 4) và nợ có khả năng mất vốn (Nhóm 5):
$$\text{NPL Ratio} = \frac{\text{Nợ nhóm 3 + Nợ nhóm 4 + Nợ nhóm 5}}{\text{Tổng dư nợ cho vay khách hàng}} \times 100\%$$
_Avoid_: Nợ quá hạn (nợ nhóm 2 chỉ là nợ cần chú ý, chưa cấu thành nợ xấu), Nợ mất vốn đơn lẻ.

**Loan Loss Reserve / Provision Coverage Ratio (A — Asset Quality / LLR)**:
Tỷ lệ bao phủ nợ xấu, đo lường năng lực "đệm chống sốc" của ngân hàng thông qua quỹ dự phòng rủi ro tín dụng đã trích lập:
$$\text{LLR} = \frac{\text{Số dư dự phòng rủi ro cho vay khách hàng}}{\text{Tổng nợ xấu (Nhóm 3 + 4 + 5)}} \times 100\%$$
_Avoid_: Tỷ lệ dự phòng chung, Dự phòng trích bổ sung trong kỳ.

**Provision to Loans Ratio (A — Asset Quality)**:
Tỷ lệ dự phòng rủi ro trên tổng dư nợ cho vay, phản ánh mức độ thận trọng chung của chính sách quản trị rủi ro tín dụng:
$$\text{Provision to Loans} = \frac{\text{Số dư dự phòng rủi ro cho vay khách hàng}}{\text{Tổng dư nợ cho vay khách hàng}} \times 100\%$$
_Avoid_: Chi phí trích lập dự phòng P&L (đây là số dư lũy kế trên bảng cân đối, không phải chi phí trích trong quý).

**Cost-to-Income Ratio (M — Management Efficiency / CIR)**:
Tỷ lệ chi phí trên thu nhập hoạt động, đo lường hiệu quả quản trị và năng suất bộ máy ngân hàng (chỉ số càng thấp phản ánh ngân hàng vận hành càng tinh gọn):
$$\text{CIR} = \frac{\text{Tổng chi phí hoạt động (OPEX)}}{\text{Tổng thu nhập hoạt động (TOI)}} \times 100\%$$
_Avoid_: Tỷ số chi phí quản lý doanh nghiệp, Tỷ lệ chi phí lãi/thu nhập lãi.

**Net Interest Margin (E — Earnings Quality / NIM)**:
Biên lãi thuần, phản ánh chênh lệch phần trăm giữa lãi suất ngân hàng thu được từ tài sản sinh lời so với chi phí huy động vốn trả cho người gửi tiền:
$$\text{NIM} = \frac{\text{Thu nhập lãi thuần (NII)}_{\text{TTM}}}{\text{Tài sản sinh lời bình quân}} \times 100\% = \frac{\text{Thu nhập lãi thuần}_{\text{TTM}}}{\frac{\text{Tài sản sinh lời}_t + \text{Tài sản sinh lời}_{t-1}}{2}} \times 100\%$$
_Avoid_: Chênh lệch lãi suất danh nghĩa (Spread), Lấy Thu nhập lãi gộp thay vì Thu nhập thuần.

**Return on Equity (E — Earnings Quality / ROE)**:
Lợi nhuận trên vốn chủ sở hữu bình quân tính theo chuẩn CFA Institute (sử dụng 4 quý dồn tích TTM):
$$\text{ROE} = \frac{\text{Lợi nhuận sau thuế}_{\text{TTM}}}{\frac{\text{Vốn CSH}_t + \text{Vốn CSH}_{t-1}}{2}} \times 100\%$$
_Avoid_: Lấy LNST một quý chia cho vốn cuối kỳ (kết quả chưa năm hóa, gây sai lệch so với P/E).

**Return on Assets (E — Earnings Quality / ROA)**:
Lợi nhuận trên tổng tài sản bình quân, đo lường năng lực sinh lời của toàn bộ danh mục tài sản:
$$\text{ROA} = \frac{\text{Lợi nhuận sau thuế}_{\text{TTM}}}{\frac{\text{Tổng tài sản}_t + \text{Tổng tài sản}_{t-1}}{2}} \times 100\%$$
_Avoid_: ROA tính trên tài sản cuối kỳ không bình quân.

**Loan-to-Deposit Ratio (L — Liquidity / LDR)**:
Tỷ lệ dư nợ tín dụng trên vốn huy động, kiểm soát rủi ro thanh khoản theo quy định trần $85\%$ của Thông tư 22/2019/TT-NHNN:
$$\text{LDR} = \frac{\text{Cho vay khách hàng}}{\text{Tiền gửi của khách hàng}} \times 100\%$$
_Avoid_: Cộng thêm phát hành giấy tờ có giá vào mẫu số (trừ khi tính toán chỉ số mở rộng LDR thuần).

**Current Account Savings Account Ratio (L — Liquidity / CASA)**:
Tỷ lệ tiền gửi không kỳ hạn, đo lường nguồn vốn chi phí cực thấp ($0.1\% - 0.5\%/\text{năm}$) giúp mở rộng biên lãi thuần:
$$\text{CASA} = \frac{\text{Tiền gửi không kỳ hạn của khách hàng}}{\text{Tổng tiền gửi của khách hàng}} \times 100\%$$
_Avoid_: Tiền gửi thanh toán của các TCTD khác, Tiền gửi ký quỹ dự án.

**Yield Curve Spread (S — Sensitivity to Market Risk)**:
Độ lệch chênh lệch lãi suất Trái phiếu Chính phủ Việt Nam giữa kỳ hạn 10 năm và 2 năm ($\Delta y = \text{VN10Y} - \text{VN02Y}$), đo lường độ dốc của đường cong lợi suất và kỳ vọng chu kỳ nới lỏng/thắt chặt tiền tệ.
_Avoid_: Lãi suất qua đêm liên ngân hàng đơn lẻ, Lãi suất tái cấp vốn danh nghĩa.

---

## Context 3: Kiến Trúc Data Lakehouse & Quản Trị Hợp Đồng (Lakehouse & Data Contracts)

**Medallion Lakehouse Architecture**:
Mô hình tổ chức dữ liệu đa tầng đảm bảo tính tin cậy và phân tách vai trò: Bronze Raw (lưu trữ nguyên trạng), Silver Curated (làm sạch, định danh, chuẩn hóa), và Gold Analytical (mô hình Star Schema, Feature Store phục vụ phân tích).
_Avoid_: Data Warehouse truyền thống, Kho dữ liệu phẳng.

**Reference Master Data Management (MDM)**:
Tầng dữ liệu tham chiếu nền tảng (`data/01_reference_mdm/`) chứa các chuẩn danh mục thực thể bất biến: 27 ngân hàng, 150 tài khoản SBV COA, 15 chỉ tiêu CAMELS, lịch giao dịch HOSE và lịch sử chuyển sàn.
_Avoid_: Bảng lookup tĩnh, Config hardcode trong code.

**Quarantined Record**:
Bản ghi bị phát hiện vi phạm một trong 5 cổng kiểm soát chất lượng (Data Quality Gates), được chuyển hướng và cô lập tại schema `quarantine` mà không bị xóa bỏ, phục vụ kiểm toán nguyên nhân gốc và giám sát dữ liệu bẩn.
_Avoid_: Dead-letter (thuật ngữ message queue), Dropped row, Bad data, Deleted row.

**Zero-Copy Serving View**:
Kỹ thuật tạo bảng ảo trên DuckDB C++ Engine trỏ trực tiếp đến các tệp Parquet vật lý nén ZSTD trên đĩa, loại bỏ 100% dung lượng trùng lặp giữa file đĩa và CSDL C++ in-memory.
_Avoid_: Bảng vật lý trùng lặp (Materialized Table Bloat), In-memory cache ngốn RAM.

**Columnar Parquet with ZSTD Compression**:
Định dạng tệp lưu trữ dữ liệu dạng cột hiệu năng cao, sử dụng thuật toán nén từ điển Zstandard (ZSTD level 3-7) tối ưu hóa kích thước đĩa cứng $>70\%$ và tăng tốc quét dữ liệu (Column Pruning / Predicate Pushdown).
_Avoid_: Tệp CSV, Tệp JSON phẳng cho phân tích lớn, Bảng SQLite chứa hàng triệu nến.

**Two-Tier Metadata Envelope**:
Hợp đồng dữ liệu 2 lớp bắt buộc đóng dấu cho mọi tệp Bronze Ingestion: Lớp 1 (Kỹ thuật: UUID v5, SHA-256 Checksum, Ingest Timestamp, Source URI) và Lớp 2 (Nghiệp vụ: Ticker Symbol, Exchange, Fiscal Period, Currency).
_Avoid_: Lưu file thô không kiểm chứng nguồn gốc, Dữ liệu phi cấu trúc không thể truy vết.

**Dual-Store Data Parity**:
Trạng thái đồng nhất 100% về số lượng bản ghi và giá trị dữ liệu giữa CSDL vận hành (SQLite Operational DB phục vụ Dashboard / CRUD) và CSDL phân tích (DuckDB Lakehouse phục vụ OLAP Analytics).
_Avoid_: Dữ liệu không khớp giữa hai kho, Kho Serving bị trễ so với Kho Analytical.

---

## Context 4: Động Lực Thời Gian & Mô Hình Định Lượng (Temporal Dynamics & Quant)

**Market Bar**:
Đơn vị dữ liệu giao dịch chuẩn hóa trong một khung thời gian cụ thể (1D, 1H, 15m), bao gồm bộ 5 giá trị cốt lõi OHLCV (Open, High, Low, Close, Volume) và giá trị giao dịch (Value), thỏa mãn điều kiện hình học: $\text{Low} \le \min(\text{Open}, \text{Close}) \le \max(\text{Open}, \text{Close}) \le \text{High}$.
_Avoid_: K-line (thuật ngữ lóng crypto), Candle / Nến giá (chỉ là cách hiển thị giao diện biểu đồ), Stock Price (dễ lẫn giữa giá khớp lệnh thời gian thực và nến).

**Fiscal Period End vs Disclosure Date**:
- **Fiscal Period End (Mốc kết thúc kỳ kế toán):** Thời điểm chốt số liệu sổ sách kế toán (ví dụ: `31/03`, `30/06`, `30/09`, `31/12`).
- **Disclosure Date / Event Time (Thời điểm công bố thông tin):** Mốc thời gian thực tế mà tài liệu BCTC hoặc tin tức xuất hiện trên thị trường đại chúng (ví dụ: ngày `28/07` cho BCTC Q2).
_Avoid_: Report Date (mơ hồ giữa ngày kết thúc quý, ngày ký kiểm toán hay ngày ra tin).

**Point-in-Time As-Of Join**:
Kỹ thuật ghép nối chuỗi thời gian không đồng bộ (Asynchronous Time Series Join) đảm bảo tại mỗi mốc thời gian thị trường $t_{\text{market}}$, mô hình chỉ được phép tiếp cận thông tin tài chính đã được công bố trước hoặc đúng thời điểm đó ($t_{\text{disclosure}} \le t_{\text{market}}$).
_Avoid_: SQL Inner Join theo mã quý (gây rò rỉ dữ liệu tương lai vì biết trước BCTC khi quý chưa công bố).

**Lookahead Bias Trap**:
Sai lầm nghiêm trọng trong kiểm nghiệm định lượng (Backtesting), xảy ra khi mô hình sử dụng dữ liệu trong tương lai mà ở thời điểm thực tế lịch sử chưa thể biết, dẫn đến kết quả lợi nhuận giả tạo và thất bại khi giao dịch thực tế.
_Avoid_: Nhầm lẫn giữa ngày kết thúc quý và ngày có thông tin.

**Trailing Twelve Months (TTM) Annualization**:
Phương pháp tính toán năm hóa dữ liệu bằng tổng số liệu của 4 quý dồn tích liên tiếp ($\text{TTM} = \sum_{i=0}^3 Q_{t-i}$), phản ánh chu kỳ đầy đủ 365 ngày mà không bị méo mó bởi tính mùa vụ của từng quý.
_Avoid_: Nhân 4 lần một quý đơn lẻ ($Q \times 4$), So sánh số lũy kế đầu năm chưa năm hóa.

**Average Balance Denominator**:
Quy chuẩn mẫu số tính toán cho các chỉ số kết hợp giữa Báo cáo Kết quả Kinh doanh (dòng tiền phát sinh trong kỳ) và Bảng Cân đối Kế toán (số dư tại một thời điểm), bắt buộc phải lấy trung bình cộng giữa đầu kỳ và cuối kỳ: $\text{Avg Balance} = \frac{\text{Balance}_t + \text{Balance}_{t-1}}{2}$.
_Avoid_: Lấy số dư cuối kỳ làm mẫu số (khiến ngân hàng tăng vốn cuối năm bị sụt giảm ROE giả tạo).

**Winsorization**:
Kỹ thuật xử lý ngoại lai (Outlier Treatment) trong phân tích định lượng bằng cách giới hạn các giá trị cực trị ở các phân vị cố định (thường là percentile $1\%$ và $99\%$) thay vì xóa bỏ bản ghi, bảo toàn kích thước mẫu dữ liệu.
_Avoid_: Xóa bản ghi ngoại lai (Trimming/Dropping), Bỏ qua ngoại lai gây sai lệch mô hình hồi quy.

---

## Context 5: Xử Lý Ngôn Ngữ Tự Nhiên & OCR Phân Tầng (News NLP & Document Vision)

**Entity Salience**:
Điểm số định lượng từ `0.0` đến `1.0` đo lường mức độ bài viết tin tức tập trung trực diện vào một ngân hàng cụ thể (dựa trên việc xuất hiện trong tiêu đề, tần suất nhắc ở đoạn mở đầu và vị trí trọng yếu trong văn bản).
_Avoid_: Tần suất từ đơn giản (Word count), Coi bài viết nhắc thoáng qua ngang hàng bài phân tích chuyên sâu.

**Primary Entity vs Incidental Mention**:
- **Primary Entity (Ngân hàng chủ thể):** Ngân hàng là đối tượng chính mà bài viết phân tích hoặc đưa tin (Salience $\ge 0.6$).
- **Incidental Mention (Nhắc đến phụ trợ):** Ngân hàng chỉ được liệt kê trong danh sách hoặc mang tính so sánh bên lề (Salience $< 0.4$).
_Avoid_: Gán cùng một tín hiệu sentiment cho mọi ngân hàng xuất hiện trong cùng một bài báo.

**Sentiment Polarity**:
Chỉ số lượng hóa sắc thái cảm xúc của bài viết đối với một ngân hàng, chuẩn hóa trên thang đo liên tục từ `-1.0` (Cực kỳ tiêu cực / Rủi ro pháp lý / Nợ xấu đột biến) đến `+1.0` (Cực kỳ tích cực / Tăng trưởng lợi nhuận / Cổ tức cao), với vùng $[-0.1, +0.1]$ là trung tính.
_Avoid_: Gán nhãn rời rạc phân loại 3 mức (Good / Neutral / Bad) thiếu độ mịn cho mô hình định lượng.

**Content Fingerprint**:
Mã băm đại diện nội dung (SimHash hoặc SHA-256 trên văn bản đã chuẩn hóa bỏ stop words) dùng để nhận diện và hợp nhất các bài viết sao chép, xào nấu giữa các trang báo điện tử (CafeF, Vietstock, VietnamBiz, Báo Đầu tư).
_Avoid_: Kiểm tra trùng lặp bằng tiêu đề (tiêu đề thường bị sửa lại để giật tít nhưng nội dung giống nhau).

**Hybrid Tiered OCR**:
Kiến trúc bóc tách văn bản phân tầng kết hợp tối ưu chi phí và độ chính xác: Tầng 1 Fast-Path dùng CPU cục bộ (PyMuPDF + RapidOCR ONNX) cho tệp scan mỏng $\le 10$ trang với chi phí $0\$$; Tầng 2 Cloud Vision dùng mô hình đa phương thức (Google Gemini Flash) cho tệp scan dày $\ge 11$ trang hoặc biểu bảng phức tạp.
_Avoid_: Gửi toàn bộ hàng chục nghìn tệp PDF lên Cloud AI (gây nổ chi phí và nghẽn hạn ngạch API), Dùng Tesseract OCR thô sơ trên các bảng biểu tài chính phức tạp.

**Physical Ground-Truth Filing**:
Tệp tài liệu gốc nguyên bản (PDF công bố thông tin) được lưu trữ tại kho lưu trữ đối tượng MinIO S3, kèm dấu vân tay SHA-256 và nhật ký tải về, đóng vai trò là chứng cứ thực nghiệm cao nhất để đối chiếu khi có sai lệch số liệu trích xuất.
_Avoid_: Dữ liệu text trích xuất không có tệp nguồn chứng minh, Xóa tệp PDF gốc sau khi OCR.

**Editorial Sapo**:
Đoạn văn bản dẫn nhập cô đọng nằm ngay dưới tiêu đề bài báo tài chính (thường từ 2–3 câu), tóm lược sự kiện kinh tế hoặc biến động ngân hàng cốt lõi nhất trước khi đi vào nội dung chi tiết, đồng thời là vùng văn bản có trọng số cao thứ hai (sau tiêu đề) khi định lượng `Entity Salience`.
_Avoid_: Đoạn văn đầu tiên cắt tự động theo số ký tự, Chú thích ảnh (Caption).

**Four-Stream News Architecture**:
Mô hình tổ chức và phân luồng thông tin báo chí tài chính thành 4 dòng chảy độc lập theo hành vi đọc của nhà phân tích: (1) *Breaking News Ticker* (Dải tin nóng cập nhật theo mốc giờ `HH:mm`), (2) *Hero Lead & Bento Grid* (Khối bài viết tiêu điểm có tác động ngành lớn nhất), (3) *Category & Entity Timeline Feed* (Dòng thời gian phân loại theo 6 chủ đề nghiệp vụ ngân hàng và 27 mã cổ phiếu), và (4) *Score-Ranked Trending Stream* (Luồng bài viết nổi bật xếp hạng theo hàm suy hao thời gian và độ nổi bật thực thể).
_Avoid_: Danh sách bài viết phẳng đơn điệu chỉ sắp xếp theo thời gian đăng.

**Continuous Media Impact Score (CMIS)**:
Chỉ số định lượng tác động truyền thông liên tục thuộc miền $[-100.0, +100.0]$, tổng hợp 5 thành phần nhân quả của một sự kiện tin tức $a$ đối với ngân hàng $e$ tại thời điểm $t$:
$$\text{CMIS}(a, e, t) = \text{Clamp}_{-100}^{+100}\Big( 100 \times S_{\text{polarity}}(a) \times R_{\text{tier}}(a, e) \times \omega_{\text{topic}}(a) \times \omega_{\text{source}}(a) \times e^{-\lambda_{\text{topic}} \cdot \Delta t_{\text{hours}}} \Big)$$
_Avoid_: Điểm cảm xúc thô chưa nhân trọng số uy tín nguồn báo và chu kỳ bán rã chủ đề.

**Event Study Effective Date ($t_0$ Alignment)**:
Phiên giao dịch gốc ($t_0$) đầu tiên mà thị trường chứng khoán có thể khớp lệnh phản ứng với một sự kiện tin tức được công bố; tuân thủ mốc đóng cửa phiên giao dịch định kỳ (`15:00:00`): mọi bản tin công bố từ `15:00:00` trở đi hoặc rơi vào ngày nghỉ lễ, cuối tuần đều phải ánh xạ $t_0$ sang phiên giao dịch hợp lệ kế tiếp.
_Avoid_: Gán ngày lịch dương (`calendar date`) của các bản tin đăng buổi tối làm ngày $t_0$ (gây sai lệch nhân quả giữa tin tức và giá đóng cửa).

**Abnormal Return & Cumulative Abnormal Return (AR & CAR)**:
- **Abnormal Return ($AR_{i,\tau}$):** Lợi suất bất thường của cổ phiếu ngân hàng $i$ tại phiên $\tau$ trong cửa sổ sự kiện, tính bằng chênh lệch giữa lợi suất logarit thực tế và lợi suất kỳ vọng từ Mô hình Thị trường OLS ($R_{i,t} = \alpha_i + \beta_i R_{m,t} + \varepsilon_{i,t}$ ước lượng trên cửa sổ $[-120, -21]$ phiên):
  $$AR_{i,\tau} = R_{i,\tau} - \left(\hat{\alpha}_i + \hat{\beta}_i R_{m,\tau}\right)$$
- **Cumulative Abnormal Return ($CAR_i(t_1, t_2)$):** Lợi nhuận bất thường tích lũy qua các phiên từ $t_1$ đến $t_2$ xung quanh ngày sự kiện $t_0$, đo lường tổng tác động định lượng của thông tin lên giá cổ phiếu:
  $$CAR_i(t_1, t_2) = \sum_{\tau=t_1}^{t_2} AR_{i,\tau}$$
_Avoid_: Tỷ suất sinh lời thô chưa loại trừ biến động thị trường chung ($\beta_i R_{m,\tau}$).

