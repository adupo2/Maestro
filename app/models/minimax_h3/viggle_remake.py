"""Single-shot Viggle Remake recipes adapted from WanGP 5b63ae9."""

from contextlib import contextmanager
import hashlib
import math
import os
from pathlib import Path


MIN_FRAMES = 90
# The longest single H3 pass. Frame-based Remake recipes are one pass, so this
# is also their shot limit; BFS Aligned Swap continues past it in passes.
MAX_FRAMES = 345
# BFS shots have the same one-hour bound as Viggle Animate's control video.
BFS_MAX_FRAMES = 24 * 3600
FPS = 24
STEPS = 6
ALIGNED_GUIDE_LORA_FILE = "minimax_h3_character_swap_v1.1_ref2va_fro.safetensors"
ALIGNED_GUIDE_LORA_REPO = "Alissonerdx/Minimax-H3-ComfyUI"
ALIGNED_GUIDE_LORA_REVISION = "5a2770de134c2f006790dddcb9ecaad3d88836f2"
ALIGNED_GUIDE_LORA_SIZE = 80_673_112
ALIGNED_GUIDE_LORA_SHA256 = "ab21167bed71db99ac09527ad1f26f5f3517687ebf2e1f1bd5e91cc0bdf9b9c3"
ALIGNED_GUIDE_LORA_URL = (
    f"https://huggingface.co/{ALIGNED_GUIDE_LORA_REPO}/resolve/"
    f"{ALIGNED_GUIDE_LORA_REVISION}/loras/{ALIGNED_GUIDE_LORA_FILE}"
)
ALIGNED_GUIDE_DEFAULT_PROMPT = "The replacement character is shown in Picture 1."
# Outfit worn by the replacement character: Picture 1's, or the source actor's.
BFS_CLOTHING_CHOICES = ("reference", "source")
# Optional 8-step Turbo for BFS Aligned Swap: the pinned LightX2V Ref2VA
# distillation LoRA, stacked with the character-swap adapter.
ALIGNED_GUIDE_TURBO_PRESET_ID = "lightx2v-ref2va-8step-v1.1-768p"
ALIGNED_GUIDE_TURBO_STEPS = 8
# Strength of the character-swap adapter. The Turbo distillation LoRA pulls
# the result back toward the guide video (original hair, blended face), so
# Turbo starts from a stronger adapter. Both are user-adjustable.
ALIGNED_GUIDE_STRENGTH_DEFAULT = 1.0
ALIGNED_GUIDE_TURBO_STRENGTH_DEFAULT = 1.3
ALIGNED_GUIDE_STRENGTH_RANGE = (0.5, 2.0)
_VERIFIED_ALIGNED_GUIDE_LORAS = set()
_SIGMAS = {
    "swap": (1.0, 0.990476, 0.965243, 0.923077, 0.8, 0.631579),
    "edit": (1.0, 0.983607, 0.96, 0.923077, 0.857143, 0.705882),
}


def sigmas(mode, shift=12.0):
    ratio = shift / 12.0
    return (*[ratio * value / (1.0 + (ratio - 1.0) * value) for value in _SIGMAS[mode]], 0.0)


