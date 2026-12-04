"""
Advance Quiz Bot — Open Source Project
This project was originally developed by Gagan (github.com/devgaganin).
Reference: https://t.me/advance_quiz_bot
The codebase has been reviewed and verified with the assistance of Claude AI.
"""

from __future__ import annotations

import json
import logging
from typing import Optional

from quizbot.creator_bot.parsing import (
    MAX_OPTIONS, MIN_OPTIONS, filter_words, parse_question_block,
    split_question_blocks, strip_source_noise,
)

logger = logging.getLogger(__name__)


def _process_txt(content: str, remove_words: list[str], out_questions: list[dict]) -> int:
    """Parse a .txt upload using the same block-parsing engine as pasted
    text, plus the legacy `RT:`/`ID:`/`<ggn>...</ggn>` structured-field
    style for reply_text/file_id metadata."""
    ggn_blocks: list[str] = []

    def _replace_ggn(match) -> str:
        placeholder = f"GGN_PLACEHOLDER_{len(ggn_blocks)}"
        ggn_blocks.append(match.group(1))
        return f"RT: <ggn>{placeholder}</ggn>"

    import re

    protected = re.sub(r"<ggn>(.*?)</ggn>", _replace_ggn, content, flags=re.DOTALL)

    blocks = split_question_blocks(protected)
    processed = 0

    for block in blocks:
        if not block.strip():
            continue
        lines = block.strip().split("\n")
        has_structured = any(ln.strip().startswith(("RT:", "ID:")) for ln in lines)

        reply_text: Optional[str] = None
        file_id: Optional[str] = None
        core_lines = lines

        if has_structured:
            reply_text, file_id, core_lines = None, None, []
            for ln in lines:
                stripped = ln.strip()
                if stripped.startswith("RT:"):
                    rt_content = stripped[3:].strip()
                    ph_match = re.search(r"<ggn>GGN_PLACEHOLDER_(\d+)</ggn>", rt_content)
                    if ph_match:
                        idx = int(ph_match.group(1))
                        reply_text = ggn_blocks[idx] if idx < len(ggn_blocks) else rt_content
                    else:
                        reply_text = rt_content
                    if remove_words:
                        reply_text = filter_words(reply_text, remove_words)
                    reply_text = strip_source_noise(reply_text)
                elif stripped.startswith("ID:"):
                    file_id = strip_source_noise(stripped[3:].strip())
                else:
                    core_lines.append(ln)

        parsed = parse_question_block("\n".join(core_lines))
        if not parsed or isinstance(parsed["correct_option_id"], list):
            continue

        q_text = parsed["question"]
        opts = parsed["options"]
        exp = parsed.get("explanation")
        ctx_text = parsed.get("context")
        if remove_words:
            q_text = filter_words(q_text, remove_words)
            opts = [filter_words(o, remove_words) for o in opts]
            if exp:
                exp = filter_words(exp, remove_words)
            if ctx_text:
                ctx_text = filter_words(ctx_text, remove_words)
        q_text = strip_source_noise(q_text)
        opts = [strip_source_noise(o) for o in opts]
        if exp:
            exp = strip_source_noise(exp)
        if ctx_text:
            ctx_text = strip_source_noise(ctx_text)

        if not q_text or len(opts) < 2:
            continue

        out_questions.append(
            {
                "question": q_text, "options": opts,
                "correct_option_id": parsed["correct_option_id"],
                "explanation": exp, "reply_text": reply_text, "file_id": file_id,
                "context": ctx_text or None,
            }
        )
        processed += 1

    return processed


