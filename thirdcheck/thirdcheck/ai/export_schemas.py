"""Write the JSON Schemas in specs/ from the models in thirdcheck.ai.schemas.

python -m thirdcheck.ai.export_schemas
"""

from __future__ import annotations

import json
from pathlib import Path

from thirdcheck.ai.schemas import OUTPUT_MODELS, SCHEMA_VERSION, EvidenceInput

SPECS = Path(__file__).resolve().parent / "specs"


def rendered() -> dict[str, str]:
    files = {"evidence_input.schema.json": EvidenceInput.model_json_schema()}
    for task, model in OUTPUT_MODELS.items():
        files[f"{task}.schema.json"] = model.model_json_schema()
    return {
        name: json.dumps({"$comment": SCHEMA_VERSION, **schema}, indent=2) + "\n"
        for name, schema in files.items()
    }


def main() -> None:
    SPECS.mkdir(exist_ok=True)
    for name, text in rendered().items():
        (SPECS / name).write_text(text, encoding="utf-8")
        print(SPECS / name)


if __name__ == "__main__":
    main()
