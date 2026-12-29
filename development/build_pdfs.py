"""Turns the two database documents into PDFs with Microsoft Edge. Needs mermaid.min.js (npm package mermaid, version 11).
    python development/build_pdfs.py <path to mermaid.min.js>"""
import re, shutil, subprocess, sys, tempfile
from pathlib import Path
import markdown
D = Path(__file__).resolve().parents[1] / "DECIVA_Customer_Churn_API/database_design"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
CSS = """@page{size:A4;margin:16mm 14mm}@page wide{size:A4 landscape;margin:8mm}.erdpage{page:wide}.erdpage h2{margin:0 0 3mm}.erd svg{width:100%!important;max-height:176mm!important}p:has(+pre){break-after:avoid}body{font:10pt/1.45 'Segoe UI',sans-serif;color:#1c2733}h1{font-size:19pt;margin:0 0 8pt}h2{font-size:13.5pt;margin:16pt 0 6pt}h3{font-size:11pt}
h1,h2,h3{break-after:avoid;color:#12344d}hr{border:0;margin:0}hr+h1{break-before:page}table{border-collapse:collapse;width:100%;margin:6pt 0 10pt;font-size:8.7pt}td,th{border:1px solid #c9d3db;padding:3.5pt 6pt;text-align:left;vertical-align:top}
th{background:#eaf0f4}th:empty{display:none}tr{break-inside:avoid}code{font:8.4pt Consolas,monospace;background:#f1f4f6;padding:0 2pt;overflow-wrap:anywhere}pre{background:#f6f8fa;border:1px solid #dde4e9;padding:7pt;white-space:pre-wrap;break-inside:avoid}
pre code{background:none;padding:0;font-size:7.6pt;line-height:1.35}blockquote{margin:8pt 0;padding:6pt 10pt;border-left:4px solid #c2570c;background:#fdf3ea}.mermaid{text-align:center;break-inside:avoid}.mermaid svg{max-width:100%!important;max-height:245mm}"""
for name in ("CHURN_DATABASE_DESIGN", "CHURN_KPIS_FOR_BACKEND"):
    body = markdown.markdown((D / f"{name}.md").read_text(encoding="utf8"), extensions=["tables", "fenced_code"])
    body = re.sub(r'<pre><code class="language-mermaid">(.*?)</code></pre>', r'<div class="mermaid">\1</div>', body, flags=re.S)
    body = re.sub(r'(<h2>Diagram</h2>)\s*<div class="mermaid">(erDiagram.*?</div>)', r'<section class="erdpage">\1<div class="mermaid erd">\2</section>', body, flags=re.S)
    body = re.sub(r'<a href="(?!http)[^"]*">(.*?)</a>', r"\1", body)  # links to files next to the PDF do not work inside it
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        shutil.copy(sys.argv[1], Path(t) / "m.js")
        page = Path(t) / "p.html"
        page.write_text(f'<!DOCTYPE html><html lang="en"><meta charset="utf8"><title>{name}</title><style>{CSS}</style><body>{body}<script src="m.js"></script><script>mermaid.initialize({{startOnLoad:true,theme:"neutral",er:{{useMaxWidth:true}}}})</script></body></html>', encoding="utf8")
        out = Path(t) / "o.pdf"
        subprocess.run([EDGE, "--headless=new", "--disable-gpu", f"--user-data-dir={t}/profile", "--no-pdf-header-footer", "--virtual-time-budget=20000", f"--print-to-pdf={out}", page.as_uri()], check=True, capture_output=True, timeout=120)
        shutil.copy(out, D / f"{name}.pdf"); print(name, out.stat().st_size)