def model_definition(base, mode):
    aligned_guide = mode == "swap_aligned"
    recipe_mode = "swap" if aligned_guide else mode
    if recipe_mode not in _SIGMAS:
        raise ValueError("Unknown Viggle Remake recipe.")
    result = {
        **base,
        "minimax_h3_viggle_remake": recipe_mode,
        "minimax_h3_lora_workflow": "ref2va" if aligned_guide else "fl2va",
        "omni_reference": bool(aligned_guide),
        "director_video_strategy": "",
        "director_reference_mode": "none",
        "director_audio_input_mode": "none",
        "director_shot_image_support": "none",
        "frames_minimum": MIN_FRAMES,
        "frames_maximum": MAX_FRAMES,
        "frames_selection_maximum": MAX_FRAMES,
        "sliding_window_size_locked": True,
        "sliding_window_defaults": {
            **base["sliding_window_defaults"],
            "window_min": MAX_FRAMES,
            "window_max": MAX_FRAMES,
            "window_default": MAX_FRAMES,
            "overlap_default": 17,
        },
        "sliding_window_auto_prompt_pacing": False,
        "extract_guide_from_window_start": True,
        "preserve_guide_frame_count": True,
        "minimax_h3_bundled_lora_reserve_gb": 3.5,
        "custom_frames_injection": False,
        "video_continuation": False,
        "control_video_trim": False,
        "set_video_prompt_type": "IVU2" if aligned_guide else "IVU",
        "image_prompt_types_allowed": "T",
        "any_image_refs_relative_size": False,
        "fit_into_canvas_image_refs": 1,
        "no_background_removal": True,
        "image_ref_choices": {"choices": [("Edited frames", "I")], "letters_filter": "I", "default": "I"},
        "guide_custom_choices": {"choices": [("Source video", "VU")], "letters_filter": "VU", "default": "VU"},
        "any_audio_prompt": True,
        "audio_prompt_choices": True,
        "output_audio_is_input_audio": True,
        "loras_disabled": True,
        "minimax_h3_turbo_eligible": False,
        "minimax_h3_two_pass_compatible": False,
        "minimax_h3_latent_upscaler_enabled": False,
        "first_block_cache": False,
        "lock_inference_steps": True,
        "inference_steps_min": STEPS,
        "inference_steps_max": STEPS,
        "lock_guidance_scale": True,
        "supports_latent_preview": False,
        "custom_settings": [],
        "runtime_custom_settings": [],
        "vae_upsamplers": {},
        "selector_help": (
            "Replace the main subject with one edited identity image. The aligned guide supplies each source frame at the matching output time; the original soundtrack is preserved."
            if aligned_guide
            else "Edit an existing shot with one to four painted frames and its original soundtrack."
        ),
    }
    if aligned_guide:
        result.update({
            "minimax_h3_aligned_guide": True,
            # Windowed BFS passes continue from the previous pass's frames
            # (see BFS_WINDOW_OVERLAP); WGP rejects multi-window jobs from
            # T2V-class models unless they declare this.
            "video_continuation": True,
            # Request-owned toggles read by the H3 runtime (see
            # normalize_request); WGP only forwards allowlisted keys.
            "runtime_custom_settings": ["bfs_boundary_anchor", "bfs_color_match"],
            "minimax_h3_two_pass_compatible": False,
            "minimax_h3_turbo_eligible": False,
            "minimax_h3_accelerators_allowed": False,
            "loras_disabled": True,
            "lock_inference_steps": False,
            "lock_guidance_scale": False,
            # The BFS adapter uses the native Ref2VA sampler, not Viggle's
            # baked six-step recipe. Preserve the resolved checkpoint range.
            "inference_steps_min": max(2, int(base.get("inference_steps_min", 2))),
            "inference_steps_max": base.get("inference_steps_max", 50),
            "image_prompt_types_allowed": "I",
            "image_ref_choices": {
                "choices": [("Replacement identity", "I")],
                "letters_filter": "I",
                "default": "I",
            },
            "guide_custom_choices": {
                "choices": [("Source video — aligned guide", "VU2")],
                "letters_filter": "VU2",
                "default": "VU2",
            },
        })
    return result


# BFS Aligned Swap can split a long shot into native H3 passes. Each pass
# continues from the previous one through H3's 17*n+1 overlap: 17 clean
# history frames plus the regenerated boundary frame. Because the aligned
# guide dictates motion frame by frame, passes stay in step with the source.
BFS_WINDOW_OVERLAP = 18
# 0 = the longest native passes (one pass up to MAX_FRAMES); otherwise the
# longest pass in frames (~3.75 s, the shortest H3 allows, then ~5.2 s,
# ~7.3 s and ~10.1 s at 24 fps, all on H3's 17*n+5 frame lattice).
BFS_WINDOW_CHOICES = (0, MIN_FRAMES, 124, 175, 243)
# H3 pads a pass's target grid with at most this many repeated guide frames.
_BFS_GUIDE_PAD_MAX = 16


def _h3_lattice_up(frames):
    return 17 * max(0, math.ceil((int(frames) - 5) / 17)) + 5


def bfs_window_choice(value):
    """Validate the requested BFS pass length (0 means the longest passes)."""
    if value is None or value == "":
        return 0
    try:
        choice = int(value)
    except (TypeError, ValueError):
        raise ValueError("Choose a supported BFS window length.") from None
    if choice not in BFS_WINDOW_CHOICES:
        raise ValueError("Choose a supported BFS window length.")
    return choice


