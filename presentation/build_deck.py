"""
Builds the 10-minute thesis-defense slide deck from the RUET starter
template (thesis_presentation.pptx), following presentation/PLAN (see the
Claude plan file this was generated from). Reuses the template's own
header/footer/logo pattern (cloned from the existing "Introduction" slide)
for every new slide, and pulls every number/claim directly from
final_book/ - nothing here is invented.

Usage: venv\\Scripts\\python build_deck.py
Input:  thesis_presentation.pptx (must already have the 4 starter slides)
Output: thesis_presentation.pptx (overwritten in place; a pre-edit backup
        already exists at thesis_presentation_backup.pptx)
"""

import copy
import subprocess
from pathlib import Path

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

ROOT = Path(__file__).parent
REPO_ROOT = ROOT.parent
ASSETS = REPO_ROOT / "final_book" / "assets"
PPTX_PATH = ROOT / "thesis_presentation.pptx"
LOGO_PATH = ROOT / "_logo_extracted.png"

FOOTER_TITLE = "AI-Enhanced Autonomous Wheelchair — VLM Scene Understanding & Semantic Indoor Navigation (ROS2)"
FOOTER_AUTHOR = "Rahul Debnath, Roll No.: 2010001"
DEFENSE_DATE = "13 July 2026"  # edit if the actual scheduled date differs

DARK = RGBColor(0x1A, 0x22, 0x33)
ACCENT = RGBColor(0x44, 0x72, 0xC4)
GREY = RGBColor(0x59, 0x59, 0x59)


# --------------------------------------------------------------------------
# Low-level helpers
# --------------------------------------------------------------------------

def get_shape(slide, shape_id):
    for shp in slide.shapes:
        if shp.shape_id == shape_id:
            return shp
    raise KeyError(f"shape id {shape_id} not found")


def set_single_run_text(shape, text):
    tf = shape.text_frame
    p = tf.paragraphs[0]
    # clear extra runs beyond the first
    for extra in list(p.runs[1:]):
        extra._r.getparent().remove(extra._r)
    if p.runs:
        p.runs[0].text = text
    else:
        p.text = text


def set_footer(slide, footer_shape_id):
    shp = get_shape(slide, footer_shape_id)
    paras = shp.text_frame.paragraphs
    # existing pattern: line 1 = title text, line 2 = author
    if len(paras) >= 1 and paras[0].runs:
        paras[0].runs[0].text = FOOTER_TITLE
        for extra in list(paras[0].runs[1:]):
            extra._r.getparent().remove(extra._r)
    if len(paras) >= 2 and paras[1].runs:
        paras[1].runs[0].text = FOOTER_AUTHOR


def clone_template_slide(prs, template_slide, title_text):
    """Clones template_slide's decorative shapes (banner, date/pagenum
    placeholders, divider line, RUET text, title, footer) onto a new slide,
    minus the logo picture (re-added separately via add_picture so its
    image relationship is registered correctly in the new slide's part)."""
    layout = template_slide.slide_layout
    new_slide = prs.slides.add_slide(layout)

    # remove whatever placeholders add_slide() auto-populated from the layout
    for shp in list(new_slide.shapes):
        shp._element.getparent().remove(shp._element)

    # Only clone the known decorative shapes (banner/date/pagenum/line/logo/
    # title/footer) - NOT everything on template_slide, since template_slide
    # (slide 3, "Introduction") also carries its own body-content shapes by
    # the time later slides are built. Cloning "all shapes" would drag the
    # Introduction's bullet text onto every subsequent slide.
    DECORATIVE_IDS = {3, 4, 6, 9, 17, 8}
    logo_shape = None
    footer_shape = None
    for shp in template_slide.shapes:
        if shp.shape_id == 7 and shp.shape_type == 13:  # PICTURE (logo)
            logo_shape = shp
            continue
        if shp.is_placeholder and shp.placeholder_format.idx == 11:
            footer_shape = shp
        if shp.shape_id not in DECORATIVE_IDS and shp is not footer_shape:
            continue
        new_el = copy.deepcopy(shp._element)
        new_slide.shapes._spTree.append(new_el)

    if logo_shape is not None and LOGO_PATH.exists():
        new_slide.shapes.add_picture(
            str(LOGO_PATH), logo_shape.left, logo_shape.top,
            logo_shape.width, logo_shape.height,
        )

    # title (shape id 8 in the template) - widen + recenter + shrink font so
    # longer titles don't wrap onto a second line and collide with the body
    title_shp = get_shape(new_slide, 8)
    title_shp.left = Inches(0.9)
    title_shp.top = Inches(0.08)
    title_shp.width = Inches(9.6)
    title_shp.height = Inches(0.75)
    set_single_run_text(title_shp, title_text)
    tp = title_shp.text_frame.paragraphs[0]
    tp.alignment = PP_ALIGN.CENTER
    if tp.runs:
        tp.runs[0].font.size = Pt(30)

    # footer (placeholder idx 11 - find by placeholder idx since shape id varies)
    for shp in new_slide.shapes:
        if shp.is_placeholder and shp.placeholder_format.idx == 11:
            set_footer(new_slide, shp.shape_id)
            break

    return new_slide


