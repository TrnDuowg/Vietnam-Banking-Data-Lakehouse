<div align="center">

# Vietnam Banking Data Lakehouse

**Hệ thống Data Lakehouse dữ liệu ngành ngân hàng Việt Nam phục vụ phân tích định lượng**

Theo dõi 27 ngân hàng niêm yết trên HOSE, HNX và UPCoM từ thu thập, làm sạch đến phục vụ trên web.

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Vercel-000000?style=for-the-badge&logo=vercel&logoColor=white)](https://vietnam-banking-data-lakehouse.vercel.app/)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![DuckDB](https://img.shields.io/badge/DuckDB-OLAP-FFF000?style=for-the-badge&logo=duckdb&logoColor=black)](https://duckdb.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Serving-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React 19](https://img.shields.io/badge/React-19-61DAFB?style=for-the-badge&logo=react&logoColor=black)](https://react.dev/)

[![Apache Spark](https://img.shields.io/badge/Spark-3.5-E25A1C?style=flat-square&logo=apachespark&logoColor=white)](https://spark.apache.org/)
[![Apache Iceberg](https://img.shields.io/badge/Iceberg-REST%20Catalog-2A6F97?style=flat-square)](https://iceberg.apache.org/)
[![Apache Airflow](https://img.shields.io/badge/Airflow-Orchestration-017CEE?style=flat-square&logo=apacheairflow&logoColor=white)](https://airflow.apache.org/)
[![MinIO](https://img.shields.io/badge/MinIO-S3%20Storage-C72E49?style=flat-square&logo=minio&logoColor=white)](https://min.io/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white)](https://www.docker.com/)
[![Azure](https://img.shields.io/badge/Azure-VM%20Backend-0078D4?style=flat-square&logo=microsoftazure&logoColor=white)](https://azure.microsoft.com/)
[![Telegram](https://img.shields.io/badge/Telegram-Ops%20Bot-26A5E4?style=flat-square&logo=telegram&logoColor=white)](https://core.telegram.org/bots/api)

[Live Demo](https://vietnam-banking-data-lakehouse.vercel.app/) · [Dữ liệu](#dữ-liệu-gồm-những-gì) · [Công nghệ](#công-nghệ-sử-dụng) · [Kiến trúc](#kiến-trúc) · [Khởi chạy](#khởi-chạy-local)

</div>

---

Dự án theo dõi 27 ngân hàng niêm yết trên ba sàn:

- HOSE: `VCB`, `BID`, `CTG`, `TCB`, `MBB`, `VPB`, `ACB`, `STB`, `HDB`, `SHB`, `LPB`, `TPB`, `VIB`, `MSB`, `OCB`, `SSB`, `EIB`.
- HNX: `BAB`, `NVB`.
- UPCoM: `BVB`, `ABB`, `NAB`, `VBB`, `KLB`, `PGB`, `SGB`, `VAB`.

## Dữ liệu gồm những gì

Dữ liệu trong Lakehouse được lấy từ các nguồn công khai thực tế, không sinh dữ liệu giả:

- Giá cổ phiếu và chỉ số thị trường: nến OHLCV của 27 ngân hàng theo nhiều khung thời gian (ngày, tuần, giờ và các khung trong phiên như 15m, 30m, 5m) cùng ba chỉ số `VNINDEX`, `VN30`, `VNFINLEAD`. Giao diện web hiển thị bốn khung `15m`, `1H`, `1D` và `1W`, trong đó nến tuần được gộp từ nến ngày.
- Dòng tiền giao dịch: mua bán ròng của khối ngoại và tự doanh theo phiên cho từng mã ngân hàng.
- Báo cáo tài chính và tỷ số CAMELS: bảng cân đối kế toán, kết quả kinh doanh, lưu chuyển tiền tệ theo quý và năm, kèm các chỉ số như ROE, ROA, NIM, LDR.
- Tin tức tài chính và vĩ mô: bài báo từ CafeF, VnExpress và VnEconomy, đã lọc trùng, gắn mã ngân hàng và chủ đề nghiệp vụ. Tin rác hoặc không liên quan được tách sang bảng cách ly `quarantine.news_articles`.
- Chỉ báo vĩ mô: tỷ giá USD/VND bán ra của Vietcombank (dự phòng bằng Yahoo Finance `VND=X`), lãi suất liên ngân hàng, lợi suất trái phiếu chính phủ Việt Nam, lãi suất điều hành NHNN và CPI.
- Văn bản công bố thông tin và dữ liệu quản trị: tệp PDF gốc, trang OCR, thông tin cổ đông lớn, công ty con, ban lãnh đạo và giao dịch nội bộ.
- Kết quả phân tích định lượng: bảng đặc trưng `gold.fact_bank_features`, kết quả kiểm định mô hình kỹ thuật, dự báo chuỗi thời gian walk-forward và dữ liệu đồ thị quan hệ quản trị.

## Công nghệ sử dụng

| Nhóm | Công nghệ |
| :--- | :--- |
| Lưu trữ và Lakehouse | Apache Parquet (nén ZSTD), PyArrow, Apache Iceberg (REST Catalog), MinIO (S3) |
| Xử lý và phân tích dữ liệu | DuckDB, PySpark, Pandas, NumPy, SciPy, Statsmodels, Scikit-learn, LightGBM |
| Đồ thị và tri thức quản trị | NetworkX, Neo4j |
| Thu thập dữ liệu và OCR | Python (`requests`, BeautifulSoup4, `pyahocorasick`), Crawl4AI, PyMuPDF, `pypdf`, RapidOCR (ONNX Runtime), Gemini Vision (`google-genai`) |
| Backend API | FastAPI, Uvicorn, Pydantic v2, SlowAPI (phân tầng rate limit) |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 4, TanStack Query, Zustand, Lightweight Charts, ECharts, Cytoscape, React Flow (`@xyflow/react`) |
| Điều phối và vận hành | Apache Airflow, Docker & Docker Compose, systemd timers, Vercel (frontend), Azure VM Ubuntu, Caddy (HTTPS), Fail2Ban, Telegram Bot API |
| Giám sát và kiểm thử | Prometheus, Grafana, Loguru, pytest, Vitest, Ruff, Mypy, oxlint |

## Kiến trúc

Tầng lưu trữ Lakehouse tách riêng khỏi mã nguồn để repo gọn nhẹ và dễ quản lý. Toàn bộ file Parquet và cơ sở dữ liệu DuckDB nằm trong thư mục `storage/data/` với các lớp Medallion (`00_landing_zone`, `01_reference_mdm`, `02_bronze_raw`, `03_silver_curated`, `04_gold_analytical`, `_catalog_and_state`).

```mermaid
flowchart TB
    Sources["Nguồn công khai: Entrade, VNDirect, SSI, CafeF, VnExpress, VnEconomy, Vietcombank JSON, Wichart, Yahoo Finance"]
    Sources --> Batch["Pipeline local & Airflow DAGs"]
    Sources --> Daily["VM daily sync (cli_21 + systemd timer)"]
    Batch --> Lakehouse["Parquet ZSTD & DuckDB (mdm, bronze, silver, quarantine, gold)"]
    Daily --> ServingDB["DuckDB serving đã materialize"]
    Lakehouse --> ServingDB
    ServingDB --> API["FastAPI (:8000) sau Caddy + Fail2Ban"]
    API --> Web["web-terminal (Vercel / :5173)"]
    API --> Ops["web-ops (:5174)"]
```

Khi chạy production, frontend `apps/web-terminal` đặt trên Vercel, còn backend FastAPI chạy đọc-only trên một máy ảo Azure Ubuntu cùng Caddy (HTTPS) và Fail2Ban. Mỗi ngày vào 02:00 sáng giờ Việt Nam, `da2-daily-sync.timer` gọi `apps/data_pipelines/cli_21_vm_daily_incremental_sync.py` trên bản sao staging để cập nhật lịch giao dịch, giá `1D`/`1H`/`15m` (gộp lại `1W`), chỉ số thị trường, dòng tiền khối ngoại và tự doanh, tin tức, tỷ giá Vietcombank, lãi suất liên ngân hàng và bảng `gold.fact_bank_features`. Bản mới chỉ được hoán đổi vào thư mục serving khi vượt qua kiểm tra toàn vẹn, và tự quay lại bản cũ nếu healthcheck thất bại. Các sự kiện đồng bộ, cảnh báo tài nguyên và chặn IP được gửi về nhóm Telegram theo từng chủ đề.

## Các cổng dịch vụ local

| Dịch vụ | Địa chỉ | Chức năng |
| :--- | :--- | :--- |
| `web-terminal` | `http://localhost:5173` | Giao diện phân tích ngành, mã cổ phiếu, BCTC, kiểm định mô hình và tin tức |
| `web-ops` | `http://localhost:5174` | Giao diện theo dõi chất lượng dữ liệu, cách ly và nhật ký vận hành |
| FastAPI | `http://localhost:8000` | API phục vụ dữ liệu cho cả hai giao diện |
| Apache Airflow | `http://localhost:8080` | Điều phối các DAG batch |
| MinIO Console / S3 API | `http://localhost:9001` / `:9000` | Lưu trữ đối tượng tương thích S3 |
| Iceberg REST Catalog | `http://localhost:8181` | Quản lý metadata bảng Apache Iceberg |
| Grafana / Prometheus | `http://localhost:3000` / `:9090` | Theo dõi tài nguyên và số liệu vận hành |

## Khởi chạy local

Cần Python 3.11+, Node.js, Docker và Docker Compose v2. Sao chép `.env.example` sang `.env` rồi điền biến môi trường trước khi chạy.

```powershell
cd da2-banking-lakehouse
.\.venv\Scripts\Activate.ps1

# Khởi động hạ tầng Docker (MinIO + Iceberg)
make up

# Chạy API serving
make serve-api

# Chạy giao diện phân tích ở terminal khác
make serve-frontend

# Chạy giao diện vận hành (tùy chọn)
make serve-ops-frontend

# Chạy cụm Airflow (tùy chọn)
make airflow-up
```

Chạy kiểm thử đơn vị:

```powershell
python -m pytest tests/unit/test_vm_daily_incremental_sync.py -v
```

## Cấu trúc thư mục

```text
da2-banking-lakehouse/
├── apps/
│   ├── analytics_notebooks/   Notebook khảo sát và thử nghiệm
│   ├── api_serving/           Dockerfile và runner của FastAPI
│   ├── data_pipelines/        Các script CLI chạy pipeline Bronze/Silver/Gold và sync hàng ngày
│   ├── web-ops/               Giao diện vận hành (React + Vite)
│   └── web-terminal/          Giao diện phân tích (React + Vite)
├── config/                    Cấu hình đường dẫn Lakehouse (paths.py)
├── dags/                      Các DAG Apache Airflow
├── docker/                    Docker Compose và unit/script systemd cho VM
├── src/
│   ├── foundation/            Catalog, storage, logging và thông báo Telegram
│   ├── domain_banking_mdm/    Danh mục ngân hàng, tài khoản NHNN, lịch và chủ đề tin
│   ├── layer1_bronze_ingestion/ Bộ thu thập dữ liệu giá, BCTC, tin tức, vĩ mô, PDF
│   ├── layer2_silver_curation/  Kiểm tra chất lượng, lọc trùng, OCR và chuẩn hóa
│   ├── layer3_gold_analytics/   Feature store, kiểm định kỹ thuật và dự báo
│   └── serving/               DuckDB client, schema, middleware rate-limit và router API
├── tests/                     Bộ kiểm thử đơn vị và kiểm tra kiến trúc
├── CONSTRAINTS.md
├── CONTRIBUTING.md
├── Makefile
└── pyproject.toml
```