def bfs_pass_plan(total_frames, window):
    """Mirror WGP's passes for a ``total_frames`` BFS shot split by ``window``.

    Returns ``(pass_length, source_frames)`` per pass. WGP sizes a
    continuation as the remaining frames plus the overlap, aligned up to
    H3's lattice and never below ``MIN_FRAMES``; ``source_frames`` is how
    much of the source is actually left to guide it.
    """
    total_frames, window = int(total_frames), int(window)
    if total_frames <= window:
        return [(_h3_lattice_up(total_frames), total_frames)]
    passes = [(window, window)]
    generated = window
    while generated < total_frames:
        with_context = total_frames - generated + BFS_WINDOW_OVERLAP
        length = min(window, max(MIN_FRAMES, _h3_lattice_up(with_context)))
        passes.append((length, min(length, with_context)))
        generated += length - BFS_WINDOW_OVERLAP
    return passes


def _bfs_pass_fits(length, source_frames, history):
    """Whether the source covers a pass's H3 target grid (see aligned_guide)."""
    target = length - history
    # One frame of slack: resampling to 24 fps can leave a frame fewer.
    for available in (source_frames - history, source_frames - history - 1):
        if available < 1 or target - available > _BFS_GUIDE_PAD_MAX:
            return False
        if _h3_lattice_up(available) != target:
            return False
    return True


def bfs_plan_fits(plan):
    history = BFS_WINDOW_OVERLAP - 1
    first_length, first_source = plan[0]
    return _bfs_pass_fits(first_length, first_source, 0) and all(
        _bfs_pass_fits(length, source, history) for length, source in plan[1:]
    )


def bfs_window_size(total_frames, requested):
    """Return the native pass length for a BFS shot of ``total_frames``.

    Uses the fewest passes no longer than ``requested`` (``0``: the native
    ``MAX_FRAMES``). Among those, prefers a split whose last pass still has
    source frames for its whole grid (H3 never runs a pass below
    ``MIN_FRAMES``; a shorter tail is padded and trimmed, costing extra
    frames), then the most balanced one, so no pass is a sliver. Returns
    ``MAX_FRAMES`` (a single pass) when the shot fits in one pass.
    """
    longest = bfs_window_choice(requested) or MAX_FRAMES
    total_frames = int(total_frames)
    if total_frames <= longest:
        return MAX_FRAMES

    def rank(window):
        plan = bfs_pass_plan(total_frames, window)
        new_frames = [plan[0][0]] + [length - BFS_WINDOW_OVERLAP for length, _ in plan[1:-1]]
        new_frames.append(total_frames - sum(new_frames))
        return (len(plan), not bfs_plan_fits(plan), -min(new_frames))

    return min(range(MIN_FRAMES, longest + 1, 17), key=rank)


def validate_remake_inputs(inputs, *, aligned_guide=False):
    if not inputs.get("video_guide"):
        raise ValueError("Viggle Remake needs a source video.")
    refs = inputs.get("image_refs")
    if aligned_guide:
        if not isinstance(refs, (list, tuple)) or len(refs) != 1:
            raise ValueError("BFS Aligned Swap needs exactly one edited replacement identity image.")
    elif not isinstance(refs, (list, tuple)) or not 1 <= len(refs) <= 4:
        raise ValueError("Viggle Remake needs one to four edited source frames.")
    if any(item is None or (isinstance(item, str) and not item.strip()) for item in refs):
        raise ValueError("Viggle Remake needs one to four edited source frames.")
    mask = inputs.get("video_mask")
    # Restored settings carry an empty mask field; only a real mask is refused.
    if mask is not None and not (isinstance(mask, str) and not mask.strip()):
        raise ValueError("This Viggle Remake recipe supports whole-shot edits.")
    return len(refs)