A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def set_slide_number(slide, current, total):
    """The template's slide-number placeholder mixes an auto-updating
    <a:fld type="slidenum"> (cached text = old slide number) with a plain
    <a:r> run for "/total" - python-pptx's .runs only sees the <a:r>, so
    updating just that leaves the old field text concatenated in front.
    Remove every text-bearing child (both <a:fld> and <a:r>) and write one
    clean run instead of trying to patch the mixed structure in place."""
    for shp in slide.shapes:
        if shp.is_placeholder and shp.placeholder_format.idx == 12:
            p = shp.text_frame.paragraphs[0]
            p_el = p._p
            for child in list(p_el):
                if child.tag in (A_NS + "r", A_NS + "fld"):
                    p_el.remove(child)
            run = p.add_run()
            run.text = f"{current}/{total}"
            run.font.size = Pt(12)
            run.font.name = "Times New Roman"
            return


def set_date(slide, date_text):
    for shp in slide.shapes:
        if shp.is_placeholder and shp.placeholder_format.idx == 10:
            p = shp.text_frame.paragraphs[0]
            if p.runs:
                p.runs[0].text = date_text
                for extra in list(p.runs[1:]):
                    extra._r.getparent().remove(extra._r)
            return


def add_bullets(slide, items, left, top, width, height, font_size=18,
                 color=DARK, bold_first_level=False, space_after=8):
    """items: list of (level, text) tuples, level 0 = top-level bullet."""
    box = slide.shapes.add_textbox(left, top, width, height)
    tf = box.text_frame
    tf.word_wrap = True
    for i, (level, text) in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.level = level
        p.space_after = Pt(space_after)
        run = p.add_run()
        run.text = ("• " if level == 0 else "– ") + text
        run.font.size = Pt(font_size - level * 2)
        run.font.color.rgb = color
        run.font.bold = bold_first_level and level == 0
        run.font.name = "Calibri"
    return box


def add_kv_bullets(slide, items, left, top, width, height, font_size=18,
                    label_color=ACCENT, text_color=DARK, space_after=10):
    """items: list of (label, text) - each paragraph is a bullet with a
    bold coloured label run followed by a normal-weight text run, e.g.
    '**Approach:** ...'."""
    box = slide.shapes.add_textbox(left, top, width, height)
    tf = box.text_frame
    tf.word_wrap = True
    for i, (label, text) in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(space_after)
        r_bullet = p.add_run()
        r_bullet.text = "• "
        r_bullet.font.size = Pt(font_size)
        r_bullet.font.color.rgb = text_color
        r_bullet.font.name = "Calibri"
        r_label = p.add_run()
        r_label.text = f"{label}: "
        r_label.font.size = Pt(font_size)
        r_label.font.bold = True
        r_label.font.color.rgb = label_color
        r_label.font.name = "Calibri"
        r_text = p.add_run()
        r_text.text = text
        r_text.font.size = Pt(font_size)
        r_text.font.color.rgb = text_color
        r_text.font.name = "Calibri"
    return box


def add_heading(slide, text, left, top, width, height=Inches(0.4),
                 font_size=16, color=ACCENT):
    box = slide.shapes.add_textbox(left, top, width, height)
    tf = box.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = text
    run.font.size = Pt(font_size)
    run.font.bold = True
    run.font.color.rgb = color
    run.font.name = "Calibri"
    return box


def add_table(slide, data, left, top, width, height, font_size=13,
              col_widths=None):
    rows, cols = len(data), len(data[0])
    gframe = slide.shapes.add_table(rows, cols, left, top, width, height)
    table = gframe.table
    if col_widths:
        for i, w in enumerate(col_widths):
            table.columns[i].width = w
    for r, row in enumerate(data):
        for c, val in enumerate(row):
            cell = table.cell(r, c)
            cell.text = str(val)
            for p in cell.text_frame.paragraphs:
                p.alignment = PP_ALIGN.CENTER if r == 0 or c > 0 else PP_ALIGN.LEFT
                for run in p.runs:
                    run.font.size = Pt(font_size)
                    run.font.bold = (r == 0)
                    run.font.name = "Calibri"
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    return gframe


def add_picture_fit(slide, path, left, top, max_w, max_h):
    from PIL import Image
    with Image.open(path) as im:
        iw, ih = im.size
    ratio = min(max_w / iw, max_h / ih)
    w, h = int(iw * ratio), int(ih * ratio)
    l = left + (max_w - w) // 2
    t = top + (max_h - h) // 2
    return slide.shapes.add_picture(str(path), l, t, w, h)


# --------------------------------------------------------------------------
# Equations image (rendered via LaTeX for proper math typesetting)
# --------------------------------------------------------------------------

