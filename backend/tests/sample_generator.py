"""Generates real sample invoice files across PDF, Scanned PDF, JPG, PNG, DOCX, handwritten, and corrupted formats."""

from pathlib import Path
from typing import Dict

from docx import Document as DocxDocument
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas


def _create_text_pdf(path: Path, lines: list[str]) -> Path:
    c = canvas.Canvas(str(path), pagesize=letter)
    y = 750
    c.setFont("Helvetica", 11)
    for line in lines:
        c.drawString(50, y, line)
        y -= 18
    c.save()
    return path


def _create_invoice_image(path: Path, lines: list[str], fmt: str = "PNG", messy: bool = False) -> Path:
    img = Image.new("RGB", (900, 700), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 20 if not messy else 22)
    except Exception:
        font = ImageFont.load_default()

    y = 40
    for idx, line in enumerate(lines):
        x = 45 + ((idx % 3) * 4 if messy else 0)
        draw.text((x, y), line, fill=(20, 20, 40) if not messy else (35, 35, 90), font=font)
        y += 32

    if fmt.upper() in {"JPG", "JPEG"}:
        img.save(str(path), format="JPEG", quality=92)
    else:
        img.save(str(path), format="PNG")
    return path


def _create_scanned_pdf_from_image(image_path: Path, pdf_path: Path) -> Path:
    with Image.open(image_path) as img:
        img.convert("RGB").save(str(pdf_path), "PDF", resolution=150.0)
    return pdf_path


def _create_docx_invoice(path: Path) -> Path:
    doc = DocxDocument()
    doc.add_heading("TAX INVOICE", level=1)
    doc.add_paragraph("Vendor Name: Apex Cloud Services Pvt Ltd")
    doc.add_paragraph("Vendor Address: Bengaluru, Karnataka")
    doc.add_paragraph("Invoice Number: AC-2026-088")
    doc.add_paragraph("Invoice Date: 2026-12-05")
    doc.add_paragraph("Customer PO: PO-9921")

    table = doc.add_table(rows=3, cols=5)
    headers = ["Item Description", "Qty", "Unit Price", "Taxable Amount", "Line Total"]
    for i, h in enumerate(headers):
        table.rows[0].cells[i].text = h

    row1 = ["Cloud Hosting Plan", "2", "15000", "30000", "30000"]
    for i, val in enumerate(row1):
        table.rows[1].cells[i].text = val

    row2 = ["Managed DB Addon", "1", "10000", "10000", "10000"]
    for i, val in enumerate(row2):
        table.rows[2].cells[i].text = val

    doc.add_paragraph("Subtotal: 40000")
    doc.add_paragraph("CGST 9%: 3600")
    doc.add_paragraph("SGST 9%: 3600")
    doc.add_paragraph("Total Tax: 7200")
    doc.add_paragraph("Grand Total: 47200 INR")
    doc.save(str(path))
    return path


