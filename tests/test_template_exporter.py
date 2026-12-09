"""Unit tests for TemplateExpenseExporter and corporate template mapping."""

import openpyxl
from pathlib import Path
from src.models import (
    InvoiceData, AuditReport, AuditStatus, DocumentType,
    ExpenseCategory, InvoiceItem, TravelMetadata
)
from src.template_exporter import TemplateExpenseExporter, infer_expense_category, normalize_currency


def test_infer_expense_category():
    # Explicit category
    inv1 = InvoiceData(
        document_type=DocumentType.COMMERCIAL_INVOICE,
        total_amount=100.0,
        expense_category=ExpenseCategory.FOOD
    )
    rep1 = AuditReport(file_path="", data=inv1, status=AuditStatus.APPROVED, audit_timestamp="")
    assert infer_expense_category(rep1) == "F"

    # THSR ticket inference
    inv2 = InvoiceData(
        document_type=DocumentType.THSR_TICKET,
        total_amount=1490.0
    )
    rep2 = AuditReport(file_path="", data=inv2, status=AuditStatus.APPROVED, audit_timestamp="")
    assert infer_expense_category(rep2) == "T"

    # Hotel keyword inference
    inv3 = InvoiceData(
        document_type=DocumentType.COMMERCIAL_INVOICE,
        seller_name="Hilton Hotel",
        total_amount=200.0
    )
    rep3 = AuditReport(file_path="", data=inv3, status=AuditStatus.APPROVED, audit_timestamp="")
    assert infer_expense_category(rep3) == "H"


def test_normalize_currency():
    assert normalize_currency("TWD") == "NT$"
    assert normalize_currency("NTD") == "NT$"
    assert normalize_currency("台幣") == "NT$"
    assert normalize_currency("RMB") == "RMB"
    assert normalize_currency("CNY") == "RMB"
    assert normalize_currency("THB") == "THB"
    assert normalize_currency("EUR") == "EUR"
    assert normalize_currency("USD") == "USD"
    assert normalize_currency("HKD") == "HKD"


def test_template_exporter_execution(tmp_path):
    template_path = Path("Template.xlsx")
    if not template_path.exists():
        return  # skip if running in environment without template

    reports = [
        AuditReport(
            file_path="sample_data/sample_china_vat_invoice.json",
            data=InvoiceData(
                document_type=DocumentType.COMMERCIAL_INVOICE,
                invoice_number="CN-882103",
                invoice_date="2026-08-18",
                seller_name="上海鼎泰豐",
                currency="RMB",
                total_amount=368.0,
                expense_category=ExpenseCategory.FOOD,
                purpose="上海商務餐敘",
                payment_method="Credit Card"
            ),
            status=AuditStatus.APPROVED,
            audit_timestamp="2026-08-18T12:00:00"
        ),
        AuditReport(
            file_path="sample_data/sample_thailand_grab.json",
            data=InvoiceData(
                document_type=DocumentType.TAXI_RECEIPT,
                invoice_number="GRB-TH-8271",
                invoice_date="2026-08-20",
                seller_name="GrabTaxi Thailand",
                currency="THB",
                total_amount=260.0,
                expense_category=ExpenseCategory.TRANSPORT,
                purpose="曼谷機場至客戶公司",
                payment_method="Credit Card"
            ),
            status=AuditStatus.APPROVED,
            audit_timestamp="2026-08-20T14:00:00"
        ),
        AuditReport(
            file_path="sample_data/sample_overseas_hotel.json",
            data=InvoiceData(
                document_type=DocumentType.COMMERCIAL_INVOICE,
                invoice_number="HTL-FRA-491",
                invoice_date="2026-08-25",
                seller_name="Frankfurt Hotel",
                currency="EUR",
                total_amount=145.0,
                expense_category=ExpenseCategory.HOTEL,
                purpose="法蘭克福住宿",
                payment_method="Credit Card"
            ),
            status=AuditStatus.APPROVED,
            audit_timestamp="2026-08-25T18:00:00"
        )
    ]

    out_file = tmp_path / "Filled_Report.xlsx"
    exporter = TemplateExpenseExporter(reports, template_path=template_path)
    result_path = exporter.export(out_file)

    assert result_path.exists()

    # Verify sheet contents
    wb = openpyxl.load_workbook(result_path, data_only=False)
    assert "Report" in wb.sheetnames
    assert "Rates" in wb.sheetnames
    assert "Calc" in wb.sheetnames
    assert "E category" in wb.sheetnames

    ws = wb["Report"]

    # Verify Days Travelling (Report!F3) & Boolean Rec't compatibility with Calc!J
    assert isinstance(ws["F3"].value, int) and ws["F3"].value >= 1
    assert ws.cell(row=13, column=6).value is True

    # Verify Row 13 (First item: China RMB 368)
    assert ws.cell(row=13, column=1).value == 1
    assert ws.cell(row=13, column=2).value == "2026/08/18"
    assert ws.cell(row=13, column=3).value == 368.0
    assert ws.cell(row=13, column=4).value == "RMB"
    assert ws.cell(row=13, column=7).value == "上海商務餐敘"
    assert ws.cell(row=13, column=8).value == "F"
    assert ws.cell(row=13, column=9).value == "上海鼎泰豐"
    # Column 10 (J) formula must still be preserved and include all 5 currencies ($E$9 THB)
    formula_j13 = str(ws.cell(row=13, column=10).value)
    assert formula_j13.startswith("=")
    assert "D13" in formula_j13
    assert "$E$9" in formula_j13

    # Verify Row 14 (Second item: Grab THB 260)
    assert ws.cell(row=14, column=1).value == 2
    assert ws.cell(row=14, column=3).value == 260.0
    assert ws.cell(row=14, column=4).value == "THB"
    assert ws.cell(row=14, column=8).value == "T"
    assert "$E$9" in str(ws.cell(row=14, column=10).value)

    # Verify Row 15 (Third item: Hotel EUR 145)
    assert ws.cell(row=15, column=1).value == 3
    assert ws.cell(row=15, column=3).value == 145.0
    assert ws.cell(row=15, column=4).value == "EUR"
    assert ws.cell(row=15, column=8).value == "H"
    assert "$E$9" in str(ws.cell(row=15, column=10).value)


