"""Generate self-contained installers from release/manifest.json and its dependency lock.

After changing dependencies: --resolve --uv <uv executable>. After changing
component pins: run without flags. CI uses --check. Resolution is explicit;
ordinary regeneration never contacts a package index.
"""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

import tomllib

ROOT = Path(__file__).resolve().parent.parent
REPOS = (
    "agent",
    "control",
    "gateway",
    "inference-driver",
    "library",
    "store",
    "tool-driver",
    "ui",
    "workbench",
)

#: Row 42: the vLLM container images this release pins, by GPU kind. The agent
#: carries the same pins (`engines/vllm_images.json`) and pulls them by digest.
VLLM_IMAGE_VARIANTS = ("cuda", "cuda12", "rocm")


def check_vllm_images(manifest):
    """Every pinned vLLM image is named by digest, never by a moving tag. A
    manifest from before row 42 (a patch line cut from v0.7.0) pins none."""
    if "vllmImages" not in manifest:
        return
    images = manifest.get("vllmImages")
    if not isinstance(images, dict):
        raise ValueError("release manifest's vllmImages is not a table of images")
    for variant in VLLM_IMAGE_VARIANTS:
        pinned = images.get(variant)
        if not isinstance(pinned, dict):
            raise ValueError(f"release manifest names no vLLM image for {variant}")
        if not re.fullmatch(r"[a-z0-9./_-]+@sha256:[0-9a-f]{64}", str(pinned.get("image"))):
            raise ValueError(f"the {variant} vLLM image must be pinned by digest")
        if not re.fullmatch(r"\d+\.\d+\.\d+", str(pinned.get("version"))):
            raise ValueError(f"the {variant} vLLM image needs its version")
    if set(images) - set(VLLM_IMAGE_VARIANTS):
        raise ValueError("release manifest names an unknown vLLM image variant")


#: Row 73: the vLLM version a managed vLLM install (Linux) puts in its private
#: environment, and the uv it builds that environment with. The agent carries
#: the same pins, with the uv archives' SHA-256 (`engines/vllm_managed.json`).
VLLM_INSTALL_KEYS = ("vllmVersion", "uvVersion")


def check_vllm_install(manifest):
    """Both pins, as plain release numbers: they become a package requirement
    and a folder name. A manifest from before row 73 pins neither."""
    present = [key for key in VLLM_INSTALL_KEYS if key in manifest]
    if not present:
        return
    for key in VLLM_INSTALL_KEYS:
        if key not in manifest:
            raise ValueError(f"release manifest pins {present[0]} but not {key}")
        if not re.fullmatch(r"\d+\.\d+\.\d+", str(manifest[key])):
            raise ValueError(f"release manifest's {key} must be a release number like 0.35.0")


_REQ_LINE = re.compile(
    r"^\s*([A-Za-z0-9._-]+)(?:\[([^\]]+)\])?\s*([^;]*?)(?:\s*;\s*(.*))?$"
)


def _version_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version))


def deduplicate_requirements(deps: set[str] | list[str]) -> list[str]:
    """Combine duplicate package specifiers from sibling pyproject.toml files
    into one canonical line per (normalized package name, marker) (TD-10)."""
    grouped: dict[tuple[str, str], tuple[str, set[str], list[str]]] = {}
    for raw in deps:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = _REQ_LINE.match(line)
        if not match:
            grouped[(line.lower(), "")] = (line, set(), [])
            continue
        name, extras_raw, spec_raw, marker_raw = match.groups()
        norm_name = re.sub(r"[-_.]+", "-", name).lower()
        marker = (marker_raw or "").strip()
        key = (norm_name, marker)
        canonical_name, extras, specs = grouped.get(key, (name.lower(), set(), []))
        if extras_raw:
            extras.update(e.strip().lower() for e in extras_raw.split(",") if e.strip())
        if spec_raw:
            specs.extend(s.strip() for s in spec_raw.split(",") if s.strip())
        grouped[key] = (canonical_name, extras, specs)

    result: list[str] = []
    for (_norm_name, marker), (name, extras, specs) in sorted(grouped.items()):
        # Keep tightest >= lower bound and tightest < upper bound, plus any other clauses.
        lowers: list[tuple[tuple[int, ...], str]] = []
        uppers: list[tuple[tuple[int, ...], str]] = []
        others: list[str] = []
        for s in dict.fromkeys(specs):
            if s.startswith(">="):
                lowers.append((_version_tuple(s[2:]), s))
            elif s.startswith("<") and not s.startswith("<="):
                uppers.append((_version_tuple(s[1:]), s))
            else:
                others.append(s)
        merged: list[str] = []
        if lowers:
            merged.append(max(lowers, key=lambda item: item[0])[1])
        if uppers:
            merged.append(min(uppers, key=lambda item: item[0])[1])
        merged.extend(others)
        extra_part = f"[{','.join(sorted(extras))}]" if extras else ""
        spec_part = ",".join(merged)
        marker_part = f"; {marker}" if marker else ""
        result.append(f"{name}{extra_part}{spec_part}{marker_part}")
    return sorted(result)