def generate_all_sample_invoices(output_dir: Path) -> Dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    samples: Dict[str, Path] = {}

    # 1. Normal text-based PDF
    samples["text_pdf"] = _create_text_pdf(
        output_dir / "01_normal_invoice.pdf",
        [
            "ABC Technologies",
            "Hyderabad, Telangana",
            "Invoice Number: INV-1001",
            "Invoice Date: 2026-12-07",
            "Customer PO: PO-5001",
            "Item: Laptop | Qty: 2 | Unit Price: 50000 | Taxable: 100000 | Total: 100000",
            "Item: USB-C Dock | Qty: 1 | Unit Price: 5000 | Taxable: 5000 | Total: 5000",
            "Subtotal: 105000",
            "CGST 9%: 9450",
            "SGST 9%: 9450",
            "Total Tax: 18900",
            "Grand Total: 123900 INR",
        ],
    )

    # 2. Scanned PDF (image-only PDF)
    scan_img = _create_invoice_image(
        output_dir / "_tmp_scan.png",
        [
            "NORTHSTAR LOGISTICS",
            "Mumbai, Maharashtra",
            "Invoice No: NSL-402",
            "Date: 2026-12-01",
            "PO Number: PO-7740",
            "Freight Service  Qty: 3  Rate: 4000  Total: 12000",
            "Subtotal: 12000",
            "IGST 18%: 2160",
            "Grand Total: 14160 INR",
        ],
        fmt="PNG",
    )
    samples["scanned_pdf"] = _create_scanned_pdf_from_image(scan_img, output_dir / "02_scanned_invoice.pdf")
    scan_img.unlink(missing_ok=True)

    # 3. JPG invoice
    samples["jpg"] = _create_invoice_image(
        output_dir / "03_vendor_invoice.jpg",
        [
            "GLOBAL OFFICE SUPPLIES",
            "Pune, Maharashtra",
            "Bill No: GOS-991",
            "Bill Date: 2026-12-03",
            "Ergonomic Chair  Qty: 4  Price: 8000  Total: 32000",
            "Subtotal: 32000",
            "CGST 9%: 2880",
            "SGST 9%: 2880",
            "Total Tax: 5760",
            "Grand Total: 37760 INR",
        ],
        fmt="JPG",
    )

    # 4. PNG invoice
    samples["png"] = _create_invoice_image(
        output_dir / "04_vendor_invoice.png",
        [
            "PIXEL DESIGN STUDIO",
            "Austin, TX",
            "Invoice #: PDS-220",
            "Invoice Date: 2026-12-04",
            "PO: PO-331",
            "UI/UX Retainer  Qty: 1  Unit Price: 2500  Total: 2500",
            "Subtotal: 2500",
            "VAT 10%: 250",
            "Grand Total: 2750 USD",
        ],
        fmt="PNG",
    )

    # 5. DOCX invoice
    samples["docx"] = _create_docx_invoice(output_dir / "05_word_invoice.docx")

    # 6. Handwritten-style invoice note
    samples["handwritten"] = _create_invoice_image(
        output_dir / "06_handwritten_note.jpg",
        [
            "Handwritten Receipt - Kiran Electricals",
            "Inv No: KE-19",
            "Date: 06/12/2026",
            "Cable Roll x 5 @ 400 = 2000",
            "Tax: 360",
            "Total: 2360 INR",
        ],
        fmt="JPG",
        messy=True,
    )

    # 7. Missing invoice number
    samples["missing_invoice_number"] = _create_text_pdf(
        output_dir / "07_missing_inv_no.pdf",
        [
            "Delta Traders",
            "Invoice Date: 2026-12-06",
            "Item: Paper Ream | Qty: 10 | Price: 200 | Total: 2000",
            "Subtotal: 2000",
            "Grand Total: 2000 INR",
        ],
    )

    # 8. Missing vendor info
    samples["missing_vendor"] = _create_text_pdf(
        output_dir / "08_missing_vendor.pdf",
        [
            "Invoice Number: INV-808",
            "Invoice Date: 2026-12-06",
            "Item: Monitor | Qty: 1 | Price: 15000 | Total: 15000",
            "Subtotal: 15000",
            "Grand Total: 15000 INR",
        ],
    )

    # 9. Multiple invoice lines & 10. Multiple tax lines
    samples["multi_line_multi_tax"] = _create_text_pdf(
        output_dir / "09_multi_line_tax.pdf",
        [
            "Omega Systems",
            "Chennai, TN",
            "Invoice Number: OMG-500",
            "Invoice Date: 2026-12-07",
            "Item 1: Server Rack | Qty: 1 | Price: 40000 | Total: 40000",
            "Item 2: Network Switch | Qty: 2 | Price: 10000 | Total: 20000",
            "Subtotal: 60000",
            "CGST 9%: 5400",
            "SGST 9%: 5400",
            "Total Tax: 10800",
            "Grand Total: 70800 INR",
        ],
    )

    # 11. Incorrect grand total
    samples["bad_total"] = _create_text_pdf(
        output_dir / "11_incorrect_total.pdf",
        [
            "Sigma Corp",
            "Invoice Number: SIG-101",
            "Invoice Date: 2026-12-07",
            "Item: Keyboard | Qty: 2 | Price: 1500 | Total: 3000",
            "Subtotal: 3000",
            "Total Tax: 540",
            "Grand Total: 9999 INR",
        ],
    )

    # 12. Corrupted PDF
    corrupted = output_dir / "12_corrupted.pdf"
    corrupted.write_bytes(b"NOT_A_REAL_PDF_BINARY_GARBAGE_123456")
    samples["corrupted"] = corrupted

    return samples
