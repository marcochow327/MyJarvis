"""MAP-01: Read-only MapBible schema and asset contract validation skill."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from myjarvis.core.registry import ToolRegistry
from myjarvis.core.types import ToolResult
from myjarvis.jarvis_desktop.blender_glb_skill import inspect_glb
from myjarvis.tools._stubs import BaseTool, ToolSpec

MAPBIBLE_CONTRACT_VERSION = "1.0"
BIOME_IDS = ("urban", "forest", "desert", "ruins", "cyber", "interior", "coastal", "mountain")
MARKER_TYPES = ("player_spawn", "enemy_spawn", "poi", "objective", "portal", "extract")
GLB_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}\.glb$")


def validate_mapbible_bundle(
    manifest_path: str | Path,
    *,
    max_triangles: int = 150_000,
    max_materials: int = 24,
) -> dict[str, Any]:
    """Validate a staging map_manifest.json and referenced .glb assets (read-only)."""
    p = Path(manifest_path).expanduser()
    if not p.exists() or not p.is_file():
        return {
            "ok": False,
            "contract_version": MAPBIBLE_CONTRACT_VERSION,
            "map_id": "",
            "asset_reports": [],
            "errors": [{"code": "file_not_found", "reason": f"找不到 manifest：{p}"}],
        }

    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {
            "ok": False,
            "contract_version": MAPBIBLE_CONTRACT_VERSION,
            "map_id": "",
            "asset_reports": [],
            "errors": [{"code": "malformed_json", "reason": f"JSON 解析失敗：{exc}"}],
        }

    errors: list[dict[str, str]] = []
    map_id = str(data.get("map_id") or "").strip()
    if not map_id:
        errors.append({"code": "missing_field", "reason": "缺少 map_id"})
    if str(data.get("contract_version") or "") != MAPBIBLE_CONTRACT_VERSION:
        errors.append({"code": "invalid_version", "reason": f"contract_version 必須為 {MAPBIBLE_CONTRACT_VERSION}"})
    if data.get("coordinate_system") != "y_up_meters":
        errors.append({"code": "invalid_coords", "reason": "coordinate_system 必須為 y_up_meters"})

    biome = str(data.get("biome") or "")
    if biome not in BIOME_IDS:
        errors.append({"code": "invalid_biome", "reason": f"biome 必須為 {BIOME_IDS}"})

    chunk_size = float(data.get("chunk_size_m") or 0)
    if not (8.0 <= chunk_size <= 256.0):
        errors.append({"code": "invalid_chunk_size", "reason": "chunk_size_m 必須介於 8 與 256 公尺之間"})

    grid = data.get("grid_chunks")
    if not isinstance(grid, list) or len(grid) != 2 or not all(isinstance(v, int) and 1 <= v <= 32 for v in grid):
        errors.append({"code": "invalid_grid", "reason": "grid_chunks 必須為 [cols, rows]，範圍 1..32"})
        max_x, max_z = 256.0, 256.0
    else:
        max_x = grid[0] * chunk_size
        max_z = grid[1] * chunk_size

    markers = data.get("markers")
    if not isinstance(markers, list) or not markers:
        errors.append({"code": "missing_markers", "reason": "markers 不可為空"})
    else:
        seen_ids: set[str] = set()
        has_player_spawn = False
        for m in markers:
            mid = str(m.get("id") or "").strip()
            mtype = str(m.get("type") or "")
            pos = m.get("position")
            if not mid or mid in seen_ids:
                errors.append({"code": "invalid_marker_id", "reason": f"重複或無效 marker id：{mid}"})
            else:
                seen_ids.add(mid)
            if mtype not in MARKER_TYPES:
                errors.append({"code": "invalid_marker_type", "reason": f"無效 marker type：{mtype}"})
            if mtype == "player_spawn":
                has_player_spawn = True
            if not isinstance(pos, list) or len(pos) != 3:
                errors.append({"code": "invalid_marker_pos", "reason": f"marker {mid} 缺少 [x, y, z]"})
            else:
                x, y, z = float(pos[0]), float(pos[1]), float(pos[2])
                if not (0.0 <= x <= max_x and -64.0 <= y <= 512.0 and 0.0 <= z <= max_z):
                    errors.append({"code": "marker_out_of_bounds", "reason": f"marker {mid} 座標超出地圖邊界"})
        if not has_player_spawn:
            errors.append({"code": "missing_player_spawn", "reason": "必須至少包含一個 player_spawn"})

    asset_reports: list[dict[str, Any]] = []
    assets = data.get("assets", [])
    if isinstance(assets, list):
        for a in assets:
            fname = str(a.get("filename") or "")
            if not GLB_NAME_RE.match(fname):
                errors.append({"code": "invalid_glb_name", "reason": f"無效 .glb 檔名：{fname}"})
            if a.get("pivot") not in ("bottom_center", "origin"):
                errors.append({"code": "invalid_pivot", "reason": f"{fname} pivot 必須為 bottom_center 或 origin"})
            if float(a.get("scale_m") or 0) <= 0:
                errors.append({"code": "invalid_scale", "reason": f"{fname} scale_m 必須大於 0"})
            raw_path = a.get("path")
            if raw_path:
                ap = Path(str(raw_path))
                if not ap.is_absolute():
                    ap = p.parent / ap
                if ap.exists():
                    qa = inspect_glb(ap, max_triangles=max_triangles, max_materials=max_materials)
                    asset_reports.append(qa)
                    if not qa.get("ok") or not qa.get("budget_passed"):
                        errors.append({"code": "asset_qa_failed", "reason": f"{fname} 未通過 GLB QA：{qa.get('budget_violations') or qa.get('error')}"})

    return {
        "ok": len(errors) == 0,
        "contract_version": MAPBIBLE_CONTRACT_VERSION,
        "map_id": map_id,
        "asset_reports": asset_reports,
        "errors": errors,
    }


if not ToolRegistry.contains("mapbible_contract_validate"):

    @ToolRegistry.register("mapbible_contract_validate")
    class MapBibleContractValidateTool(BaseTool):
        tool_id = "mapbible_contract_validate"
        is_local = True

        @property
        def spec(self) -> ToolSpec:
            return ToolSpec(
                name="mapbible_contract_validate",
                description="Validate a staging map_manifest.json and .glb assets against MapBible's contract (read-only).",
                parameters={
                    "type": "object",
                    "properties": {"manifest_path": {"type": "string", "minLength": 1}},
                    "required": ["manifest_path"],
                },
                category="3d",
                safety_level="read_only",
                strict_schema=True,
            )

        def execute(self, **params: Any) -> ToolResult:
            res = validate_mapbible_bundle(params["manifest_path"])
            msg = (
                f"MapBible 合約驗證通過（{res['map_id']}）"
                if res["ok"]
                else f"MapBible 合約驗證失敗（{len(res['errors'])} 項錯誤）"
            )
            return ToolResult(
                tool_name="mapbible_contract_validate",
                content=msg,
                success=bool(res["ok"]),
                metadata={"structured": res},
            )


__all__ = ["BIOME_IDS", "MAPBIBLE_CONTRACT_VERSION", "MARKER_TYPES", "validate_mapbible_bundle"]
