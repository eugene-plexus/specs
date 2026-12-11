"""release-inputs.py's checks on release/manifest.json, offline (row 42)."""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("release_inputs", SCRIPTS / "release-inputs.py")
assert _spec is not None and _spec.loader is not None
release_inputs = importlib.util.module_from_spec(_spec)
sys.modules["release_inputs"] = release_inputs
_spec.loader.exec_module(release_inputs)

_agree = importlib.util.spec_from_file_location(
    "vllm_images_agree", SCRIPTS / "vllm-images-agree.py"
)
assert _agree is not None and _agree.loader is not None
agree = importlib.util.module_from_spec(_agree)
_agree.loader.exec_module(agree)

MANIFEST = json.loads((SCRIPTS.parent / "release" / "manifest.json").read_text(encoding="utf-8"))


class VllmImageTests(unittest.TestCase):
    def test_the_vllm_image_is_pinned_by_digest(self) -> None:
        images = MANIFEST["vllmImages"]
        self.assertEqual({"cuda", "cuda12", "rocm"}, set(images))
        for variant, pinned in images.items():
            with self.subTest(variant=variant):
                self.assertRegex(pinned["image"], r"^[a-z0-9./_-]+@sha256:[0-9a-f]{64}$")
                self.assertRegex(pinned["version"], r"^\d+\.\d+\.\d+$")
        release_inputs.check_vllm_images(MANIFEST)

    def test_a_moving_tag_is_refused(self) -> None:
        moved = copy.deepcopy(MANIFEST)
        moved["vllmImages"]["cuda"]["image"] = "vllm/vllm-openai:latest"
        with self.assertRaisesRegex(ValueError, "by digest"):
            release_inputs.check_vllm_images(moved)

    def test_a_missing_variant_is_refused(self) -> None:
        moved = copy.deepcopy(MANIFEST)
        del moved["vllmImages"]["cuda12"]
        with self.assertRaisesRegex(ValueError, "cuda12"):
            release_inputs.check_vllm_images(moved)

    def test_a_manifest_from_before_row_42_pins_none_and_passes(self) -> None:
        """A patch line cut from v0.7.0 carries a manifest with no images."""
        older = copy.deepcopy(MANIFEST)
        del older["vllmImages"]
        release_inputs.check_vllm_images(older)


class VllmInstallPinsTests(unittest.TestCase):
    """Row 73: the vLLM and the uv a managed vLLM install uses."""

    def test_vllm_and_uv_are_pinned(self) -> None:
        self.assertRegex(MANIFEST["vllmVersion"], r"^\d+\.\d+\.\d+$")
        self.assertRegex(MANIFEST["uvVersion"], r"^\d+\.\d+\.\d+$")
        release_inputs.check_vllm_install(MANIFEST)

    def test_a_loose_vllm_version_is_refused(self) -> None:
        for bad in ("latest", ">=0.35", "0.35.0 ; os_name", "https://x/vllm.whl", "0.35"):
            moved = copy.deepcopy(MANIFEST)
            moved["vllmVersion"] = bad
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "vllmVersion"):
                release_inputs.check_vllm_install(moved)

    def test_one_pin_without_the_other_is_refused(self) -> None:
        moved = copy.deepcopy(MANIFEST)
        del moved["uvVersion"]
        with self.assertRaisesRegex(ValueError, "uvVersion"):
            release_inputs.check_vllm_install(moved)

    def test_a_manifest_from_before_row_73_pins_neither_and_passes(self) -> None:
        older = copy.deepcopy(MANIFEST)
        del older["vllmVersion"], older["uvVersion"]
        release_inputs.check_vllm_install(older)

    def test_the_agents_install_pins_must_equal_the_manifests(self) -> None:
        pins = {"vllm": MANIFEST["vllmVersion"], "uv": {"version": MANIFEST["uvVersion"]}}
        self.assertEqual([], agree.install_disagreements(MANIFEST, pins))
        pins["uv"]["version"] = "0.0.1"
        found = agree.install_disagreements(MANIFEST, pins)
        self.assertTrue(any(line.startswith("uvVersion") for line in found), found)


class AgentPinsTests(unittest.TestCase):
    def test_the_agents_pins_must_equal_the_manifests(self) -> None:
        pins = {"comment": "x", **copy.deepcopy(MANIFEST["vllmImages"])}
        self.assertEqual([], agree.disagreements(MANIFEST, pins))
        pins["cuda"]["image"] = "vllm/vllm-openai@sha256:" + "e" * 64
        del pins["rocm"]
        found = agree.disagreements(MANIFEST, pins)
        self.assertTrue(any(line.startswith("cuda.image") for line in found), found)
        self.assertTrue(any(line.startswith("rocm: only in the manifest") for line in found))


class SupplyChainHygieneTests(unittest.TestCase):
    """TD-10: no duplicate requirements.in entries and digest-pinned Dockerfile base."""

    def test_deduplicate_requirements_keeps_tightest_bounds(self) -> None:
        merged = release_inputs.deduplicate_requirements(
            [
                "argon2-cffi>=23.1,<26",
                "argon2-cffi>=23.1,<24",
                "pyjwt[crypto]>=2.9,<3",
                "pyjwt[crypto]>=2.10,<3",
                "pywin32>=306; sys_platform == 'win32'",
            ]
        )
        self.assertEqual(
            [
                "argon2-cffi>=23.1,<24",
                "pyjwt[crypto]>=2.10,<3",
                "pywin32>=306; sys_platform == 'win32'",
            ],
            merged,
        )

    def test_release_requirements_in_has_no_duplicate_packages(self) -> None:
        lines = [
            line.strip()
            for line in (SCRIPTS.parent / "release" / "requirements.in")
            .read_text(encoding="utf-8")
            .splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        self.assertEqual(lines, release_inputs.deduplicate_requirements(lines))

    def test_dockerfile_pins_base_image_by_digest(self) -> None:
        dockerfile = (SCRIPTS.parent / "docker" / "Dockerfile").read_text(encoding="utf-8")
        from_lines = [
            line.strip() for line in dockerfile.splitlines() if line.strip().startswith("FROM ")
        ]
        self.assertTrue(from_lines)
        for line in from_lines:
            self.assertRegex(line, r"^FROM\s+\S+@sha256:[0-9a-f]{64}(\s+AS\s+\S+)?$")


if __name__ == "__main__":
    unittest.main()