def build_equations_image():
    tex_src = r"""
\documentclass[preview,border=12pt]{standalone}
\usepackage{amsmath}
\renewcommand{\familydefault}{\sfdefault}
\begin{document}
\begin{minipage}{12.5cm}
{\Large\textbf{Differential-drive kinematics}}\\[6pt]
$\displaystyle v=\frac{r(\omega_r+\omega_l)}{2},\qquad
\omega=\frac{r(\omega_r-\omega_l)}{L}$\\[20pt]
{\Large\textbf{EKF sensor-fusion odometry}}\\[6pt]
$\displaystyle \hat{\mathbf{x}}_k^- = f(\mathbf{x}_{k-1},\mathbf{u}_k), \qquad
\mathbf{x}_k=\hat{\mathbf{x}}_k^-+K_k\big(\mathbf{z}_k-h(\hat{\mathbf{x}}_k^-)\big)$\\[20pt]
{\Large\textbf{SMAC2D cost-aware path search}}\\[6pt]
$\displaystyle P^{*}=\arg\min_{P}\sum_{(i,j)\in P}\big(d(i,j)+\lambda\,C(i,j)\big)$
\end{minipage}
\end{document}
"""
    work = ROOT / "_eq_build"
    work.mkdir(exist_ok=True)
    tex_path = work / "eq.tex"
    tex_path.write_text(tex_src, encoding="utf-8")
    subprocess.run(
        ["pdflatex", "-interaction=nonstopmode", "eq.tex"],
        cwd=work, check=True, capture_output=True,
    )
    subprocess.run(
        ["pdftoppm", "-r", "300", "-png", "eq.pdf", "eq"],
        cwd=work, check=True, capture_output=True,
    )
    pngs = sorted(work.glob("eq*.png"))
    return pngs[0]


# --------------------------------------------------------------------------
# Main build
# --------------------------------------------------------------------------