def _process_json(raw: dict, remove_words: list[str], out_questions: list[dict]) -> int:
    """Parse the simple JSON schema:
    `{"questions": [{"question_text", "options": [{"id","text"}],
    "correct_option_id", "explanation"?, "reference_text"?, "file_id"?}]}`
    """
    questions = raw.get("questions")
    if not isinstance(questions, list):
        raise ValueError("'questions' should be an array.")

    processed = 0
    for q in questions:
        try:
            if not isinstance(q, dict):
                continue
            if not all(k in q for k in ("question_text", "options", "correct_option_id")):
                continue
            question_text = q["question_text"]
            if remove_words:
                question_text = filter_words(question_text, remove_words)
            question_text = strip_source_noise(question_text)

            options_data = q["options"]
            if not isinstance(options_data, list) or not (MIN_OPTIONS <= len(options_data) <= MAX_OPTIONS):
                continue

            options: list[str] = []
            id_to_index: dict = {}
            for opt in options_data:
                if not isinstance(opt, dict) or "id" not in opt or "text" not in opt:
                    continue
                text = opt["text"]
                if remove_words:
                    text = filter_words(text, remove_words)
                text = strip_source_noise(text)
                if not text:
                    continue
                id_to_index[opt["id"]] = len(options)
                options.append(text)
            if not (MIN_OPTIONS <= len(options) <= MAX_OPTIONS):
                continue

            correct_id = q["correct_option_id"]
            if correct_id not in id_to_index:
                continue
            correct_index = id_to_index[correct_id]

            explanation = q.get("explanation")
            if explanation and remove_words:
                explanation = filter_words(explanation, remove_words)
            if explanation:
                explanation = strip_source_noise(explanation)

            reply_text = q.get("reference_text")
            if reply_text and remove_words:
                reply_text = filter_words(reply_text, remove_words)
            if reply_text:
                reply_text = strip_source_noise(reply_text)

            ctx_text = q.get("context") or q.get("caselet")
            if ctx_text and remove_words:
                ctx_text = filter_words(ctx_text, remove_words)
            if ctx_text:
                ctx_text = strip_source_noise(ctx_text)

            out_questions.append(
                {
                    "question": question_text, "options": options,
                    "correct_option_id": correct_index, "explanation": explanation,
                    "reply_text": reply_text, "file_id": q.get("file_id"),
                    "context": ctx_text or None,
                }
            )
            processed += 1
        except Exception:
            logger.debug("Skipped malformed question in JSON import", exc_info=True)
            continue
    return processed


def process_uploaded_file(
    content: bytes, filename: str, out_questions: list[dict], remove_words: list[str]
) -> tuple[Optional[int], Optional[str]]:
    """Parse an uploaded .txt or .json quiz-question file (bytes already in
    memory) and append parsed questions to `out_questions` in place.
    Returns (count_processed, error_message).
    """
    lower = filename.lower()
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return None, "❌ File is not valid UTF-8 text."

    try:
        if lower.endswith(".json"):
            data = json.loads(text)
            if not isinstance(data, dict) or "questions" not in data:
                return None, "❌ Invalid JSON format. Expected an object with a 'questions' array."
            count = _process_json(data, remove_words, out_questions)
        elif lower.endswith(".txt"):
            count = _process_txt(text, remove_words, out_questions)
        else:
            return None, "❌ Only .txt and .json files are supported."
        return count, None
    except json.JSONDecodeError as exc:
        return None, f"❌ Invalid JSON format: {exc}"
    except Exception as exc:
        logger.exception("process_uploaded_file failed for %s", filename)
        return None, f"⚠️ Error processing file: {exc}"


def export_quiz_markdown(quiz_name: str, questions: list[dict]) -> str:
    """Export a quiz's questions to clean, human-readable Markdown."""
    lines = [f"# {quiz_name}", ""]
    for idx, q in enumerate(questions, start=1):
        lines.append(f"## Q{idx}. {q.get('question', '').strip()}")
        coid = q.get("correct_option_id", 0)
        correct_set = set(coid) if isinstance(coid, list) else {coid}
        for opt_idx, opt in enumerate(q.get("options", [])):
            mark = "✅" if opt_idx in correct_set else "  "
            label = chr(65 + opt_idx) if opt_idx < 26 else str(opt_idx + 1)
            lines.append(f"- {mark} {label}) {opt}")
        if q.get("explanation"):
            lines.append(f"  > Explanation: {q['explanation']}")
        lines.append("")
    return "\n".join(lines)


def export_quiz_anki_tsv(questions: list[dict]) -> str:
    """Export a quiz as tab-separated Anki flashcards (Front<TAB>Back)."""
    rows: list[str] = []
    for q in questions:
        q_text = str(q.get("question", "")).replace("\t", " ").replace("\n", "<br>")
        opts = q.get("options", [])
        coid = q.get("correct_option_id", 0)
        correct_set = set(coid) if isinstance(coid, list) else {coid}
        ans_parts = [str(opts[i]) for i in sorted(correct_set) if 0 <= i < len(opts)]
        back = ", ".join(ans_parts)
        if q.get("explanation"):
            back += f"<br><br><i>{q['explanation']}</i>"
        back = back.replace("\t", " ").replace("\n", "<br>")
        rows.append(f"{q_text}\t{back}")
    return "\n".join(rows)
