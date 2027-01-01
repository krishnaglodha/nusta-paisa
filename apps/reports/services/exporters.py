import csv
import io

import openpyxl
from django.http import HttpResponse
from django.template.loader import render_to_string
from openpyxl.styles import Font, PatternFill
from weasyprint import HTML

from apps.core.models import CompanySettings


def _flatten_report_tables(report_data: dict) -> list[tuple[str, list[str], list[list]]]:
    """Convert any report dict into list of (sheet_title, headers, rows)."""
    kind = report_data.get("report", "")
    if kind == "GSTR-1":
        inv_headers = [
            "Invoice #",
            "Date",
            "Client",
            "GSTIN",
            "Place of Supply",
            "Currency",
            "FX Value",
            "Taxable (INR)",
            "CGST",
            "SGST",
            "IGST",
            "Total (INR)",
        ]

        def _rows(items):
            return [
                [
                    r["invoice_number"],
                    r["invoice_date"],
                    r["client_name"],
                    r["gstin"],
                    r["place_of_supply"],
                    r["currency"],
                    r["invoice_value_fx"],
                    r["taxable_inr"],
                    r["cgst_inr"],
                    r["sgst_inr"],
                    r["igst_inr"],
                    r["total_inr"],
                ]
                for r in items
            ]

        return [
            ("B2B", inv_headers, _rows(report_data["b2b"])),
            ("B2CL", inv_headers, _rows(report_data["b2cl"])),
            ("Exports", inv_headers, _rows(report_data["exports"])),
            (
                "B2CS",
                ["Place of Supply", "Taxable (INR)", "CGST", "SGST", "IGST"],
                [
                    [r["place_of_supply"], r["taxable_inr"], r["cgst_inr"], r["sgst_inr"], r["igst_inr"]]
                    for r in report_data["b2cs"]
                ],
            ),
            (
                "HSN Summary",
                ["HSN/SAC", "Qty", "Taxable (INR)", "CGST", "SGST", "IGST", "Total (INR)"],
                [
                    [
                        r["hsn_sac"],
                        r["quantity"],
                        r["taxable_inr"],
                        r["cgst_inr"],
                        r["sgst_inr"],
                        r["igst_inr"],
                        r["total_inr"],
                    ]
                    for r in report_data["hsn_summary"]
                ],
            ),
        ]
    if kind == "GSTR-3B":
        out = report_data["outward_supplies"]
        itc = report_data["eligible_itc"]
        net = report_data["net_tax_payable"]
        return [
            (
                "GSTR-3B Summary",
                ["Section", "Metric", "Amount (INR)"],
                [
                    ["3.1 Outward", "Taxable Value", out["taxable_value_inr"]],
                    ["3.1 Outward", "Zero-Rated Exports (LUT)", out["zero_rated_exports_inr"]],
                    ["3.1 Outward", "CGST", out["cgst_inr"]],
                    ["3.1 Outward", "SGST", out["sgst_inr"]],
                    ["3.1 Outward", "IGST", out["igst_inr"]],
                    ["3.1 Outward", "Total Output Tax", out["total_tax_inr"]],
                    ["4 Eligible ITC", "CGST", itc["cgst_inr"]],
                    ["4 Eligible ITC", "SGST", itc["sgst_inr"]],
                    ["4 Eligible ITC", "IGST", itc["igst_inr"]],
                    ["4 Eligible ITC", "Total ITC", itc["total_itc_inr"]],
                    ["Net Payable", "CGST", net["cgst_inr"]],
                    ["Net Payable", "SGST", net["sgst_inr"]],
                    ["Net Payable", "IGST", net["igst_inr"]],
                    ["Net Payable", "Total Net GST Payable", net["total_net_inr"]],
                ],
            )
        ]

    # Monthly / Quarterly
    s = report_data["summary"]
    return [
        ("Summary", ["Metric", "Value"], [[k.replace("_", " ").title(), v] for k, v in s.items()]),
        (
            "Currencies",
            ["Currency", "Invoices", "FX Total", "INR Total"],
            [[r["code"], r["count"], r["amount_fx"], r["amount_inr"]] for r in report_data["currency_breakdown"]],
        ),
        (
            "Invoices",
            ["Number", "Date", "Client", "Currency", "FX Total", "INR Total", "Status"],
            [
                [
                    r["number"],
                    r["date"],
                    r["client"],
                    r["currency"],
                    r["grand_total_fx"],
                    r["grand_total_inr"],
                    r["status"],
                ]
                for r in report_data["invoices"]
            ],
        ),
        (
            "Vendor Payments",
            ["Bill #", "Bill Date", "Vendor", "Total INR", "TDS INR", "Status"],
            [
                [r["bill_number"], r["bill_date"], r["vendor"], r["total_bill_inr"], r["tds_inr"], r["status"]]
                for r in report_data["vendor_payments"]
            ],
        ),
    ]


def export_report_csv(report_data: dict, filename: str) -> HttpResponse:
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = f'attachment; filename="{filename}.csv"'
    writer = csv.writer(resp)
    writer.writerow(
        [report_data.get("report", "Report"), f"{report_data.get('start_date')} to {report_data.get('end_date')}"]
    )
    for title, headers, rows in _flatten_report_tables(report_data):
        writer.writerow([])
        writer.writerow([f"--- {title} ---"])
        writer.writerow(headers)
        writer.writerows(rows)
    return resp


def export_report_xlsx(report_data: dict, filename: str) -> HttpResponse:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    header_fill = PatternFill(start_color="39C5C7", end_color="39C5C7", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")

    for title, headers, rows in _flatten_report_tables(report_data):
        ws = wb.create_sheet(title=title[:31])
        ws.append(headers)
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
        for row in rows:
            ws.append(row)
        for col in ws.columns:
            max_len = max((len(str(c.value or "")) for c in col), default=10)
            ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 42)

    buf = io.BytesIO()
    wb.save(buf)
    resp = HttpResponse(
        buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    resp["Content-Disposition"] = f'attachment; filename="{filename}.xlsx"'
    return resp


def export_report_pdf(report_data: dict, filename: str) -> HttpResponse:
    company = CompanySettings.load()
    sections = _flatten_report_tables(report_data)
    html_str = render_to_string(
        "reports/pdf/report.html",
        {"report": report_data, "sections": sections, "company": company},
    )
    pdf_bytes = HTML(string=html_str, base_url="/").write_pdf()
    resp = HttpResponse(pdf_bytes, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="{filename}.pdf"'
    return resp
