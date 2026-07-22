from __future__ import annotations

"""
Natural-language-ish pipeline for personal free mode.

Parses simple intents and chains workers:
- face swap
- image gen + overlay compose
- subtitle overlay
"""

import re
from typing import Any, Callable, Dict, List

from app.config import Settings
from app.workers import compose as compose_worker
from app.workers import face_swap as face_swap_worker
from app.workers import image_gen as image_gen_worker


ProgressCb = Callable[[float, str], None]


def parse_command(text: str) -> Dict[str, Any]:
    t = (text or "").strip()
    low = t.lower()
    intents: List[str] = []

    if any(k in low for k in ["얼굴", "페이스", "face", "바꿔", "swap", "합성해"]):
        intents.append("face_swap")
    if any(k in low for k in ["만들어", "생성", "generate", "그려", "이미지"]):
        intents.append("image_gen")
    if any(k in low for k in ["올려", "붙여", "오버레이", "overlay", "오른쪽", "왼쪽", "위에"]):
        intents.append("compose")
    if any(k in low for k in ["자막", "subtitle", "텍스트", "써줘"]):
        intents.append("subtitle")

    if not intents:
        # default: if both media present handled by caller; here mark compose
        intents = ["compose"]

    position = "top_right"
    if any(k in low for k in ["왼쪽", "left"]):
        position = "top_left"
    if any(k in low for k in ["가운데", "center", "중앙"]):
        position = "center"
    if any(k in low for k in ["아래", "bottom"]):
        position = "bottom_right"

    # crude subtitle extract: ... 자막 "..." or 자막: ...
    subtitle = ""
    m = re.search(r'자막\s*[:：]?\s*[\"“]?([^\"”\n]+)[\"”]?', t)
    if m:
        subtitle = m.group(1).strip()
    else:
        m2 = re.search(r'subtitle\s*[:：]?\s*[\"“]?([^\"”\n]+)[\"”]?', t, re.I)
        if m2:
            subtitle = m2.group(1).strip()

    # image prompt: after 만들어/생성 keywords
    prompt = t
    for key in ["만들어줘", "만들어", "생성해줘", "생성", "generate", "그려줘"]:
        if key in low:
            idx = low.find(key)
            # take text before keyword as prompt-ish, or whole
            prompt = t[: idx if idx > 0 else len(t)].strip(" ,./") or t
            break

    return {
        "intents": intents,
        "position": position,
        "subtitle": subtitle,
        "prompt": prompt,
        "raw": t,
    }


def run(request: Dict[str, Any], settings: Settings, progress: ProgressCb) -> Dict[str, Any]:
    command = request.get("command") or ""
    parsed = parse_command(command)
    steps: List[Dict[str, Any]] = []
    video_file = request.get("video_file")
    face_file = request.get("face_file")
    image_file = request.get("image_file")
    current_video = video_file
    current_image = image_file

    intents = parsed["intents"]

    # face swap first if requested and assets present
    if "face_swap" in intents and video_file and face_file:
        progress(0.1, "Pipeline: identity transfer…")
        r = face_swap_worker.run(
            {
                "video_file": video_file,
                "face_file": face_file,
                "quality": request.get("quality") or settings.face_swap_quality or "studio",
            },
            settings,
            lambda p, m: progress(0.1 + 0.55 * p, f"identity · {m}"),
        )
        # move output into uploads-like reference via outputs name; compose resolves uploads only
        # So copy/link: workers resolve uploads; for chaining, re-point by copying into uploads
        from shutil import copy2
        from uuid import uuid4

        src = settings.outputs_path / r["output_file"]
        chained = f"{uuid4().hex}_chain.mp4"
        copy2(src, settings.uploads_path / chained)
        current_video = chained
        steps.append({"step": "face_swap", "result": r})

    if "image_gen" in intents and not current_image:
        progress(0.7, "Pipeline: image generation…")
        r = image_gen_worker.run(
            {"prompt": parsed["prompt"] or command},
            settings,
            lambda p, m: progress(0.7 + 0.15 * p, f"image_gen · {m}"),
        )
        from shutil import copy2
        from uuid import uuid4

        src = settings.outputs_path / r["output_file"]
        chained = f"{uuid4().hex}_chain.png"
        copy2(src, settings.uploads_path / chained)
        current_image = chained
        steps.append({"step": "image_gen", "result": r})

    need_compose = (
        "compose" in intents
        or "subtitle" in intents
        or (current_image and current_video)
        or parsed.get("subtitle")
    )
    # If only face_swap done and nothing else, return swap result
    if not need_compose and steps and steps[-1]["step"] == "face_swap":
        progress(1.0, "Pipeline complete")
        return {
            "parsed": parsed,
            "steps": steps,
            "output_file": steps[-1]["result"]["output_file"],
            "output_url": steps[-1]["result"]["output_url"],
        }

    if not current_video:
        raise ValueError("pipeline needs a video_file (except pure image_gen).")

    if "image_gen" in intents and not current_image and not image_file:
        # pure image gen without video already handled above; if video missing was error
        pass

    progress(0.88, "Pipeline: compose…")
    r = compose_worker.run(
        {
            "video_file": current_video,
            "image_file": current_image,
            "subtitle": parsed.get("subtitle") or request.get("subtitle") or "",
            "position": parsed.get("position") or "top_right",
            "overlay_scale": float(request.get("overlay_scale") or 0.28),
        },
        settings,
        lambda p, m: progress(0.88 + 0.1 * p, f"compose · {m}"),
    )
    steps.append({"step": "compose", "result": r})
    progress(1.0, "Pipeline complete")
    return {
        "parsed": parsed,
        "steps": steps,
        "output_file": r["output_file"],
        "output_url": r["output_url"],
    }
