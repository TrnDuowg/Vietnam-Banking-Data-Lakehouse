"""Trang 5: Hàng Đợi Hậu Kiểm & Gán Tay Metadata PDF (Slice 6 - HITL Curation).

Tuân thủ:
- Taste Skill: Dark-Tech Slate Aesthetic, Density 9/10, Anti-Slop Discipline.
- Zero-Lock Contention: timeout=60.0 & PRAGMA busy_timeout=60000.
- Browser Security Defense: Hỗ trợ Embedded PDF Viewer nhúng base64 + Textbox Copy Windows Explorer.
- Safe Execution: Mở tệp trực tiếp qua os.startfile trên Windows.
"""

import os
import sys
import json
import base64
import math
import streamlit as st
import pandas as pd
from typing import Dict, Any, List

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
SQLITE_DB = os.path.join(PROJECT_ROOT, "data", "_catalog_and_state", "operational_db", "banking_database.sqlite")

from src.serving.components.curation_data import (
    load_curation_queue_stats,
    load_curation_queue,
    count_curation_queue,
    load_filing_pages_text,
    batch_approve_procedural_notices,
    classify_filing_category
)
from src.layer2_silver_curation.filings_ocr.pdf_text_extractor import apply_filing_manual_override
from src.serving.components.data_loader import ALL_BANK_SYMBOLS


