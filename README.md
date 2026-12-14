# VIETNAM BANKING DATA LAKEHOUSE FOR QUANTITATIVE FINANCE
## ĐỒ ÁN 2: HỆ THỐNG DATA LAKEHOUSE DỮ LIỆU CHỨNG KHOÁN NGÀNH NGÂN HÀNG VIỆT NAM PHỤC VỤ PHÂN TÍCH ĐỊNH LƯỢNG

[![Python Version](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![Apache Spark](https://img.shields.io/badge/Apache%20Spark-3.5-orange.svg)](https://spark.apache.org/)
[![Apache Iceberg](https://img.shields.io/badge/Apache%20Iceberg-1.5-blue.svg)](https://iceberg.apache.org/)
[![Apache Airflow](https://img.shields.io/badge/Apache%20Airflow-2.9-017CEE.svg)](https://airflow.apache.org/)
[![Storage](https://img.shields.io/badge/MinIO-S3%20Compatible-red.svg)](https://min.io/)
[![DuckDB](https://img.shields.io/badge/DuckDB-In--Memory%20OLAP-yellow.svg)](https://duckdb.org/)
[![React 19](https://img.shields.io/badge/React-19%20SPA-61DAFB.svg)](https://react.dev/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Serving%20Engine-009688.svg)](https://fastapi.tiangolo.com/)

---

## I. TỔNG QUAN ĐỀ TÀI

Hệ thống **Data Lakehouse & Cơ sở dữ liệu chứng khoán ngành ngân hàng tại Việt Nam phục vụ phân tích định lượng** bao phủ toàn diện **27 ngân hàng thương mại** trên cả 3 sàn giao dịch (HOSE, HNX, UPCoM):
* **Sàn HOSE (17 ngân hàng):** `VCB`, `BID`, `CTG`, `TCB`, `MBB`, `VPB`, `ACB`, `STB`, `HDB`, `SHB`, `LPB`, `TPB`, `VIB`, `MSB`, `OCB`, `SSB`, `EIB`.
* **Sàn HNX (2 ngân hàng):** `BAB`, `NVB`.
* **Sàn UPCoM (8 ngân hàng):** `BVB`, `ABB`, `NAB`, `VBB`, `KLB`, `PGB`, `SGB`, `VAB`.

Dự án vận hành theo **MỆNH LỆNH TỐI CAO - CHÍNH SÁCH ZERO-SYNTHETIC DATA POLICY (100% DỮ LIỆU THỰC)**:
1. **Nến giá thị trường Real Broker API (379.311 bản ghi nến THẬT 100%):** Thu thập toàn bộ nến Ngày (**1D - 130.600 nến thật** từ ngày chào sàn 2006–2026), nến Giờ (**1H - 105.364 nến thật**), nến 5 Phút (**5m - 96.024 nến thật**), cùng các khung 15m (25.014 nến), 30m (14.297 nến), 1W (7.877 nến) từ Broker API (DNSE/Entrade). Cờ kiểm toán `data_tier = 'REAL_API'`, triệt tiêu vĩnh viễn nến sinh ảo.
2. **Báo cáo tài chính số hóa THẬT 19 năm (122.611 chỉ tiêu BCTC THẬT 100%):** Đầy đủ 3 bảng CĐTS, KQKD, LTTT thu thập trực tiếp từ API CafeF V2 qua 19 năm trọn vẹn (2008–2026) gồm 93.546 chỉ tiêu Quý (phủ kín 4 quý Q1–Q4) và 29.065 chỉ tiêu Năm.
3. **Kho Tin tức Báo chí Toàn văn 100% THẬT (87.687 bài độc bản):** Thu thập từ mạng lưới 6 cơ quan báo chí tài chính uy tín (CafeF, VnEconomy, Vietstock, VietnamBiz, Báo Đầu Tư, Thoibaonganhang); tích hợp **Mô hình Phễu Lai (Cascade Hybrid: Heuristic + SVO Parsing)** tính `Entity Salience Score` $\ge 0.45$ và lọc trùng SimHash 64-bit ($\ge 85\%$).
4. **Kho Tệp Văn bản Gốc Pháp lý THẬT 100% (12.176 Tệp PDF Gốc, 21,39 GB):** Tải 100% tệp PDF công bố thông tin gốc từ cổng CafeF Event và SGDCK; mã băm SHA-256 kèm sidecar JSON. Bóc tách toàn văn tầng Silver đạt **8.874 tệp** (**79.697 trang**) với 0% lỗi qua RapidOCR CPU Engine và Gemini Vision Deep Curator.
5. **Kiến trúc Tách biệt Lưu trữ & Tính toán (Decoupled Storage & Compute):** Toàn bộ kho lưu trữ Lakehouse 29.0 GB được đặt tại `F:\DA2\storage/data` với 5 phân vùng chuẩn (`00_landing_zone`, `01_reference_mdm`, `02_bronze_raw`, `03_silver_curated`, `04_gold_analytical`). Repo mã nguồn siêu nhẹ (< 50 MB).
6. **Điều phối Tự động hóa Apache Airflow (LocalExecutor):** Cụm điều phối tinh gọn (~1.0 GB RAM) quản lý 3 DAGs chuỗi Medallion theo chu kỳ thị trường tài chính với cơ chế bật/tắt on-demand không làm mất lịch sử chạy.

---

## II. SƠ ĐỒ KIẾN TRÚC MEDALLION LAKEHOUSE & SERVING

```mermaid
flowchart TB
    subgraph Sources["0. NGUỒN NGOẠI SINH (27 NGÂN HÀNG, 2006 ĐẾN 2026)"]
        direction LR
        S1["DNSE/Entrade API (379.311 Nến Thật 1D/1H/5m)"]
        S2["CafeF V2 API (122.611 BCTC Thật 19 Năm)"]
        S3["6 Tòa Soạn Báo Chí (87.687 Bài Toàn Văn Thật)"]
        S4["CafeF Event & SGDCK (12.176 PDF Thật Gốc 21,39 GB)"]
    end

    subgraph Orchestration["1. TẦNG ĐIỀU PHỐI (APACHE AIRFLOW LOCALEXECUTOR :8080)"]
        DAG1["dag_01_market_daily_eod (15:30 Mon-Fri)"]
        DAG2["dag_02_news_hourly_nlp (Every 2 Hours)"]
        DAG3["dag_03_financials_quarterly (On-Demand Filings)"]
    end

    Sources --> Orchestration

    subgraph Lakehouse["2. HỒ DỮ LIỆU DATA LAKEHOUSE (F:\\DA2\\storage\\data - 29.0 GB)"]
        direction TB
        B["02_bronze_raw: Dữ liệu thô nguyên bản kèm Two-Tier Metadata"]
        SV["03_silver_curated: Bộ 5 Cổng PySpark DQ Gates + Hệ Thống 13 Bẫy"]
        G["04_gold_analytical: Star Schema (5 Dims, 5 Facts, 2 Marts)"]
        B --> SV --> G
    end

    Orchestration --> Lakehouse

    subgraph ServingEngine["3. TẦNG TRUY VẤN & PHỤC VỤ (IN-MEMORY OLAP)"]
        direction LR
        DUCK["DuckDB In-Memory C++ Engine (1GB Buffer, 4 Threads)<br/>5 Schemas: mdm, bronze, silver, quarantine, gold<br/>Độ trễ < 15ms"]
        API["FastAPI Serving Engine (:8000)<br/>REST Endpoints + RBAC JWT"]
        DUCK --> API
    end

    G -.-> DUCK

    subgraph Apps["4. HỆ SINH THÁI GIAO DIỆN PHÂN TÁCH (DECOUPLED FRONTENDS)"]
        direction LR
        UI1["apps/web-terminal (:5173)<br/>Quant BI Terminal (Vite React 19)"]
        UI2["apps/web-ops (:5174)<br/>DataOps, Governance & Security Console"]
    end

    API --> UI1
    API --> UI2
```

---

## III. BẢNG CHỈ MỤC CỔNG DỊCH VỤ (SERVICE PORT MATRIX)

| Dịch vụ | URL Truy cập | Tài khoản / Quyền | Mục đích sử dụng |
| :--- | :--- | :--- | :--- |
| **Quant BI Terminal** | `http://localhost:5173` | Public (READ-ONLY) | Giao diện phân tích kỹ thuật TradingView Canvas, Leaderboard, BCTC 19 năm |
| **DataOps & Security Console** | `http://localhost:5174` | Operator / Admin | Giám sát Data Quality, Lineage, Audit Logs, Quarantine Manager |
| **FastAPI Backend Serving** | `http://localhost:8000` | OpenAPI / JWT Auth | Cổng API phục vụ dữ liệu cho cả 2 Frontend (`/api/v1/*`, `/api/ops/*`) |
| **Apache Airflow Web UI** | `http://localhost:8080` | `admin` / `admin` | Trung tâm điều phối DAGs, theo dõi tiến trình chạy batch Medallion |
| **MinIO Object Storage Console**| `http://localhost:9001` | `admin` / `password123` | Quản trị lưu trữ S3, kiểm tra các bucket Bronze, Silver, Gold |
| **MinIO S3 API** | `http://localhost:9000` | Access Key / Secret Key | Endpoint kết nối S3 cho PySpark, DuckDB và Boto3 |
| **Iceberg REST Catalog** | `http://localhost:8181` | Không yêu cầu | Catalog quản lý metadata bảng Apache Iceberg v2 và ACID transactions |
| **Grafana Dashboard** | `http://localhost:3000` | `admin` / `lakehousegrafana` | Giám sát phần cứng, dung lượng MinIO và tiến trình Spark |
| **Prometheus Server** | `http://localhost:9090` | Không yêu cầu | Thu thập và lưu trữ số liệu telemetry SRE nền tảng |

---

## IV. HƯỚNG DẪN KHỞI CHẠY NHANH (QUICKSTART)

### 1. Yêu cầu Phần cứng & Môi trường
* Máy trạm: **16 GB RAM**, CPU đa luồng (khuyến nghị $\ge 4$ cores).
* Hệ điều hành: Windows 11 với **WSL2** (cấu hình trần `memory=3GB`, `processors=4`, `swap=1GB` trong `~/.wslconfig`).
* Docker & Docker Compose v2.20+.
* Python 3.10+ (quản lý qua Virtualenv chuẩn PEP 621).

### 2. Các bước Khởi chạy Hệ thống

```powershell
# Bước 1: Di chuyển vào thư mục mã nguồn
cd "f:\DA2\da2-banking-lakehouse"

# Bước 2: Kích hoạt môi trường ảo Python
.\.venv\Scripts\Activate.ps1

# Bước 3: Khởi động Hạ tầng Docker Core (MinIO S3 + Iceberg REST)
make up

# Bước 4: Khởi chạy FastAPI Backend Serving Engine (:8000)
make serve-api

# Bước 5: Khởi chạy Quant BI Terminal (:5173) trong terminal mới
make serve-frontend

# Bước 6: Khởi chạy DataOps & Security Console (:5174) trong terminal mới
make serve-ops-frontend

# Bước 7 (Tùy chọn): Khởi chạy cụm điều phối Apache Airflow (:8080)
make airflow-up
```

---

## V. CẤU TRÚC THƯ MỤC MONOREPO

```
f:\DA2\
├── da2-banking-lakehouse\             <-- MONOREPO MÃ NGUỒN (< 50 MB)
│   ├── .editorconfig
│   ├── .env / .env.example            <-- CẤU HÌNH MÔI TRƯỜNG & RAM ENVELOPE
│   ├── CONSTRAINTS.md                 <-- HỢP ĐỒNG CHẤT LƯỢNG KỸ THUẬT & TOÁN HỌC
│   ├── CONTRIBUTING.md                <-- QUY CHUẨN ĐÓNG GÓP & GIT FLOW ĐỘC LẬP
│   ├── Makefile                       <-- ĐIỀU HÀNH TOÀN BỘ HỆ THỐNG
│   ├── pyproject.toml                 <-- SINGLE SOURCE OF TRUTH CHO DEPENDENCIES
│   ├── README.md                      <-- TÀI LIỆU HƯỚNG DẪN NÀY
│   ├── requirements.txt               <-- CON TRỎ PEP 621 TRỎ VÀO ".[dev]"
│   │
│   ├── apps/                          <-- 5 ỨNG DỤNG ĐIỀU HÀNH ĐỘC LẬP
│   │   ├── analytics_notebooks/       <-- Jupyter Notebooks (EDA & Benchmarking)
│   │   ├── api_serving/               <-- FastAPI Application Runner (server.py)
│   │   ├── data_pipelines/            <-- 7 Batch Medallion ETL CLI Runners
│   │   ├── web-ops/                   <-- DataOps Console (Vite React 19 :5174)
│   │   └── web-terminal/              <-- Quant BI Terminal (Vite React 19 :5173)
│   ├── config/                        <-- Cấu hình đường dẫn hệ thống (paths.py)
│   ├── dags/                          <-- 3 Apache Airflow Medallion DAGs
│   ├── docker/                        <-- Cấu hình Docker Compose (Core + Airflow)
│   ├── src/                           <-- 6 THƯ VIỆN NGHIỆP VỤ CỐT LÕI
│   │   ├── foundation/                <-- Catalog, Spark, Storage, Telemetry
│   │   ├── domain_banking_mdm/        <-- Entities, COA, Taxonomy, Calendar, CAMELS
│   │   ├── layer1_bronze_ingestion/   <-- Collectors (Market, Fin, News, Filings)
│   │   ├── layer2_silver_curation/    <-- 5 DQ Gates, SimHash, NER, OCR Worker
│   │   ├── layer3_gold_analytics/     <-- Technical Indicators, As-Of Join, Feature Store
│   │   └── serving/                   <-- DuckDB Client, Schemas, Routers, Components
│   └── tests/                         <-- 291 KIỂM THỬ TỰ ĐỘNG (100% XANH)
│
├── storage/data/                      <-- LƯU TRỮ LAKEHOUSE TÁCH BIỆT (29.0 GB)
│   ├── 00_landing_zone/
│   ├── 01_reference_mdm/
│   ├── 02_bronze_raw/
│   ├── 03_silver_curated/
│   ├── 04_gold_analytical/
│   └── _catalog_and_state/
│
└── [bao-cao, dac-ta-ky-thuat, kien-truc, slide-thuyet-trinh, tai-lieu-tham-khao, thao-luan]
```