def test_template_exporter_uses_trip_day1_bot_rates_and_preserves_company_formulas(tmp_path, monkeypatch):
    """Day-1 BOT cash_sell rates go into F5:F9; A3 gets '<user> employed by <company>'; F3 gets days; C8/C10 & other sheets stay untouched."""
    from unittest.mock import patch
    from src.services.fx_service import fx_service

    monkeypatch.setenv("COMPANY_ENGLISH_NAME", "Test Corp Ltd.")

    # Build a minimal company-like template workbook with C8/C10/G8 + other sheets
    tpl_path = tmp_path / "blank_company_template.xlsx"
    wb_tpl = openpyxl.Workbook()
    ws_rep = wb_tpl.active
    ws_rep.title = "Report"
    ws_rep["A3"] = "Original Staff employed by Test Corp Ltd."
    ws_rep["G8"] = "台灣銀行"
    ws_rep["C5"] = "=SUM(J13:J85)"
    ws_rep["C8"] = "=Rates!C33"
    ws_rep["C10"] = "=C5+C8-C9"
    ws_rates = wb_tpl.create_sheet("Rates")
    ws_rates["C18"] = "=Report!F3"
    ws_calc = wb_tpl.create_sheet("Calc")
    ws_calc["D1"] = "=ROUND(SUM(D4:D121),0)"
    wb_tpl.save(tpl_path)

    reports = [
        AuditReport(
            file_path="receipt_usd.jpg",
            data=InvoiceData(
                document_type=DocumentType.COMMERCIAL_INVOICE,
                invoice_number="INV-DAY1-001",
                invoice_date="2026-10-03",
                seller_name="US Hilton Hotel",
                currency="USD",
                total_amount=250.0,
                expense_category=ExpenseCategory.HOTEL,
                purpose="美國客戶拜訪住宿",
                payment_method="Company Card",
            ),
            status=AuditStatus.APPROVED,
            audit_timestamp="2026-10-03T10:00:00",
        ),
        AuditReport(
            file_path="receipt_cash.jpg",
            data=InvoiceData(
                document_type=DocumentType.TAXI_RECEIPT,
                invoice_number="TX-CASH-002",
                invoice_date="2026-10-04",
                seller_name="City Taxi",
                currency="USD",
                total_amount=40.0,
                expense_category=ExpenseCategory.TRANSPORT,
                purpose="市區交通",
                payment_method="現金",
            ),
            status=AuditStatus.APPROVED,
            audit_timestamp="2026-10-04T12:00:00",
        ),
    ]
    trip_meta = {
        "trip_code": "TRIP-202610-001",
        "title": "美國出差",
        "applicant_name": "林專員",
        "start_date": "2026-10-01",
        "end_date": "2026-10-05",
        "advance_payment": 10000.0,
    }
    mock_day1_rates = {"EUR": 35.12, "HKD": 4.11, "RMB": 4.52, "USD": 32.05, "THB": 0.95}
    seen_targets = []

    def _fake_rate_lookup(curr, target_date=None, rate_type="spot_sell"):
        seen_targets.append((curr, target_date, rate_type))
        return {"rate": mock_day1_rates.get(curr, 1.0), "rate_date": target_date}

    out_path = tmp_path / "Company_Report_Out.xlsx"
    with patch.object(fx_service, "get_rate_for_date", side_effect=_fake_rate_lookup):
        TemplateExpenseExporter(reports, template_path=tpl_path, trip_meta=trip_meta).export(out_path)

    assert all(dt == "2026-10-01" and rtype == "cash_sell" for _, dt, rtype in seen_targets)
    wb_out = openpyxl.load_workbook(out_path, data_only=False)
    ws_out = wb_out["Report"]

    # A3 = "<User> employed by <Company>"
    assert ws_out["A3"].value == "林專員 employed by Test Corp Ltd."
    # F3 = trip duration (Oct 1 .. Oct 5 = 5 days)
    assert ws_out["F3"].value == 5
    # F5:F9 populated with Day-1 BOT cash_sell rates; G8 untouched
    assert ws_out["F5"].value == 35.12
    assert ws_out["F6"].value == 4.11
    assert ws_out["F7"].value == 4.52
    assert ws_out["F8"].value == 32.05
    assert ws_out["F9"].value == 0.95
    assert ws_out["G8"].value == "台灣銀行"

    # Original top summary formulas on C8 and C10 preserved
    assert ws_out["C8"].value == "=Rates!C33"
    assert ws_out["C10"].value == "=C5+C8-C9"

    # B13..J14 row columns mapped accurately & E strictly normalized to Cash/Credit Card
    assert ws_out["A13"].value == 1
    assert ws_out["B13"].value == "2026/10/03"
    assert ws_out["C13"].value == 250.0
    assert ws_out["D13"].value == "USD"
    assert ws_out["E13"].value == "Credit Card"
    assert ws_out["E14"].value == "Cash"
    assert ws_out["F13"].value is True
    assert ws_out["G13"].value == "美國客戶拜訪住宿"
    assert ws_out["H13"].value == "H"
    assert ws_out["I13"].value == "US Hilton Hotel"
    assert "$F$8" in str(ws_out["J13"].value)
    assert "$F$9" in str(ws_out["J13"].value)

    # Other sheets untouched for normal-sized trips
    assert wb_out["Rates"]["C18"].value == "=Report!F3"
    assert wb_out["Calc"]["D1"].value == "=ROUND(SUM(D4:D121),0)"