def render_curation_page():
    """Render giao diện Phân hệ Hậu kiểm & Gán tay Curation Queue."""
    st.markdown(
        """
        <div class="section-banner">
            <div>
                <div class="section-code">DATAOPS HITL // CURATION QUEUE</div>
                <div class="section-heading">HÀNG ĐỢI HẬU KIỂM & GÁN TAY METADATA PDF (HUMAN-IN-THE-LOOP)</div>
            </div>
            <div style="font-family: 'Fira Code', monospace; font-size: 0.75rem; color: #64748B;">
                SESSION 2 SCANNED PDF RECOVERY • ZERO-LOSS QUALITY BAR
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )

    # 1. TELEMETRY RACK: THỐNG KÊ TRẠNG THÁI KIỂM DUYỆT
    stats = load_curation_queue_stats(SQLITE_DB)
    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        st.metric("TỔNG HỒ SƠ SUMMARY", f"{stats['total']:,}")
    with c2:
        st.metric("TỰ ĐỘNG XÁC NHẬN", f"{stats['AUTO_VERIFIED']:,}", delta="Auto Clean")
    with c3:
        st.metric("NGHI VẤN CẦN DUYỆT", f"{stats['NEEDS_REVIEW']:,}", delta="Flagged", delta_color="inverse")
    with c4:
        st.metric("ĐÃ GÁN TAY (OVERRIDE)", f"{stats['MANUALLY_OVERRIDDEN']:,}", delta="Immutable")
    with c5:
        st.metric("TỪ CHỐI / HỦY (REJECTED)", f"{stats['REJECTED']:,}")

    st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)

    # 2. BỘ LỌC TÌM KIẾM 4 CỘT
    f_col1, f_col2, f_col3, f_col4 = st.columns([1.2, 1.2, 2.0, 1.6])
    with f_col1:
        status_options = ["NEEDS_REVIEW", "MANUALLY_OVERRIDDEN", "AUTO_VERIFIED", "REJECTED", "TẤT CẢ"]
        selected_status = st.selectbox("LỌC THEO TRẠNG THÁI:", options=status_options, index=0)

    with f_col2:
        bank_filter_options = ["TẤT CẢ"] + ALL_BANK_SYMBOLS
        selected_bank = st.selectbox("LỌC THEO NGÂN HÀNG:", options=bank_filter_options, index=0)

    with f_col3:
        category_options = {
            "TẤT CẢ": "TẤT CẢ PHÂN LOẠI",
            "RESOLUTION": "🎯 NGHỊ QUYẾT ĐHĐCĐ (ƯU TIÊN GÁN TAY)",
            "MATERIALS": "📑 TÀI LIỆU HỌP PHỤ TRỢ (TỜ TRÌNH/BÁO CÁO)",
            "PROCEDURAL": "📨 THÔNG BÁO THỦ TỤC (LINK/HOÃN/MỜI)"
        }
        selected_category = st.selectbox(
            "PHÂN LOẠI TỆP:",
            options=list(category_options.keys()),
            format_func=lambda k: category_options[k],
            index=0
        )

    with f_col4:
        search_kw = st.text_input("TÌM KIẾM THEO TÊN:", placeholder="vd: nq_dhdcd, bid...").strip().lower()

    # 2.5 PHÂN TRANG (PAGINATION CONTROLS)
    total_matched = count_curation_queue(
        SQLITE_DB,
        status=selected_status,
        symbol=selected_bank,
        category=selected_category
    )

    p_col1, p_col2, p_col3 = st.columns([1.5, 1.5, 3.0])
    with p_col1:
        page_size_options = [50, 100, 200, 500]
        selected_page_size = st.selectbox("SỐ HỒ SƠ / TRANG:", options=page_size_options, index=1)

    total_pages_count = max(1, math.ceil(total_matched / selected_page_size))

    with p_col2:
        current_page = st.number_input("TRANG:", min_value=1, max_value=total_pages_count, value=1, step=1)

    offset = (current_page - 1) * selected_page_size
    start_rec = min(total_matched, offset + 1) if total_matched > 0 else 0
    end_rec = min(total_matched, offset + selected_page_size)

    with p_col3:
        st.markdown(
            f"""
            <div style="font-family: 'Fira Code', monospace; font-size: 0.78rem; color: #94A3B8; margin-top: 32px; text-align: right;">
                HIỂN THỊ: <b style="color: #38BDF8;">{start_rec:,} - {end_rec:,}</b> / TỔNG SỐ <b style="color: #F8FAFC;">{total_matched:,}</b> HỒ SƠ (TRANG {current_page}/{total_pages_count})
            </div>
            """,
            unsafe_allow_html=True
        )

    # Truy vấn dữ liệu hàng đợi phân trang
    df_queue = load_curation_queue(
        SQLITE_DB,
        status=selected_status,
        symbol=selected_bank,
        category=selected_category,
        limit=selected_page_size,
        offset=offset
    )

    if search_kw and not df_queue.empty:
        mask = (
            df_queue["file_name"].str.lower().str.contains(search_kw, na=False) |
            df_queue["file_id"].str.lower().str.contains(search_kw, na=False)
        )
        df_queue = df_queue[mask]

    # BATCH ACTION BANNER CHO THÔNG BÁO THỦ TỤC HÀNH CHÍNH
    if selected_status in ("NEEDS_REVIEW", "TẤT CẢ"):
        proc_in_queue = df_queue[df_queue["category"] == "PROCEDURAL"] if "category" in df_queue.columns else pd.DataFrame()
        proc_cnt = len(proc_in_queue)
        if proc_cnt > 0:
            st.markdown(
                f"""
                <div style="background: #111C2E; border: 1px dashed #38BDF8; border-radius: 4px; padding: 10px 14px; margin-top: 8px; margin-bottom: 12px; display: flex; justify-content: space-between; align-items: center;">
                    <div>
                        <span style="font-family: 'Fira Code', monospace; font-size: 0.78rem; font-weight: 700; color: #38BDF8;">⚡ TÁC VỤ DUYỆT NHANH HÀNG ĐỢI:</span>
                        <span style="font-size: 0.76rem; color: #94A3B8; margin-left: 8px;">Phát hiện <b>{proc_cnt}</b> thông báo thủ tục (Link, Thư mời, Hoãn họp) không chứa chỉ tiêu LNTT.</span>
                    </div>
                </div>
                """,
                unsafe_allow_html=True
            )
            b_c1, b_c2 = st.columns([2.5, 3.5])
            with b_c1:
                if st.button(f"⚡ DUYỆT TỰ ĐỘNG {proc_cnt} THÔNG BÁO THỦ TỤC -> AUTO_VERIFIED", key="btn_batch_approve_proc"):
                    approved_n = batch_approve_procedural_notices(SQLITE_DB, operator_name="Kiểm duyệt viên")
                    st.toast(f"Đã duyệt tự động thành công {approved_n} thông báo thủ tục!", icon="✅")
                    st.rerun()

    st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)

    if df_queue.empty:
        st.info(f"✨ Không có hồ sơ nào khớp với bộ lọc '{selected_status}' (Phân loại: '{selected_category}') cho ngân hàng '{selected_bank}'.")
        return

    # 3. DANH SÁCH LỰA CHỌN TỆP ĐỂ HẬU KIỂM
    category_icons = {
        "RESOLUTION": "🎯 [NGHỊ QUYẾT]",
        "MATERIALS": "📑 [TÀI LIỆU]",
        "PROCEDURAL": "📨 [THỦ TỤC]",
        "OTHER": "📄 [HỒ SƠ]"
    }
    queue_display_options = []
    for _, row in df_queue.iterrows():
        flags_str = ""
        if row["flag_reasons"]:
            try:
                flags_list = json.loads(row["flag_reasons"])
                flags_str = " | CỜ: " + ", ".join(flags_list)
            except Exception:
                flags_str = f" | {row['flag_reasons']}"
        cat_badge = category_icons.get(row.get("category", "OTHER"), "📄")
        opt_label = f"{cat_badge} [{row['symbol']} - {row['fiscal_year']}] {row['file_name'][:40]}... ({row['verification_status']}{flags_str})"
        queue_display_options.append((row["file_id"], opt_label))

    file_id_map = {label: fid for fid, label in queue_display_options}
    selected_label = st.selectbox(
        "CHỌN HỒ SƠ ĐANG HẬU KIỂM TỪ HÀNG ĐỢI:",
        options=[lbl for _, lbl in queue_display_options],
        key="selected_curation_file"
    )
    selected_file_id = file_id_map[selected_label]
    target_row = df_queue[df_queue["file_id"] == selected_file_id].iloc[0]

    st.markdown("---")

    # 4. KHU VỰC THAO TÁC HẬU KIỂM 2 CỘT
    col_left, col_right = st.columns([1.1, 0.9])

    # ----------------------------------------------------
    # CỘT TRÁI: XEM TRƯỚC VĂN BẢN & BẰNG CHỨNG GỐC
    # ----------------------------------------------------
    with col_left:
        st.markdown(
            f"""
            <div style="background: #0D131F; border: 1px solid #1E293B; border-radius: 4px; padding: 12px; margin-bottom: 12px;">
                <div style="display: flex; justify-content: space-between; align-items: center;">
                    <span style="font-family: 'Fira Code', monospace; font-size: 0.8rem; font-weight: 700; color: #38BDF8;">
                        // HỒ SƠ: {target_row['symbol']} - NĂM {target_row['fiscal_year']} ({target_row['doc_type']})
                    </span>
                    <span style="font-family: 'Fira Code', monospace; font-size: 0.68rem; padding: 2px 6px; border-radius: 3px; background: #162035; color: #38BDF8; border: 1px solid #1E293B;">
                        {target_row.get('category', 'OTHER')}
                    </span>
                </div>
                <div style="font-family: 'Fira Code', monospace; font-size: 0.72rem; color: #94A3B8; margin-top: 4px;">
                    FILE ID: <b style="color: #F8FAFC;">{target_row['file_id']}</b> | TỔNG SỐ TRANG: <b style="color: #F8FAFC;">{target_row['total_pages']}</b>
                </div>
            </div>
            """,
            unsafe_allow_html=True
        )

        file_path = target_row["file_path"] or ""

        # PHÒNG VỆ 1: Text box copy đường dẫn Windows Explorer
        st.markdown("<div style='font-family: Fira Code; font-size: 0.72rem; color: #64748B;'>// ĐƯỜNG DẪN TỆP NỘI BỘ (COPY ĐỂ MỞ WINDOWS EXPLORER):</div>", unsafe_allow_html=True)
        st.code(file_path, language="text")

        # Nút mở trực tiếp hệ điều hành (chỉ khả dụng khi chạy localhost trên Windows)
        btn_c1, btn_c2 = st.columns([1, 1])
        with btn_c1:
            if st.button("🚀 MỞ BẰNG VIEWER HỆ ĐIỀU HÀNH", key=f"btn_open_{selected_file_id}"):
                if os.path.exists(file_path):
                    try:
                        os.startfile(file_path)
                        st.toast("Đã gửi lệnh mở file tới Windows Viewer!", icon="📂")
                    except Exception as err:
                        st.error(f"Lỗi mở file: {err}")
                else:
                    st.warning("Tệp không tồn tại tại đường dẫn cục bộ trên ổ đĩa.")

        with btn_c2:
            show_embed = st.checkbox("👁️ NHÚNG PDF TRỰC TIẾP", value=True, key=f"embed_chk_{selected_file_id}")

        # PHÒNG VỆ 2: Embedded PDF Viewer
        if show_embed:
            if os.path.exists(file_path):
                try:
                    file_size = os.path.getsize(file_path)
                    if file_size < 25 * 1024 * 1024:  # Giới hạn 25MB để tránh lag trình duyệt
                        with open(file_path, "rb") as f:
                            b64_pdf = base64.b64encode(f.read()).decode("utf-8")
                        pdf_display = (
                            f'<iframe src="data:application/pdf;base64,{b64_pdf}" '
                            f'width="100%" height="450px" type="application/pdf" '
                            f'style="border: 1px solid #1E293B; border-radius: 4px; margin-top: 8px;"></iframe>'
                        )
                        st.markdown(pdf_display, unsafe_allow_html=True)
                    else:
                        st.info(f"Tệp quá lớn ({file_size / (1024*1024):.1f} MB) để nhúng trực tiếp. Vui lòng bấm nút mở bằng OS Viewer.")
                except Exception as exc:
                    st.warning(f"Không thể nhúng PDF trực tiếp: {exc}")
            else:
                st.warning("⚠️ Không tìm thấy tệp PDF trên đường dẫn máy chủ.")

        # Extracted OCR text tabs
        pages_content = load_filing_pages_text(SQLITE_DB, selected_file_id)
        if pages_content:
            st.markdown("<div style='font-family: Fira Code; font-size: 0.72rem; color: #64748B; margin-top: 10px;'>// NỘI DUNG VĂN BẢN ĐÃ TRÍCH XUẤT (OCR / FAST-PATH):</div>", unsafe_allow_html=True)
            tabs = st.tabs([f"Trang {p['page_number']}" for p in pages_content[:15]])
            for idx, tab in enumerate(tabs):
                with tab:
                    p_info = pages_content[idx]
                    st.caption(f"Chế độ: {p_info['extraction_mode']} • Độ tin cậy OCR: {p_info['ocr_confidence_avg']:.2f} • Số ký tự: {p_info['char_count']}")
                    st.text_area(
                        "Văn bản bóc tách:",
                        value=p_info["page_text"],
                        height=240,
                        key=f"ocr_txt_{selected_file_id}_{p_info['page_number']}",
                        disabled=True
                    )
        else:
            st.caption("Chưa có nội dung từng trang được lưu cho tệp này.")

    # ----------------------------------------------------
    # CỘT PHẢI: FORM GÁN TAY & GHI ĐÈ METADATA (HITL FORM)
    # ----------------------------------------------------
    with col_right:
        st.markdown(
            """
            <div style="background: #0D131F; border: 1px solid #1E293B; border-radius: 4px; padding: 12px; margin-bottom: 12px;">
                <div style="font-family: 'Fira Code', monospace; font-size: 0.8rem; font-weight: 700; color: #F59E0B;">
                    // THÔNG TIN NGHI VẤN & GHI ĐÈ METADATA
                </div>
                <div style="font-family: 'Fira Code', monospace; font-size: 0.72rem; color: #94A3B8; margin-top: 4px;">
                    CÁC SỐ LIỆU ĐƯỢC LƯU SẼ VĨNH VIỄN BẢO VỆ KHỎI PIPELINE TỰ ĐỘNG
                </div>
            </div>
            """,
            unsafe_allow_html=True
        )

        # Hiển thị các cờ nghi vấn hiện tại
        flags_raw = target_row["flag_reasons"]
        if flags_raw:
            try:
                flags_list = json.loads(flags_raw)
                st.markdown("<div style='font-size: 0.75rem; font-weight: 600; color: #F59E0B; margin-bottom: 4px;'>CỜ CẢNH BÁO PHÁT HIỆN:</div>", unsafe_allow_html=True)
                for flg in flags_list:
                    st.markdown(f"<span style='background: #3B1C10; color: #F59E0B; border: 1px solid #78350F; padding: 2px 6px; border-radius: 3px; font-size: 0.72rem; font-family: monospace; margin-right: 4px;'>⚠️ {flg}</span>", unsafe_allow_html=True)

                if any("AMBIGUOUS_DIGIT" in f for f in flags_list):
                    st.warning("🔍 CẢNH BÁO SỐ MỜ: Con số chỉ tiêu chứa ký tự nhạy cảm (3, 8, 5, 6, 9, 0) có độ tin cậy OCR thấp. Vui lòng đối chiếu kỹ trang PDF gốc trước khi duyệt!")
                if any("MAGNITUDE_1000X" in f for f in flags_list):
                    st.error("🚨 CẢNH BÁO LỆCH QUY MÔ 1.000 LẦN: Nghi vấn nhầm dấu phân cách nghìn/thập phân hoặc nhầm đơn vị triệu/tỷ đồng. Vui lòng kiểm tra lại đơn vị tính!")
            except Exception:
                st.caption(f"Cờ: {flags_raw}")

        st.markdown("<div style='height: 8px;'></div>", unsafe_allow_html=True)

        # Thông tin trích xuất thô
        raw_pbt = target_row["raw_profit_before_tax_target"] or target_row["profit_before_tax_target"]
        raw_div = target_row["raw_dividend_cash_rate"] or target_row["dividend_cash_rate"]

        st.markdown(
            f"""
            <div style="font-size: 0.72rem; color: #64748B; font-family: 'Fira Code', monospace; margin-bottom: 8px;">
                • SỐ LIỆU RAW BAN ĐẦU: LNTT: <b style="color: #F8FAFC;">{raw_pbt if raw_pbt is not None else 'N/A'}</b> | CỔ TỨC: <b style="color: #F8FAFC;">{raw_div if raw_div is not None else 'N/A'}%</b>
            </div>
            """,
            unsafe_allow_html=True
        )

        # Form gán tay
        with st.form(key=f"curation_form_{selected_file_id}"):
            new_status = st.selectbox(
                "TRẠNG THÁI KIỂM DUYỆT:",
                options=["MANUALLY_OVERRIDDEN", "AUTO_VERIFIED", "REJECTED"],
                index=0
            )

            pbt_val = float(target_row["profit_before_tax_target"]) if target_row["profit_before_tax_target"] is not None else 0.0
            new_pbt = st.number_input(
                "KẾ HOẠCH LNTT (TỶ ĐỒNG):",
                value=pbt_val,
                step=100.0,
                format="%.1f",
                help="Nhập 0 nếu văn bản không giao chỉ tiêu này"
            )

            div_cash_val = float(target_row["dividend_cash_rate"]) if target_row["dividend_cash_rate"] is not None else 0.0
            new_div_cash = st.number_input(
                "CỔ TỨC TIỀN MẶT (%):",
                value=div_cash_val,
                step=1.0,
                format="%.1f"
            )

            div_stock_val = float(target_row["dividend_stock_rate"]) if target_row["dividend_stock_rate"] is not None else 0.0
            new_div_stock = st.number_input(
                "CỔ TỨC CỔ PHIẾU (%):",
                value=div_stock_val,
                step=1.0,
                format="%.1f"
            )

            auditor_val = target_row["auditor_name"] or ""
            new_auditor = st.text_input(
                "HÃNG KIỂM TOÁN:",
                value=auditor_val,
                placeholder="PwC, KPMG, EY, Deloitte, v.v."
            )

            evidence_ref = st.text_input(
                "VỊ TRÍ / TRANG BẰNG CHỨNG (*BẮT BUỘC):",
                value=target_row["evidence_page_ref"] or "",
                placeholder="vd: Trang 3, Mục IV.1 Kế hoạch LNTT"
            )

            notes = st.text_area(
                "GHI CHÚ HẬU KIỂM:",
                value=target_row["manual_notes"] or "",
                placeholder="Mô tả lý do sửa đổi hoặc chi tiết ngữ cảnh văn bản...",
                height=80
            )

            reviewer = st.text_input(
                "NGƯỜI KIỂM DUYỆT:",
                value=target_row["overridden_by"] or "Chuyên viên Phân tích"
            )

            submit_btn = st.form_submit_button("💾 LƯU & GHI ĐÈ METADATA (COMMIT OVERRIDE)")

            if submit_btn:
                if new_status == "MANUALLY_OVERRIDDEN" and not evidence_ref.strip():
                    st.error("❌ Bắt buộc phải điền 'Vị trí / Trang bằng chứng' khi thực hiện gán tay!")
                else:
                    success = apply_filing_manual_override(
                        db_path=SQLITE_DB,
                        file_id=selected_file_id,
                        profit_before_tax_target=new_pbt if new_pbt > 0 else None,
                        dividend_cash_rate=new_div_cash if new_div_cash > 0 else None,
                        dividend_stock_rate=new_div_stock if new_div_stock > 0 else None,
                        auditor_name=new_auditor.strip() if new_auditor.strip() else None,
                        evidence_page_ref=evidence_ref.strip(),
                        manual_notes=notes.strip(),
                        overridden_by=reviewer.strip(),
                        verification_status=new_status
                    )

                    if success:
                        st.success("✅ Đã ghi đè metadata thành công! Pipeline tự động sẽ không bao giờ can thiệp vào tệp này.")
                        st.rerun()
                    else:
                        st.error("❌ Không thể cập nhật CSDL. Vui lòng kiểm tra file database có bị khóa không.")
