"""
Social upload export presets — Instagram / TikTok / YouTube.

Outputs are sized and encoded for each platform's common upload guidelines
(vertical Shorts/Reels/TikTok vs horizontal YouTube).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

# API-accepted keys
PLATFORM_KEYS = ("instagram", "tiktok", "youtube_shorts", "youtube")

# Backward-compat aliases from older quality names
_ALIASES = {
    "studio": "instagram",
    "balanced": "youtube_shorts",
    "draft": "tiktok",
    "ig": "instagram",
    "tt": "tiktok",
    "yt": "youtube",
    "shorts": "youtube_shorts",
}


def normalize_platform(value: Optional[str], default: str = "instagram") -> str:
    v = (value or default).strip().lower()
    v = _ALIASES.get(v, v)
    if v not in PLATFORM_KEYS:
        return default
    return v


# User-facing + encode specs
PRESETS: Dict[str, Dict[str, Any]] = {
    "instagram": {
        "id": "instagram",
        "title": "Instagram",
        "subtitle": "릴스 · 스토리 · 피드 세로",
        "badge": "세로 추천",
        "width": 1080,
        "height": 1920,
        "aspect_label": "9:16",
        "res_label": "1080×1920 (Full HD 세로)",
        "fps": 30,
        "crf": 18,
        "audio_br": "192k",
        "x264_preset": "medium",
        "profile": "high",
        "fit": "cover",  # center-crop fill
        "hint": (
            "<strong>Instagram</strong> — 릴스·스토리 기준 <strong>1080×1920 (9:16)</strong>. "
            "가운데를 기준으로 잘라 Full HD 세로로 저장합니다. H.264 · 고화질(CRF 18) · 오디오 192kbps. "
            "앱에 올리면 추가 압축이 있으므로 이 해상도가 가장 무난합니다."
        ),
        "bullets": [
            "해상도: 1080×1920 (9:16 세로)",
            "맞춤: 화면을 꽉 채우도록 가운데 크롭",
            "프레임: 최대 30fps",
            "인코딩: H.264 High · CRF 18 (업로드용 고화질)",
            "오디오: AAC 192kbps",
            "용도: 릴스, 스토리, 세로 피드 영상",
        ],
    },
    "tiktok": {
        "id": "tiktok",
        "title": "TikTok",
        "subtitle": "틱톡 세로 영상",
        "badge": None,
        "width": 1080,
        "height": 1920,
        "aspect_label": "9:16",
        "res_label": "1080×1920 (Full HD 세로)",
        "fps": 30,
        "crf": 19,
        "audio_br": "192k",
        "x264_preset": "medium",
        "profile": "high",
        "fit": "cover",
        "hint": (
            "<strong>TikTok</strong> — <strong>1080×1920 (9:16)</strong> 세로 풀스크린. "
            "가운데 크롭 · 30fps · H.264(CRF 19). 틱톡 업로드 권장 규격에 맞춥니다."
        ),
        "bullets": [
            "해상도: 1080×1920 (9:16 세로)",
            "맞춤: 풀스크린 가운데 크롭",
            "프레임: 최대 30fps",
            "인코딩: H.264 High · CRF 19",
            "오디오: AAC 192kbps",
            "용도: 틱톡 업로드 전용",
        ],
    },
    "youtube_shorts": {
        "id": "youtube_shorts",
        "title": "YouTube Shorts",
        "subtitle": "유튜브 쇼츠 세로",
        "badge": None,
        "width": 1080,
        "height": 1920,
        "aspect_label": "9:16",
        "res_label": "1080×1920 (Full HD 세로)",
        "fps": 30,
        "crf": 17,
        "audio_br": "192k",
        "x264_preset": "medium",
        "profile": "high",
        "fit": "cover",
        "hint": (
            "<strong>YouTube Shorts</strong> — <strong>1080×1920 (9:16)</strong>. "
            "쇼츠 세로 권장 해상도. CRF 17로 조금 더 선명하게 뽑습니다."
        ),
        "bullets": [
            "해상도: 1080×1920 (9:16 세로)",
            "맞춤: 가운데 크롭으로 풀스크린",
            "프레임: 최대 30fps",
            "인코딩: H.264 High · CRF 17 (쇼츠용 선명)",
            "오디오: AAC 192kbps",
            "용도: 유튜브 쇼츠",
        ],
    },
    "youtube": {
        "id": "youtube",
        "title": "YouTube",
        "subtitle": "일반 업로드 가로 1080p",
        "badge": "가로",
        "width": 1920,
        "height": 1080,
        "aspect_label": "16:9",
        "res_label": "1920×1080 (Full HD 가로)",
        "fps": 30,
        "crf": 18,
        "audio_br": "192k",
        "x264_preset": "medium",
        "profile": "high",
        "fit": "cover",
        "hint": (
            "<strong>YouTube 일반</strong> — <strong>1920×1080 (16:9)</strong> 가로 Full HD. "
            "긴 영상·가로 원본에 맞습니다. 세로 원본이면 위아래가 잘릴 수 있어요. "
            "세로 쇼츠는 「YouTube Shorts」를 고르세요."
        ),
        "bullets": [
            "해상도: 1920×1080 (16:9 가로)",
            "맞춤: 16:9에 맞게 가운데 크롭",
            "프레임: 최대 30fps",
            "인코딩: H.264 High · CRF 18",
            "오디오: AAC 192kbps",
            "용도: 유튜브 일반 업로드 (가로)",
        ],
    },
}


def get_preset(platform: Optional[str]) -> Dict[str, Any]:
    key = normalize_platform(platform)
    return PRESETS[key]


def list_presets_public() -> List[Dict[str, Any]]:
    """Safe fields for /api/config (no internal-only keys needed)."""
    out = []
    for key in PLATFORM_KEYS:
        p = PRESETS[key]
        out.append(
            {
                "id": p["id"],
                "title": p["title"],
                "subtitle": p["subtitle"],
                "badge": p.get("badge"),
                "res_label": p["res_label"],
                "aspect_label": p["aspect_label"],
                "width": p["width"],
                "height": p["height"],
                "bullets": p["bullets"],
                "hint": p["hint"],
            }
        )
    return out


def vf_fit_cover(width: int, height: int, fps: int) -> str:
    """
    Scale to cover target box then center-crop (social full-bleed).
    Even dimensions guaranteed by even width/height in presets.
    """
    return (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},fps={fps},format=yuv420p"
    )


def ffmpeg_encode_args(preset: Dict[str, Any], output: str, has_audio: bool) -> List[str]:
    """Args after inputs/maps are set — video encode tail."""
    args: List[str] = [
        "-c:v",
        "libx264",
        "-preset",
        str(preset["x264_preset"]),
        "-profile:v",
        str(preset.get("profile") or "high"),
        "-crf",
        str(preset["crf"]),
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
    ]
    if has_audio:
        args += ["-c:a", "aac", "-b:a", str(preset["audio_br"])]
    args.append(output)
    return args
