"""Resync MVP: compare contractor and adjuster repair estimates.

Modules:
    extraction    - validate PDFs and pull text lines (pdfplumber)
    parsing       - turn text lines into structured line items
    normalize     - description, unit and code normalization
    matching      - pair equivalent line items between the two estimates
    discrepancies - classify differences, compute signed dollar gaps, rank rows
    compare       - orchestrates the pipeline above
    report_pdf    - comparison report PDF
    supplement    - supplement draft (text + PDF) from contractor-reviewed rows
    api           - FastAPI HTTP layer
"""

__version__ = "0.1.0"