def verify_aligned_guide_lora(path):
    """Require the exact revision-pinned BFS adapter bytes."""

    candidate = Path(path).resolve(strict=True)
    if candidate.name != ALIGNED_GUIDE_LORA_FILE:
        raise ValueError("BFS Aligned Swap requires its pinned character-swap adapter.")
    stat = candidate.stat()
    key = (
        str(candidate),
        stat.st_size,
        stat.st_mtime_ns,
        stat.st_ctime_ns,
        ALIGNED_GUIDE_LORA_SHA256,
    )
    if key in _VERIFIED_ALIGNED_GUIDE_LORAS:
        return str(candidate)
    if stat.st_size != ALIGNED_GUIDE_LORA_SIZE:
        raise ValueError("BFS Aligned Swap adapter size differs from the pinned upstream asset.")
    digest = hashlib.sha256()
    with candidate.open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != ALIGNED_GUIDE_LORA_SHA256:
        raise ValueError("BFS Aligned Swap adapter checksum differs from the pinned upstream asset.")
    current = candidate.stat()
    if (current.st_size, current.st_mtime_ns, current.st_ctime_ns) != key[1:4]:
        raise ValueError("BFS Aligned Swap adapter changed during verification.")
    _VERIFIED_ALIGNED_GUIDE_LORAS.add(key)
    return str(candidate)


def validate_aligned_guide_lora_names(paths):
    """Require the pinned BFS adapter, optionally with its pinned 8-step Turbo.

    Returns the BFS adapter path; the Turbo LoRA is verified by its managed
    download checksum and by the H3 Turbo preset checks at load time.
    """

    if isinstance(paths, (str, os.PathLike)):
        candidates = [paths]
    else:
        try:
            candidates = list(paths or ())
        except TypeError as error:
            raise ValueError("BFS Aligned Swap needs its pinned character-swap adapter.") from error
    names = [os.path.basename(os.fspath(item).replace("\\", "/")) for item in candidates]
    if len(names) not in (1, 2) or names[0] != ALIGNED_GUIDE_LORA_FILE:
        raise ValueError("BFS Aligned Swap requires exactly its one pinned character-swap adapter.")
    if len(names) == 2 and names[1].lower() != aligned_guide_turbo_filename().lower():
        raise ValueError("BFS Aligned Swap requires only its pinned character-swap adapter and optional 8-step Turbo.")
    return os.fspath(candidates[0])


def validate_aligned_guide_loras(paths):
    """Validate the one required adapter and its pinned bytes."""

    candidate = validate_aligned_guide_lora_names(paths)
    return verify_aligned_guide_lora(candidate)


def _seconds(value):
    if isinstance(value, bool):
        raise ValueError("Remake timestamps must be numbers in seconds.")
    try:
        seconds = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("Remake timestamps must be numbers in seconds.") from None
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("Remake timestamps must be finite and nonnegative.")
    return seconds


def frame_times(inputs, count):
    values = inputs.get("viggle_remake_frame_times")
    if not isinstance(values, (list, tuple)) or len(values) != count:
        raise ValueError("Set a source timestamp for every edited frame.")
    times = [_seconds(value) for value in values]
    if any(left >= right for left, right in zip(times, times[1:])):
        raise ValueError("Edited frame timestamps must be in strictly increasing order.")
    return times


def aligned_guide_turbo_preset():
    from .turbo import minimax_h3_turbo_preset

    preset = minimax_h3_turbo_preset(
        ALIGNED_GUIDE_TURBO_PRESET_ID, workflow="ref2va", full_checkpoint=False,
    )
    if int(preset["steps"]) != ALIGNED_GUIDE_TURBO_STEPS:
        raise ValueError("BFS Aligned Swap Turbo preset no longer has 8 steps.")
    return preset


def aligned_guide_turbo_filename():
    return str(aligned_guide_turbo_preset()["filename"])


def aligned_guide_strength(inputs, turbo):
    raw = inputs.get("bfs_swap_strength")
    if raw is None or raw == "":
        return ALIGNED_GUIDE_TURBO_STRENGTH_DEFAULT if turbo else ALIGNED_GUIDE_STRENGTH_DEFAULT
    if isinstance(raw, bool):
        raise ValueError("BFS Aligned Swap identity strength must be a number.")
    try:
        value = float(raw)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("BFS Aligned Swap identity strength must be a number.") from None
    low, high = ALIGNED_GUIDE_STRENGTH_RANGE
    if not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"BFS Aligned Swap identity strength must be between {low:g} and {high:g}.")
    return value


def bfs_clothing_choice(value):
    """Whose outfit the replacement character wears; unset keeps the reference's."""
    if value in (None, ""):
        return BFS_CLOTHING_CHOICES[0]
    if value not in BFS_CLOTHING_CHOICES:
        raise ValueError("BFS Aligned Swap clothing must come from the reference or the source.")
    return value


