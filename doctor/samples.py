"""Build the three sample PDFs the agent works on."""
import os

CASES = {
    "pure_arabic": "تقرير أداء المتجر — ديسمبر ٢٠٢٦",
    "zwnj_persian": "می\u200cز و می\u200cخواهم",
    "mixed_numbers": "نمت مبيعات المتجر بنسبة 27% خلال ديسمبر 2026، وسجلت 1,240 طلبًا جديدًا.",
}


def build(outdir: str) -> dict:
    from reportlab.pdfgen import canvas
    from pdf_arabic_fix.reportlab_helper import draw_paragraph, register_font
    os.makedirs(outdir, exist_ok=True)
    register_font()
    paths = {}
    for name, text in CASES.items():
        path = os.path.join(outdir, f"{name}.pdf")
        c = canvas.Canvas(path)
        draw_paragraph(c, text, 40, 780, 515, size=14)
        c.showPage()
        c.save()
        paths[name] = path
    return paths


if __name__ == "__main__":
    for k, v in build("samples").items():
        print(k, v)
