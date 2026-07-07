#!/usr/bin/env python3
"""
Generate example kp_template.docx with Jinja2-style placeholders for docxtpl.

Run once: python create_kp_template.py
Then replace with real company template keeping the same {{placeholder}} names.
"""

from docx import Document
from docx.shared import Pt, Inches, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.style import WD_STYLE_TYPE
from pathlib import Path

TEMPLATES_DIR = Path(__file__).parent / "templates"
TEMPLATES_DIR.mkdir(exist_ok=True)
OUT = TEMPLATES_DIR / "kp_template.docx"

doc = Document()

# Set narrow margins
for section in doc.sections:
    section.top_margin = Cm(2)
    section.bottom_margin = Cm(2)
    section.left_margin = Cm(2.5)
    section.right_margin = Cm(2.5)

# Header / Company info
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
run = p.add_run("{{company_name}}")
run.bold = True
run.font.size = Pt(14)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
p.add_run("ИНН 7700000000  ОГРН 0000000000000").font.size = Pt(9)

doc.add_paragraph()

# Title
title = doc.add_paragraph()
title.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = title.add_run("КОММЕРЧЕСКОЕ ПРЕДЛОЖЕНИЕ")
run.bold = True
run.font.size = Pt(18)

subtitle = doc.add_paragraph()
subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
subtitle.add_run("на участие в закупке № {{external_id}}").font.size = Pt(12)

doc.add_paragraph()

# Info table-like
info = doc.add_paragraph()
info.add_run("Заказчик: ").bold = True
info.add_run("{{customer}}\n")
info.add_run("Наименование закупки: ").bold = True
info.add_run("{{tender_name}}\n")
info.add_run("Начальная (максимальная) цена: ").bold = True
info.add_run("{{price}}\n")
info.add_run("Срок окончания подачи заявок: ").bold = True
info.add_run("{{deadline}}\n")
info.add_run("Ссылка: ").bold = True
info.add_run("{{url}}")

doc.add_paragraph()

# Main body
doc.add_paragraph("Уважаемые коллеги!")

p = doc.add_paragraph()
p.add_run("{{our_proposal_text}}")

doc.add_paragraph()

# Our advantages (example)
adv = doc.add_paragraph()
adv.add_run("Наши преимущества:\n").bold = True
doc.add_paragraph("• Более 7 лет опыта в создании VR/AR и мультимедийных решений для музеев и выставок", style="List Bullet")
doc.add_paragraph("• Собственная команда разработчиков, дизайнеров и инженеров", style="List Bullet")
doc.add_paragraph("• Реализованные проекты в 12 регионах РФ", style="List Bullet")
doc.add_paragraph("• Полный цикл: от концепции до монтажа и обучения персонала", style="List Bullet")

doc.add_paragraph()

# Call to action
cta = doc.add_paragraph()
cta.add_run("Готовы обсудить детали и подготовить финальную версию предложения в кратчайшие сроки.\n\n")
cta.add_run("С уважением,\n")
cta.add_run("Команда {{company_name}}\n")
cta.add_run("Контакты: +7 (XXX) XXX-XX-XX | info@company.ru")

# Footer
doc.add_paragraph()
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.add_run("Документ сгенерирован автоматически {{generated_at}} | Не является офертой").font.size = Pt(8)

doc.save(str(OUT))
print(f"Created example template: {OUT}")
print("Replace this file with the real company template. Keep the {{...}} placeholders.")