def normalize_request(inputs, *, aligned_guide=False):
    count = validate_remake_inputs(inputs, aligned_guide=aligned_guide)
    if inputs.get("video_mask") is not None:
        inputs.pop("video_mask")
    if not aligned_guide:
        frame_times(inputs, count)
    inputs.pop("_enhance_on_generation", None)
    if aligned_guide:
        if not str(inputs.get("prompt") or "").strip():
            inputs["prompt"] = ALIGNED_GUIDE_DEFAULT_PROMPT
        turbo = inputs.get("bfs_swap_turbo") is True
        inputs["bfs_swap_turbo"] = turbo
        inputs["bfs_window_frames"] = bfs_window_choice(inputs.get("bfs_window_frames"))
        inputs["bfs_clothing"] = bfs_clothing_choice(inputs.get("bfs_clothing"))
        # Pin each continuation pass's first frame to the previous pass's
        # last frame (H3's native boundary anchor). On unless turned off.
        anchor = inputs.get("bfs_boundary_anchor") is not False
        inputs["bfs_boundary_anchor"] = anchor
        # Correct each pinned pass's colour shift against the previous pass.
        color_match = inputs.get("bfs_color_match") is not False
        inputs["bfs_color_match"] = color_match
        inputs["custom_settings"] = {
            **(inputs.get("custom_settings") if isinstance(inputs.get("custom_settings"), dict) else {}),
            "bfs_boundary_anchor": anchor,
            "bfs_color_match": color_match,
        }
        strength = aligned_guide_strength(inputs, turbo)
        loras = [ALIGNED_GUIDE_LORA_URL]
        multipliers = [f"{strength:.2f}"]
        if turbo:
            multipliers.append("1.00")
            loras.append(aligned_guide_turbo_filename())
            inputs.update({
                "num_inference_steps": ALIGNED_GUIDE_TURBO_STEPS,
                "guidance_scale": 1.0,
                "audio_guidance_scale": 1.0,
                "skip_steps_cache_type": "",
            })
        inputs.update({
            "prompt_enhancer": "",
            "video_prompt_type": "IVU2",
            "audio_prompt_type": str(inputs.get("audio_prompt_type") or ""),
            "activated_loras": loras,
            "loras_multipliers": " ".join(multipliers),
            "minimax_h3_turbo_mode": False,
            "minimax_h3_turbo_preset": "",
            "sample_solver": "euler",
            "guidance_phases": 1,
            "flow_shift": 12.0,
            "audio_flow_shift": 3.0,
            "denoising_strength": 1.0,
            "masking_strength": 1.0,
            "image_mode": 0,
            "multi_prompts_gen_type": 2,
            "image_prompt_type": "I",
            # H3 only samples 24 fps; resample 25/30/48/60 fps sources.
            "force_fps": "24",
            "settings_version": 2.58,
        })
        return
    inputs.update({
        "num_inference_steps": STEPS,
        "guidance_scale": 1.0,
        "guidance_phases": 1,
        "flow_shift": 12.0,
        "sample_solver": "euler",
        "image_mode": 0,
        "multi_prompts_gen_type": 2,
        "prompt_enhancer": "",
        "image_prompt_type": "",
        "video_prompt_type": "IVU",
        "audio_prompt_type": "K",
        "force_fps": "24",
        "sliding_window_size": MAX_FRAMES,
        "sliding_window_overlap": 17,
        "sliding_window_discard_last_frames": 0,
        "minimax_h3_turbo_mode": False,
        "denoising_strength": 1.0,
        "masking_strength": 1.0,
        "skip_steps_cache_type": "",
        "settings_version": 2.58,
    })