def generate(*, check=False, resolve=False, uv="uv"):
    release = ROOT / "release"
    manifest = json.loads((release / "manifest.json").read_text())
    if resolve:
        deps = set()
        for repo in REPOS:
            project = tomllib.loads((ROOT.parent / repo / "pyproject.toml").read_text())
            deps.update(project["project"].get("dependencies", []))
            deps.update(project["build-system"]["requires"])
            if repo == "agent":
                deps.update(project["project"]["optional-dependencies"]["service"])
        (release / "requirements.in").write_text(
            "\n".join(deduplicate_requirements(deps)) + "\n", encoding="utf-8", newline="\n"
        )
        subprocess.run(
            [
                uv,
                "pip",
                "compile",
                str(release / "requirements.in"),
                "--universal",
                "--python-version",
                manifest["python"],
                "--generate-hashes",
                "--no-annotate",
                "--no-header",
                "--output-file",
                str(release / "requirements.lock"),
                "--quiet",
            ],
            check=True,
        )
    lock = (release / "requirements.lock").read_text(encoding="utf-8")
    constraints = (
        "\n".join(
            line.rstrip(" \\") for line in lock.splitlines() if line and not line[0].isspace()
        )
        + "\n"
    )
    if check:
        if (release / "constraints.txt").read_text(encoding="utf-8") != constraints:
            raise ValueError("release constraints are stale")
    else:
        (release / "constraints.txt").write_text(constraints, encoding="utf-8", newline="\n")
    digest = hashlib.sha256(lock.encode()).hexdigest()
    if check and manifest["dependenciesSha256"] != digest:
        raise ValueError("release manifest dependency digest is stale")
    manifest["dependenciesSha256"] = digest
    components = manifest["components"]
    if not re.fullmatch(r"3\.\d+(?:\.\d+)?", manifest["python"]) or not re.fullmatch(
        r"\d+\.\d+\.\d+", manifest["uvMinimum"]
    ):
        raise ValueError("invalid release tool versions")
    if set(components) != set(REPOS) - {"workbench"} or any(
        not re.fullmatch("[a-f0-9]{40}", v) for v in components.values()
    ):
        raise ValueError("release components must be eight full commit IDs")
    check_vllm_images(manifest)
    check_vllm_install(manifest)
    for name in ("install.sh", "install.ps1"):
        path = ROOT / "scripts" / name
        before = path.read_text(encoding="utf-8")
        if "# BEGIN GENERATED DEPENDENCIES\n" not in before:
            raise ValueError(f"{name}: missing dependency generation block")
        body = before
        if name.endswith(".sh"):
            body = re.sub(r"(?m)^PY_VERSION=[0-9.]+$", "PY_VERSION=" + manifest["python"], body)
            body = re.sub(r"(?m)^UV_MINIMUM=[0-9.]+$", "UV_MINIMUM=" + manifest["uvMinimum"], body)
        else:
            body = re.sub(
                r'(?m)^\$PyVersion = "[0-9.]+"$',
                lambda m: '$PyVersion = "' + manifest["python"] + '"',
                body,
            )
            body = re.sub(
                r'(?m)^\$UvMinimum = \[version\]"[0-9.]+"$',
                lambda m: '$UvMinimum = [version]"' + manifest["uvMinimum"] + '"',
                body,
            )
        for repo, sha in components.items():
            if name.endswith(".sh"):
                key = "DRIVER" if repo == "inference-driver" else repo.upper().replace("-", "_")
                body = re.sub(rf"(?m)^PIN_{key}=[a-f0-9]{{40}}", f"PIN_{key}={sha}", body)
            else:
                body = re.sub(rf'("{repo}"\s*=\s*")[a-f0-9]{{40}}', lambda m: m[1] + sha, body)
        if name.endswith(".sh"):
            block = (
                'in_prefix "$PYBIN" -c \'import pathlib,sys; '
                'pathlib.Path(sys.argv[1]).write_text(sys.stdin.read(), '
                'encoding="utf-8", newline="\\n")\' "$PREFIX/release-requirements.lock" '
                "<<'EUGENE_REQUIREMENTS'\n"
                + lock
                + "EUGENE_REQUIREMENTS\n"
            )
        else:
            block = (
                "$ReleaseRequirements = @'\n" + lock + "'@\n"
                '[System.IO.File]::WriteAllText((Join-Path $Prefix "release-requirements.lock"), '
                '($ReleaseRequirements.Replace("`r`n", "`n") + "`n"), '
                '[System.Text.UTF8Encoding]::new($false))\n'
            )
        body = re.sub(
            r"(?ms)^# BEGIN GENERATED DEPENDENCIES\n.*?^# END GENERATED DEPENDENCIES",
            lambda m: "# BEGIN GENERATED DEPENDENCIES\n" + block + "# END GENERATED DEPENDENCIES",
            body,
        )
        if check:
            if body != before:
                raise ValueError(f"{name} is stale; run scripts/release-inputs.py")
        else:
            path.write_text(body, encoding="utf-8", newline="\n")
    if not check:
        (release / "manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--resolve", action="store_true")
    parser.add_argument("--uv", default="uv")
    args = parser.parse_args()
    if args.check and args.resolve:
        parser.error("--check and --resolve are exclusive")
    generate(**vars(args))
