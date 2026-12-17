"""
Advance Quiz Bot — Open Source Project
This project was originally developed by Gagan (github.com/devgaganin).
Reference: https://t.me/advance_quiz_bot
The codebase has been reviewed and verified with the assistance of Claude AI.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Any, Literal, Optional

logger = logging.getLogger(__name__)

PdfStyle = Literal["classic", "modern"]

_SECTION_COLORS = [
    "#FF6B6B", "#4ECDC4", "#45B7D1", "#96CEB4", "#FFEAA7",
    "#DDA0DD", "#98D8C8", "#F7DC6F", "#BB8FCE", "#85C1E9",
]


def _render_math_in_html(text: str) -> str:
    """Convert $$...$$ (display) and $...$ (inline) LaTeX to MathML so
    WeasyPrint renders proper math symbols. Falls back to raw text if
    latex2mathml isn't installed or conversion fails."""
    try:
        import latex2mathml.converter as _lc
    except ImportError:
        return text

    def _display(m: re.Match) -> str:
        try:
            ml = _lc.convert(m.group(1).strip())
            return ml.replace("<math>", '<math display="block">', 1)
        except Exception:
            return m.group(0)

    def _inline(m: re.Match) -> str:
        try:
            return _lc.convert(m.group(1).strip())
        except Exception:
            return m.group(0)

    text = re.sub(r"\$\$([\s\S]+?)\$\$", _display, text)
    text = re.sub(r"(?<!\$)\$(?!\$)([^$\n]+?)(?<!\$)\$(?!\$)", _inline, text)
    return text


