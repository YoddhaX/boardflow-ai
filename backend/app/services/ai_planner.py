from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Optional

import httpx

from app.config import settings
from app.models.schemas import (
    AnimationType,
    AnnotationItem,
    AnnotationPlan,
    AnnotationType,
    Position,
    Size,
    TranscriptResult,
    TranscriptSegment,
)
from app.services.layout_manager import (
    BBox,
    LayoutConfig,
    analyze_layout,
    find_available_position,
    validate_annotation_layout,
)

logger = logging.getLogger(__name__)


def analyze_board_canvas(image_path: str | Path) -> dict:
    """Backward-compatible wrapper returning layout analysis summary."""
    layout = analyze_layout(image_path)
    primary = layout.safe_zones[0].to_bbox(layout.canvas_width, layout.canvas_height)
    return {
        "width": layout.canvas_width,
        "height": layout.canvas_height,
        "is_dark_board": layout.is_dark_board,
        "primary_ink": layout.primary_ink,
        "accent_ink": layout.accent_ink,
        "formula_ink": layout.formula_ink,
        "highlight_color": layout.highlight_color,
        "free_box": (primary.x, primary.y, primary.width, primary.height),
        "layout": layout,
    }


_EQUATION_PATTERN = re.compile(
    r"([A-Za-z0-9][A-Za-z0-9_+\-*/×÷^²³ ]*\s*=\s*[^\n,;]+)"
)
_NUMBER_ASSIGN_PATTERN = re.compile(
    r"\b([a-zA-Z])\s*(?:equals|is equal to|is|=)\s*([-+]?\d+(?:\.\d+)?(?:\s*(?:cm²|cm|m/s²|m/s|m|kg|N|s|units))?)",
    re.IGNORECASE,
)
_COORD_PAIR_PATTERN = re.compile(
    r"(?:([A-Z])\s*)?\(?\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\)?"
)
_OPTION_ANS_PATTERN = re.compile(
    r"(?:option(?:\s+number)?\s+)?\b([A-Da-d])\s+(?:will be|is)\s+(?:the\s+)?answer",
    re.IGNORECASE,
)
_STEP_CUE_PATTERN = re.compile(
    r"\b(step\s*\d+|given|formula|therefore|thus|hence|finally)\b",
    re.IGNORECASE,
)


