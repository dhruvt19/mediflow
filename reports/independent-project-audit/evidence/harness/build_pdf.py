"""Build a single print-ready HTML from the audit Markdown files, then print to PDF with headless Chrome."""

from __future__ import annotations

import html
import re
import subprocess
import sys
from pathlib import Path

import markdown

AUDIT = Path(sys.argv[1]).resolve()
CHROME = sys.argv[2]
ORDER = ["COMPLETE_PROJECT_AUDIT_REPORT.md"] + sorted(p.name for p in AUDIT.glob("[0-1][0-9]_*.md"))
CSS = """
@page { size: A4; margin: 16mm 14mm 16mm 14mm; }
body { font-family: 'Segoe UI', Arial, sans-serif; font-size: 9.6pt; line-height: 1.42; color: #1b1f24; }
h1 { font-size: 17pt; color: #0b3d5c; border-bottom: 2px solid #0b3d5c; padding-bottom: 4px; margin-top: 0; }
h2 { font-size: 12.5pt; color: #0b3d5c; margin-top: 18px; border-bottom: 1px solid #d0d7de; padding-bottom: 2px; }
h3 { font-size: 10.5pt; color: #24292f; margin-top: 12px; }
table { border-collapse: collapse; width: 100%; margin: 8px 0; font-size: 8.4pt; page-break-inside: auto; }
th, td { border: 1px solid #c9d1d9; padding: 3px 5px; vertical-align: top; text-align: left; }
th { background: #eef3f7; }
tr { page-break-inside: avoid; }
code { font-family: Consolas, monospace; font-size: 8.2pt; background: #f3f5f7; padding: 0 2px; word-break: break-word; }
pre { background: #f6f8fa; border: 1px solid #d0d7de; padding: 6px; font-size: 7.6pt; white-space: pre-wrap; word-break: break-word; }
.doc { page-break-before: always; }
.cover { text-align: center; padding-top: 70mm; }
.cover h1 { border: none; font-size: 24pt; }
.cover p { font-size: 11pt; color: #444; }
.mermaid-note { font-size: 7.8pt; color: #666; font-style: italic; }
a { color: #0b5cad; text-decoration: none; }
"""
parts = ["<div class='cover'><h1>MediFlow — Independent Project Audit</h1>"
         "<p>Complete audit, end-to-end verification and production-readiness assessment</p>"
         "<p>Audit date: 26 November 2026 · Code audited: 616edc4</p>"
         "<p>Includes reports 00–18 and the consolidated report. Diagrams are given as Mermaid source.</p></div>"]
for name in ORDER:
    text = (AUDIT / name).read_text(encoding="utf-8")
    text = re.sub(r"```mermaid\n", "```text\n", text)
    fixed, prev, in_code = [], "", False
    item = re.compile(r"^\s*([*-] |\d+\. )")
    for line in text.split("\n"):
        if line.startswith("```"):
            in_code = not in_code
        if not in_code:
            if re.match(r"^ {2,3}([*-] |\d+\. )", line):
                line = "    " + line.lstrip(" ")
            if item.match(line) and prev.strip() and not item.match(prev) and not prev.lstrip().startswith("|"):
                fixed.append("")
        fixed.append(line)
        prev = line
    text = "\n".join(fixed)
    body = markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists", "toc"])
    body = body.replace('<code class="language-text">', '<code>')
    parts.append(f"<div class='doc' id='{html.escape(name)}'>{body}</div>")
doc = f"<!doctype html><html><head><meta charset='utf-8'><title>MediFlow Independent Audit</title><style>{CSS}</style></head><body>{''.join(parts)}</body></html>"
out_html = Path(sys.argv[3]).resolve()
out_html.write_text(doc, encoding="utf-8")
pdf = AUDIT / "MediFlow_Independent_Project_Audit.pdf"
subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--no-sandbox",
                f"--print-to-pdf={pdf}", out_html.as_uri()], check=True, timeout=180,
               capture_output=True)
print(pdf, pdf.stat().st_size)
