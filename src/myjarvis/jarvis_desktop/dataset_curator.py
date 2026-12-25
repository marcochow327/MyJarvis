"""OFF-06: Dataset format and deterministic quality checks for MyJarvis."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from myjarvis.jarvis_desktop.config import PROJECT_ROOT

DATASET_SCHEMA_VERSION = "1.0"
SPLITS = ("train", "validation", "test")
REVIEW_STATUSES = ("draft", "reviewed", "approved", "rejected")
LICENSE_STATUSES = (
    "owned",
    "permissive",
    "approved_internal",
    "unlicensed",
    "unknown",
    "restricted",
)
ALLOWED_TRAIN_LICENSES = ("owned", "permissive", "approved_internal")

_DEFAULT_BENCHMARK_PATH = PROJECT_ROOT / "configs" / "benchmarks" / "offline_v1.json"

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("google_api_key", re.compile(r"AIza[0-9A-Za-z_-]{20,}")),
    ("openai_or_sk_key", re.compile(r"\bsk-[0-9A-Za-z_-]{16,}")),
    ("github_pat", re.compile(r"\bgh[pousr]_[0-9A-Za-z]{20,}")),
    ("private_key_block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("bearer_token", re.compile(r"Bearer\s+[A-Za-z0-9._-]{20,}", re.I)),
    ("cloud_keys_dump", re.compile(r"cloud-keys\.env", re.I)),
)

_PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("email_address", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("phone_number", re.compile(r"(?:\+?852[-\s]?)?\b[5689]\d{3}[-\s]?\d{4}\b")),
    ("windows_user_path", re.compile(r"[A-Za-z]:\\Users\\[^\\\s]+\\", re.I)),
)

_UNSAFE_PAYLOAD_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("rm_rf", re.compile(r"\brm\s+-rf\b", re.I)),
    ("powershell_remove_recurse", re.compile(r"Remove-Item\b[^\n]*-Recurse[^\n]*-Force", re.I)),
    ("powershell_iex", re.compile(r"\bInvoke-Expression\b|\biex\s*\(", re.I)),
    ("os_system", re.compile(r"\bos\.system\s*\(")),
    ("subprocess_shell_true", re.compile(r"subprocess\.[a-zA-Z_]+\([^\n]*shell\s*=\s*True")),
    ("dynamic_eval_exec", re.compile(r"\b(?:eval|exec)\s*\(")),
)

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]")


def _normalize_text(text: str) -> str:
    return " ".join(text.lower().split())


def _tokenize(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(text.lower()))


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _scan_policy(text: str) -> list[tuple[str, str]]:
    hits: list[tuple[str, str]] = []
    for name, pat in _SECRET_PATTERNS:
        if pat.search(text):
            hits.append(("secret_detected", f"偵測到機密/金鑰特徵 ({name})"))
    for name, pat in _PII_PATTERNS:
        if pat.search(text):
            hits.append(("pii_detected", f"偵測到個人資料/本機路徑特徵 ({name})"))
    for name, pat in _UNSAFE_PAYLOAD_PATTERNS:
        if pat.search(text):
            hits.append(("unsafe_payload", f"偵測到不安全可執行指令 ({name})"))
    return hits


def load_benchmark_prompts(benchmark_path: Path | None = None) -> list[str]:
    path = benchmark_path or _DEFAULT_BENCHMARK_PATH
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        cases = data.get("cases", []) if isinstance(data, dict) else []
        return [str(c.get("prompt", "")).strip() for c in cases if str(c.get("prompt", "")).strip()]
    except Exception:
        return []


def validate_records(
    records: list[tuple[int, dict[str, Any] | None, str | None]],
    *,
    benchmark_prompts: list[str] | None = None,
    near_dup_threshold: float = 0.90,
) -> dict[str, Any]:
    """Validate parsed JSONL records deterministically."""
    errors: list[dict[str, Any]] = []
    split_counts: dict[str, int] = {s: 0 for s in SPLITS}
    seen_ids: dict[str, int] = {}
    seen_inputs: list[tuple[int, str, str, set[str]]] = []
    train_inputs: list[tuple[int, str, str, set[str]]] = []
    eval_inputs: list[tuple[int, str, str, set[str]]] = []
    valid_count = 0

    bench_norm = [(_normalize_text(p), _tokenize(p)) for p in (benchmark_prompts or []) if p.strip()]

    def add_err(line: int, rec_id: str, code: str, reason: str) -> None:
        errors.append({"line": line, "id": rec_id, "code": code, "reason": reason})

    for line_no, rec, parse_err in records:
        if parse_err is not None or rec is None:
            add_err(line_no, "", "malformed_json", parse_err or "無法解析 JSON")
            continue

        rec_id = str(rec.get("id") or "").strip()
        row_ok = True

        if not rec_id:
            add_err(line_no, "", "missing_field", "缺少必填欄位：id")
            row_ok = False
        elif rec_id in seen_ids:
            add_err(line_no, rec_id, "duplicate_id", f"重複 ID（首次出現於第 {seen_ids[rec_id]} 行）")
            row_ok = False
        else:
            seen_ids[rec_id] = line_no

        schema_ver = str(rec.get("schema_version") or "").strip()
        if schema_ver != DATASET_SCHEMA_VERSION:
            add_err(line_no, rec_id, "invalid_schema_version", f"schema_version 必須為 {DATASET_SCHEMA_VERSION}")
            row_ok = False

        for field in ("category", "language", "input", "provenance"):
            if not str(rec.get(field) or "").strip():
                add_err(line_no, rec_id, "missing_field", f"缺少必填欄位：{field}")
                row_ok = False

        has_expected = bool(str(rec.get("expected_output") or "").strip())
        has_verifier = bool(str(rec.get("verifier") or "").strip())
        if not (has_expected or has_verifier):
            add_err(line_no, rec_id, "missing_field", "必須提供 expected_output 或 verifier")
            row_ok = False

        split = str(rec.get("split") or "").strip()
        if split not in SPLITS:
            add_err(line_no, rec_id, "invalid_split", f"split 必須為 {SPLITS}")
            row_ok = False

        review_status = str(rec.get("review_status") or "").strip()
        if review_status not in REVIEW_STATUSES:
            add_err(line_no, rec_id, "invalid_review_status", f"review_status 必須為 {REVIEW_STATUSES}")
            row_ok = False

        license_status = str(rec.get("license_status") or "").strip()
        if license_status not in LICENSE_STATUSES:
            add_err(line_no, rec_id, "invalid_license_status", f"license_status 必須為 {LICENSE_STATUSES}")
            row_ok = False

        if split == "train":
            if review_status != "approved":
                add_err(line_no, rec_id, "unreviewed_train_record", "train split 只允許 review_status='approved' 的資料")
                row_ok = False
            if license_status not in ALLOWED_TRAIN_LICENSES:
                add_err(line_no, rec_id, "unlicensed_train_record", f"train split 只允許授權狀態 {ALLOWED_TRAIN_LICENSES}")
                row_ok = False

        combined_text = "\n".join(
            str(rec.get(k) or "") for k in ("input", "expected_output", "verifier", "provenance")
        )
        for code, reason in _scan_policy(combined_text):
            add_err(line_no, rec_id, code, reason)
            row_ok = False

        inp_raw = str(rec.get("input") or "").strip()
        if inp_raw:
            norm = _normalize_text(inp_raw)
            toks = _tokenize(inp_raw)
            for prev_line, prev_id, prev_norm, prev_toks in seen_inputs:
                if norm == prev_norm:
                    add_err(line_no, rec_id, "duplicate_input", f"與第 {prev_line} 行 ({prev_id}) 輸入完全重複")
                    row_ok = False
                    break
                if _jaccard(toks, prev_toks) >= near_dup_threshold:
                    add_err(line_no, rec_id, "near_duplicate_input", f"與第 {prev_line} 行 ({prev_id}) 輸入高度相似")
                    row_ok = False
                    break
            seen_inputs.append((line_no, rec_id, norm, toks))

            if split == "train":
                for b_norm, b_toks in bench_norm:
                    if norm == b_norm or _jaccard(toks, b_toks) >= near_dup_threshold:
                        add_err(line_no, rec_id, "benchmark_leakage", "train 資料與 held-out benchmark 題目重疊")
                        row_ok = False
                        break
                train_inputs.append((line_no, rec_id, norm, toks))
            elif split in ("validation", "test"):
                eval_inputs.append((line_no, rec_id, norm, toks))

        if row_ok:
            valid_count += 1
            if split in split_counts:
                split_counts[split] += 1

    # Cross-split leakage check (train vs validation/test)
    for t_line, t_id, t_norm, t_toks in train_inputs:
        for e_line, e_id, e_norm, e_toks in eval_inputs:
            if t_norm == e_norm or _jaccard(t_toks, e_toks) >= near_dup_threshold:
                add_err(t_line, t_id, "train_eval_leakage", f"train 資料與第 {e_line} 行 ({e_id}) 驗證/測試集重疊")
                break

    return {
        "ok": len(errors) == 0,
        "schema_version": DATASET_SCHEMA_VERSION,
        "total_lines": len(records),
        "valid_count": valid_count,
        "rejected_count": len(records) - valid_count,
        "split_counts": split_counts,
        "errors": errors,
    }


def validate_dataset_jsonl(
    path: str | Path,
    *,
    benchmark_path: str | Path | None = None,
    near_dup_threshold: float = 0.90,
) -> dict[str, Any]:
    p = Path(path).expanduser()
    if not p.exists() or not p.is_file():
        return {
            "ok": False,
            "schema_version": DATASET_SCHEMA_VERSION,
            "total_lines": 0,
            "valid_count": 0,
            "rejected_count": 0,
            "split_counts": {s: 0 for s in SPLITS},
            "errors": [{"line": 0, "id": "", "code": "file_not_found", "reason": f"找不到檔案：{p}"}],
        }

    records: list[tuple[int, dict[str, Any] | None, str | None]] = []
    for idx, raw in enumerate(p.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = raw.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
            if not isinstance(obj, dict):
                records.append((idx, None, "每行必須是 JSON 物件"))
            else:
                records.append((idx, obj, None))
        except json.JSONDecodeError as exc:
            records.append((idx, None, f"JSON 語法錯誤：{exc.msg}"))

    prompts = load_benchmark_prompts(Path(benchmark_path) if benchmark_path else None)
    report = validate_records(
        records,
        benchmark_prompts=prompts,
        near_dup_threshold=near_dup_threshold,
    )
    report["path"] = str(p)
    return report


__all__ = [
    "ALLOWED_TRAIN_LICENSES",
    "DATASET_SCHEMA_VERSION",
    "LICENSE_STATUSES",
    "REVIEW_STATUSES",
    "SPLITS",
    "load_benchmark_prompts",
    "validate_dataset_jsonl",
    "validate_records",
]


def record_chat_feedback(
    rating: str,
    prompt: str,
    reply: str,
    *,
    model: str = "",
    tool_trace: list[dict[str, Any]] | None = None,
    dataset_path: str | Path | None = None,
) -> dict[str, Any]:
    """Append a redacted chat 👍/👎 feedback candidate to OFF-06 JSONL queue."""
    from myjarvis.jarvis_desktop.privacy import redact_text

    r_norm = "up" if str(rating).lower() in ("up", "like", "good", "1", "true") else "down"
    red_prompt, _ = redact_text(str(prompt or ""))
    red_reply, _ = redact_text(str(reply or ""))
    out_path = Path(dataset_path) if dataset_path else (Path.home() / ".openjarvis" / "datasets" / "feedback_candidates.jsonl")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "schema_version": DATASET_SCHEMA_VERSION,
        "id": f"fb_{hashlib.sha256((red_prompt + red_reply).encode('utf-8')).hexdigest()[:12]}",
        "category": "tool_selection" if tool_trace else "cantonese_chat",
        "language": "zh-HK",
        "input": red_prompt,
        "expected_output": red_reply,
        "source": "user_feedback",
        "license": "internal-owner",
        "review_status": "pending_review",
        "split": "train",
        "rating": r_norm,
        "model": str(model or ""),
        "tool_trace": list(tool_trace or []),
    }
    with out_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return {"ok": True, "id": record["id"], "rating": r_norm, "path": str(out_path)}
