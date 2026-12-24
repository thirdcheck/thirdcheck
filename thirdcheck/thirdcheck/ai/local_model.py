"""Local llama.cpp wrapper with grammar-constrained JSON and pinned revisions."""

from __future__ import annotations

import atexit
import hashlib
import json
import os
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from thirdcheck.ai.prompts import build_messages
from thirdcheck.ai.runner import installed_runner
from thirdcheck.ai.schemas import (
    OUTPUT_MODELS,
    SCHEMA_VERSION,
    TCPA_TEST_IDS,
    Channel,
    EvidenceInput,
    PurposeOutput,
    RevocationOutput,
    SpecViolation,
    Task,
    validate_output,
)
from thirdcheck.app.engagement_store import user_data_directory

DEFAULT_BASE_MODEL = "Qwen/Qwen3-4B-Instruct-2507"
DEFAULT_BASE_REVISION = "cdbee75f17c01a7cc42f958dc650907174af0554"
DEFAULT_ADAPTER = "sv314/workpaper-slm-v0.5-lora"
DEFAULT_ADAPTER_REVISION = "794692d9cbe3ee5e4408d4a07940dee12d1c091b"
DEFAULT_GGUF_REPO = "sv314/workpaper-slm-v0.5-nf4merge-GGUF"
DEFAULT_GGUF_FILENAME = "workpaper-slm-v0.5-nf4merge-q8_0.gguf"
DEFAULT_GGUF_REVISION = "be89ee0f9e74ad9c9897d93d9ee1015f7b75be8f"
DEFAULT_GGUF_SHA256 = "c4008f3f8491800d32aba507bcbc0ad02d5e184a8907295aeb0360e3eb78e096"

DEFAULT_GGUF_BYTES = 4_280_403_392

_DEFAULT_MODEL: LocalEvidenceModel | None = None


def server_url() -> str:
    """Address of a model server the user runs themselves, or an empty string."""
    return os.environ.get("THIRDCHECK_MODEL_URL", "").rstrip("/")


class EvidenceAnalysis(BaseModel):
    """Schema-validated evidence interpretation returned by ``analyze_evidence``."""

    schema_version: str = SCHEMA_VERSION
    task: Task
    tcpa_test_id: str
    valid: bool
    output: RevocationOutput | PurposeOutput | None = None
    label: str
    evidence_span: str | None = None
    review_required: bool
    violations: list[str] = Field(default_factory=list)
    raw_output: str
    model_repo: str
    model_revision: str
    model_file: str
    input_ref: str | None = None


def json_schema_for_task(task: Task) -> dict[str, Any]:
    """Return the JSON Schema matching ``specs/*.schema.json``."""
    return OUTPUT_MODELS[task].model_json_schema()


_GBNF_COMMON = r"""
ws ::= [ \t\n\r]*
bool ::= "true" | "false"
char ::= [^"\\\x7F\x00-\x1F] | "\\" (["\\/bfnrt] | "u" [0-9a-fA-F]{4})
string ::= "\"" char* "\""
nonempty-string ::= "\"" char+ "\""
nullable-string ::= "null" | nonempty-string
""".strip()

_REVOCATION_GBNF = "\n".join(
    [
        'root ::= ws "{" ws (signal-body | no-rev-body | review-body) ws "}" ws',
        (
            'signal-body ::= "\\"label\\"" ws ":" ws "\\"REVOCATION_SIGNAL\\"" '
            'ws "," ws "\\"evidence_span\\"" ws ":" ws nonempty-string '
            'ws "," ws "\\"requested_scope\\"" ws ":" ws scope '
            'ws "," ws "\\"requested_channels\\"" ws ":" ws channels '
            'ws "," ws "\\"review_required\\"" ws ":" ws bool'
        ),
        (
            'no-rev-body ::= "\\"label\\"" ws ":" ws "\\"NO_REVOCATION\\"" '
            'ws "," ws "\\"evidence_span\\"" ws ":" ws nullable-string '
            'ws "," ws "\\"requested_scope\\"" ws ":" ws "null" '
            'ws "," ws "\\"requested_channels\\"" ws ":" ws "[" ws "]" '
            'ws "," ws "\\"review_required\\"" ws ":" ws bool'
        ),
        (
            'review-body ::= "\\"label\\"" ws ":" ws '
            '("\\"AMBIGUOUS\\"" | "\\"INSUFFICIENT_CONTEXT\\"") '
            'ws "," ws "\\"evidence_span\\"" ws ":" ws nullable-string '
            'ws "," ws "\\"requested_scope\\"" ws ":" ws "null" '
            'ws "," ws "\\"requested_channels\\"" ws ":" ws "[" ws "]" '
            'ws "," ws "\\"review_required\\"" ws ":" ws "true"'
        ),
        (
            'scope ::= "\\"all\\"" | "\\"marketing_only\\"" | '
            '"\\"specific_program\\"" | "\\"all_except\\"" | "\\"unspecified\\""'
        ),
        'channels ::= "[" ws (channel (ws "," ws channel)*)? ws "]"',
        'channel ::= "\\"sms\\"" | "\\"voice\\"" | "\\"email\\""',
        _GBNF_COMMON,
    ]
)