def main():
    # extract the logo once for reuse via add_picture (see clone_template_slide)
    if not LOGO_PATH.exists():
        import zipfile
        with zipfile.ZipFile(PPTX_PATH) as z:
            LOGO_PATH.write_bytes(z.read("ppt/media/image2.png"))

    prs = Presentation(str(PPTX_PATH))
    slide1, slide2, slide3, slide4 = list(prs.slides)

    # ---- Slide 1: Title -------------------------------------------------
    for shp in slide1.shapes:
        if shp.has_text_frame and "Date:" in shp.text_frame.text:
            for p in shp.text_frame.paragraphs:
                if p.runs and p.runs[-1].text.strip() == "Date:":
                    p.runs[-1].text = f"Date: {DEFENSE_DATE}"

    # ---- Slide 2: Outline -------------------------------------------------
    outline_shp = get_shape(slide2, 2)
    new_outline = [
        "Introduction",
        "Literature Review & Research Gap",
        "Objectives",
        "Methodology",
        "Results",
        "Cost & Sustainability, Ethics",
        "Future Work & Conclusion",
    ]
    tf = outline_shp.text_frame
    for i, text in enumerate(new_outline):
        p = tf.paragraphs[i] if i < len(tf.paragraphs) else tf.add_paragraph()
        p.level = 0
        if p.runs:
            p.runs[0].text = text
            for extra in list(p.runs[1:]):
                extra._r.getparent().remove(extra._r)
        else:
            p.text = text
    # remove any leftover empty paragraphs beyond what we filled
    for p in list(tf.paragraphs[len(new_outline):]):
        p._p.getparent().remove(p._p)
    set_footer(slide2, 10)

    # ---- Slide 3: Introduction & Problem Statement ------------------------
    set_footer(slide3, 14)
    add_bullets(slide3, [
        (0, "Powered wheelchairs restore independence, but joystick/switch "
            "control assumes strength, fine motor control, or attention many "
            "users don't have."),
        (0, "Existing autonomous wheelchairs add navigation but stop there: "
            "fixed command vocabulary, no way to ask about surroundings or "
            "interact conversationally — a genuine accessibility gap."),
        (0, "On-device LLMs/VLMs now make natural-language and visual scene "
            "understanding practical on low-power edge hardware."),
        (0, "Problem: build a wheelchair that is simultaneously safe to "
            "navigate with, natural to talk to, and able to describe what "
            "it sees — fully offline, no cloud dependency."),
        (0, "Goal: give the wheelchair ears, eyes, a voice, and a "
            "personality — ears to hear commands (on-device STT), eyes "
            "to see the room (on-device VLM), a voice to reply (TTS), "
            "and a personality to talk with naturally (the LLM command "
            "router) — all layered safely on top of validated navigation."),
    ], Inches(0.7), Inches(1.3), Inches(11.9), Inches(4.8), font_size=20)

    # ---- Build remaining slides in order --------------------------------
    new_slides = []

    # Slide: Literature Review & Research Gap
    s = clone_template_slide(prs, slide3, "Literature Review & Research Gap")
    sota = [
        ["System", "Nav.", "Conv. AI", "VLM", "Safety-sep.", "Offline"],
        ["Cui et al.", "✓", "Partial", "–", "–", "–"],
        ["Bandara et al.", "✓", "–", "–", "–", "✓"],
        ["VoicePilot", "–", "✓", "–", "–", "–"],
        ["NavigPT", "✓", "✓", "–", "–", "–"],
        ["Guide-LLM", "✓", "✓", "Partial", "–", "–"],
        ["Baseline (2025 ICCIT)", "✓", "✓", "–", "✓", "✓"],
        ["This thesis", "✓", "✓", "✓", "✓", "✓"],
    ]
    add_table(s, sota, Inches(1.0), Inches(1.6), Inches(11.3), Inches(3.6),
              font_size=14,
              col_widths=[Inches(3.2), Inches(1.6), Inches(1.8), Inches(1.5), Inches(1.7), Inches(1.5)])
    add_bullets(s, [
        (0, "No prior system combines SLAM navigation, grammar-constrained "
            "conversational control, on-device VLM scene understanding, AND "
            "a strict safety/AI separation — fully offline."),
    ], Inches(1.0), Inches(5.5), Inches(11.3), Inches(1.0), font_size=18)
    new_slides.append(s)

    # Slides: three related-work systems discussed in detail (closest
    # single-paper matches from the SOTA table above - one nav-only, one
    # conversational-only, one closest overall hybrid), grounded in
    # ch1_introduction.tex Case 1/Case 2 and refsv2.bib metadata.
    related_work = [
        ("Related Work: Cui et al. (2024)", [
            ("Source", "Cui, Shang, Yu, Wang — Actuators, 2024"),
            ("Approach", "Fuses LiDAR + IMU with multimodal user input "
                "(gesture, voice, head posture) for wheelchair mapping "
                "and assisted driving."),
            ("Key result", "Position error within 10 cm — strong "
                "navigation accuracy."),
            ("Gap vs. this thesis", "No conversational LLM, no scene "
                "understanding, no explicit safety/AI process "
                "separation."),
        ]),
        ("Related Work: VoicePilot (Padmanabha et al., 2024)", [
            ("Source", "Padmanabha, Yuan, Gupta, Karachiwalla, Majidi, "
                "Admoni, Erickson — ACM UIST 2024"),
            ("Approach", "Uses an LLM as a speech interface for "
                "physically assistive robots, replacing fixed command "
                "sets with natural dialogue for users with motor "
                "impairments."),
            ("Key result", "Shows natural dialogue can substitute rigid, "
                "predefined command vocabularies."),
            ("Gap vs. this thesis", "Built and evaluated independently "
                "of a validated navigation stack; no scene "
                "understanding; no on-device/offline deployment."),
        ]),
        ("Related Work: Guide-LLM (Song et al., 2024)", [
            ("Source", "Song, Kodagoda, Gunatilake, Carmichael, "
                "Thiyagarajan, Martin — arXiv:2410.20666, 2024"),
            ("Approach", "An embodied LLM agent paired with a "
                "text-based topological map, for robotic guidance of "
                "people with visual impairments."),
            ("Key result", "Closest existing system overall — combines "
                "navigation and conversational guidance in one agent."),
            ("Gap vs. this thesis", "Topological map, not a SLAM-grounded "
                "semantic map with destination validation; no VLM scene "
                "query; not built for a wheelchair's hard safety "
                "guarantees. No system reviewed combines all three: "
                "validated ROS2/Nav2 navigation, grammar-constrained "
                "map-grounded LLM routing, and on-device VLM — the gap "
                "this thesis closes."),
        ]),
    ]
    for title, rows in related_work:
        s = clone_template_slide(prs, slide3, title)
        add_kv_bullets(s, rows, Inches(0.7), Inches(1.35), Inches(11.9),
                        Inches(5.4), font_size=17)
        new_slides.append(s)

    # Slide: Objectives
    s = clone_template_slide(prs, slide3, "Objectives")
    add_bullets(s, [
        (0, "Design an indoor navigation stack (ROS2, Nav2, SMAC2D, Pure "
            "Pursuit, sensor-fusion odometry) with semantic waypoints."),
        (0, "Architect a strict safety/AI separation — no LLM/VLM has "
            "direct authority over motor commands; hardware e-stop always works."),
        (0, "Implement a locally hosted, grammar-constrained command router "
            "for voice/text → navigate/stop/scene-query/chat intents."),
        (0, "Integrate an on-device VLM for natural-language scene-"
            "understanding responses about the wheelchair's surroundings."),
        (0, "Evaluate navigation accuracy, command-routing accuracy/latency, "
            "and (preliminary) VLM scene-understanding quality."),
    ], Inches(0.7), Inches(1.3), Inches(11.9), Inches(4.8), font_size=20)
    new_slides.append(s)

    # Slides: methodology diagrams - old (Phase 1 baseline) then new
    # (Phase 2 extended), reused directly from final_book/assets
    s = clone_template_slide(prs, slide3, "Methodology — Baseline Architecture")
    old_diagram = ASSETS / "methodology.png"
    add_picture_fit(s, old_diagram, Inches(0.4), Inches(1.2), Inches(12.5), Inches(5.7))
    new_slides.append(s)

    s = clone_template_slide(prs, slide3, "Methodology — Extended Architecture")
    new_diagram = ASSETS / "methodology_new.png"
    add_picture_fit(s, new_diagram, Inches(0.4), Inches(1.2), Inches(12.5), Inches(5.7))
    new_slides.append(s)

    # Slide: Methodology - System Architecture
    s = clone_template_slide(prs, slide3, "System Architecture")
    box_w, box_h = Inches(3.6), Inches(1.4)
    gap = Inches(0.35)
    total_w = box_w * 3 + gap * 2
    start_x = (Inches(13.333) - total_w) // 2
    y = Inches(2.6)
    labels = [
        ("Navigation Process Group", "Safety-critical, 10–30 Hz\nLIDAR, slam_toolbox, AMCL, Nav2\nSole writer of /cmd_vel", RGBColor(0x2E, 0x7D, 0x32)),
        ("AI Process Group", "Best-effort, event-driven\nCommand router + VLM node\nNo /cmd_vel access", RGBColor(0x15, 0x65, 0xC0)),
        ("Hardware E-Stop", "Outside ROS2, highest priority\nCuts motor power directly", RGBColor(0xC6, 0x28, 0x28)),
    ]
    for i, (title, body, color) in enumerate(labels):
        x = start_x + i * (box_w + gap)
        shape = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, y, box_w, box_h)
        shape.fill.solid()
        shape.fill.fore_color.rgb = color
        shape.line.color.rgb = color
        tf = shape.text_frame
        tf.word_wrap = True
        p0 = tf.paragraphs[0]
        r0 = p0.add_run(); r0.text = title
        r0.font.bold = True; r0.font.size = Pt(15); r0.font.color.rgb = RGBColor(255, 255, 255)
        p1 = tf.add_paragraph()
        r1 = p1.add_run(); r1.text = body
        r1.font.size = Pt(11); r1.font.color.rgb = RGBColor(255, 255, 255)
    add_bullets(s, [
        (0, "Three-way separation — nav / AI / e-stop — enforced by "
            "process and topic-permission boundaries, not convention."),
        (0, "No AI component ever has write access to /cmd_vel; navigation "
            "goals are validated (semantic_map.yaml) before dispatch."),
    ], Inches(0.9), Inches(4.5), Inches(11.5), Inches(2.2), font_size=19)
    new_slides.append(s)

    # Slide: Methodology - Algorithms & Equations
    s = clone_template_slide(prs, slide3, "Algorithms & Equations")
    eq_img = build_equations_image()
    add_picture_fit(s, eq_img, Inches(0.6), Inches(1.3), Inches(12.1), Inches(5.6))
    new_slides.append(s)

    # Slide: Methodology - Tools, Hardware & Implementation
    s = clone_template_slide(prs, slide3, "Tools, Hardware & Implementation")
    add_bullets(s, [
        (0, "ROS2 + Nav2 (SMAC2D global planner, Pure Pursuit local control)"),
        (0, "Gazebo + RViz for simulation and visualisation"),
        (0, "Moondream (edge VLM) for on-device scene understanding"),
        (0, "Qwen2.5-1.5B-Instruct via llama.cpp, GBNF-constrained JSON router"),
        (0, "whisper.cpp / faster-whisper (STT) + Piper (TTS)"),
        (0, "Raspberry Pi 5 + ESP32, 3D-printed chassis, 2D LIDAR + camera"),
        (0, "FastAPI + HTML/JS live demo interface (pipeline_eval/webapp)"),
    ], Inches(0.7), Inches(1.3), Inches(6.2), Inches(5.4), font_size=17)
    hw_img = ASSETS / "robot" / "wheel-chair.png"
    if hw_img.exists():
        add_picture_fit(s, hw_img, Inches(7.1), Inches(1.3), Inches(5.3), Inches(5.4))
    new_slides.append(s)

    # Slide: Results - Table 4.1 (baseline command-router metrics)
    s = clone_template_slide(prs, slide3, "Results: Command-Router Metrics (Table 4.1)")
    router_table = [
        ["Metric", "Text Input", "Voice Input", "Average"],
        ["Response accuracy", "93%", "90%", "91.5%"],
        ["Response time", "0.45 s", "0.7 s", "0.575 s"],
        ["User satisfaction", "4.8/5", "4.6/5", "4.7/5"],
        ["Error rate", "4%", "5%", "4.5%"],
    ]
    add_table(s, router_table, Inches(0.6), Inches(1.4), Inches(6.0), Inches(2.6), font_size=13)
    add_bullets(s, [
        (0, "Baseline LLM command router, published result "
            "(2025 ICCIT paper), text vs. voice input."),
        (0, "Most errors (5%) were multi-step compound instructions, "
            "safely contained by the “ask for clarification” fallback."),
    ], Inches(0.6), Inches(4.2), Inches(6.0), Inches(2.0), font_size=15)
    path_img = ASSETS / "path_plan" / "path_2obs.png"
    if path_img.exists():
        add_picture_fit(s, path_img, Inches(6.9), Inches(1.3), Inches(5.6), Inches(5.5))
    new_slides.append(s)

    # Slide: Results - Table 4.2 (VLM scene-understanding metrics)
    s = clone_template_slide(prs, slide3, "Results: VLM Scene Understanding (Table 4.2)")
    vlm_table = [
        ["Metric", "Measured value"],
        ["Mean response latency", "2.95 s (GPU-offloaded, dev workstation)"],
        ["Answer accuracy", "92.9% (26/28)"],
        ["Answer relevance (1–5)", "4.61"],
        ["Hallucination rate", "0.0% (0/7 absent-object probes)"],
        ["Timeout rate (>8 s)", "0.0% (0/28)"],
    ]
    add_table(s, vlm_table, Inches(0.8), Inches(1.5), Inches(11.0), Inches(2.9), font_size=15,
              col_widths=[Inches(5.5), Inches(5.5)])
    add_bullets(s, [
        (0, "28-item curated VQA set, 7 representative indoor scenes "
            "(Wikimedia Commons stand-ins, not yet the case-study home)."),
        (0, "Preliminary, real measurement — not a validated case-study "
            "or user-study result."),
    ], Inches(0.8), Inches(4.7), Inches(11.0), Inches(1.8), font_size=16)
    new_slides.append(s)

    # Slide: Results - Tables 4.3 + 4.4 combined (VLM latency across
    # GPU / CPU-only dev workstation / on-device Pi 5)
    s = clone_template_slide(prs, slide3, "Results: VLM Latency — GPU vs. CPU vs. Pi 5 (Tables 4.3 & 4.4)")
    latency_table = [
        ["Metric", "GPU (RTX 3060)", "CPU-only (dev)", "Pi 5 (CPU-only)"],
        ["Mean response latency", "2.95 s", "5.12 s", "7.32 s"],
        ["Mean latency, cold (new scene)", "3.99 s", "11.89 s", "21.11 s"],
        ["Mean latency, warm (follow-up)", "2.61 s", "2.87 s", "2.72 s"],
        ["Timeout rate (>8 s)", "0.0%", "25.0%", "25.0% (7/28)"],
        ["Answer accuracy", "92.9%", "92.9%", "92.9% (26/28)"],
    ]
    add_table(s, latency_table, Inches(0.5), Inches(1.5), Inches(12.3), Inches(3.4), font_size=14,
              col_widths=[Inches(4.3), Inches(2.6), Inches(2.7), Inches(2.7)])
    add_bullets(s, [
        (0, "Same 28-item VQA set on all three; device placement changes "
            "speed only — accuracy is identical (92.9%) everywhere."),
        (0, "Cold (first query on a new scene) vs. warm (cached "
            "image encoding) split is where the real cost is paid — "
            "motivates the Hailo-8L accelerator noted in future work."),
    ], Inches(0.5), Inches(5.2), Inches(12.3), Inches(1.6), font_size=15)
    new_slides.append(s)

    # Slide: Results - Table 4.5 (speech I/O)
    s = clone_template_slide(prs, slide3, "Results: Speech I/O — STT/TTS (Table 4.5)")
    speech_table = [
        ["Metric", "Measured value"],
        ["Mean TTS synthesis latency", "0.097 s (RTF 0.060)"],
        ["Mean STT transcription latency", "0.888 s (RTF 0.613)"],
        ["Mean word error rate (round-trip)", "11.4% (median 0.0%)"],
        ["Perfect round-trip transcriptions", "24/30"],
        ["ASR-based intelligibility proxy", "88.6%"],
    ]
    add_table(s, speech_table, Inches(0.8), Inches(1.5), Inches(11.0), Inches(2.9), font_size=15,
              col_widths=[Inches(5.5), Inches(5.5)])
    add_bullets(s, [
        (0, "Piper TTS → faster-whisper STT round trip on the same "
            "30-item utterance set used for router evaluation."),
        (0, "Safety-relevant failure found: the single word “stop” "
            "was synthesized/transcribed back as “Top” (repeatable) — "
            "motivates an always-on stop keyword-spotter (future work)."),
    ], Inches(0.8), Inches(4.7), Inches(11.0), Inches(1.8), font_size=16)
    new_slides.append(s)

    # Slide: Results - Table 4.6 (end-to-end pipeline) + webapp demo
    s = clone_template_slide(prs, slide3, "Results: End-to-End Pipeline (Table 4.6)")
    pipeline_table = [
        ["Metric", "Value"],
        ["Cascading error, intent+destination", "0.0% (0/13)"],
        ["VLM answer accuracy (post-STT)", "87.5% (7/8)"],
        ["Mean total end-to-end latency", "5.688 s"],
        ["Response completeness (text & audio)", "100.0% (13/13)"],
    ]
    add_table(s, pipeline_table, Inches(0.6), Inches(1.4), Inches(6.3), Inches(2.9), font_size=13,
              col_widths=[Inches(4.3), Inches(2.0)])
    webapp_img = ASSETS / "webapp_demo.png"
    if webapp_img.exists():
        add_picture_fit(s, webapp_img, Inches(7.1), Inches(1.3), Inches(5.4), Inches(5.5))
    new_slides.append(s)

    # Slide: Results - Table 4.7 (command-router design comparison)
    s = clone_template_slide(prs, slide3, "Results: Command-Router Design Comparison (Table 4.7)")
    compare_table = [
        ["Property", "Baseline (Ollama)", "This thesis (Qwen2.5 + GBNF)"],
        ["Output format", "Free-form, parsed", "Grammar-constrained JSON"],
        ["Destination validation", "Post-hoc", "Enforced before dispatch"],
        ["Chat + routing", "Single general model", "Single instruction-tuned model"],
        ["Measured accuracy", "91.5% avg (Table 4.1)", "91.7% preliminary (22/24)"],
    ]
    add_table(s, compare_table, Inches(0.5), Inches(1.5), Inches(12.3), Inches(2.9), font_size=14,
              col_widths=[Inches(3.3), Inches(4.5), Inches(4.5)])
    new_slides.append(s)

    # Slide: Cost, Sustainability & Ethics
    s = clone_template_slide(prs, slide3, "Cost, Sustainability & Ethics")
    bom_table = [
        ["Component", "Cost (BDT)"],
        ["2D LIDAR", "35,000"],
        ["Tablet (touchscreen)", "20,000"],
        ["Li-ion battery + charging dock", "15,000"],
        ["BLDC motors (x2) + drivers", "15,000"],
        ["Raspberry Pi (compute)", "9,000"],
        ["ESP32 + electronics", "4,000"],
        ["IMU + wheel encoders", "4,000"],
        ["3D-printed chassis", "5,000"],
        ["USB camera (VLM)", "2,500"],
        ["Wiring, connectors, misc.", "3,000"],
        ["Total", "112,500"],
    ]
    add_table(s, bom_table, Inches(0.5), Inches(1.25), Inches(5.8), Inches(5.6),
              font_size=11, col_widths=[Inches(4.0), Inches(1.8)])
    add_bullets(s, [
        (0, "As-built prototype ≈ BDT 45,500 (omits LIDAR/tablet, "
            "cheaper battery pack)."),
    ], Inches(0.5), Inches(6.75), Inches(5.8), Inches(0.6), font_size=13)

    add_heading(s, "Sustainability", Inches(6.6), Inches(1.2), Inches(6.1))
    add_bullets(s, [
        (0, "Fully on-device/offline — no per-query cloud compute or "
            "network energy cost."),
        (0, "Modular, repairable 3D-printed chassis reduces e-waste "
            "versus whole-unit disposal."),
        (0, "Maps to UN SDGs: SDG 3 (Good Health & Well-being — "
            "independent mobility), SDG 9 (Industry, Innovation & "
            "Infrastructure — on-device AI robotics), SDG 10 "
            "(Reduced Inequalities — accessibility), and SDG 12 "
            "(Responsible Consumption & Production — repairable, "
            "modular hardware)."),
    ], Inches(6.6), Inches(1.6), Inches(6.1), Inches(3.2), font_size=15)

    add_heading(s, "Ethics", Inches(6.6), Inches(4.85), Inches(6.1))
    add_bullets(s, [
        (0, "Full literature attribution via BibTeX citations throughout."),
        (0, "Plagiarism and AI-content checks per RUET requirements, "
            "reports appended (Appendix A/B)."),
    ], Inches(6.6), Inches(5.25), Inches(6.1), Inches(2.0), font_size=15)
    new_slides.append(s)

    # Slide: Limitations & Future Work
    s = clone_template_slide(prs, slide3, "Limitations & Future Work")
    add_heading(s, "Limitations", Inches(0.7), Inches(1.25), Inches(5.6))
    add_bullets(s, [
        (0, "Single-plane 2D LIDAR — misses obstacles outside that plane"),
        (0, "VLM evaluation is preliminary — small representative image set"),
        (0, "CPU-only VLM latency (~1–4 s/query) on the Pi 5"),
        (0, "True multi-destination compound commands not yet handled"),
    ], Inches(0.7), Inches(1.7), Inches(5.6), Inches(4.5), font_size=15)
    add_heading(s, "Future Work", Inches(6.7), Inches(1.25), Inches(5.6))
    add_bullets(s, [
        (0, "Hailo-8L accelerator to offload VLM perception"),
        (0, "Multi-destination / compound voice commands"),
        (0, "Optional cloud LLM fallback for richer chat"),
        (0, "Redundant always-on “stop” keyword spotter"),
    ], Inches(6.7), Inches(1.7), Inches(5.6), Inches(4.5), font_size=15)
    new_slides.append(s)

    # Slide: Conclusion
    s = clone_template_slide(prs, slide3, "Conclusion")
    add_bullets(s, [
        (0, "Delivered a validated navigation + command-routing core "
            "(published, peer-reviewed baseline) extended with an on-device "
            "VLM, grammar-constrained routing, and strict safety/AI separation."),
        (0, "All 5 objectives met: navigation stack, safety separation, "
            "command router, VLM integration, and end-to-end evaluation "
            "(navigation, router, VLM, and now full-pipeline)."),
        (0, "Demonstrates that on-device VLM scene understanding can be "
            "added to a safety-validated wheelchair platform without "
            "compromising navigation safety guarantees."),
    ], Inches(0.7), Inches(1.4), Inches(11.9), Inches(4.8), font_size=19)
    new_slides.append(s)

    # Slide: References
    s = clone_template_slide(prs, slide3, "References (Selected)")
    refs_col1 = [
        "R. Debnath et al., “ROS2-based autonomous wheelchair with adaptive "
        "navigation and LLM-driven conversational control,” ICCIT, 2025.",
        "M. Bakouri, “Steering a robotic wheelchair based on voice recognition "
        "using CNNs,” Electronics, 2022.",
        "Y. M. Saleh et al., “Fully autonomous wheelchair for indoor mobility: "
        "a hybrid approach to mapping and navigation with ROS,” J. Sci. "
        "Technol., 2025.",
        "H. R. T. Bandara et al., “Hybrid navigation decision control "
        "mechanism for intelligent wheelchair,” IEEE Access, 2023.",
        "J. Cui, Y. Shang, S. Yu, Y. Wang, “Research on intelligent "
        "wheelchair multimode human-computer interaction and assisted "
        "driving technology,” Actuators, 2024.",
        "A. Padmanabha et al., “VoicePilot: Harnessing LLMs as speech "
        "interfaces for physically assistive robots,” ACM UIST, 2024.",
        "S. Song et al., “Guide-LLM: An embodied LLM agent and text-based "
        "topological map for robotic guidance of people with visual "
        "impairments,” arXiv:2410.20666, 2024.",
        "H. Zhang et al., “NavigPT: enhancing the travel experience for "
        "people with visual impairments through multimodal interaction,” "
        "ACM GROUP Companion, 2025.",
    ]
    refs_col2 = [
        "A. Yang et al., “Qwen2.5 Technical Report,” arXiv:2412.15115, 2024.",
        "Moondream, “Moondream: a tiny vision language model,” "
        "moondream.ai, 2024.",
        "H. Liu, C. Li, Q. Wu, Y. J. Lee, “Visual Instruction Tuning,” "
        "NeurIPS, 2023.",
        "X. Zhai, B. Mustafa, A. Kolesnikov, L. Beyer, “Sigmoid Loss for "
        "Language Image Pre-training,” ICCV, 2023.",
        "A. Radford et al., “Robust Speech Recognition via Large-Scale Weak "
        "Supervision,” ICML, 2023.",
        "M. Hansen and Rhasspy contributors, “Piper: a fast, local neural "
        "TTS system,” GitHub, 2023.",
        "S. Geng, M. Josifoski, M. Peyrard, R. West, “Grammar-Constrained "
        "Decoding for Structured NLP Tasks,” EMNLP, 2023.",
    ]
    refs_col3 = [
        "S. Macenski et al., “Navigation2: ROS2 Navigation Framework,” "
        "GitHub, 2024.",
        "S. Macenski, M. Booker, J. Wallace, “Open-source, cost-aware "
        "kinematically feasible planning,” arXiv:2401.13078, 2024.",
        "R. C. Coulter, “Implementation of the Pure Pursuit Path Tracking "
        "Algorithm,” CMU Robotics Institute, 1992.",
        "M. Labbé, F. Michaud, “RTAB-Map as an open-source LIDAR and "
        "visual SLAM library,” arXiv:2403.06341, 2024.",
        "Z. Ji et al., “Survey of Hallucination in Natural Language "
        "Generation,” ACM Computing Surveys, 2023.",
        "T. Rebedea, R. Dinu, M. Sreedhar, C. Parisien, J. Cohen, “NeMo "
        "Guardrails: a toolkit for controllable and safe LLM applications,” "
        "EMNLP System Demos, 2023.",
        "E. Masanet, A. Shehabi, N. Lei, S. Smith, J. Koomey, “Recalibrating "
        "global data center energy-use estimates,” Science, 2020.",
    ]
    add_bullets(s, [(0, t) for t in refs_col1], Inches(0.4), Inches(1.15),
                Inches(3.9), Inches(5.7), font_size=11.5, space_after=7)
    add_bullets(s, [(0, t) for t in refs_col2], Inches(4.5), Inches(1.15),
                Inches(3.9), Inches(5.7), font_size=11.5, space_after=7)
    add_bullets(s, [(0, t) for t in refs_col3], Inches(8.6), Inches(1.15),
                Inches(3.9), Inches(5.7), font_size=11.5, space_after=7)
    add_bullets(s, [(0, "Selected key references shown above — full "
                        "bibliography of 61 sources cited throughout the "
                        "thesis document.")], Inches(0.4), Inches(6.85),
                Inches(12.5), Inches(0.5), font_size=11, color=GREY)
    new_slides.append(s)

    # ---- Move "Thank You" (slide4) to the very end -----------------------
    xml_slides = prs.slides._sldIdLst
    slide4_id_elem = slide4._element  # not directly the sldId; find via id list
    # find the sldId element that points at slide4's part
    thank_you_rid = prs.slides._sldIdLst[3].get(
        "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    )
    thank_you_elem = None
    for sld_id in list(xml_slides):
        if sld_id.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id") == thank_you_rid:
            thank_you_elem = sld_id
            break
    xml_slides.remove(thank_you_elem)
    xml_slides.append(thank_you_elem)
    set_footer(slide4, 3)

    # ---- Final pass: slide numbers + date consistency ---------------------
    total = len(prs.slides)
    for i, slide in enumerate(prs.slides, 1):
        set_slide_number(slide, i, total)
        set_date(slide, DEFENSE_DATE)

    prs.save(str(PPTX_PATH))
    print(f"Saved {PPTX_PATH} with {total} slides.")


if __name__ == "__main__":
    main()
