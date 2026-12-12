from __future__ import annotations

import base64
import binascii
import re
import tempfile
from contextlib import closing
from pathlib import Path
from typing import Any

import yaml

from ..platform.instances.artwork import artwork_paths, decode_template_artwork
from ..platform.instances.manifest import asset_files
from ..platform.instances.service import (
    describe_config,
    load_yaml,
    validate_world_template,
    validate_config,
    world_template_schema,
    world_package_template,
    write_world_package_from_template,
    create_instance as bootstrap_create_instance,
)
from ..platform.instances.package import compile_package, compile_plan
from ..platform.runtime import Platform


class AuthoringService:
    """Transport-neutral authoring operations for the browser workbench.

    The service deliberately works on an in-memory template and disposable
    packages.  It delegates all structural and execution checks to the same
    bootstrap/compiler code used by the CLI; it never opens or mutates a live
    world instance.
    """

    def __init__(self, authoring_root: Path | None = None, runtime_root: Path | None = None) -> None:
        self.authoring_root = authoring_root.resolve() if authoring_root is not None else None
        self.runtime_root = runtime_root.resolve() if runtime_root is not None else (Path.home() / ".sim2").resolve()

    def list_packages(self, *, validate: bool = True) -> dict[str, Any]:
        """List selectable declarative packages under the configured root."""

        if self.authoring_root is None:
            return {"status": "rejected", "errors": ["an authoring_root is required to list world packages"], "packages": []}
        packages: list[dict[str, Any]] = []
        candidates = [self.authoring_root] + sorted(item for item in self.authoring_root.iterdir() if item.is_dir())
        for path in candidates:
            manifest_path = path / "manifest.yaml"
            if not manifest_path.is_file():
                continue
            try:
                manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
                if not isinstance(manifest, dict):
                    raise ValueError("manifest.yaml must contain an object")
                status = "unchecked"
                errors = []
                if validate:
                    validation = validate_config(path)
                    status = "passed" if validation.get("valid") else "rejected"
                    errors = list(validation.get("errors") or [])
                packages.append({
                    "id": str(manifest.get("world_id") or path.name),
                    "name": str(manifest.get("name") or manifest.get("world_id") or path.name),
                    "path": str(path),
                    "config_version": str(manifest.get("content_version") or "unknown"),
                    "format_version": int(manifest.get("format_version", 1) or 1),
                    "status": status,
                    "errors": errors,
                })
            except (OSError, TypeError, ValueError, yaml.YAMLError) as exc:
                packages.append({"id": path.name, "name": path.name, "path": str(path), "status": "rejected", "errors": [str(exc)]})
        return {"status": "ok", "packages": packages}

    def create_instance(self, package_id: str, instance_id: str, *, runtime_root: Path | None = None) -> dict[str, Any]:
        """Create an independent SQLite instance from a catalog package."""

        catalog = self.list_packages(validate=False)
        wanted = str(package_id or "").strip()
        package = next((item for item in catalog.get("packages", []) if item.get("id") == wanted), None)
        if package is None:
            return {"status": "rejected", "errors": [f"unknown world package: {wanted}"], "packages": catalog.get("packages", [])}
        if package.get("status") == "rejected":
            return {"status": "rejected", "errors": list(package.get("errors") or ["selected package is invalid"]), "package": package}
        return self._create_package_instance(package, instance_id, runtime_root)

    def _create_package_instance(self, package: dict[str, Any], instance_id: str, runtime_root: Path | None = None) -> dict[str, Any]:
        normalized_instance = str(instance_id or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", normalized_instance):
            return {"status": "rejected", "errors": ["instance_id must contain 1-64 letters, numbers, underscores or hyphens"]}
        destination = Path(runtime_root).resolve() if runtime_root is not None else self.runtime_root
        try:
            db_path = bootstrap_create_instance(Path(str(package["path"])), normalized_instance, destination)
        except (FileExistsError, OSError, TypeError, ValueError) as exc:
            return {"status": "rejected", "errors": [str(exc)], "package": package}
        return {
            "status": "passed",
            "package": {"id": package["id"], "name": package["name"], "path": package["path"]},
            "instance_id": normalized_instance,
            "runtime_root": str(destination),
            "db_path": str(db_path),
            "start_command": f"sim2 serve --db {db_path}",
        }

    def _check_path(self, config_dir: Path, *, trusted: bool = False) -> Path:
        resolved = config_dir.resolve()
        if trusted:
            return resolved
        if self.authoring_root is None:
            raise ValueError("an authoring_root is required to open a path")
        try:
            resolved.relative_to(self.authoring_root)
        except ValueError as exc:
            raise ValueError("config path is outside the configured authoring_root") from exc
        return resolved

    def open_package(self, config_dir: Path, *, trusted: bool = False) -> dict[str, Any]:
        """Load an existing package without touching its SQLite instance."""

        try:
            path = self._check_path(Path(config_dir), trusted=trusted)
        except (TypeError, ValueError, OSError) as exc:
            errors = [str(exc)]
            return {"status": "rejected", "errors": errors, "diagnostics": self.diagnostics(errors)}
        if not path.is_dir():
            return {"status": "rejected", "errors": [f"config directory does not exist: {path}"]}
        compiled = compile_package(path, include_artwork=True)
        validation = compiled.validation
        template = compiled.template
        if template is None:
            try:
                template = world_package_template(path, include_artwork=False)
            except (OSError, ValueError):
                pass
        errors = list(validation["errors"])
        source_files = {}
        package_assets = {}
        if validation["valid"]:
            declared = ["manifest.yaml", *compiled.source_files]
            for name in declared:
                file = (path / name).resolve()
                if file.suffix in {".yaml", ".yml"} and file.is_relative_to(path) and file.is_file():
                    source_files[name] = file.read_text(encoding="utf-8")
            template_artwork = (template or {}).get("world", {}).get("artwork", {})
            for name in asset_files(compiled.manifest):
                if name in template_artwork:
                    continue
                package_assets[name] = base64.b64encode((path / name).read_bytes()).decode("ascii")
        return {
            "status": "passed" if validation["valid"] else "rejected",
            "source_path": str(path),
            "template": template,
            "package_files": source_files,
            "package_assets": package_assets,
            "errors": errors,
            "diagnostics": self.diagnostics(errors),
            "description": {
                "world_id": (validation.get("manifest") or {}).get("world_id"),
                "config_version": (validation.get("manifest") or {}).get("content_version"),
                "format_version": (validation.get("manifest") or {}).get("format_version", 1),
                "source_hash": compiled.source_hash,
                "semantic_hash": compiled.semantic_hash,
                "offer_semantics": validation.get("offer_semantics", {}),
                "people": validation.get("people", {}),
                "source_index": {key: value.as_dict() for key, value in compiled.source_index.items()},
            },
            "source_hash": compiled.source_hash,
            "semantic_hash": compiled.semantic_hash,
            "source_index": {key: value.as_dict() for key, value in compiled.source_index.items()},
        }

    def schema(self) -> dict[str, Any]:
        return {"status": "ok", "schema": world_template_schema()}

    def _resolve_package_path(self, package_id: str | None, path: str | None, *, trusted: bool = False) -> tuple[Path | None, str | None]:
        wanted = str(package_id or "").strip()
        if wanted:
            catalog = self.list_packages()
            match = next((item for item in catalog.get("packages", []) if item.get("id") == wanted), None)
            if match is None:
                return None, f"unknown world package: {wanted}"
            return Path(str(match["path"])), None
        raw = str(path or "").strip()
        if not raw:
            return None, "package_id or path is required"
        try:
            resolved = self._check_path(Path(raw), trusted=trusted)
        except (TypeError, ValueError, OSError) as exc:
            return None, str(exc)
        if not resolved.is_dir():
            return None, f"config directory does not exist: {resolved}"
        return resolved, None

    def validate_package(self, package_id: str | None = None, path: str | None = None, *, trusted: bool = False) -> dict[str, Any]:
        """CLI `validate-world` equivalent for one catalog package or sandboxed path."""

        target, error = self._resolve_package_path(package_id, path, trusted=trusted)
        if target is None:
            return {"status": "rejected", "errors": [str(error)], "diagnostics": self.diagnostics([str(error)])}
        validation = validate_config(target)
        errors = list(validation.get("errors") or [])
        return {
            "status": "passed" if validation.get("valid") else "rejected",
            "source_path": str(target),
            "valid": bool(validation.get("valid")),
            "errors": errors,
            "diagnostics": self.diagnostics(errors),
            "manifest": validation.get("manifest") or {},
        }

    def describe_package(self, package_id: str | None = None, path: str | None = None, *, trusted: bool = False) -> dict[str, Any]:
        """CLI `describe-world` equivalent for one catalog package or sandboxed path."""

        target, error = self._resolve_package_path(package_id, path, trusted=trusted)
        if target is None:
            return {"status": "rejected", "errors": [str(error)], "diagnostics": self.diagnostics([str(error)])}
        try:
            report = describe_config(target)
        except (TypeError, ValueError, OSError) as exc:
            errors = [str(exc)]
            return {"status": "rejected", "errors": errors, "diagnostics": self.diagnostics(errors)}
        if not report.get("valid"):
            return {**report, "status": "rejected", "source_path": str(target)}
        return {**report, "status": "passed", "source_path": str(target)}

    def plan(self, value: Any = None, *, source: Any = None, source_path: str | None = None) -> dict[str, Any]:
        """Compile an edited draft and compare it with its source package."""

        if not source_path:
            return {"status": "unavailable", "reason": "source_path is required"}
        template, errors = self._template(value, source)
        if template is None:
            return {"status": "invalid", "errors": errors}
        try:
            with tempfile.TemporaryDirectory(prefix="sim2-authoring-plan-") as directory:
                draft = self._write_draft(template, Path(directory) / "world", overwrite=True, validate_template=False)
                result = compile_plan(Path(source_path), draft)
        except (TypeError, ValueError, OSError) as exc:
            return {"status": "invalid", "errors": [str(exc)]}
        return result

    def build_world_package(
        self,
        template: Any = None,
        *,
        output: str | None = None,
        overwrite: bool = False,
        instance_id: str | None = None,
        source_path: str | None = None,
    ) -> dict[str, Any]:
        """CLI `build-world --template` equivalent writing into the authoring root."""

        if self.authoring_root is None:
            return {"status": "rejected", "errors": ["an authoring_root is required to write a world package"]}
        name = str(output or "").strip()
        if not name or name == "." or any(part in name for part in ("/", "\\", "..")):
            return {"status": "rejected", "errors": ["output must be a plain directory name inside the authoring root"]}
        compiled = self.compile(template, source_path=source_path)
        if compiled.get("status") != "passed":
            return {**compiled, "phase": "compile"}
        raw, _ = self._template(template)
        assert raw is not None
        destination = (self.authoring_root / name).resolve()
        if destination == self.authoring_root:
            return {"status": "rejected", "errors": ["output must be a subdirectory of the authoring root"]}
        try:
            destination.relative_to(self.authoring_root)
        except ValueError:
            return {"status": "rejected", "errors": ["output escapes the configured authoring_root"]}
        try:
            package = self._write_draft(raw, destination, overwrite=bool(overwrite), validate_template=not bool(source_path))
            description = describe_config(package)
        except (FileExistsError, TypeError, ValueError, OSError) as exc:
            return {"status": "rejected", "errors": [str(exc)], "diagnostics": self.diagnostics([str(exc)])}
        result: dict[str, Any] = {
            "status": "passed" if description.get("valid") else "rejected",
            "package": str(package),
            "package_id": str(description.get("world_id") or name),
            "description": description,
            "files": sorted(path.relative_to(package).as_posix() for path in package.rglob("*.yaml")),
        }
        wanted = str(instance_id or "").strip()
        if wanted and result["status"] == "passed":
            manifest = load_yaml(package, "manifest.yaml", {})
            result.update(self._create_package_instance({
                "id": result["package_id"], "name": manifest.get("name") or result["package_id"], "path": str(package),
            }, wanted))
        return result

    def build_from_brief(self, brief: str, *, provider_name: str | None = None, provider: Any = None) -> dict[str, Any]:
        """Run the existing bounded WorldBuilder behind an explicit UI action.

        Provider construction stays server-side, so credentials and provider
        metadata never reach the browser.  The returned audit is deliberately
        limited to iteration/usage and does not expose hidden reasoning.
        """

        if not str(brief or "").strip():
            return {"status": "rejected", "errors": ["a non-empty world brief is required"]}
        from ..world_builder import WorldBuilderError, WorldBuilderService, load_authoring_router

        try:
            if provider is None:
                router = load_authoring_router()
                provider = router.new_provider_for_name(provider_name, role="world_builder") if provider_name else router.provider_for_role("world_builder")
            draft = WorldBuilderService(provider).build(str(brief), verify_playability=True)
        except (WorldBuilderError, ValueError, OSError, KeyError) as exc:
            usage = getattr(exc, "usage", {}) or {}
            return {"status": "rejected", "errors": [str(exc), *getattr(exc, "validation_errors", [])], "usage": usage}
        return {
            "status": "passed",
            "template": draft.template,
            "audit": {"iterations": draft.iterations, "usage": draft.usage, "playability": draft.playability},
        }

    @staticmethod
    def diagnostics(errors: list[str]) -> list[dict[str, str]]:
        return [
            {
                "code": "template_validation_error",
                "path": str(error).split(" ", 1)[0] or "template",
                "message": str(error),
            }
            for error in errors
        ]

    @staticmethod
    def _template(value: Any, source: Any = None) -> tuple[dict[str, Any] | None, list[str]]:
        raw = value if value is not None else source
        if isinstance(raw, dict):
            return dict(raw), []
        if isinstance(raw, str):
            try:
                parsed = yaml.safe_load(raw)
            except yaml.YAMLError as exc:
                return None, [f"source is not valid YAML: {exc}"]
            if isinstance(parsed, dict):
                return parsed, []
        return None, ["template must be a JSON object or source must contain a YAML object"]

    @staticmethod
    def _write_draft(draft: dict, destination: Path, *, overwrite: bool, validate_template: bool) -> Path:
        if "package_files" not in draft:
            return write_world_package_from_template(draft, destination, overwrite=overwrite, validate_template=validate_template)
        files = draft["package_files"]
        if not isinstance(files, dict) or "manifest.yaml" not in files:
            raise ValueError("package_files must contain the YAML sources and manifest.yaml")
        destination = destination.resolve()
        if destination.exists() and any(destination.iterdir()) and not overwrite:
            raise FileExistsError(f"world package directory is not empty: {destination}")
        for name, source in files.items():
            if not isinstance(name, str) or not isinstance(source, str):
                raise ValueError("package_files must map relative YAML paths to text")
            path = destination / name
            if path.suffix not in {".yaml", ".yml"} or Path(name).is_absolute() or ".." in Path(name).parts or not path.resolve().is_relative_to(destination):
                raise ValueError(f"invalid YAML source path {name!r}")
        for name, source in files.items():
            path = destination / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source, encoding="utf-8")
        setting = load_yaml(destination, "setting.yaml", {})
        manifest = load_yaml(destination, "manifest.yaml", {})
        encoded = draft.get("artwork", {})
        names = set(asset_files(manifest))
        if not isinstance(encoded, dict) or set(encoded) != names:
            raise ValueError("source artwork must contain exactly the assets declared in manifest.files")
        ui = setting.get("ui")
        artwork = decode_template_artwork({"ui": ui, "artwork": {
            name: encoded[name] for name in artwork_paths(ui) if name in encoded
        }})
        for name in names - artwork.keys():
            try:
                artwork[name] = base64.b64decode(encoded[name], validate=True)
            except (ValueError, TypeError, binascii.Error) as exc:
                raise ValueError(f"artwork {name} must be valid base64") from exc
        for name, data in artwork.items():
            path = destination / name
            if not path.resolve().is_relative_to(destination):
                raise ValueError(f"artwork {name} must be inside its package")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        validation = validate_config(destination)
        if not validation["valid"]:
            raise ValueError("Invalid world configuration: " + "; ".join(validation["errors"]))
        return destination

    def compile(self, value: Any = None, *, source: Any = None, source_path: str | None = None, draft_revision: int = 0) -> dict[str, Any]:
        template, parse_errors = self._template(value, source)
        revision = max(0, int(draft_revision or 0))
        if template is None:
            return {"status": "rejected", "draft_revision": revision, "errors": parse_errors, "diagnostics": self.diagnostics(parse_errors), "warnings": []}
        source_draft = "package_files" in template
        strict_validation = {"valid": True, "errors": []} if source_draft else validate_world_template(template)
        existing_package = bool(source_path)
        validation = strict_validation
        if existing_package:
            validation = {"valid": True, "errors": []}
        if not validation["valid"]:
            return {
                "status": "rejected",
                "draft_revision": revision,
                "errors": validation["errors"],
                "diagnostics": self.diagnostics(validation["errors"]),
                "warnings": [],
            }
        try:
            with tempfile.TemporaryDirectory(prefix="sim2-authoring-compile-") as directory:
                package = self._write_draft(template, Path(directory) / "world", overwrite=True, validate_template=not existing_package)
                description = describe_config(package)
                files = ["manifest.yaml", *description["source_files"]]
        except (TypeError, ValueError, OSError) as exc:
            return {
                "status": "rejected",
                "draft_revision": revision,
                "errors": [str(exc)],
                "diagnostics": self.diagnostics([str(exc)]),
                "warnings": [],
            }
        return {
            "status": "passed",
            "draft_revision": revision,
            "errors": [],
            "diagnostics": [],
            "warnings": (
                [f"Imported package passed package validation; {len(strict_validation['errors'])} unified-template advisories are source-format specific."]
                if existing_package and strict_validation["errors"] else []
            ),
            "world_id": str(description.get("world_id") or ""),
            "description": description,
            "source_hash": description.get("source_hash"),
            "semantic_hash": description.get("semantic_hash"),
            "files": files,
        }

    def smoke(self, value: Any = None, *, source: Any = None, source_path: str | None = None, draft_revision: int = 0, minutes: int = 1) -> dict[str, Any]:
        compiled = self.compile(value, source=source, source_path=source_path, draft_revision=draft_revision)
        if compiled.get("status") != "passed":
            return {**compiled, "phase": "compile", "smoke": None}
        template, _ = self._template(value, source)
        assert template is not None
        steps = max(1, min(int(minutes), 30))
        try:
            with tempfile.TemporaryDirectory(prefix="sim2-authoring-smoke-") as directory:
                root = Path(directory)
                package = self._write_draft(template, root / "world", overwrite=True, validate_template=not bool(source_path))
                if load_yaml(package, "manifest.yaml", {}).get("runtime") == "rts":
                    from ..bridge.rts.competition import Competition
                    from ..platform.rts.service import Session
                    from ..world.rts.scenario import Scenario

                    scenario = Scenario.from_package(package)
                    with closing(Session(scenario, None)) as session:
                        session.set_clock(False)
                        through = Competition(session).advance(min(steps * 60, scenario.season_seconds))
                        smoke = {"status": "passed", "world_second": through, "runtime": "rts",
                                 "squads": len(session.game.state.squads), "events": len(session.game.state.events)}
                    return {**compiled, "phase": "smoke", "smoke": smoke}
                db_path = bootstrap_create_instance(package, "authoring-smoke", root / "runtime")
                platform = Platform(db_path)
                try:
                    steps_run = [platform.step() for _ in range(steps)]
                    observer = platform.observer_view(event_limit=12)
                    timeline = platform.timeline(limit=24)
                finally:
                    platform.close()
        except (TypeError, ValueError, OSError, KeyError) as exc:
            return {
                **compiled,
                "status": "rejected",
                "phase": "smoke",
                "errors": [str(exc)],
                "diagnostics": self.diagnostics([str(exc)]),
                "smoke": None,
            }
        return {
            **compiled,
            "phase": "smoke",
            "smoke": {
                "status": "passed",
                "minutes": steps,
                "last_step": steps_run[-1],
                "world_minute": observer.get("world_time"),
                "event_types": sorted({str(item.get("event_type")) for item in timeline.get("events", [])}),
                "agent_count": len(observer.get("agents", [])),
            },
        }

    def export(self, value: Any = None, *, source: Any = None, source_path: str | None = None, draft_revision: int = 0) -> dict[str, Any]:
        compiled = self.compile(value, source=source, source_path=source_path, draft_revision=draft_revision)
        if compiled.get("status") != "passed":
            return compiled
        template, _ = self._template(value, source)
        assert template is not None
        try:
            with tempfile.TemporaryDirectory(prefix="sim2-authoring-export-") as directory:
                package = self._write_draft(template, Path(directory) / "world", overwrite=True, validate_template=not bool(source_path))
                files = {
                    name: (package / name).read_text(encoding="utf-8")
                    for name in compiled["files"]
                }
        except (TypeError, ValueError, OSError) as exc:
            return {**compiled, "status": "rejected", "errors": [str(exc)], "diagnostics": self.diagnostics([str(exc)])}
        exported = {**compiled, "package_format": "yaml-files", "files": files}
        if "package_files" in template:
            exported["artwork"] = template.get("artwork", {})
        elif artwork := (template.get("world") or {}).get("artwork"):
            exported["artwork"] = artwork
        return exported

