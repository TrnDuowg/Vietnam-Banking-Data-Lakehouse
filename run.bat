@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0"

if "%~1"=="" goto :help
if /i "%~1"=="help" goto :help
if /i "%~1"=="start-all" goto :start_all
if /i "%~1"=="stop-all" goto :stop_all
if /i "%~1"=="up" goto :up
if /i "%~1"=="down" goto :down
if /i "%~1"=="ps" goto :ps
if /i "%~1"=="airflow-init" goto :airflow_init
if /i "%~1"=="airflow-up" goto :airflow_up
if /i "%~1"=="airflow-down" goto :airflow_down
if /i "%~1"=="airflow-logs" goto :airflow_logs
if /i "%~1"=="init-mdm" goto :init_mdm
if /i "%~1"=="bronze-stamp" goto :bronze_stamp
if /i "%~1"=="silver-curate" goto :silver_curate
if /i "%~1"=="gold-build" goto :gold_build
if /i "%~1"=="news-curate" goto :news_curate
if /i "%~1"=="macro-sync" goto :macro_sync
if /i "%~1"=="event-study" goto :event_study
if /i "%~1"=="audit" goto :audit
if /i "%~1"=="query-sql" goto :query_sql
if /i "%~1"=="test" goto :test
if /i "%~1"=="serve-api" goto :serve_api
if /i "%~1"=="serve-frontend" goto :serve_frontend
if /i "%~1"=="serve-ops" goto :serve_ops
if /i "%~1"=="build-frontend" goto :build_frontend
if /i "%~1"=="build-ops" goto :build_ops

echo [ERROR] Lenh khong hop le: "%~1"
goto :help

:help
echo ======================================================================
echo    DA2 BANKING DATA LAKEHOUSE - BANG DIEU KHIEN WINDOWS (RUN.BAT)
echo ======================================================================
echo 0. Khoi dong nhanh toan he thong (One-Click 4 Ports):
echo    run.bat start-all      : Bat cung luc FastAPI (:8000), Terminal (:5173), Ops (:5174), Airflow (:8080)
echo    run.bat stop-all       : Dung cac dich vu va ha cum Docker Airflow
echo.
echo 1. Quan ly Ha tang Docker ^& Apache Airflow (:8080):
echo    run.bat up             : Khoi chay cum MinIO S3 + Iceberg Catalog
echo    run.bat down           : Dung cum ha tang Docker
echo    run.bat ps             : Kiem tra trang thai cac container
echo    run.bat airflow-init   : Khoi tao database Airflow ^& tao tai khoan admin
echo    run.bat airflow-up     : Bat cum Airflow Web UI cong 8080
echo    run.bat airflow-down   : Tat Airflow giai phong RAM
echo    run.bat airflow-logs   : Theo doi nhat ky Scheduler
echo.
echo 2. Chuoi Pipeline Medallion Lakehouse (5 Zones ^& 5 Schemas):
echo    run.bat init-mdm       : [CLI 01] Khoi tao 9 bang Master Data (mdm)
echo    run.bat bronze-stamp   : [CLI 02] Dong dau Metadata tang Bronze (bronze)
echo    run.bat silver-curate  : [CLI 03] Lam sach Silver ^& Quarantine (silver/quarantine)
echo    run.bat gold-build     : [CLI 04] Xay dung Star Schema ^& Feature Store (gold)
echo    run.bat news-curate    : [CLI 07] Phan loai tin tuc ^& xuat Gold News Signals
echo    run.bat macro-sync     : [CLI 08] Dong bo du lieu Vi mo ^& Yield Curve
echo    run.bat event-study    : [CLI 13] Tinh toan CAR [-2, +2] ^& Kiem dinh su kien tin tuc CMIS
echo    run.bat audit          : [CLI 05] Kiem toan toan dien 46 bang Parquet ^& 5 Schemas
echo    run.bat query-sql      : [CLI 06] Truy van mau bang gold.fact_camels_ratios (VCB)
echo.
echo 3. Kiem thu ^& Giao dien (Portals):
echo    run.bat test           : Chay kiem thu Pytest + TypeScript + Vitest
echo    run.bat serve-api      : Khoi chay FastAPI Serving Engine (:8000)
echo    run.bat serve-frontend : Khoi chay Web Terminal React 19 (:5173)
echo    run.bat serve-ops      : Khoi chay Web Ops Console React 19 (:5174)
echo    run.bat build-frontend : Bien dich Web Terminal
echo    run.bat build-ops      : Bien dich Web Ops Console
echo ======================================================================
exit /b 0