def _remake_prompt(description, mode, times, *, aligned_guide=False, clothing="reference"):
    description = str(description).strip()
    if aligned_guide:
        identity = (
            "the character shown in <Picture 1>"
            if description == ALIGNED_GUIDE_DEFAULT_PROMPT
            else description or "the character shown in <Picture 1>"
        )
        if clothing == "source":
            summary_outfit = " <Subject 1> wears the guide subject's outfit."
            appearance = (
                "Keep the identity, face, hair, skin, and body shape from <Picture 1> stable. "
                "Clothing, footwear, accessories, and jewelry come only from the guide subject: <Subject 1> wears the same garments with the same colors, patterns, and fit at each matching frame. "
                "The outfit shown in <Picture 1> is not carried over. "
                "<Subject 1>'s identity stays identical from the first frame to the last, and the outfit changes only where the guide subject's outfit changes.\n\n"
            )
        else:
            summary_outfit = ""
            appearance = (
                "Keep the identity, face, hair, skin, body shape, and clothing from <Picture 1> stable. "
                # Each pass sees the source subject frame by frame; without
                # this, a later pass can adopt a source accessory the earlier
                # ones dropped (a necklace appearing mid-shot).
                "Accessories and jewelry come only from <Picture 1>; anything the guide subject wears that <Picture 1> does not show is not carried over. "
                "<Subject 1>'s appearance stays identical from the first frame to the last: nothing is added to or removed from <Subject 1> over time.\n\n"
            )
        return (
            "body_swap: subject_definitions: <Subject 1> is the replacement character shown in <Picture 1>; "
            f"the character identity is {identity}. The aligned guide supplies the source scene and performance frame by frame.\n\n"
            "summary:\n[video generation + reference] Replace the main guide subject with <Subject 1>, keeping the scene, camera, timing, and performance."
            f"{summary_outfit}\n\n"
            "detailed_description:\n[Shot 1] <Subject 1> takes the guide subject's place. Preserve the source framing, environment, lighting, body pose, gestures, head motion, gaze, speech, and facial expression at each matching frame. "
            f"{appearance}"
            "overall_soundscape:\nThe source soundtrack, unchanged.\n\nnon_diegetic_music:\nN/A"
        )
    if description.startswith("subject_definitions:"):
        return description
    intent = "video editing + character replacement" if mode == "swap" else "video editing"
    pictures = "\n".join(
        f"<Picture {index}> is an edited target frame at {time:.3f} seconds."
        for index, time in enumerate(times, 1)
    )
    return (
        f"subject_definitions:\n<Video 1> is the source video.\n{pictures}\n\n"
        f"summary:\n[{intent}] {description}\n\n"
        "retention_analysis:\n<Video 1>: Preserve camera, movement, cut timing and soundtrack. "
        "Retain the people and scene details that are outside the requested change.\n\n"
        f"detailed_description:\n[Shot 1] {description} Match each edited picture at its specified moment.\n\n"
        "overall_soundscape:\nThe source soundtrack, unchanged.\n\nnon_diegetic_music:\nN/A"
    )


@contextmanager
def prepare_remake_media(inputs, mode, *, resolve_media, aborted, update, aligned_guide=False):
    from services.viggle_media import prepare_control_media, probe_control_video
    from shared.utils.audio_video import extract_audio_tracks

    count = validate_remake_inputs(inputs, aligned_guide=aligned_guide)
    times = [] if aligned_guide else frame_times(inputs, count)
    source = resolve_media(inputs["video_guide"])
    if not source:
        raise ValueError("The Remake source video could not be found.")
    info = probe_control_video(source, aborted=aborted)
    duration = info["duration_seconds"]
    start = _seconds(inputs.get("viggle_trim_start") or 0)
    raw_end = inputs.get("viggle_trim_end")
    end = duration if raw_end is None else _seconds(raw_end)
    if duration < end <= duration + 1 / FPS:
        end = duration
    if not 0 <= start < end <= duration:
        raise ValueError("The Remake range must be inside the source video.")
    count_frames = math.floor((end - start) * FPS + 1e-6)
    if count_frames < MIN_FRAMES:
        raise ValueError("Choose a Remake range of at least 3.75 seconds.")
    if aligned_guide and count_frames > BFS_MAX_FRAMES:
        raise ValueError("Choose a BFS range of at most one hour.")
    if not aligned_guide and count_frames > MAX_FRAMES:
        raise ValueError("Choose a single shot from 3.75 to 14.37 seconds.")
    if any(not start <= time < end for time in times):
        raise ValueError("Every edited frame must fall inside the Remake range.")
    settings = dict(inputs)
    normalize_request(settings, aligned_guide=aligned_guide)
    # Remake has no Animate character frame. Drop any Animate frame state left
    # in the parameters so the shared trim check does not validate it.
    settings.pop("viggle_character", None)
    settings.update({
        "_viggle_frame_seconds": start,
        "video_guide": str(source),
        "_viggle_trim_start": start,
        "_viggle_trim_end": end,
        "video_length": count_frames,
        "prompt": _remake_prompt(
            inputs.get("prompt") or "",
            mode,
            [time - start for time in times],
            aligned_guide=aligned_guide,
            clothing=settings.get("bfs_clothing", BFS_CLOTHING_CHOICES[0]),
        ),
        "video_prompt_type": "IVU2" if aligned_guide else "IVU",
        "audio_prompt_type": "K" if extract_audio_tracks(str(source), query_only=True) else "",
    })
    if aligned_guide:
        window = bfs_window_size(count_frames, settings.get("bfs_window_frames"))
        windowed = window < count_frames
        settings.update({
            "sliding_window_size": window,
            "sliding_window_overlap": BFS_WINDOW_OVERLAP if windowed else 17,
            "sliding_window_discard_last_frames": 0,
            # The pass length is chosen here; VRAM policies must not shorten
            # the shot to one pass instead.
            "sliding_window_memory_override": True,
        })
        if windowed:
            passes = len(bfs_pass_plan(count_frames, window))
            update(f"BFS: {count_frames} frames in about {passes} passes of up to {window} frames.")
    with prepare_control_media(settings, resolve_media=resolve_media, aborted=aborted, update=update) as prepared:
        yield {**settings, **prepared}