_PURPOSE_GBNF = "\n".join(
    [
        (
            'root ::= ws "{" ws (marketing-body | mixed-body | '
            'nonpromo-body | review-body) ws "}" ws'
        ),
        (
            'marketing-body ::= "\\"label\\"" ws ":" ws "\\"MARKETING\\"" '
            'ws "," ws "\\"evidence_span\\"" ws ":" ws nonempty-string '
            'ws "," ws "\\"review_required\\"" ws ":" ws bool'
        ),
        (
            'mixed-body ::= "\\"label\\"" ws ":" ws "\\"MIXED\\"" '
            'ws "," ws "\\"evidence_span\\"" ws ":" ws nonempty-string '
            'ws "," ws "\\"review_required\\"" ws ":" ws "true"'
        ),
        (
            'nonpromo-body ::= "\\"label\\"" ws ":" ws '
            '("\\"ACCOUNT_SERVICING\\"" | "\\"FRAUD_SECURITY\\"" | '
            '"\\"INFORMATIONAL\\"") '
            'ws "," ws "\\"evidence_span\\"" ws ":" ws nullable-string '
            'ws "," ws "\\"review_required\\"" ws ":" ws bool'
        ),
        (
            'review-body ::= "\\"label\\"" ws ":" ws '
            '("\\"AMBIGUOUS\\"" | "\\"INSUFFICIENT_CONTEXT\\"") '
            'ws "," ws "\\"evidence_span\\"" ws ":" ws nullable-string '
            'ws "," ws "\\"review_required\\"" ws ":" ws "true"'
        ),
        _GBNF_COMMON,
    ]
)

_TASK_GBNF: dict[Task, str] = {
    "revocation_intent": _REVOCATION_GBNF,
    "message_purpose": _PURPOSE_GBNF,
}


def gbnf_grammar_for_task(task: Task) -> str:
    """Return an ordered GBNF grammar enforcing schema and cross-field rules."""
    return _TASK_GBNF[task]