def test_template_exporter_25_mock_records_into_template(tmp_path):
    """Exporting 25 multi-currency mock items maps B13:J37 cleanly with Cash/Credit Card."""
    tpl_path = Path("Template.xlsx")
    if not tpl_path.exists():
        return

    currencies = ["EUR", "HKD", "RMB", "USD", "THB", "NT$"]
    cats = [
        ExpenseCategory.FOOD,
        ExpenseCategory.HOTEL,
        ExpenseCategory.TRANSPORT,
        ExpenseCategory.INSURANCE,
        ExpenseCategory.SOCIAL,
        ExpenseCategory.EXTRA,
    ]
    reports = []
    for i in range(25):
        reports.append(
            AuditReport(
                file_path=f"mock_receipt_{i+1:02d}.jpg",
                data=InvoiceData(
                    document_type=DocumentType.COMMERCIAL_INVOICE,
                    invoice_number=f"MOCK25-{i+1:03d}",
                    invoice_date=f"2026-11-{(i % 9) + 10:02d}",
                    seller_name=f"Vendor #{i+1}",
                    currency=currencies[i % len(currencies)],
                    total_amount=float(100 + i * 25),
                    expense_category=cats[i % len(cats)],
                    purpose=f"出差測試項目 #{i+1}",
                    payment_method="Cash" if i % 3 == 0 else "Credit Card",
                ),
                status=AuditStatus.APPROVED,
                audit_timestamp="2026-11-10T10:00:00",
            )
        )

    out_path = tmp_path / "Mock_25_Report.xlsx"
    trip_meta = {
        "trip_code": "TRIP-202611-025",
        "title": "25筆模擬報銷測試",
        "applicant_name": "林專員",
        "start_date": "2026-11-10",
        "end_date": "2026-11-18",
    }
    TemplateExpenseExporter(
        reports,
        template_path=tpl_path,
        trip_meta=trip_meta,
        applicant_name="林專員",
    ).export(out_path)

    wb = openpyxl.load_workbook(out_path, data_only=False)
    ws = wb["Report"]
    assert ws["F3"].value == 9
    assert "林專員 employed by" in str(ws["A3"].value)
    for row in range(13, 38):
        assert ws.cell(row=row, column=1).value == row - 12
        assert ws.cell(row=row, column=5).value in ("Cash", "Credit Card")
        assert "$E$9" in str(ws.cell(row=row, column=10).value)
