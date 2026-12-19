"""Pixel-space preparation for MiniMax H3's frame-aligned guide condition."""

from __future__ import annotations

import torch
import torch.nn.functional as F

from .packing import MINIMAX_H3_FRAMES_PER_CHUNK, align_num_frames


def prepare_control_video_tensor(video, height: int, width: int) -> torch.Tensor | None:
    """Normalize control video pixels to CPU CTHW in ``[-1, 1]``."""

    if video is None or not isinstance(video, torch.Tensor):
        return None
    source = video
    if source.ndim == 3:
        source = source.unsqueeze(1)
    if source.ndim != 4 or source.shape[1] < 1:
        return None
    source = source.detach().to(device="cpu")
    if source.dtype == torch.uint8:
        source = source.float().div(127.5).sub(1.0)
    else:
        source = source.float()
        if float(source.amin()) >= -0.01 and float(source.amax()) <= 1.01:
            source = source.mul(2.0).sub(1.0)
        source = source.clamp(-1.0, 1.0)
    if tuple(source.shape[-2:]) != (int(height), int(width)):
        source = F.interpolate(
            source.permute(1, 0, 2, 3),
            size=(int(height), int(width)),
            mode="bilinear",
            align_corners=False,
        ).permute(1, 0, 2, 3)
    return source.contiguous()


def aligned_guide_visual_condition(
    input_frames,
    history_count: int,
    target_frame_num: int,
    height: int,
    width: int,
) -> dict:
    """Slice exact source frames and fill only H3's internal alignment tail."""

    source = prepare_control_video_tensor(input_frames, height, width)
    if source is None:
        raise ValueError("BFS Aligned Swap requires readable source-video frames.")
    start = int(history_count)
    count = int(target_frame_num)
    if start < 0 or count < 1:
        raise ValueError("BFS Aligned Swap received invalid source-window geometry.")
    stop = start + count
    available = max(0, int(source.shape[1]) - start)
    if available < 1:
        raise ValueError(
            "BFS Aligned Swap source window has no frames at the requested start."
        )
    source_window = source[:, start:min(stop, int(source.shape[1]))]
    missing = count - int(source_window.shape[1])
    if missing > 0:
        # WGP aligns the internal H3 denoise grid upward to 17*n+5 while it
        # keeps the published source duration exact. Pad only that grid tail;
        # all real source frames stay at their original indices.
        # A continuation pass at the end of a shot can also outrun the
        # source: WGP raises a short tail to the BFS minimum pass length and
        # trims every frame past the source end from the joined output,
        # which are exactly the padded positions. Only that case may pad more.
        from .viggle_remake import MIN_FRAMES

        minimum_tail = start > 0 and start + count == MIN_FRAMES
        if not minimum_tail and (
            missing > MINIMAX_H3_FRAMES_PER_CHUNK - 1
            or align_num_frames(available) != count
        ):
            raise ValueError(
                "BFS Aligned Swap source window is materially shorter than the "
                "requested H3 target grid."
            )
        source_window = torch.cat(
            [
                source_window,
                source_window[:, -1:].expand(
                    -1, missing, -1, -1
                ),
            ],
            dim=1,
        )
    aligned = source_window.contiguous()
    if int(aligned.shape[1]) != count:
        raise ValueError("BFS Aligned Swap could not map every target frame to its source frame.")
    return {"anchor": "first", "source": aligned, "keep_all_latents": True}


# A BFS continuation pass re-renders the previous pass's last frame as its
# first target frame (pinned to it). Any colour difference between the two is
# the pass's own shift, so one per-channel gain and offset that maps the
# re-render back onto the original corrects the whole pass. Unlike per-frame
# colour matching, a fixed correction keeps real changes inside the pass.
_COLOR_MATCH_GAIN_LIMITS = (0.9, 1.1)
_COLOR_MATCH_OFFSET_LIMIT = 16.0  # 8-bit levels
_COLOR_MATCH_MIN_SHIFT = 0.5      # below this the pass is left untouched
_COLOR_MATCH_CHUNK = 16


def match_pass_colors(
    target: torch.Tensor,
    rendered_boundary: torch.Tensor,
    original_boundary: torch.Tensor,
) -> tuple[torch.Tensor, dict | None]:
    """Correct a uint8 ``CTHW`` pass so its pinned boundary matches the original.

    ``rendered_boundary`` is the pass's re-render of the previous last frame,
    ``original_boundary`` that frame as already published (both ``CHW``
    uint8). Returns the corrected pass and the applied gain/offset, or the
    pass unchanged and ``None`` when the shift is negligible.
    """

    rendered = rendered_boundary.float().flatten(1)
    original = original_boundary.float().flatten(1)
    rendered_mean, original_mean = rendered.mean(1), original.mean(1)
    gain = (original.std(1) / rendered.std(1).clamp_min(1.0)).clamp(*_COLOR_MATCH_GAIN_LIMITS)
    offset = (original_mean - rendered_mean * gain).clamp(
        -_COLOR_MATCH_OFFSET_LIMIT, _COLOR_MATCH_OFFSET_LIMIT,
    )
    corrected_mean = rendered_mean * gain + offset
    if float((corrected_mean - rendered_mean).abs().max()) < _COLOR_MATCH_MIN_SHIFT and float(
        (gain - 1).abs().max()
    ) < 0.005:
        return target, None
    result = torch.empty_like(target)
    scale = gain.view(-1, 1, 1, 1)
    shift = offset.view(-1, 1, 1, 1)
    for start in range(0, int(target.shape[1]), _COLOR_MATCH_CHUNK):
        chunk = target[:, start:start + _COLOR_MATCH_CHUNK].float()
        result[:, start:start + _COLOR_MATCH_CHUNK] = (
            chunk.mul_(scale).add_(shift).round_().clamp_(0, 255).to(target.dtype)
        )
    return result, {
        "gain": [round(float(value), 4) for value in gain],
        "offset": [round(float(value), 2) for value in offset],
        "boundary_shift": [round(float(value), 2) for value in (original_mean - rendered_mean)],
    }
