from datetime import datetime
from typing import List

from app.config import Settings, get_settings
from app.schemas.invoice import (
    InvoiceExtractionResult,
    ValidationIssue,
    ValidationResult,
)


class InvoiceValidator:
    """Validates extracted structured invoice data against business and arithmetic rules."""

    DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d")

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def _is_valid_date(self, value: str) -> bool:
        for fmt in self.DATE_FORMATS:
            try:
                datetime.strptime(value.strip(), fmt)
                return True
            except ValueError:
                continue
        return False

    def validate(self, data: InvoiceExtractionResult) -> ValidationResult:
        issues: List[ValidationIssue] = []
        missing_fields: List[str] = []
        tol = self.settings.math_tolerance

        header = data.invoice_header
        totals = data.totals

        # 1. Required header fields
        if not header.invoice_number or not header.invoice_number.strip():
            missing_fields.append("invoice_header.invoice_number")
            issues.append(
                ValidationIssue(
                    code="MISSING_INVOICE_NUMBER",
                    field="invoice_header.invoice_number",
                    message="Invoice number is missing.",
                )
            )

        if not header.invoice_date or not header.invoice_date.strip():
            missing_fields.append("invoice_header.invoice_date")
            issues.append(
                ValidationIssue(
                    code="MISSING_INVOICE_DATE",
                    field="invoice_header.invoice_date",
                    message="Invoice date is missing.",
                )
            )
        elif not self._is_valid_date(header.invoice_date):
            issues.append(
                ValidationIssue(
                    code="INVALID_INVOICE_DATE",
                    field="invoice_header.invoice_date",
                    message=f"Invalid invoice date format: '{header.invoice_date}'.",
                )
            )

        if not header.vendor_name or not header.vendor_name.strip():
            missing_fields.append("invoice_header.vendor_name")
            issues.append(
                ValidationIssue(
                    code="MISSING_VENDOR_NAME",
                    field="invoice_header.vendor_name",
                    message="Vendor name is missing.",
                )
            )

        if self.settings.require_customer_po and (not header.customer_po or not header.customer_po.strip()):
            missing_fields.append("invoice_header.customer_po")
            issues.append(
                ValidationIssue(
                    code="MISSING_CUSTOMER_PO",
                    field="invoice_header.customer_po",
                    message="Customer PO number is required by business rules.",
                )
            )

        # 2. Invoice lines presence & line math
        if not data.invoice_lines:
            missing_fields.append("invoice_lines")
            issues.append(
                ValidationIssue(
                    code="MISSING_INVOICE_LINES",
                    field="invoice_lines",
                    message="No invoice line items were extracted.",
                )
            )
        else:
            for idx, line in enumerate(data.invoice_lines):
                if line.quantity is not None and line.unit_price is not None:
                    expected_base = round(line.quantity * line.unit_price, 2)
                    target = line.taxable_amount if line.taxable_amount is not None else line.line_total
                    if target is not None and abs(expected_base - target) > tol:
                        issues.append(
                            ValidationIssue(
                                code="LINE_CALCULATION_MISMATCH",
                                field=f"invoice_lines[{idx}]",
                                message=(
                                    f"Line {idx + 1} math mismatch: {line.quantity} x {line.unit_price} = "
                                    f"{expected_base}, but found {target}."
                                ),
                            )
                        )

        # 3. Tax & grand total consistency
        if totals.grand_total is None:
            missing_fields.append("totals.grand_total")
            issues.append(
                ValidationIssue(
                    code="MISSING_GRAND_TOTAL",
                    field="totals.grand_total",
                    message="Grand total is missing.",
                )
            )

        if data.tax_lines and totals.total_tax is not None:
            sum_taxes = round(sum(t.tax_amount or 0.0 for t in data.tax_lines), 2)
            if abs(sum_taxes - totals.total_tax) > tol:
                issues.append(
                    ValidationIssue(
                        code="TAX_TOTAL_MISMATCH",
                        field="totals.total_tax",
                        message=(
                            f"Sum of tax lines ({sum_taxes}) does not match total_tax ({totals.total_tax})."
                        ),
                    )
                )

        if totals.subtotal is not None and totals.grand_total is not None:
            discount = totals.discount or 0.0
            total_tax = totals.total_tax or 0.0
            other_charges = totals.other_charges or 0.0
            expected_grand = round(totals.subtotal - discount + total_tax + other_charges, 2)
            if abs(expected_grand - totals.grand_total) > tol:
                issues.append(
                    ValidationIssue(
                        code="GRAND_TOTAL_MISMATCH",
                        field="totals.grand_total",
                        message=(
                            f"Grand total mismatch: subtotal ({totals.subtotal}) - discount ({discount}) "
                            f"+ tax ({total_tax}) + other ({other_charges}) = {expected_grand}, "
                            f"but found {totals.grand_total}."
                        ),
                    )
                )

        errors = [i for i in issues if i.severity == "error"]
        is_valid = len(errors) == 0

        exception_type = None
        summary_reason = None
        if not is_valid:
            if missing_fields:
                exception_type = "INCOMPLETE_DATA"
            else:
                exception_type = errors[0].code
            summary_reason = "; ".join(e.message for e in errors)

        return ValidationResult(
            is_valid=is_valid,
            missing_fields=missing_fields,
            issues=issues,
            exception_type=exception_type,
            summary_reason=summary_reason,
        )