def prepare_references(
    input_frames,
    images,
    history_count,
    frame_num,
    height,
    width,
    *,
    aligned_guide=False,
):
    import numpy as np
    import torch
    from PIL import Image

    from .packing import prepare_keyframe_image
    from .ref2va import MiniMaxH3PreparedReference

    video = input_frames
    if video is not None and isinstance(video, torch.Tensor) and video.ndim == 3:
        video = video.unsqueeze(1)
    if (
        video is None
        or not isinstance(video, torch.Tensor)
        or video.ndim != 4
        or video.shape[1] < 1
    ):
        video = None
    if video is None or not images:
        raise ValueError("Viggle Remake requires a source video and edited reference image.")
    if aligned_guide and len(images) != 1:
        raise ValueError("BFS Aligned Swap requires exactly one replacement identity image.")
    if not aligned_guide and not 1 <= len(images) <= 4:
        raise ValueError("Viggle Remake requires one to four edited frames.")
    references = []
    if not aligned_guide:
        from .viggle import _window_pixels

        pixels = _window_pixels(video, history_count, frame_num, height, width)
        references.append(MiniMaxH3PreparedReference(kind="video", frames=pixels))
    for item in images:
        if isinstance(item, Image.Image):
            image = item.convert("RGB")
        elif isinstance(item, torch.Tensor):
            tensor = item.detach().to("cpu")
            if tensor.ndim == 4:
                tensor = tensor[:, 0]
            if tensor.ndim != 3:
                raise ValueError("A Viggle Remake edited frame must be a CHW image.")
            if tensor.dtype == torch.uint8:
                pixels = tensor.permute(1, 2, 0).numpy()
            else:
                pixels = tensor.float().clamp(-1, 1).add(1).mul(127.5).round().to(torch.uint8)
                pixels = pixels.permute(1, 2, 0).numpy()
            image = Image.fromarray(pixels).convert("RGB")
        else:
            image = Image.fromarray(np.asarray(item).astype(np.uint8)).convert("RGB")
        if image is None:
            raise ValueError("A Viggle Remake edited frame could not be decoded.")
        references.append(MiniMaxH3PreparedReference(
            kind="image", image=prepare_keyframe_image(image, height, width),
        ))
    return references


def text_presentation(prompt, frame_count, image_count, *, aligned_guide=False):
    if aligned_guide:
        if image_count != 1:
            raise ValueError("BFS Aligned Swap prompt conditioning requires exactly one identity image.")
        return f"<Picture 1>: replacement identity. {prompt}"
    timestamps = list(range(0, frame_count, FPS // 2))
    if len(timestamps) % 2:
        timestamps.append(timestamps[-1])
    times = "".join(
        f"<{(left + right) / (2 * FPS):.1f} seconds>"
        for left, right in zip(timestamps[::2], timestamps[1::2])
    )
    pictures = "".join(f"<Picture {index}>: " for index in range(1, image_count + 1))
    return f"<Video 1>: {times}{pictures}{prompt}"