def _normalize_spoken_math(text: str) -> str:
    """Convert spoken math & unit phrases into clean symbolic board notation."""
    cleaned = text.strip()
    replacements = [
        (r"\bsquare centimeters\b", "cm²"),
        (r"\bcentimeters\b", "cm"),
        (r"\bmeters per second squared\b", "m/s²"),
        (r"\bkilograms\b", "kg"),
        (r"\bnewtons\b", "N"),
        (r"\bis equal to\b", "="),
        (r"\bequals\b", "="),
        (r"\bx\s*2\b", "x₂"),
        (r"\bx\s*1\b", "x₁"),
        (r"\by\s*2\b", "y₂"),
        (r"\by\s*1\b", "y₁"),
        (r"\bz\s*2\b", "z₂"),
        (r"\bz\s*1\b", "z₁"),
        (r"\bwhole square\b", ")²"),
        (r"\bunder root of\b", "√("),
        (r"\bunder root\b", "√"),
        (r"\bplus\b", "+"),
        (r"\bminus\b", "-"),
        (r"\btimes\b", "×"),
        (r"\bmultiplied by\b", "×"),
        (r"\bdivided by\b", "/"),
        (r"\bsquared\b", "²"),
        (r"\bcubed\b", "³"),
        (r"\bpi\b", "π"),
        (r"\btheta\b", "θ"),
        (r"\bdelta\b", "Δ"),
    ]
    for pattern, repl in replacements:
        cleaned = re.sub(pattern, repl, cleaned, flags=re.IGNORECASE)

    # Fix ")²" openings on expressions like "x₂ - x₁)², 4 - 1)²" -> "(x₂ - x₁)²"
    cleaned = re.sub(r"([A-Za-z0-9₁₂]+\s*[-+]\s*[A-Za-z0-9₁₂]+)\)\²", r"(\1)²", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _extract_concise_board_lines(seg: TranscriptSegment, state: dict) -> list[dict]:
    """Convert a narration segment into structured, non-duplicate board steps."""
    raw = seg.text.strip()
    lower = raw.lower()
    norm = _normalize_spoken_math(raw)
    items: list[dict] = []

    # 1. Coordinate pairs (e.g., "points A 1, 2 and 4, 6")
    coords = _COORD_PAIR_PATTERN.findall(raw)
    if coords and ("point" in lower or "between" in lower or "options" in lower or len(coords) >= 2):
        if not state.get("given_shown"):
            items.append({"kind": "label", "content": "Given:", "col": 0})
            state["given_shown"] = True
        labels = ["A", "B", "C", "D"]
        for lbl, x_val, y_val in coords[:2]:
            cidx = state.get("coord_idx", 0)
            name = lbl if lbl else labels[min(cidx, len(labels) - 1)]
            state["coord_idx"] = cidx + 1
            items.append({"kind": "handwriting", "content": f"{name} = ({x_val}, {y_val})", "highlight": False, "col": 0})
        return items

    # 2. Skip pure MCQ option reading / greetings / conversational intros / sign-off
    if "options are" in lower and not _OPTION_ANS_PATTERN.search(raw):
        return []
    if any(p in lower for p in ["hello students", "let's solve this question", "thank you"]):
        if not _EQUATION_PATTERN.search(norm) and not _NUMBER_ASSIGN_PATTERN.search(raw):
            return []

    # 3. Option answer (e.g., "option number c will be the answer")
    opt_m = _OPTION_ANS_PATTERN.search(raw)
    if opt_m:
        ans_letter = opt_m.group(1).upper()
        items.append({"kind": "label", "content": "Final Answer:", "col": 1})
        items.append({"kind": "handwriting", "content": f"Option ({ans_letter})", "highlight": True, "col": 1})
        return items

    # 4. General formula detection (e.g. √((x₂ - x₁)² + (y₂ - y₁)²))
    if "√" in norm and ("x₂" in norm or "y₂" in norm):
        if "z₂" in norm:
            # Skip optional 3D aside so 2D board stays clean
            return []
        if not state.get("formula_shown"):
            items.append({"kind": "label", "content": "Formula:", "col": 0})
            state["formula_shown"] = True
        items.append({"kind": "handwriting", "content": "d = √((x2 - x1)² + (y2 - y1)²)", "highlight": True, "col": 0})
        return items

    # 5. Substitution / intermediate square steps (e.g. "(4 - 1)² + (6 - 2)²" or "3² + 4²" or "9 + 16")
    if "x₂" in lower or ("write as" in lower and ")²" in norm):
        m_sub = re.search(r"(\(\d+\s*-\s*\d+\)²)", norm)
        if m_sub:
            if not state.get("sub_shown"):
                items.append({"kind": "label", "content": "Calculation:", "col": 1})
                state["sub_shown"] = True
            items.append({"kind": "handwriting", "content": m_sub.group(1), "highlight": False, "col": 1})
            return items

    if "3² + 4²" in norm or "9 + 16" in norm or "√25" in norm:
        if not state.get("sub_shown"):
            items.append({"kind": "label", "content": "Calculation:", "col": 1})
            state["sub_shown"] = True
        if "3² + 4²" in norm:
            items.append({"kind": "handwriting", "content": "d = √(3² + 4²)", "highlight": False, "col": 1})
        if "9 + 16" in norm:
            items.append({"kind": "handwriting", "content": "d = √(9 + 16)", "highlight": False, "col": 1})
        if "√25" in norm or "√ 25" in norm:
            items.append({"kind": "handwriting", "content": "d = √25", "highlight": False, "col": 1})
        return items

    # 6. General step cues & equations (Math, Physics, Geometry)
    step_match = _STEP_CUE_PATTERN.search(raw)
    if step_match:
        cue = step_match.group(1).title()
        if cue.lower() in {"therefore", "thus", "hence", "finally"}:
            items.append({"kind": "label", "content": f"∴ {cue}:", "col": 1})
        elif cue.lower() in {"given", "formula"}:
            items.append({"kind": "label", "content": f"{cue}:", "col": 0})

    clauses = [c.strip(" .,;:") for c in re.split(r"[,;]|\band\b|\bwhich gives\b|\bso\b", norm) if c.strip(" .,;:")]
    seen_contents: set[str] = set()
    for clause in clauses:
        assigns = _NUMBER_ASSIGN_PATTERN.findall(clause)
        eqs = _EQUATION_PATTERN.findall(clause)
        if assigns:
            for var, val in assigns[:2]:
                expr = f"{var.strip()} = {val.strip()}"
                if expr.lower() not in seen_contents:
                    seen_contents.add(expr.lower())
                    target_col = 1 if state.get("sub_shown") else 0
                    items.append({"kind": "handwriting", "content": expr, "highlight": True, "col": target_col})
        elif eqs:
            for eq in eqs[:2]:
                eq_clean = eq.strip(" .,;:")
                if eq_clean.lower().startswith("area "):
                    eq_clean = "Area" + eq_clean[4:]
                if len(eq_clean) >= 3 and eq_clean.lower() not in seen_contents:
                    seen_contents.add(eq_clean.lower())
                    items.append({"kind": "handwriting", "content": eq_clean, "highlight": True, "col": 0})

    if not items and len(norm.split()) <= 10:
        items.append({"kind": "handwriting", "content": norm, "highlight": False, "col": 0})

    return items


async def _try_llm_plan(
    transcript: TranscriptResult,
    layout: LayoutConfig,
) -> Optional[AnnotationPlan]:
    if not settings.openai_api_key:
        return None

    primary = layout.safe_zones[0].to_bbox(layout.canvas_width, layout.canvas_height)
    system_prompt = (
        "You are an expert educational whiteboard choreographer. "
        "Output ONLY valid JSON matching:\n"
        '{"annotations": [{"id": "a1", "start_time": 1.0, "end_time": 2.5, '
        '"type": "handwriting|highlight|circle|arrow|line|text", '
        '"content": "...", "position": {"x": 300, "y": 100}, '
        '"color": "#111827", "font_size": 24, "animation": "write|draw"}]}\n'
        f"Canvas size: {layout.canvas_width}x{layout.canvas_height}. "
        f"Safe solution region: x={primary.x}..{primary.x2}, y={primary.y}..{primary.y2}. "
        f"Use primary ink {layout.primary_ink}, formula ink {layout.formula_ink}, "
        f"accent {layout.accent_ink}, highlight #FFFF00."
    )
    user_payload = {
        "duration": transcript.duration,
        "segments": [{"start": s.start, "end": s.end, "text": s.text} for s in transcript.segments],
    }

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                json={
                    "model": settings.openai_model,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": json.dumps(user_payload)},
                    ],
                    "temperature": 0.2,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            raw_json = json.loads(data["choices"][0]["message"]["content"])
            items = [AnnotationItem.model_validate(a) for a in raw_json.get("annotations", [])]
            if items:
                return AnnotationPlan(
                    annotations=items,
                    image_width=layout.canvas_width,
                    image_height=layout.canvas_height,
                    duration=max(1.0, transcript.duration),
                )
    except Exception as exc:
        logger.warning("LLM planning failed, falling back to local planner: %s", exc)
    return None


async def generate_annotation_plan(
    image_path: str | Path,
    transcript: TranscriptResult,
    use_llm: bool = True,
) -> AnnotationPlan:
    """Generate a collision-free, structured AnnotationPlan using layout_manager."""
    layout = analyze_layout(image_path)
    w, h = layout.canvas_width, layout.canvas_height
    font_size = max(20, min(34, int(h * 0.048)))

    existing_bboxes: list[BBox] = [
        pz.to_bbox(w, h) for pz in layout.protection_zones
    ]

    if use_llm:
        llm_plan = await _try_llm_plan(transcript, layout)
        if llm_plan is not None:
            resolved: list[AnnotationItem] = []
            for ann in llm_plan.annotations:
                if ann.type == AnnotationType.highlight:
                    resolved.append(ann)
                    continue
                placed, bbox = find_available_position(
                    ann, layout.safe_zones, existing_bboxes, w, h, min_spacing=10
                )
                existing_bboxes.append(bbox)
                resolved.append(placed)
            return llm_plan.model_copy(update={"annotations": resolved})

    annotations: list[AnnotationItem] = []
    ann_idx = 1
    state: dict = {}

    if transcript.segments:
        first_start = max(0.2, transcript.segments[0].start)
        header_ann = AnnotationItem(
            id=f"ann_{ann_idx}",
            start_time=round(first_start, 2),
            end_time=round(first_start + 0.8, 2),
            type=AnnotationType.text,
            content="SOLUTION:",
            position=Position(x=0, y=0),
            color=layout.accent_ink,
            font_size=font_size + 2,
            animation=AnimationType.write,
        )
        placed_hdr, hdr_bbox = find_available_position(
            header_ann, layout.safe_zones, existing_bboxes, w, h, min_spacing=10, preferred_col=0
        )
        existing_bboxes.append(hdr_bbox)
        annotations.append(placed_hdr)
        ann_idx += 1

    for seg in transcript.segments:
        extracted = _extract_concise_board_lines(seg, state)
        if not extracted:
            continue
        seg_dur = max(0.8, seg.end - seg.start)
        slot_dur = seg_dur / max(1, len(extracted))

        for i, item in enumerate(extracted):
            t_start = seg.start + i * slot_dur
            t_end = min(transcript.duration, t_start + max(0.75, slot_dur * 0.85))
            kind = item["kind"]
            content = item["content"]
            pref_col = int(item.get("col", 0))

            if kind == "label":
                lbl_ann = AnnotationItem(
                    id=f"ann_{ann_idx}",
                    start_time=round(t_start, 2),
                    end_time=round(t_end, 2),
                    type=AnnotationType.text,
                    content=content,
                    position=Position(x=0, y=0),
                    color=layout.accent_ink,
                    font_size=font_size,
                    animation=AnimationType.write,
                )
                placed_lbl, lbl_bbox = find_available_position(
                    lbl_ann, layout.safe_zones, existing_bboxes, w, h, min_spacing=10, preferred_col=pref_col
                )
                existing_bboxes.append(lbl_bbox)
                annotations.append(placed_lbl)
                ann_idx += 1

            elif kind == "handwriting":
                is_eq = "=" in content or any(op in content for op in ["+", "-", "×", "/", "²", "√"])
                color = layout.formula_ink if is_eq else layout.primary_ink
                hw_ann = AnnotationItem(
                    id=f"ann_{ann_idx}",
                    start_time=round(t_start, 2),
                    end_time=round(t_end, 2),
                    type=AnnotationType.handwriting,
                    content=content,
                    position=Position(x=0, y=0),
                    color=color,
                    font_size=font_size,
                    animation=AnimationType.write,
                )
                placed_hw, hw_bbox = find_available_position(
                    hw_ann, layout.safe_zones, existing_bboxes, w, h, min_spacing=10, preferred_col=pref_col
                )
                existing_bboxes.append(hw_bbox)
                annotations.append(placed_hw)
                ann_idx += 1

                if item.get("highlight"):
                    hl_start = min(transcript.duration - 0.1, t_end + 0.05)
                    hl_end = min(transcript.duration, hl_start + 0.65)
                    annotations.append(
                        AnnotationItem(
                            id=f"ann_{ann_idx}",
                            start_time=round(hl_start, 2),
                            end_time=round(hl_end, 2),
                            type=AnnotationType.highlight,
                            content=placed_hw.content,
                            position=Position(x=max(0, hw_bbox.x - 4), y=max(0, hw_bbox.y - 2)),
                            size=Size(width=hw_bbox.width + 8, height=hw_bbox.height + 4),
                            color=layout.highlight_color,
                            animation=AnimationType.draw,
                        )
                    )
                    ann_idx += 1

    plan = AnnotationPlan(
        annotations=annotations,
        image_width=w,
        image_height=h,
        duration=max(1.0, transcript.duration),
    )
    warnings = validate_annotation_layout(plan, layout.protection_zones)
    if warnings:
        logger.warning("Layout validation warnings: %s", warnings)
    return plan
