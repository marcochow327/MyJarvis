# MyJarvis Dataset Format & Quality Policy (OFF-06)

Every training, validation, and test example for MyJarvis offline model improvement is stored as **UTF-8 JSONL** (one JSON object per line).

## Required Fields

| Field | Type | Rules |
|---|---|---|
| `id` | string | Unique non-empty identifier across the dataset |
| `schema_version` | string | Must be `"1.0"` |
| `category` | string | Task category (e.g. `factual`, `reasoning`, `coding`, `tool_selection`, `blender`) |
| `language` | string | Language code (e.g. `yue`, `en`, `zh-HK`) |
| `input` | string | Non-empty user prompt or task input |
| `expected_output` / `verifier` | string | At least one must be non-empty |
| `provenance` | string | Origin of the example (e.g. `human_authored`, `blender_verified_v1`) |
| `license_status` | string | `owned`, `permissive`, `approved_internal`, `unlicensed`, `unknown`, `restricted` |
| `review_status` | string | `draft`, `reviewed`, `approved`, `rejected` |
| `split` | string | `train`, `validation`, or `test` |

## Quality & Safety Gates

1. **Train Split Gate**: Records in `train` must have `review_status == "approved"` and `license_status` in `("owned", "permissive", "approved_internal")`.
2. **Deduplication**: Duplicate `id` values, exact duplicate `input`s, and near-duplicates (Jaccard token similarity $\ge 0.90$) are rejected.
3. **Leakage Prevention**: `train` inputs are checked against `validation`/`test` splits and against held-out benchmark prompts in `configs/benchmarks/offline_v1.json`.
4. **Policy Rejections**: Secrets (API keys, private keys, Bearer tokens), PII (emails, phone numbers, `C:\Users\<user>\` paths), and unsafe executable payloads (`rm -rf`, `Invoke-Expression`, `os.system(`, `subprocess.*shell=True`, `eval(`, `exec(`) are rejected.

## Validation Command / Skill

- Python API: `ultron.jarvis_desktop.dataset_curator.validate_dataset_jsonl(path)`
- Local Skill: `local-dataset-validate`
