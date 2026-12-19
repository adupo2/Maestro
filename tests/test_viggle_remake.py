"""Remake's bounded source edit keeps selected timing and source audio."""
from contextlib import contextmanager
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from models.minimax_h3 import viggle_remake


class ViggleRemakeTests(unittest.TestCase):
    def test_model_contract_keeps_source_audio_and_reviewable_frame_refs(self):
        definition = viggle_remake.model_definition(
            {"fps": 24, "sliding_window_defaults": {}}, "swap",
        )

        self.assertEqual(definition["set_video_prompt_type"], "IVU")
        self.assertEqual(definition["image_ref_choices"]["default"], "I")
        self.assertTrue(definition["output_audio_is_input_audio"])
        self.assertEqual(definition["fps"], viggle_remake.FPS)
        self.assertNotIn("VU2", str(definition.get("guide_custom_choices", {})))

    def test_preparation_uses_absolute_keyframe_times_and_same_trim_for_audio(self):
        body = {
            "video_guide": "source.mp4",
            "image_refs": ["edited.png"],
            "viggle_remake_frame_times": [2.25],
            "viggle_trim_start": 1.0,
            "viggle_trim_end": 4.75,
            "prompt": "Replace the performer with the edited character.",
        }
        observed = {}

        @contextmanager
        def prepare(settings, **_kwargs):
            observed.update(settings)
            yield {"video_guide": "trimmed-source.mp4"}

        with patch(
            "services.viggle_media.probe_control_video",
            return_value={"duration_seconds": 6.0},
        ), patch(
            "services.viggle_media.prepare_control_media",
            side_effect=prepare,
        ), patch(
            "shared.utils.audio_video.extract_audio_tracks",
            return_value=["source-audio.wav"],
        ):
            with viggle_remake.prepare_remake_media(
                body,
                "swap",
                resolve_media=lambda path: path,
                aborted=lambda: False,
                update=lambda _message: None,
            ) as prepared:
                self.assertEqual(prepared["video_guide"], "trimmed-source.mp4")

        self.assertEqual(observed["_viggle_trim_start"], 1.0)
        self.assertEqual(observed["_viggle_trim_end"], 4.75)
        self.assertEqual(observed["video_length"], 90)
        self.assertEqual(observed["audio_prompt_type"], "K")
        self.assertEqual(observed["video_prompt_type"], "IVU")
        self.assertIn("<Picture 1> is an edited target frame at 1.250 seconds.", observed["prompt"])
        self.assertIn("The source soundtrack, unchanged.", observed["prompt"])

    def test_stale_animate_frame_does_not_block_aligned_swap_trim(self):
        from services.viggle_media import selected_range

        body = {
            "video_guide": "source.mp4",
            "image_refs": ["identity.png"],
            "viggle_trim_start": 1.0,
            "viggle_trim_end": 5.0,
            # Left behind by an earlier Viggle Animate session.
            "_viggle_frame_seconds": 9.0,
            "viggle_character": {"frame_seconds": 9.0, "reference_path": "old.png"},
        }
        observed = {}

        @contextmanager
        def prepare(settings, **_kwargs):
            observed["range"] = selected_range(settings)
            observed.update(settings)
            yield {}

        with patch(
            "services.viggle_media.probe_control_video",
            return_value={"duration_seconds": 10.0},
        ), patch(
            "services.viggle_media.prepare_control_media",
            side_effect=prepare,
        ), patch(
            "shared.utils.audio_video.extract_audio_tracks",
            return_value=[],
        ):
            with viggle_remake.prepare_remake_media(
                body,
                "swap",
                resolve_media=lambda path: path,
                aborted=lambda: False,
                update=lambda _message: None,
                aligned_guide=True,
            ):
                pass

        self.assertEqual(observed["range"], (1.0, 5.0))
        self.assertNotIn("viggle_character", observed)
        self.assertEqual(body["_viggle_frame_seconds"], 9.0)

    def test_bfs_passes_always_fit_h3_and_respect_the_requested_length(self):
        import torch
        from models.minimax_h3.aligned_guide import aligned_guide_visual_condition

        overlap = viggle_remake.BFS_WINDOW_OVERLAP
        self.assertIn(viggle_remake.MIN_FRAMES, viggle_remake.BFS_WINDOW_CHOICES)
        for requested in viggle_remake.BFS_WINDOW_CHOICES:
            longest = requested or viggle_remake.MAX_FRAMES
            for total in range(viggle_remake.MIN_FRAMES, 1500):
                window = viggle_remake.bfs_window_size(total, requested)
                if total <= longest:
                    self.assertEqual(window, viggle_remake.MAX_FRAMES)
                    continue
                self.assertEqual((window - 5) % 17, 0, (total, requested, window))
                self.assertTrue(viggle_remake.MIN_FRAMES <= window <= longest, (total, requested, window))
                plan = viggle_remake.bfs_pass_plan(total, window)
                # Every pass, the minimum-size last one included, builds a
                # guide for its whole H3 target grid (the old planner left
                # some tails "materially shorter" than the grid).
                for index, (length, source) in enumerate(plan):
                    history = 0 if index == 0 else overlap - 1
                    condition = aligned_guide_visual_condition(
                        torch.zeros(3, source, 2, 2), history, length - history, 2, 2,
                    )
                    self.assertEqual(condition["source"].shape[1], length - history)
                # Trimming the padded tail leaves exactly the source length.
                kept = plan[0][1] + sum(source - overlap for _, source in plan[1:])
                self.assertEqual(kept, total, (total, requested, plan))

        self.assertEqual(viggle_remake.bfs_window_size(345, 124), 107)
        self.assertEqual(viggle_remake.bfs_window_size(345, viggle_remake.MIN_FRAMES), viggle_remake.MIN_FRAMES)
        self.assertEqual(viggle_remake.bfs_window_size(345, 0), viggle_remake.MAX_FRAMES)
        # A minute at 24 fps: five balanced native passes, not one huge one.
        self.assertEqual(viggle_remake.bfs_window_size(1440, 0), 311)

    def test_pass_colour_match_undoes_the_boundary_shift_and_keeps_real_changes(self):
        import torch
        from models.minimax_h3.aligned_guide import match_pass_colors

        generator = torch.Generator().manual_seed(3)
        original = torch.randint(40, 200, (3, 1, 24, 32), generator=generator, dtype=torch.uint8)
        # The pass: its pinned re-render of the boundary, then frames that
        # legitimately get brighter, all carrying the same small colour cast.
        clean = torch.cat([original, (original.float() + 30).clamp(0, 255).to(torch.uint8)], dim=1)
        gain = torch.tensor([1.04, 0.97, 1.0]).view(3, 1, 1, 1)
        offset = torch.tensor([-3.0, 4.0, 2.0]).view(3, 1, 1, 1)
        cast = (clean.float() * gain + offset).round().clamp(0, 255).to(torch.uint8)

        corrected, applied = match_pass_colors(cast, cast[:, 0], original[:, 0])
        self.assertIsNotNone(applied)
        error = (corrected.float() - clean.float()).abs()
        self.assertLessEqual(float(error.mean()), 1.0)
        # The real brightening inside the pass survives the fixed correction.
        brighten = float((corrected[:, 1].float() - corrected[:, 0].float()).mean())
        self.assertAlmostEqual(brighten, 30.0, delta=2.0)

        untouched, none = match_pass_colors(clean, clean[:, 0], original[:, 0])
        self.assertIsNone(none)
        self.assertIs(untouched, clean)

        runtime = (Path(viggle_remake.__file__).with_name("minimax_h3_main.py")).read_text(encoding="utf-8")
        self.assertIn('(custom_settings or {}).get("bfs_color_match", True) is not False', runtime)

    def test_only_a_final_continuation_may_outrun_the_source(self):
        import torch
        from models.minimax_h3.aligned_guide import aligned_guide_visual_condition

        # A first pass must have its source; padding there would freeze motion.
        with self.assertRaisesRegex(ValueError, "materially shorter"):
            aligned_guide_visual_condition(torch.zeros(3, 40, 2, 2), 0, 90, 2, 2)
        tail = aligned_guide_visual_condition(torch.zeros(3, 40, 2, 2), 17, 73, 2, 2)
        self.assertEqual(tail["source"].shape[1], 73)

    def test_bfs_prompt_keeps_source_accessories_off_the_character(self):
        # Every pass reads the same prompt while it sees the source subject
        # frame by frame; the accessory rule stops a later pass adopting a
        # source necklace the earlier passes left out.
        for description in (viggle_remake.ALIGNED_GUIDE_DEFAULT_PROMPT, "A tall woman in a red coat"):
            prompt = viggle_remake._remake_prompt(description, "swap", [], aligned_guide=True)
            self.assertTrue(prompt.startswith("body_swap: subject_definitions:"))
            self.assertIn("Accessories and jewelry come only from <Picture 1>", prompt)
            self.assertIn("nothing is added to or removed from <Subject 1> over time", prompt)
        frame_based = viggle_remake._remake_prompt("Swap the actor", "swap", [1.0])
        self.assertNotIn("Accessories and jewelry", frame_based)

    def test_bfs_clothing_choice_selects_the_outfit_owner(self):
        def prompt(**extra):
            return viggle_remake._remake_prompt(
                viggle_remake.ALIGNED_GUIDE_DEFAULT_PROMPT, "swap", [], aligned_guide=True, **extra)

        self.assertEqual(prompt(), prompt(clothing="reference"))
        self.assertIn("body shape, and clothing from <Picture 1> stable", prompt())
        source = prompt(clothing="source")
        self.assertTrue(source.startswith("body_swap: subject_definitions:"))
        self.assertIn("accessories, and jewelry come only from the guide subject", source)
        self.assertIn("The outfit shown in <Picture 1> is not carried over", source)
        self.assertIn("face, hair, skin, and body shape from <Picture 1> stable", source)
        # No leftover reference-outfit rule may contradict the choice.
        self.assertNotIn("and clothing from <Picture 1>", source)
        self.assertNotIn("Accessories and jewelry come only from <Picture 1>", source)

        for value, expected in ((None, "reference"), ("reference", "reference"), ("source", "source")):
            request = {"video_guide": "source.mp4", "image_refs": ["identity.png"], "bfs_clothing": value}
            viggle_remake.normalize_request(request, aligned_guide=True)
            self.assertEqual(request["bfs_clothing"], expected)
        with self.assertRaisesRegex(ValueError, "clothing"):
            viggle_remake.bfs_clothing_choice("both")

    def test_bfs_boundary_anchor_reaches_the_runtime(self):
        base = {"fps": 24, "sliding_window_defaults": {}}
        definition = viggle_remake.model_definition(base, "swap_aligned")
        # WGP forwards request custom settings only when allowlisted.
        self.assertIn("bfs_boundary_anchor", definition["runtime_custom_settings"])
        self.assertEqual(viggle_remake.model_definition(base, "swap")["runtime_custom_settings"], [])

        def normalized(**extra):
            request = {"video_guide": "source.mp4", "image_refs": ["identity.png"], **extra}
            viggle_remake.normalize_request(request, aligned_guide=True)
            return request

        default = normalized()
        self.assertIs(default["bfs_boundary_anchor"], True)
        self.assertEqual(default["custom_settings"], {"bfs_boundary_anchor": True, "bfs_color_match": True})
        off = normalized(bfs_boundary_anchor=False, bfs_color_match=False, custom_settings={"other": 1})
        self.assertIs(off["bfs_boundary_anchor"], False)
        self.assertEqual(
            off["custom_settings"],
            {"other": 1, "bfs_boundary_anchor": False, "bfs_color_match": False},
        )
        self.assertIn("bfs_color_match", definition["runtime_custom_settings"])

        # The runtime pins the previous pass's boundary frame for BFS unless
        # the request turns it off.
        main = (Path(viggle_remake.__file__).with_name("minimax_h3_main.py")).read_text(encoding="utf-8")
        self.assertIn('(custom_settings or {}).get("bfs_boundary_anchor", True) is not False', main)
        self.assertIn("if aligned_guide and not bfs_boundary_anchor", main)

    def test_only_bfs_declares_video_continuation(self):
        base = {"fps": 24, "sliding_window_defaults": {}}
        self.assertTrue(viggle_remake.model_definition(base, "swap_aligned")["video_continuation"])
        self.assertFalse(viggle_remake.model_definition(base, "swap")["video_continuation"])
        self.assertFalse(viggle_remake.model_definition(base, "edit")["video_continuation"])

    def test_bfs_window_choice_is_validated(self):
        self.assertEqual(viggle_remake.bfs_window_choice(None), 0)
        self.assertEqual(viggle_remake.bfs_window_choice("175"), 175)
        for invalid in (100, "fast", -1):
            with self.assertRaises(ValueError):
                viggle_remake.bfs_window_choice(invalid)

    def test_aligned_swap_preparation_applies_window_choice(self):
        def prepared_settings(window_frames, end=345 / 24, aligned=True):
            body = {
                "video_guide": "source.mp4",
                "image_refs": ["identity.png"],
                "viggle_trim_start": 0.0,
                "viggle_trim_end": end,
                "bfs_window_frames": window_frames,
            }
            if not aligned:
                body["viggle_remake_frame_times"] = [1.0]
            observed = {}

            @contextmanager
            def prepare(settings, **_kwargs):
                observed.update(settings)
                yield {}

            with patch(
                "services.viggle_media.probe_control_video",
                return_value={"duration_seconds": 90.0},
            ), patch(
                "services.viggle_media.prepare_control_media",
                side_effect=prepare,
            ), patch(
                "shared.utils.audio_video.extract_audio_tracks",
                return_value=[],
            ):
                with viggle_remake.prepare_remake_media(
                    body, "swap", resolve_media=lambda path: path,
                    aborted=lambda: False, update=lambda _message: None,
                    aligned_guide=aligned,
                ):
                    pass
            return observed

        windowed = prepared_settings(124)
        self.assertEqual(windowed["video_length"], 345)
        self.assertEqual(windowed["sliding_window_size"], 107)
        self.assertEqual(windowed["sliding_window_overlap"], viggle_remake.BFS_WINDOW_OVERLAP)
        self.assertTrue(windowed["sliding_window_memory_override"])

        single = prepared_settings(0)
        self.assertEqual(single["sliding_window_size"], viggle_remake.MAX_FRAMES)
        self.assertEqual(single["sliding_window_overlap"], 17)

        # BFS is no longer bound to one 14.37 s pass.
        minute = prepared_settings(0, end=60.0)
        self.assertEqual(minute["video_length"], 1440)
        self.assertEqual(minute["sliding_window_size"], 311)
        self.assertEqual(minute["sliding_window_overlap"], viggle_remake.BFS_WINDOW_OVERLAP)
        short_passes = prepared_settings(124, end=60.0)
        self.assertLessEqual(short_passes["sliding_window_size"], 124)

        # Frame-based Remake recipes stay a single native pass.
        with self.assertRaisesRegex(ValueError, "3.75 to 14.37"):
            prepared_settings(0, end=20.0, aligned=False)

    def test_frame_timestamps_must_be_strictly_ordered(self):
        with self.assertRaisesRegex(ValueError, "strictly increasing"):
            viggle_remake.frame_times({"viggle_remake_frame_times": [2.0, 2.0]}, 2)

    def test_aligned_swap_uses_ref2va_and_native_recipe(self):
        definition = viggle_remake.model_definition(
            {
                "fps": 24,
                "sliding_window_defaults": {},
                "omni_reference": True,
                "minimax_h3_lora_workflow": "ref2va",
                "num_inference_steps": 20,
                "inference_steps_min": 1,
                "inference_steps_max": 50,
            },
            "swap_aligned",
        )
        self.assertTrue(definition["minimax_h3_aligned_guide"])
        self.assertTrue(definition["omni_reference"])
        self.assertEqual(definition["minimax_h3_viggle_remake"], "swap")
        self.assertEqual(definition["minimax_h3_lora_workflow"], "ref2va")
        self.assertEqual(definition["set_video_prompt_type"], "IVU2")
        self.assertFalse(definition["lock_inference_steps"])
        self.assertEqual(definition["inference_steps_min"], 2)
        self.assertEqual(definition["inference_steps_max"], 50)
        self.assertFalse(definition["minimax_h3_two_pass_compatible"])
        self.assertTrue(definition["loras_disabled"])

    def test_aligned_request_needs_one_identity_and_pins_adapter(self):
        request = {
            "video_guide": "source.mp4",
            "image_refs": ["identity.png"],
            "viggle_trim_start": 1.0,
            "viggle_trim_end": 5.0,
            "prompt": "",
            "num_inference_steps": 20,
        }
        viggle_remake.normalize_request(request, aligned_guide=True)
        self.assertEqual(request["video_prompt_type"], "IVU2")
        self.assertEqual(request["force_fps"], "24")
        self.assertEqual(request["activated_loras"], [viggle_remake.ALIGNED_GUIDE_LORA_URL])
        self.assertEqual(request["loras_multipliers"], "1.00")
        self.assertEqual(request["num_inference_steps"], 20)
        self.assertTrue(request["prompt"])
        self.assertNotIn("viggle_remake_frame_times", request)
        with self.assertRaisesRegex(ValueError, "exactly one"):
            viggle_remake.validate_remake_inputs(
                {**request, "image_refs": ["one.png", "two.png"]},
                aligned_guide=True,
            )

    def test_aligned_turbo_stacks_pinned_8step_lora(self):
        request = {
            "video_guide": "source.mp4",
            "image_refs": ["identity.png"],
            "prompt": "",
            "num_inference_steps": 20,
            "bfs_swap_turbo": True,
        }
        viggle_remake.normalize_request(request, aligned_guide=True)
        turbo = viggle_remake.aligned_guide_turbo_filename()
        self.assertEqual(request["activated_loras"], [viggle_remake.ALIGNED_GUIDE_LORA_URL, turbo])
        self.assertEqual(request["loras_multipliers"], "1.30 1.00")
        self.assertEqual(request["num_inference_steps"], 8)
        self.assertEqual(request["guidance_scale"], 1.0)
        self.assertFalse(request["minimax_h3_turbo_mode"])
        # Normalizing twice (HTTP request, then media preparation) is stable.
        viggle_remake.normalize_request(request, aligned_guide=True)
        self.assertEqual(len(request["activated_loras"]), 2)

        from models.minimax_h3.turbo import minimax_h3_turbo_preset_for_path
        preset = minimax_h3_turbo_preset_for_path(turbo)
        self.assertEqual((preset["workflow"], preset["steps"], preset["runtime"]), ("ref2va", 8, "standard_lora"))

        adapter = f"loras/{viggle_remake.ALIGNED_GUIDE_LORA_FILE}"
        self.assertEqual(viggle_remake.validate_aligned_guide_lora_names([adapter, f"loras/{turbo}"]), adapter)
        for bad in ([f"loras/{turbo}", adapter], [adapter, "loras/minimax_h3_dmad_8step_full_critic_lora_bf16.safetensors"],
                    [adapter, f"loras/{turbo}", f"loras/{turbo}"]):
            with self.assertRaises(ValueError):
                viggle_remake.validate_aligned_guide_lora_names(bad)

    def test_identity_strength_is_adjustable_and_bounded(self):
        base = {"video_guide": "source.mp4", "image_refs": ["identity.png"]}
        request = {**base, "bfs_swap_turbo": True, "bfs_swap_strength": 1.6}
        viggle_remake.normalize_request(request, aligned_guide=True)
        self.assertEqual(request["loras_multipliers"], "1.60 1.00")
        request = {**base, "bfs_swap_strength": "1.2"}
        viggle_remake.normalize_request(request, aligned_guide=True)
        self.assertEqual(request["loras_multipliers"], "1.20")
        for bad in (0.2, 3, "x", True, float("nan")):
            with self.assertRaises(ValueError):
                viggle_remake.normalize_request({**base, "bfs_swap_strength": bad}, aligned_guide=True)

    def test_empty_restored_mask_is_not_a_masked_edit(self):
        request = {"video_guide": "source.mp4", "image_refs": ["identity.png"],
                   "video_mask": "", "bfs_swap_turbo": True}
        viggle_remake.normalize_request(request, aligned_guide=True)
        self.assertNotIn("video_mask", request)
        with self.assertRaisesRegex(ValueError, "whole-shot"):
            viggle_remake.validate_remake_inputs(
                {"video_guide": "source.mp4", "image_refs": ["identity.png"], "video_mask": "mask.mp4"},
                aligned_guide=True,
            )

    def test_aligned_without_turbo_keeps_single_adapter(self):
        request = {"video_guide": "source.mp4", "image_refs": ["identity.png"], "num_inference_steps": 20}
        viggle_remake.normalize_request(request, aligned_guide=True)
        self.assertEqual(request["activated_loras"], [viggle_remake.ALIGNED_GUIDE_LORA_URL])
        self.assertEqual(request["num_inference_steps"], 20)
        self.assertFalse(request["bfs_swap_turbo"])

    def test_aligned_prompt_and_references_hide_source_video(self):
        import torch
        from PIL import Image

        source = torch.zeros((3, 22, 64, 64), dtype=torch.float32)
        refs = viggle_remake.prepare_references(
            source,
            [Image.new("RGB", (64, 64), "white")],
            0,
            22,
            64,
            64,
            aligned_guide=True,
        )
        presentation = viggle_remake.text_presentation(
            "Replace the performer.", 22, 1, aligned_guide=True,
        )
        self.assertEqual([reference.kind for reference in refs], ["image"])
        self.assertIn("<Picture 1>", presentation)
        self.assertNotIn("<Video 1>", presentation)

    def test_aligned_adapter_pin_verifies_exact_bytes(self):
        import hashlib
        from tempfile import TemporaryDirectory
        from unittest.mock import patch as mock_patch

        payload = b"test aligned adapter bytes"
        with TemporaryDirectory() as directory:
            path = Path(directory) / viggle_remake.ALIGNED_GUIDE_LORA_FILE
            path.write_bytes(payload)
            with mock_patch.object(viggle_remake, "ALIGNED_GUIDE_LORA_SIZE", len(payload)), \
                    mock_patch.object(viggle_remake, "ALIGNED_GUIDE_LORA_SHA256", hashlib.sha256(payload).hexdigest()):
                self.assertEqual(
                    Path(viggle_remake.validate_aligned_guide_loras([path])),
                    path.resolve(),
                )
                path.write_bytes(payload + b"tamper")
                with self.assertRaisesRegex(ValueError, "size differs"):
                    viggle_remake.validate_aligned_guide_loras([path])


if __name__ == "__main__":
    unittest.main()