def find_llama_server(explicit: Path | None = None) -> Path:
    """Locate ``llama-server``: explicit path, env, the copy setup installed, then PATH."""
    if explicit is not None:
        if not explicit.is_file():
            raise FileNotFoundError(f"llama-server not found at {explicit}")
        return explicit
    env_bin = os.environ.get("THIRDCHECK_LLAMA_SERVER")
    if env_bin:
        candidate = Path(env_bin).expanduser()
        if not candidate.is_file():
            raise FileNotFoundError(
                f"THIRDCHECK_LLAMA_SERVER does not exist: {candidate}"
            )
        return candidate
    installed = installed_runner()
    if installed:
        return installed
    on_path = shutil.which("llama-server")
    if on_path:
        return Path(on_path)
    raise FileNotFoundError(
        "llama-server was not found."
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resolve_gguf_path(
    *,
    model_path: Path | None = None,
    repo_id: str = DEFAULT_GGUF_REPO,
    filename: str = DEFAULT_GGUF_FILENAME,
    revision: str = DEFAULT_GGUF_REVISION,
    expected_sha256: str | None = DEFAULT_GGUF_SHA256,
    local_files_only: bool = False,
) -> Path:
    """Resolve a local GGUF file or fetch the pinned revision from Hugging Face."""
    if model_path is None:
        env_path = os.environ.get("THIRDCHECK_MODEL_PATH")
        if env_path:
            model_path = Path(env_path).expanduser()
    if model_path is not None:
        if not model_path.is_file():
            raise FileNotFoundError(f"GGUF file not found: {model_path}")
        return model_path
    from huggingface_hub import hf_hub_download

    downloaded = Path(
        hf_hub_download(
            repo_id=repo_id,
            filename=filename,
            revision=revision,
            local_files_only=local_files_only,
        )
    )
    if expected_sha256 is not None:
        actual = _sha256(downloaded)
        if actual != expected_sha256:
            raise ValueError(
                f"GGUF checksum mismatch for {downloaded}: "
                f"expected {expected_sha256}, got {actual}"
            )
    return downloaded


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class LocalEvidenceModel:
    """Llama.cpp client running the pinned GGUF with grammar-constrained JSON."""

    def __init__(
        self,
        *,
        model_path: Path | None = None,
        repo_id: str = DEFAULT_GGUF_REPO,
        filename: str = DEFAULT_GGUF_FILENAME,
        revision: str = DEFAULT_GGUF_REVISION,
        expected_sha256: str | None = DEFAULT_GGUF_SHA256,
        base_url: str | None = None,
        llama_server_bin: Path | None = None,
        ctx_size: int = 4096,
        threads: int | None = None,
        gpu_layers: int | None = None,
        local_files_only: bool = False,
        request_timeout: float = 120.0,
        startup_timeout: float = 300.0,
        grammar_constrained: bool = True,
    ) -> None:
        self.model_path = model_path
        self.repo_id = repo_id
        self.filename = filename
        self.revision = revision
        self.expected_sha256 = expected_sha256
        self._external_url = (base_url or server_url()).rstrip("/")
        self.llama_server_bin = llama_server_bin
        self.ctx_size = ctx_size
        self.threads = threads
        self.gpu_layers = gpu_layers
        self.local_files_only = local_files_only
        self.request_timeout = request_timeout
        self.startup_timeout = startup_timeout
        self.grammar_constrained = grammar_constrained
        self._proc: subprocess.Popen[str] | None = None
        self._base_url: str | None = self._external_url or None
        self._log_file: Any = None
        atexit.register(self.close)

    def __enter__(self) -> LocalEvidenceModel:
        self.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def start(self) -> str:
        """Ensure a llama-server endpoint is reachable and return its base URL."""
        if self._base_url is not None and (
            self._external_url or (self._proc and self._proc.poll() is None)
        ):
            return self._base_url
        binary = find_llama_server(self.llama_server_bin)
        gguf = resolve_gguf_path(
            model_path=self.model_path,
            repo_id=self.repo_id,
            filename=self.filename,
            revision=self.revision,
            expected_sha256=self.expected_sha256,
            local_files_only=self.local_files_only,
        )
        port = _free_port()
        cmd = [
            str(binary),
            "--model",
            str(gguf),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--ctx-size",
            str(self.ctx_size),
            "--temp",
            "0",
            "--seed",
            "0",
            "--no-webui",
        ]
        if self.threads is not None:
            cmd.extend(["--threads", str(self.threads)])
        if self.gpu_layers is not None:
            cmd.extend(["--n-gpu-layers", str(self.gpu_layers)])
        env = os.environ.copy()
        lib_dir = str(binary.parent)
        if env.get("DYLD_LIBRARY_PATH"):
            env["DYLD_LIBRARY_PATH"] = f"{lib_dir}:{env['DYLD_LIBRARY_PATH']}"
        else:
            env["DYLD_LIBRARY_PATH"] = lib_dir
        if env.get("LD_LIBRARY_PATH"):
            env["LD_LIBRARY_PATH"] = f"{lib_dir}:{env['LD_LIBRARY_PATH']}"
        else:
            env["LD_LIBRARY_PATH"] = lib_dir

        log_dir = user_data_directory() / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        self._log_path = log_dir / "llama-server.log"
        self._log_file = self._log_path.open("wb")
        self._proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=self._log_file,
            env=env,
        )
        self._base_url = f"http://127.0.0.1:{port}"
        self._wait_ready()
        return self._base_url

    def _wait_ready(self) -> None:
        assert self._base_url is not None
        deadline = time.monotonic() + self.startup_timeout
        health_url = f"{self._base_url}/health"
        while time.monotonic() < deadline:
            if self._proc is not None and self._proc.poll() is not None:
                stderr = ""
                log_path = getattr(self, "_log_path", None)
                if log_path is not None and log_path.exists():
                    stderr = log_path.read_text(errors="replace")[-4000:]
                raise RuntimeError(
                    f"llama-server exited early ({self._proc.returncode}): {stderr}"
                )
            try:
                with urllib.request.urlopen(health_url, timeout=2.0) as resp:
                    if resp.status == 200:
                        return
            except (urllib.error.URLError, TimeoutError, OSError):
                time.sleep(0.25)
        self.close()
        raise TimeoutError(
            f"llama-server did not become healthy within {self.startup_timeout}s"
        )

    def close(self) -> None:
        """Stop a managed llama-server subprocess if one was started."""
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                self._proc.wait(timeout=5)
        if self._proc is not None and self._proc.stderr is not None:
            self._proc.stderr.close()
        if self._log_file is not None:
            self._log_file.close()
            self._log_file = None
        self._proc = None
        if not self._external_url:
            self._base_url = None

    def predict_raw(self, task: Task, evidence: EvidenceInput) -> str:
        """Run one deterministic chat completion and return raw JSON text."""
        base_url = self.start()
        payload: dict[str, Any] = {
            "model": self.filename,
            "messages": build_messages(task, evidence),
            "temperature": 0,
            "seed": 0,
            "max_tokens": 300,
        }
        if self.grammar_constrained:
            payload["grammar"] = gbnf_grammar_for_task(task)
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{base_url}/v1/chat/completions",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.request_timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return str(data["choices"][0]["message"]["content"] or "").strip()

    def analyze(
        self,
        task: Task,
        evidence: EvidenceInput,
        *,
        input_ref: str | None = None,
    ) -> EvidenceAnalysis:
        """Run inference and validate output against the task schema and text."""
        raw = self.predict_raw(task, evidence)
        try:
            out = validate_output(task, raw, evidence)
        except SpecViolation as exc:
            return EvidenceAnalysis(
                task=task,
                tcpa_test_id=TCPA_TEST_IDS[task],
                valid=False,
                output=None,
                label="INVALID",
                evidence_span=None,
                review_required=True,
                violations=exc.problems,
                raw_output=raw,
                model_repo=self.repo_id,
                model_revision=self.revision,
                model_file=self.filename,
                input_ref=input_ref,
            )
        return EvidenceAnalysis(
            task=task,
            tcpa_test_id=TCPA_TEST_IDS[task],
            valid=True,
            output=out,
            label=out.label,
            evidence_span=out.evidence_span,
            review_required=out.review_required,
            violations=[],
            raw_output=raw,
            model_repo=self.repo_id,
            model_revision=self.revision,
            model_file=self.filename,
            input_ref=input_ref,
        )


