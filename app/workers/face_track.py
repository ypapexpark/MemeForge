"""
Lightweight multi-face tracker for stable left→right identity slots.

Keeps identity assignment stable when people briefly cross or detection flickers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional, Sequence, Tuple


def _iou(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


@dataclass
class Track:
    track_id: int
    bbox: Tuple[float, float, float, float]
    identity_idx: Optional[int] = None
    miss: int = 0
    hits: int = 1

    @property
    def cx(self) -> float:
        return (self.bbox[0] + self.bbox[2]) * 0.5


@dataclass
class FaceTracker:
    n_identities: int
    iou_thresh: float = 0.25
    max_miss: int = 12
    _next_id: int = 1
    tracks: List[Track] = field(default_factory=list)

    def update(self, face_bboxes: Sequence[Tuple[float, float, float, float]]) -> List[Tuple[Any, int]]:
        """
        face_bboxes: list of (x1,y1,x2,y2)
        returns list of (bbox, identity_idx) for faces that should be swapped.
        """
        boxes = [tuple(map(float, b)) for b in face_bboxes]
        if not boxes and not self.tracks:
            return []

        assigned_det = set()
        assigned_tr = set()
        pairs: List[Tuple[int, int, float]] = []
        for ti, tr in enumerate(self.tracks):
            for di, box in enumerate(boxes):
                pairs.append((ti, di, _iou(tr.bbox, box)))
        pairs.sort(key=lambda x: x[2], reverse=True)

        for ti, di, sc in pairs:
            if sc < self.iou_thresh:
                break
            if ti in assigned_tr or di in assigned_det:
                continue
            self.tracks[ti].bbox = boxes[di]
            self.tracks[ti].miss = 0
            self.tracks[ti].hits += 1
            assigned_tr.add(ti)
            assigned_det.add(di)

        # unmatched tracks
        for ti, tr in enumerate(self.tracks):
            if ti not in assigned_tr:
                tr.miss += 1

        # new tracks for unmatched detections
        for di, box in enumerate(boxes):
            if di in assigned_det:
                continue
            self.tracks.append(
                Track(track_id=self._next_id, bbox=box, identity_idx=None, miss=0, hits=1)
            )
            self._next_id += 1

        # drop stale
        self.tracks = [t for t in self.tracks if t.miss <= self.max_miss]

        # assign identities to tracks that lack one: by current left→right among unassigned
        used = {t.identity_idx for t in self.tracks if t.identity_idx is not None}
        free = [i for i in range(self.n_identities) if i not in used]
        need = [t for t in self.tracks if t.identity_idx is None]
        need.sort(key=lambda t: t.cx)
        for t, ident in zip(need, free):
            t.identity_idx = ident

        # output: only tracks with identity and recently seen
        out: List[Tuple[Tuple[float, float, float, float], int]] = []
        for t in self.tracks:
            if t.identity_idx is None or t.miss > 0:
                # if miss>0 we don't have a current detection — skip swap this frame
                continue
            out.append((t.bbox, int(t.identity_idx)))
        # stable paint order left to right
        out.sort(key=lambda x: (x[0][0] + x[0][2]) * 0.5)
        return out