def _escape_html(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


def _safe_html(text: str, render_math: bool = True) -> str:
    """HTML-escape text for embedding in the PDF template, converting
    LaTeX to MathML first (if present) so the MathML tags survive escaping."""
    if render_math and ("$$" in text or "$" in text):
        rendered = _render_math_in_html(text)
        parts = re.split(r"(<math[\s\S]*?</math>)", rendered)
        escaped = []
        for part in parts:
            if part.startswith("<math"):
                escaped.append(part)
            else:
                escaped.append(
                    part.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br>")
                )
        return "".join(escaped)
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br>")


def render_markdown_to_html(text: str) -> str:
    """Convert a GitHub-flavored-markdown subset (tables, lists, blockquotes,
    inline code/code blocks, bold/italic/strikethrough, headings, math,
    horizontal rules, links/images, task lists) into HTML for PDF embedding."""
    if not text:
        return ""

    code_blocks: dict[str, str] = {}
    code_counter = 0

    def _save_code_block(match: re.Match) -> str:
        nonlocal code_counter
        code_counter += 1
        placeholder = f"__CODE_BLOCK_{code_counter}__"
        code_blocks[placeholder] = match.group(0)
        return placeholder

    text = re.sub(r"```([\s\S]*?)```", _save_code_block, text)

    inline_codes: dict[str, str] = {}
    inline_counter = 0

    def _save_inline_code(match: re.Match) -> str:
        nonlocal inline_counter
        inline_counter += 1
        placeholder = f"__INLINE_CODE_{inline_counter}__"
        inline_codes[placeholder] = match.group(0)
        return placeholder

    text = re.sub(r"`([^`]+)`", _save_inline_code, text)

    lines = text.split("\n")
    html_lines: list[str] = []
    in_table = False
    table_header = False
    table_rows: list[list[str]] = []
    in_list = False
    list_type: Optional[str] = None
    in_blockquote = False
    blockquote_lines: list[str] = []
    in_code_block = False
    code_block_lang = ""
    code_block_content: list[str] = []
    in_paragraph = False
    paragraph_lines: list[str] = []

    def _flush_paragraph() -> None:
        nonlocal in_paragraph, paragraph_lines
        if in_paragraph and paragraph_lines:
            html_lines.append(f"<p>{' '.join(paragraph_lines)}</p>")
            paragraph_lines = []
            in_paragraph = False

    def _flush_blockquote() -> None:
        nonlocal in_blockquote, blockquote_lines
        if in_blockquote and blockquote_lines:
            html_lines.append(f"<blockquote>{' '.join(blockquote_lines)}</blockquote>")
            blockquote_lines = []
            in_blockquote = False

    def _flush_list() -> None:
        nonlocal in_list, list_type
        if in_list:
            html_lines.append(f"</{list_type}>")
            in_list = False
            list_type = None

    def _process_inline_markdown(line: str) -> str:
        line = line.strip()
        line = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", line)
        line = re.sub(r"__([^_]+)__", r"<strong>\1</strong>", line)
        line = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", line)
        line = re.sub(r"_([^_]+)_", r"<em>\1</em>", line)
        line = re.sub(r"~~([^~]+)~~", r"<del>\1</del>", line)
        for placeholder, code in inline_codes.items():
            if placeholder in line:
                code_content = code[1:-1]
                line = line.replace(placeholder, f"<code>{_escape_html(code_content)}</code>")
        line = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2" target="_blank">\1</a>', line)
        line = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", r'<img src="\2" alt="\1" style="max-width:100%;"/>', line)
        line = re.sub(
            r"\$\$([\s\S]+?)\$\$",
            lambda m: f'<div class="math-display">\\[ {_escape_html(m.group(1))} \\]</div>',
            line,
        )
        line = re.sub(
            r"(?<!\$)\$(?!\$)([^$\n]+?)(?<!\$)\$(?!\$)",
            lambda m: f'<span class="math-inline">\\( {_escape_html(m.group(1))} \\)</span>',
            line,
        )
        return line

    i = 0
    while i < len(lines):
        line = lines[i]

        if line.strip().startswith("```"):
            if not in_code_block:
                in_code_block = True
                code_block_lang = line.strip()[3:].strip()
                code_block_content = []
                i += 1
                continue
            in_code_block = False
            _flush_paragraph()
            _flush_blockquote()
            _flush_list()
            code_html = _escape_html("\n".join(code_block_content))
            lang_class = f' class="language-{_escape_html(code_block_lang)}"' if code_block_lang else ""
            html_lines.append(f"<pre><code{lang_class}>{code_html}</code></pre>")
            i += 1
            continue

        if in_code_block:
            code_block_content.append(line)
            i += 1
            continue

        if re.match(r"^---+$", line.strip()):
            _flush_paragraph()
            _flush_blockquote()
            _flush_list()
            html_lines.append("<hr/>")
            i += 1
            continue

        heading_match = re.match(r"^(#{1,6})\s+(.+)$", line.strip())
        if heading_match:
            _flush_paragraph()
            _flush_blockquote()
            _flush_list()
            level = len(heading_match.group(1))
            content = _process_inline_markdown(heading_match.group(2))
            html_lines.append(f"<h{level}>{content}</h{level}>")
            i += 1
            continue

        if line.strip().startswith(">"):
            if not in_blockquote:
                _flush_paragraph()
                _flush_list()
                in_blockquote = True
            content = line.strip()[1:].strip()
            blockquote_lines.append(_process_inline_markdown(content) if content else "")
            i += 1
            continue
        if in_blockquote:
            _flush_blockquote()

        if "|" in line and not line.strip().startswith("<!--"):
            cells = [c.strip() for c in line.split("|")[1:-1]]
            if all(re.match(r"^[\s\-:]+$", c) for c in cells if c):
                table_header = True
                i += 1
                continue
            if cells:
                if not in_table:
                    _flush_paragraph()
                    _flush_blockquote()
                    _flush_list()
                    in_table = True
                    table_header = False
                    table_rows = []
                row_cells = [_process_inline_markdown(cell) if cell else "" for cell in cells]
                table_rows.append(row_cells)
                i += 1
                continue

        ul_match = re.match(r"^(\s*)[*\-+]\s+(.*)$", line)
        ol_match = re.match(r"^(\s*)(\d+)\.\s+(.*)$", line)
        task_match = re.match(r"^(\s*)- \[([ xX])\] (.*)$", line)

        if task_match:
            _flush_paragraph()
            checked = task_match.group(2).lower() == "x"
            content = _process_inline_markdown(task_match.group(3))
            if not in_list or list_type != "ul":
                _flush_list()
                html_lines.append("<ul>")
                in_list, list_type = True, "ul"
            checkbox = "\u2611\ufe0f" if checked else "\u2610"
            html_lines.append(f'<li><span class="task-checkbox">{checkbox}</span> {content}</li>')
            i += 1
            continue

        if ul_match:
            _flush_paragraph()
            content = _process_inline_markdown(ul_match.group(2))
            if not in_list or list_type != "ul":
                _flush_list()
                html_lines.append("<ul>")
                in_list, list_type = True, "ul"
            html_lines.append(f"<li>{content}</li>")
            i += 1
            continue

        if ol_match:
            _flush_paragraph()
            content = _process_inline_markdown(ol_match.group(3))
            if not in_list or list_type != "ol":
                _flush_list()
                html_lines.append("<ol>")
                in_list, list_type = True, "ol"
            html_lines.append(f"<li>{content}</li>")
            i += 1
            continue

        if not line.strip():
            _flush_paragraph()
            _flush_blockquote()
            _flush_list()
            i += 1
            continue

        if not in_paragraph:
            in_paragraph = True
            paragraph_lines = []
        paragraph_lines.append(_process_inline_markdown(line))
        i += 1

    _flush_paragraph()
    _flush_blockquote()
    _flush_list()

    if in_table and table_rows:
        html_lines.append('<table class="md-table">')
        html_lines.append("<thead><tr>")
        for cell in table_rows[0]:
            html_lines.append(f"<th>{cell}</th>")
        html_lines.append("</tr></thead>")
        table_rows = table_rows[1:]
        if table_rows:
            html_lines.append("<tbody>")
            for row in table_rows:
                html_lines.append("<tr>")
                for cell in row:
                    html_lines.append(f"<td>{cell}</td>")
                html_lines.append("</tr>")
            html_lines.append("</tbody>")
        html_lines.append("</table>")

    result = "\n".join(html_lines)
    for placeholder, code_block in code_blocks.items():
        if placeholder in result:
            code_content = code_block[3:-3].strip()
            lines_split = code_content.split("\n")
            lang = ""
            if lines_split and lines_split[0].strip() and not lines_split[0].strip().startswith("```"):
                lang = lines_split[0].strip()
                code_content = "\n".join(lines_split[1:])
            lang_class = f' class="language-{_escape_html(lang)}"' if lang else ""
            result = result.replace(placeholder, f"<pre><code{lang_class}>{_escape_html(code_content)}</code></pre>")
    return result


def _build_section_map(sections: Optional[list[dict]]) -> dict[int, str]:
    section_map: dict[int, str] = {}
    if not sections:
        return section_map
    for sec in sections:
        sec_name = sec.get("name", "")
        q_indices = sec.get("question_indices", [])
        if not q_indices and "start" in sec and "end" in sec:
            q_indices = list(range(sec["start"], sec["end"] + 1))
        for qi in q_indices:
            section_map[int(qi)] = sec_name
    return section_map


def _build_leaderboard_rows(leaderboard: list[dict], style: PdfStyle) -> str:
    rows_html = ""
    for rank, u in enumerate(leaderboard, 1):
        attempted = u["correct"] + u["wrong"]
        acc = (u["correct"] / attempted * 100) if attempted else 0
        minutes, seconds = divmod(u["total_time"], 60)
        medal = {1: "\U0001F947", 2: "\U0001F948", 3: "\U0001F949"}.get(rank, f"{rank}.")
        row_class = "even-row" if rank % 2 == 0 else "odd-row"
        if style == "modern":
            score_color = "#10B981" if u["score"] >= 0 else "#EF4444"
            rows_html += (
                f'<tr class="{row_class}">'
                f'<td class="rank-col">{medal}</td>'
                f'<td class="name-col">{_escape_html(str(u["name"])[:35])}</td>'
                f'<td><span class="badge-correct">{u["correct"]}</span></td>'
                f'<td><span class="badge-wrong">{u["wrong"]}</span></td>'
                f'<td class="score-col" style="color:{score_color}; font-weight:700; font-size:11pt;">{u["score"]:.1f}</td>'
                f'<td><span class="badge-acc">{acc:.0f}%</span></td>'
                f"<td>{int(minutes)}m {int(seconds)}s</td></tr>"
            )
        else:
            score_color = "#16a34a" if u["score"] >= 0 else "#dc2626"
            rows_html += (
                f'<tr class="{row_class}">'
                f'<td class="rank-col">{medal}</td>'
                f'<td class="name-col">{_escape_html(str(u["name"])[:35])}</td>'
                f'<td>{u["correct"]}</td><td>{u["wrong"]}</td>'
                f'<td class="score-col" style="color:{score_color}; font-weight:bold;">{u["score"]:.1f}</td>'
                f"<td>{acc:.0f}%</td><td>{int(minutes)}m {int(seconds)}s</td></tr>"
            )
    return rows_html


def _build_questions_html(
    questions: list[dict], session_polls: dict, sections: Optional[list[dict]],
    shuffle_options: bool, style: PdfStyle,
) -> str:
    import random

    section_map = _build_section_map(sections)
    questions_html = ""
    polls_list = sorted(session_polls.items(), key=lambda x: x[1].get("question_index", 0))
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    last_section = None

    for i, (_poll_id, pdata) in enumerate(polls_list):
        q_idx = pdata.get("question_index", i)
        if q_idx < 0 or q_idx >= len(questions):
            continue
        q = questions[q_idx]

        sec_name = section_map.get(q_idx, "")
        if sec_name and sec_name != last_section:
            last_section = sec_name
            if style == "modern":
                color = _SECTION_COLORS[len(section_map) % len(_SECTION_COLORS)]
                questions_html += (
                    f'</div><div class="section-banner" '
                    f'style="background: linear-gradient(135deg, {color}, {color}dd);">'
                    f"\U0001F4C2 {_escape_html(sec_name)}</div><div class=\"questions-container\">"
                )
            else:
                safe_sec = sec_name.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                questions_html += (
                    f'</div><div class="section-banner">\U0001F4C2 {safe_sec}</div>'
                    f'<div class="questions-container">'
                )

        orig_options = list(q.get("options", []))
        orig_correct_id = q.get("correct_option_id", 0)
        orig_correct_ids = orig_correct_id if isinstance(orig_correct_id, list) else [orig_correct_id]
        try:
            orig_correct_ids = [int(c) for c in orig_correct_ids]
        except Exception:
            orig_correct_ids = [0]

        if shuffle_options:
            idx_list = list(range(len(orig_options)))
            random.shuffle(idx_list)
            shuffled_options = [orig_options[k] for k in idx_list]
            old_to_new = {old: new for new, old in enumerate(idx_list)}
            correct_ids_final = [old_to_new[c] for c in orig_correct_ids if c in old_to_new]
        else:
            shuffled_options = orig_options
            correct_ids_final = orig_correct_ids

        opts_html = ""
        for j, opt in enumerate(shuffled_options):
            is_correct = j in correct_ids_final
            cls = "opt-correct" if is_correct else "opt-normal"
            opts_html += f'<div class="{cls}"><span class="opt-letter">{letters[j]})</span> {_safe_html(str(opt))}</div>'

        expl_raw = q.get("explanation", "")
        expl_html = (
            f'<div class="explanation-box"><strong>\U0001F4A1 Explanation:</strong> {_safe_html(str(expl_raw))}</div>'
            if expl_raw else ""
        )
        reply_raw = q.get("reply_text", "")
        reply_html = (
            f'<div class="reference-box"><strong>\U0001F4DD Reference:</strong> {_safe_html(str(reply_raw))}</div>'
            if reply_raw else ""
        )
        safe_q = _safe_html(str(q.get("question", "")))

        questions_html += (
            f'<div class="question-card"><div class="q-header">'
            f'<span class="q-badge">Q{i + 1}</span><span class="q-text">{safe_q}</span></div>'
            f'<div class="options-container">{opts_html}</div>{reply_html}{expl_html}</div>'
        )

    return questions_html


_CLASSIC_CSS = """
@page { size: A4; margin: 1.5cm 1.5cm 2cm 1.5cm;
  @bottom-center { content: "Page " counter(page); font-family: 'Noto Sans', sans-serif; font-size: 9pt; color: #64748b; }
  @top-right { content: "{title_short}"; font-family: 'Noto Sans', sans-serif; font-size: 8pt; color: #94a3b8; font-style: italic; } }
body { font-family: 'Noto Sans', 'Noto Sans Devanagari', sans-serif; color: #1e293b; line-height: 1.5; font-size: 10pt; background-color: #fff; }
.report-header { text-align: center; border-bottom: 2px solid #1e3a8a; padding-bottom: 15px; margin-bottom: 20px; }
.report-title { font-family: 'Merriweather', serif; font-size: 20pt; color: #1e3a8a; margin: 0 0 5px 0; }
.report-meta { font-size: 9pt; color: #64748b; margin-top: 5px; }
.report-meta span { margin: 0 8px; }
.section-title { background-color: #1e3a8a; color: white; padding: 6px 10px; font-weight: bold; font-size: 11pt; margin-top: 20px; margin-bottom: 10px; border-radius: 4px; text-transform: uppercase; letter-spacing: 1px; page-break-after: avoid; }
table.leaderboard { width: 100%; border-collapse: collapse; margin-bottom: 20px; font-size: 8.5pt; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }
table.leaderboard th { background-color: #2563eb; color: white; padding: 6px; text-align: center; font-weight: 600; }
table.leaderboard td { padding: 6px; text-align: center; border-bottom: 1px solid #e2e8f0; }
.rank-col { width: 35px; font-weight: bold; }
.name-col { text-align: left !important; max-width: 120px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.even-row { background-color: #f8fafc; } .odd-row { background-color: #ffffff; }
.questions-container { column-count: 2; column-gap: 20px; column-rule: 1px solid #e2e8f0; }
.question-card { border: 1px solid #cbd5e1; border-left: 3px solid #1e3a8a; border-radius: 4px; padding: 8px; margin-bottom: 12px; page-break-inside: avoid; break-inside: avoid; background-color: #fff; }
.q-header { display: flex; align-items: baseline; margin-bottom: 6px; }
.q-badge { background-color: #1e3a8a; color: white; font-weight: bold; padding: 1px 6px; border-radius: 3px; font-size: 8pt; margin-right: 8px; min-width: 25px; text-align: center; flex-shrink: 0; }
.q-text { font-weight: 600; color: #1e293b; font-size: 9.5pt; line-height: 1.4; }
.options-container { margin-left: 2px; }
.opt-normal { color: #475569; margin-bottom: 2px; padding: 1px 0; font-size: 9pt; }
.opt-correct { color: #16a34a; font-weight: 600; margin-bottom: 2px; padding: 1px 4px; background-color: #f0fdf4; border-radius: 3px; font-size: 9pt; }
.opt-letter { font-weight: bold; margin-right: 4px; color: #64748b; }
.explanation-box { margin-top: 6px; padding: 5px; background-color: #fef9c3; border-left: 2px solid #d97706; font-size: 8pt; color: #78350f; border-radius: 0 3px 3px 0; line-height: 1.3; }
math { font-size: 9.5pt; } math[display="block"] { display: block; margin: 6px auto; text-align: center; }
.reference-box { margin-top: 6px; padding: 5px; background-color: #eff6ff; border-left: 2px solid #2563eb; font-size: 8pt; color: #1e3a8a; border-radius: 0 3px 3px 0; line-height: 1.3; }
.footer-info { text-align: center; font-size: 7pt; color: #94a3b8; margin-top: 20px; border-top: 1px solid #e2e8f0; padding-top: 8px; }
.section-banner { column-span: all; background: linear-gradient(90deg, #1e3a8a, #2563eb); color: white; padding: 7px 12px; font-weight: bold; font-size: 10.5pt; margin: 16px 0 10px 0; border-radius: 5px; letter-spacing: 0.5px; page-break-after: avoid; }
"""

_MODERN_CSS = """
@page { size: A4; margin: 1.5cm 1.5cm 2cm 1.5cm;
  @bottom-center { content: "Page " counter(page); font-family: 'Noto Sans', sans-serif; font-size: 9pt; color: #64748b; } }
body { font-family: 'Noto Sans', 'Noto Sans Devanagari', sans-serif; color: #1e293b; line-height: 1.6; font-size: 10pt; background-color: #fff; }
.report-header { text-align: center; padding: 20px; margin-bottom: 20px; background: linear-gradient(135deg, #667eea, #764ba2); border-radius: 10px; color: white; }
.report-title { font-family: 'Merriweather', serif; font-size: 22pt; margin: 0 0 8px 0; }
.report-meta { font-size: 9.5pt; opacity: 0.9; }
.report-meta span { margin: 0 8px; }
.section-title { background: linear-gradient(135deg, #667eea, #764ba2); color: white; padding: 8px 12px; font-weight: bold; font-size: 12pt; margin-top: 22px; margin-bottom: 12px; border-radius: 6px; page-break-after: avoid; }
table.leaderboard { width: 100%; border-collapse: collapse; margin-bottom: 22px; font-size: 8.5pt; }
table.leaderboard th { background: #667eea; color: white; padding: 7px; text-align: center; font-weight: 600; }
table.leaderboard td { padding: 7px; text-align: center; border-bottom: 1px solid #e2e8f0; }
.rank-col { width: 35px; font-weight: bold; }
.name-col { text-align: left !important; max-width: 120px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.even-row { background-color: #f5f3ff; } .odd-row { background-color: #ffffff; }
.badge-correct { color: #10B981; font-weight: 700; } .badge-wrong { color: #EF4444; font-weight: 700; } .badge-acc { color: #667eea; font-weight: 700; }
.questions-container { column-count: 2; column-gap: 22px; column-rule: 1px solid #e9d5ff; }
.question-card { border: 1px solid #ddd6fe; border-left: 4px solid #764ba2; border-radius: 6px; padding: 9px; margin-bottom: 14px; page-break-inside: avoid; break-inside: avoid; background: #fdfcff; }
.q-header { display: flex; align-items: baseline; margin-bottom: 7px; }
.q-badge { background: linear-gradient(135deg, #667eea, #764ba2); color: white; font-weight: bold; padding: 2px 7px; border-radius: 4px; font-size: 8pt; margin-right: 8px; min-width: 25px; text-align: center; flex-shrink: 0; }
.q-text { font-weight: 700; color: #1e1b3a; font-size: 9.5pt; line-height: 1.45; }
.options-container { margin-left: 2px; }
.opt-normal { color: #475569; margin-bottom: 3px; padding: 1px 0; font-size: 9pt; }
.opt-correct { color: #10B981; font-weight: 700; margin-bottom: 3px; padding: 2px 5px; background: #ecfdf5; border-radius: 4px; font-size: 9pt; }
.opt-letter { font-weight: bold; margin-right: 4px; color: #764ba2; }
.explanation-box { margin-top: 7px; padding: 6px; background: #fef3c7; border-left: 3px solid #d97706; font-size: 8pt; color: #78350f; border-radius: 0 4px 4px 0; line-height: 1.35; }
math { font-size: 9.5pt; } math[display="block"] { display: block; margin: 6px auto; text-align: center; }
.reference-box { margin-top: 7px; padding: 6px; background: #ede9fe; border-left: 3px solid #764ba2; font-size: 8pt; color: #4c1d95; border-radius: 0 4px 4px 0; line-height: 1.35; }
.footer-info { text-align: center; font-size: 7pt; color: #94a3b8; margin-top: 22px; border-top: 1px solid #e9d5ff; padding-top: 8px; }
.section-banner { column-span: all; color: white; padding: 8px 14px; font-weight: bold; font-size: 10.5pt; margin: 18px 0 10px 0; border-radius: 6px; letter-spacing: 0.5px; page-break-after: avoid; }
"""


def render_quiz_pdf(
    quiz_name: str,
    chat_title: str,
    questions: list[dict],
    leaderboard: list[dict],
    session_polls: dict,
    neg: float,
    correct_mark: float,
    output_path: str,
    sections: Optional[list[dict]] = None,
    bg_image_b64: Optional[str] = None,
    shuffle_options: bool = False,
    style: PdfStyle = "classic",
) -> bool:
    """Render a professional quiz PDF report (questions, answers, and
    leaderboard) via WeasyPrint. Synchronous -- callers MUST run this via
    `loop.run_in_executor`. Returns True on success, False if WeasyPrint
    isn't installed or rendering failed.
    """
    try:
        from weasyprint import HTML
    except ImportError:
        logger.error("WeasyPrint not installed. Run: pip install weasyprint")
        return False

    now_str = datetime.now().strftime("%d %b %Y, %I:%M %p")

    bg_css = ""
    if bg_image_b64:
        watermark_size = "300px" if style == "modern" else "240px"
        opacity = "0.04" if style == "modern" else "0.05"
        bg_css = f"""
        .watermark-circle {{ position: fixed; top: 50%; left: 50%; transform: translate(-50%, -50%);
            width: {watermark_size}; height: {watermark_size}; background-image: url('{bg_image_b64}');
            background-repeat: no-repeat; background-position: center center; background-size: cover;
            border-radius: 50%; opacity: {opacity}; z-index: 0; pointer-events: none; }}
        body > *:not(.watermark-circle) {{ position: relative; z-index: 1; }}
        """

    lb_rows_html = _build_leaderboard_rows(leaderboard, style) if leaderboard else ""
    questions_html = _build_questions_html(questions, session_polls, sections, shuffle_options, style)

    css = (_MODERN_CSS if style == "modern" else _CLASSIC_CSS).replace(
        "{title_short}", _escape_html(quiz_name[:30])
    )

    section_banner_bg = (
        "linear-gradient(135deg, #667eea, #764ba2)" if style == "modern" else "linear-gradient(90deg, #1e3a8a, #2563eb)"
    )
    css = css.replace(".section-banner { column-span: all;", f".section-banner {{ column-span: all; background: {section_banner_bg};")

    watermark_div = '<div class="watermark-circle"></div>' if bg_image_b64 else ""
    leaderboard_title = '<div class="section-title">\U0001F3C6 Leaderboard</div>' if leaderboard else ""
    leaderboard_table = (
        f"""<table class="leaderboard"><thead><tr>
            <th>Rank</th><th style="text-align:left">Participant</th><th>\u2705</th><th>\u274c</th>
            <th>Score</th><th>Acc%</th><th>Time</th></tr></thead>
            <tbody>{lb_rows_html}</tbody></table>"""
        if leaderboard else ""
    )
    footer_label = "Modern Report Edition" if style == "modern" else "Pro++ Report Edition"

    html_content = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8">
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans:wght@400;600;700&family=Noto+Sans+Devanagari:wght@400;600;700&family=Merriweather:wght@700&display=swap" rel="stylesheet">
<style>{css}{bg_css}</style></head>
<body>
{watermark_div}
<div class="report-header">
  <h1 class="report-title">{_escape_html(quiz_name or "Quiz Report")}</h1>
  <div class="report-meta">
    <span>\U0001F4DA {_escape_html(chat_title)}</span> |
    <span>\U0001F4C5 {now_str}</span> |
    <span>\u2753 {len(questions)} Questions</span> |
    <span>\u2705 +{correct_mark} / \u274c -{neg}</span>
  </div>
</div>
{leaderboard_title}
{leaderboard_table}
<div class="section-title">\U0001F4CB Questions &amp; Answers</div>
<div class="questions-container">{questions_html}</div>
<div class="footer-info">Generated by Quiz Bot &bull; {footer_label}</div>
</body></html>"""

    try:
        HTML(string=html_content, base_url=".").write_pdf(output_path)
        return True
    except Exception as e:
        logger.error("WeasyPrint PDF generation failed: %s", e, exc_info=True)
        return False


def _format_option_choices(options: list[str], indices: list[int] | int | None) -> str:
    if indices is None:
        return "Not answered"
    if isinstance(indices, int):
        indices = [indices]
    labels = []
    for idx in indices:
        try:
            i = int(idx)
        except (TypeError, ValueError):
            continue
        letter = chr(65 + i) if 0 <= i < 26 else str(i + 1)
        if 0 <= i < len(options):
            labels.append(f"{letter}) {options[i]}")
        else:
            labels.append(letter)
    return ", ".join(labels) if labels else "Not answered"


def collect_participant_mistakes(
    questions: list[dict],
    user_summary: list[dict],
    polls: dict,
) -> list[dict]:
    """Build ordered per-participant mistake lists from a completed group quiz."""
    from quizbot.runner_bot.quiz_utils import is_correct

    report_rows: list[dict] = []
    for rank, user in enumerate(user_summary, start=1):
        answers = user.get("answers", {}) or {}
        mistakes: list[dict] = []
        seen_q: set[int] = set()
        # Sort by question_index so mistakes appear in quiz order
        ordered_items = []
        for poll_id, ans in answers.items():
            pinfo = polls.get(poll_id) or {}
            q_idx = pinfo.get("question_index")
            if q_idx is None:
                continue
            try:
                qi = int(q_idx)
            except (TypeError, ValueError):
                continue
            if not (0 <= qi < len(questions)):
                continue
            ordered_items.append((qi, pinfo, ans))
        ordered_items.sort(key=lambda item: item[0])

        for qi, pinfo, ans in ordered_items:
            if qi in seen_q:
                continue
            chosen_opts = ans.get("option", [])
            correct_opts = pinfo.get("correct_option", [])
            if is_correct(chosen_opts, correct_opts):
                continue
            seen_q.add(qi)
            q = questions[qi]
            options = [str(o) for o in (pinfo.get("options") or q.get("options") or [])]
            mistakes.append({
                "q_num": qi + 1,
                "question": str(q.get("question") or ""),
                "chosen": _format_option_choices(options, chosen_opts),
                "correct": _format_option_choices(options, correct_opts),
                "explanation": str(q.get("explanation") or "").strip(),
            })

        report_rows.append({
            "rank": rank,
            "user_id": user.get("user_id"),
            "name": str(user.get("name") or "Aspirant"),
            "score": user.get("score", 0),
            "correct": int(user.get("correct", 0) or 0),
            "wrong": int(user.get("wrong", 0) or 0),
            "mistakes": mistakes,
        })
    return report_rows


def _render_group_mistakes_fitz_fallback(
    quiz_name: str,
    chat_title: str,
    participant_rows: list[dict],
    correct_mark: float,
    neg: float,
    total_mistakes: int,
    output_path: str,
) -> bool:
    """Pure PyMuPDF fallback renderer when WeasyPrint is unavailable or crashes."""
    try:
        import fitz
    except ImportError:
        logger.error("Neither WeasyPrint nor PyMuPDF is available for group mistakes PDF")
        return False

    now_str = datetime.now().strftime("%d %b %Y, %I:%M %p")
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)  # A4
    margin_x = 40
    max_w = 595 - 2 * margin_x
    y = 48.0

    def _new_page() -> None:
        nonlocal page, y
        page = doc.new_page(width=595, height=842)
        y = 44.0

    def _wrap_lines(text: str, fontsize: float) -> list[str]:
        chars_per_line = max(40, int(max_w / (fontsize * 0.52)))
        out: list[str] = []
        for para in str(text or "").splitlines() or [""]:
            words = para.split()
            if not words:
                out.append("")
                continue
            cur = words[0]
            for w in words[1:]:
                if len(cur) + 1 + len(w) <= chars_per_line:
                    cur += " " + w
                else:
                    out.append(cur)
                    cur = w
            out.append(cur)
        return out

    def _draw_text(text: str, fontsize: float = 9.5, color: tuple = (0.12, 0.16, 0.23), bold: bool = False, indent: float = 0.0, space_after: float = 2.0) -> None:
        nonlocal y
        fontname = "hebo" if bold else "helv"
        line_h = fontsize * 1.38
        for line in _wrap_lines(text, fontsize):
            if y + line_h > 800:
                _new_page()
            safe_line = line.encode("latin-1", errors="replace").decode("latin-1")
            page.insert_text((margin_x + indent, y), safe_line, fontsize=fontsize, fontname=fontname, color=color)
            y += line_h
        y += space_after

    # Header banner
    page.draw_rect(fitz.Rect(margin_x, 30, 595 - margin_x, 82), color=None, fill=(0.12, 0.23, 0.54))
    title_safe = f"Group Mistakes Report - {quiz_name or 'Quiz'}".encode("latin-1", errors="replace").decode("latin-1")
    meta_safe = (
        f"{chat_title} | {now_str} | {len(participant_rows)} Participants | {total_mistakes} Mistakes | +{correct_mark:g} / -{neg:g}"
    ).encode("latin-1", errors="replace").decode("latin-1")
    page.insert_text((margin_x + 12, 54), title_safe[:80], fontsize=13.5, fontname="hebo", color=(1, 1, 1))
    page.insert_text((margin_x + 12, 71), meta_safe[:105], fontsize=8.5, fontname="helv", color=(0.9, 0.92, 1))
    y = 100.0

    for row in participant_rows:
        if y > 745:
            _new_page()
        score_str = f"{float(row['score']):g}"
        _draw_text(
            f"#{row['rank']} {row['name']}  |  Score: {score_str}  |  Correct: {row['correct']}  |  Wrong: {row['wrong']}",
            fontsize=11,
            color=(0.12, 0.23, 0.54),
            bold=True,
            space_after=4,
        )
        if not row["mistakes"]:
            _draw_text("All attempted questions answered correctly (0 mistakes)!", fontsize=9.5, color=(0.04, 0.45, 0.25), indent=8, space_after=8)
            continue
        for m in row["mistakes"]:
            if y > 730:
                _new_page()
            _draw_text(f"Q{m['q_num']}: {m['question']}", fontsize=9.5, bold=True, indent=6, space_after=1.5)
            _draw_text(f"Your Answer: {m['chosen']}", fontsize=9, color=(0.72, 0.11, 0.11), indent=14, space_after=1.0)
            _draw_text(f"Correct Answer: {m['correct']}", fontsize=9, color=(0.08, 0.50, 0.24), indent=14, space_after=1.0)
            if m["explanation"]:
                _draw_text(f"Explanation: {m['explanation']}", fontsize=8.5, color=(0.47, 0.21, 0.06), indent=14, space_after=2.0)
            y += 4.0
        y += 6.0

    _draw_text("Shikimori Quiz Studio | Created by @NotSoErudite (Mukesh)", fontsize=8, color=(0.55, 0.6, 0.67), space_after=0)
    try:
        doc.save(output_path, deflate=True)
        return True
    except Exception as exc:
        logger.error("PyMuPDF fallback group mistakes PDF failed: %s", exc, exc_info=True)
        return False
    finally:
        doc.close()


def render_group_mistakes_pdf(
    quiz_name: str,
    chat_title: str,
    questions: list[dict],
    user_summary: list[dict],
    polls: dict,
    correct_mark: float,
    neg: float,
    output_path: str,
) -> bool:
    """Render a group mistakes PDF covering all participants' wrong answers.
    Tries WeasyPrint first, then falls back cleanly to PyMuPDF."""
    participant_rows = collect_participant_mistakes(questions, user_summary, polls)
    total_mistakes = sum(len(row["mistakes"]) for row in participant_rows)
    if not participant_rows or total_mistakes == 0:
        return False

    now_str = datetime.now().strftime("%d %b %Y, %I:%M %p")
    sections_html: list[str] = []
    for row in participant_rows:
        name_html = _escape_html(row["name"])
        score_str = f"{float(row['score']):g}"
        header_html = (
            f'<div class="p-header">'
            f'<span class="p-name">#{row["rank"]} {name_html}</span>'
            f'<span class="p-stats">Score: {score_str} &bull; ✅ {row["correct"]} &bull; ❌ {row["wrong"]}</span>'
            f'</div>'
        )
        if not row["mistakes"]:
            cards_html = '<div class="no-mistakes">🎉 All attempted questions answered correctly (0 mistakes)!</div>'
        else:
            card_parts = []
            for m in row["mistakes"]:
                exp_html = (
                    f'<div class="m-exp">💡 <b>Explanation:</b> {_safe_html(m["explanation"])}</div>'
                    if m["explanation"]
                    else ""
                )
                card_parts.append(
                    f'<div class="m-card">'
                    f'<div class="m-q"><span class="m-badge">Q{m["q_num"]}</span> {_safe_html(m["question"])}</div>'
                    f'<div class="m-wrong">❌ <b>Your Answer:</b> {_safe_html(m["chosen"], render_math=False)}</div>'
                    f'<div class="m-right">✅ <b>Correct Answer:</b> {_safe_html(m["correct"], render_math=False)}</div>'
                    f'{exp_html}'
                    f'</div>'
                )
            cards_html = "".join(card_parts)
        sections_html.append(f'<div class="p-block">{header_html}{cards_html}</div>')

    mistakes_css = """
    @page { size: A4; margin: 1.4cm 1.4cm 1.8cm 1.4cm;
      @bottom-center { content: "Shikimori Quiz Studio™ • Page " counter(page); font-family: 'Noto Sans', sans-serif; font-size: 8.5pt; color: #64748b; } }
    body { font-family: 'Noto Sans', 'Noto Sans Devanagari', sans-serif; color: #1e293b; font-size: 9.5pt; line-height: 1.45; }
    .header { text-align: center; padding: 14px 18px; margin-bottom: 16px; background: linear-gradient(135deg, #1e3a8a, #4338ca); color: white; border-radius: 8px; }
    .header h1 { margin: 0 0 6px 0; font-size: 16pt; }
    .meta { font-size: 8.5pt; opacity: 0.92; }
    .p-block { margin-bottom: 16px; }
    .p-header { display: flex; justify-content: space-between; align-items: center; background: #e0e7ff; color: #1e3a8a; padding: 7px 12px; border-radius: 6px; font-weight: 700; margin-bottom: 8px; page-break-after: avoid; }
    .p-stats { font-size: 8.5pt; font-weight: 600; color: #312e81; }
    .no-mistakes { padding: 8px 12px; background: #ecfdf5; border-left: 3px solid #10b981; color: #065f46; border-radius: 4px; font-size: 9pt; }
    .m-card { border: 1px solid #e2e8f0; border-left: 3px solid #ef4444; border-radius: 5px; padding: 8px 10px; margin-bottom: 8px; background: #ffffff; page-break-inside: avoid; break-inside: avoid; }
    .m-q { font-weight: 600; margin-bottom: 5px; color: #0f172a; }
    .m-badge { background: #1e3a8a; color: white; padding: 1px 6px; border-radius: 3px; font-size: 8pt; margin-right: 6px; }
    .m-wrong { color: #b91c1c; background: #fef2f2; padding: 3px 6px; border-radius: 4px; margin-bottom: 3px; font-size: 8.8pt; }
    .m-right { color: #15803d; background: #f0fdf4; padding: 3px 6px; border-radius: 4px; margin-bottom: 3px; font-size: 8.8pt; }
    .m-exp { margin-top: 4px; padding: 5px 7px; background: #fffbeb; border-left: 2px solid #d97706; color: #78350f; font-size: 8.3pt; border-radius: 0 3px 3px 0; }
    .footer { text-align: center; font-size: 7.5pt; color: #94a3b8; margin-top: 16px; border-top: 1px solid #e2e8f0; padding-top: 6px; }
    """

    html_content = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><style>{mistakes_css}</style></head>
<body>
<div class="header">
  <h1>📝 Group Mistakes Report — {_escape_html(quiz_name or "Quiz")}</h1>
  <div class="meta">📚 {_escape_html(chat_title)} &bull; 📅 {now_str} &bull; 👥 {len(participant_rows)} Participants &bull; ❌ {total_mistakes} Total Mistakes &bull; ✅ +{correct_mark:g} / -{neg:g}</div>
</div>
{"".join(sections_html)}
<div class="footer">Shikimori Quiz Studio™ &bull; Created by @NotSoErudite (Mukesh)™</div>
</body></html>"""

    try:
        from weasyprint import HTML
        HTML(string=html_content, base_url=".").write_pdf(output_path)
        return True
    except Exception as e:
        logger.warning("WeasyPrint group mistakes PDF failed (%s); falling back to PyMuPDF", e)
        return _render_group_mistakes_fitz_fallback(
            quiz_name,
            chat_title,
            participant_rows,
            correct_mark,
            neg,
            total_mistakes,
            output_path,
        )