def resolve_task(task_id: str) -> Task:
    """Resolve a task name or TCPA test ID (TCPA-07, TCPA-03) to a task."""
    normalized = task_id.strip()
    if normalized in ("revocation_intent", "message_purpose"):
        return normalized  # type: ignore[return-value]
    by_tcpa = {code.upper(): task for task, code in TCPA_TEST_IDS.items()}
    match = by_tcpa.get(normalized.upper())
    if match is None:
        raise ValueError(
            f"Unsupported task_id {task_id!r}; expected revocation_intent, "
            "message_purpose, TCPA-07, or TCPA-03"
        )
    return match


def _coerce_input(
    task: Task,
    evidence: EvidenceInput | dict[str, Any] | str,
    metadata: dict[str, Any] | None,
    *,
    channel: Channel | None,
    direction: Literal["inbound", "outbound"] | None,
    context: str | None,
) -> tuple[EvidenceInput, str | None]:
    meta = dict(metadata or {})
    ref = meta.get("input_ref") or meta.get("ref")
    if isinstance(evidence, EvidenceInput):
        return evidence, ref
    if isinstance(evidence, dict):
        return EvidenceInput.model_validate(evidence), ref
    default_direction: Literal["inbound", "outbound"] = (
        "inbound" if task == "revocation_intent" else "outbound"
    )
    resolved_channel = channel or meta.get("channel") or "sms"
    resolved_direction = direction or meta.get("direction") or default_direction
    resolved_context = context if context is not None else meta.get("context")
    return (
        EvidenceInput(
            channel=resolved_channel,
            direction=resolved_direction,
            text=evidence,
            context=resolved_context,
        ),
        ref,
    )


def analyze_evidence(
    task_id: Task | str,
    evidence_text: EvidenceInput | dict[str, Any] | str,
    metadata: dict[str, Any] | None = None,
    *,
    channel: Channel | None = None,
    direction: Literal["inbound", "outbound"] | None = None,
    context: str | None = None,
    input_ref: str | None = None,
    model: LocalEvidenceModel | None = None,
) -> EvidenceAnalysis:
    """Interpret one evidence item with the pinned local model."""
    global _DEFAULT_MODEL
    task = resolve_task(task_id)
    parsed, meta_ref = _coerce_input(
        task,
        evidence_text,
        metadata,
        channel=channel,
        direction=direction,
        context=context,
    )
    resolved_ref = input_ref if input_ref is not None else meta_ref
    runner = model
    if runner is None:
        if _DEFAULT_MODEL is None:
            _DEFAULT_MODEL = LocalEvidenceModel()
        runner = _DEFAULT_MODEL
    return runner.analyze(task, parsed, input_ref=resolved_ref)