:start_all
echo [*] Dang khoi dong FastAPI Backend (:8000)...
start "DA2 FastAPI :8000" cmd /k "cd /d "%~dp0" && set ENABLE_OPS_PLANE=true && python -m uvicorn src.serving.api:app --host 127.0.0.1 --port 8000"
echo [*] Dang khoi dong Portal 1 - Quant Web Terminal (:5173)...
start "DA2 Web Terminal :5173" cmd /k "cd /d "%~dp0apps\web-terminal" && npm run dev -- --port 5173"
echo [*] Dang khoi dong Portal 2 - DataOps Console (:5174)...
start "DA2 Web Ops :5174" cmd /k "cd /d "%~dp0apps\web-ops" && npm run dev -- --port 5174"
echo [*] Dang khoi dong Apache Airflow Orchestrator (:8080)...
docker compose -f docker/docker-compose.yml --profile orchestration up -d
echo [+] Da kich hoat toan bo 4 he thong (:8000, :5173, :5174, :8080).
exit /b 0

:stop_all
echo [*] Dang ha cum Docker Airflow...
docker compose -f docker/docker-compose.yml --profile orchestration down
echo [*] Dang dung cac tien trinh phuc vu cuc bo...
taskkill /F /FI "WINDOWTITLE eq DA2 FastAPI*" >nul 2>&1
taskkill /F /FI "WINDOWTITLE eq DA2 Web Terminal*" >nul 2>&1
taskkill /F /FI "WINDOWTITLE eq DA2 Web Ops*" >nul 2>&1
echo [+] Hoan tat.
exit /b 0

:up
docker compose -f docker/docker-compose.yml --profile core up -d
exit /b %errorlevel%

:down
docker compose -f docker/docker-compose.yml down
exit /b %errorlevel%

:ps
docker compose -f docker/docker-compose.yml ps
exit /b %errorlevel%

:airflow_init
docker compose -f docker/docker-compose.yml --profile orchestration run --rm airflow-webserver airflow db migrate || exit /b 1
docker compose -f docker/docker-compose.yml --profile orchestration run --rm airflow-webserver airflow users create --username admin --firstname Admin --lastname Lakehouse --role Admin --email admin@example.com --password admin
docker compose -f docker/docker-compose.yml --profile orchestration run --rm airflow-webserver airflow pools set duckdb_writer_pool 1 "Single writer concurrency slot for DuckDB Lakehouse"
exit /b %errorlevel%

:airflow_up
docker compose -f docker/docker-compose.yml --profile orchestration up -d
exit /b %errorlevel%

:airflow_down
docker compose -f docker/docker-compose.yml --profile orchestration down
exit /b %errorlevel%

:airflow_logs
docker compose -f docker/docker-compose.yml --profile orchestration logs -f airflow-scheduler
exit /b %errorlevel%

:init_mdm
python apps/data_pipelines/cli_01_init_banking_mdm.py
exit /b %errorlevel%

:bronze_stamp
python apps/data_pipelines/cli_02_bronze_ingest_and_stamp.py
exit /b %errorlevel%

:silver_curate
python apps/data_pipelines/cli_03_silver_curate_all.py
exit /b %errorlevel%

:gold_build
python apps/data_pipelines/cli_04_gold_build_and_sync.py
exit /b %errorlevel%

:news_curate
python apps/data_pipelines/cli_07_curate_gold_news_signals.py
exit /b %errorlevel%

:macro_sync
python apps/data_pipelines/cli_08_macro_curate_and_sync.py
exit /b %errorlevel%

:event_study
echo [*] Dang chay Econometric Event Study Engine (CLI 13)...
python apps/data_pipelines/cli_13_event_study_cmis.py
exit /b %errorlevel%

:audit
python apps/data_pipelines/cli_05_forensic_lakehouse_audit.py
exit /b %errorlevel%

:query_sql
python apps/data_pipelines/cli_06_query_lakehouse_sql.py "SELECT * FROM gold.fact_camels_ratios WHERE symbol='VCB' LIMIT 5"
exit /b %errorlevel%

:test
python -m pytest tests/unit/test_architecture_and_naming_guard.py tests/unit/test_serving_api.py tests/unit/test_market_gap_resolver.py -v || exit /b 1
pushd apps\web-terminal
call npx tsc -b || (popd & exit /b 1)
call npx vitest run || (popd & exit /b 1)
popd
exit /b 0

:serve_api
python -m uvicorn src.serving.api:app --host 127.0.0.1 --port 8000 --reload
exit /b %errorlevel%

:serve_frontend
cd /d "%~dp0apps\web-terminal" && npm run dev -- --port 5173
exit /b %errorlevel%

:serve_ops
cd /d "%~dp0apps\web-ops" && npm run dev -- --port 5174
exit /b %errorlevel%

:build_frontend
cd /d "%~dp0apps\web-terminal" && npm run build
exit /b %errorlevel%

:build_ops
cd /d "%~dp0apps\web-ops" && npm run build
exit /b %errorlevel%
