"""The `api` provider: any model LiteLLM can reach, paid per token with your own API key.

Model strings carry the backend: `openai/gpt-…`, `anthropic/claude-…`, `gemini/…`, `azure/<deployment>`,
`azure_ai/…`, `github/<model>` (GitHub Models), `ollama/<model>` (local, free), and anything else LiteLLM supports.
Keys come from the standard env vars (OPENAI_API_KEY, ANTHROPIC_API_KEY, GEMINI_API_KEY, AZURE_API_KEY +
AZURE_API_BASE + AZURE_API_VERSION, GITHUB_API_KEY, …), which may live in backend/.env (see base.load_dotenv_credentials).

Structured output goes through instructor (`instructor.from_litellm`): strict `json_schema` response_format when
LiteLLM says the model supports it, else JSON mode with the schema in the system prompt, else (if the backend rejects
response_format) fenced JSON. Replies are validated against the caller's JSON Schema with jsonschema and re-asked once
with the error. We never set the global `litellm.drop_params` (it can silently drop response_format).

Prompt caching: for models that take explicit cache markers (Claude on Anthropic, Bedrock, Vertex AI, Azure AI) the
system message — the instructions and, in JSON mode, the schema: the same on every call of a kind — is marked as a
cache breakpoint (LiteLLM's `cache_control_injection_points`), so repeat calls read it from the cache at a tenth of
the price. Prompts under the model's minimum (about 1-2k tokens) are simply not cached. Other backends get no
markers (OpenAI, Gemini and DeepSeek cache long prefixes on their own; local models have nothing to cache).
"""
from __future__ import annotations

import base64
import logging
import mimetypes
import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict, model_validator

from app.ai.base import (BaseProvider, Capabilities, Health, ProviderError, drop_blank_credentials, env_file_hint,
                         extract_json, image_note, is_strict_schema, schema_error)

log = logging.getLogger("scrollback.ai")

def _litellm():
    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")  # don't fetch the price list from GitHub on import
    import litellm

    return litellm


def _parse_errors() -> tuple[type[Exception], ...]:
    import json

    from pydantic import ValidationError

    return (ValidationError, json.JSONDecodeError, ValueError)


class _SchemaModel(BaseModel):
    """Base for `schema_model`: a pydantic model that *is* a plain JSON Schema dict, so instructor can drive it.

    instructor needs a pydantic model; our callers hand us JSON Schema. Rather than translating the schema into
    pydantic fields (lossy: enums, bounds, $defs, nullable unions…), the model reports the caller's schema verbatim
    and validates replies with jsonschema, so the request schema and the acceptance check are exactly the schema the
    caller wrote. The validated data is kept as-is in extra fields and comes back out with `model_dump()`.
    """

    model_config = ConfigDict(extra="allow")
    __json_schema__: dict = {}

    @classmethod
    def model_json_schema(cls, *args, **kwargs) -> dict:  # noqa: ARG003 — the caller's schema, untouched
        import copy

        return copy.deepcopy(cls.__json_schema__)

    @classmethod
    def model_validate_json(cls, json_data, *, strict=None, context=None, **kwargs):  # noqa: ARG003
        # Tolerate prose / ``` fences around the object (local models in JSON mode do this); a missing object becomes
        # a pydantic ValidationError so instructor re-asks with the reason.
        text = json_data.decode() if isinstance(json_data, (bytes, bytearray)) else str(json_data)
        try:
            data = extract_json(text)
        except ValueError as e:
            data = {"__invalid__": str(e)}
        return cls.model_validate(data, context=context)

    @model_validator(mode="before")
    @classmethod
    def _check_schema(cls, data):
        if isinstance(data, dict) and set(data) == {"__invalid__"}:
            raise ValueError(f"reply is not a JSON object: {data['__invalid__']}")
        problem = schema_error(data, cls.__json_schema__)
        if problem:
            raise ValueError(f"reply doesn't match the JSON Schema {problem}")
        return data


def schema_model(schema: dict, name: str = "result") -> type[_SchemaModel]:
    """A pydantic response model for instructor that stands for this JSON Schema (see `_SchemaModel`)."""
    return type(name, (_SchemaModel,), {"__json_schema__": schema, "__module__": __name__})


CACHE_SYSTEM = [{"location": "message", "role": "system"}]


def cache_kwargs(model: str, system: str) -> dict:
    """LiteLLM arguments that mark the system prompt as a prompt-cache breakpoint, for backends that take explicit
    markers; {} for everything else (and when there's no system prompt)."""
    if not system:
        return {}
    try:
        _litellm()  # with the local price list: never fetched from GitHub
        from litellm.llms.anthropic.common_utils import supports_anthropic_cache_control

        ok = supports_anthropic_cache_control(model, None)
    except Exception:  # noqa: BLE001 — an older/newer LiteLLM without it: no caching, never a failed call
        ok = False
    return {"cache_control_injection_points": CACHE_SYSTEM} if ok else {}


def _data_url(path: Path) -> str:
    mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(Path(path).read_bytes()).decode()}"


class LiteLLMProvider(BaseProvider):
    name = "api"
    label = "API (LiteLLM)"
    capabilities = Capabilities(schema="native", images="native", streaming="tokens")  # where the model supports it
    default_models = {"pipeline": None, "ask": None, "fast": None}  # must be configured: AI_MODEL or AI_MODEL_*

    # -- helpers --
    def _model(self, model: str | None) -> str:
        if not model:
            raise ProviderError("AI_PROVIDER=api needs a model: set AI_MODEL (or AI_MODEL_PIPELINE / AI_MODEL_ASK / "
                                f"AI_MODEL_FAST) in {env_file_hint()}, e.g. AI_MODEL=openai/gpt-4.1-mini",
                                kind="config", provider=self.name)
        return model

    def _base_kwargs(self, model: str, timeout: int) -> dict:
        kw: dict = {"model": model, "timeout": timeout}
        if self.settings.ai_api_base:
            kw["api_base"] = self.settings.ai_api_base
        return kw

    @staticmethod
    def _vision_ok(lm, model: str) -> bool:
        try:
            info = lm.get_model_info(model)
        except Exception:  # noqa: BLE001 — unknown to LiteLLM's map (e.g. a local model): just try
            return True
        return bool(info.get("supports_vision"))

    @staticmethod
    def _schema_ok(lm, model: str) -> bool:
        try:
            return bool(lm.supports_response_schema(model=model))
        except Exception:  # noqa: BLE001
            return False

    def _messages(self, system: str, prompt: str, images: list[Path]) -> list[dict]:
        msgs = [{"role": "system", "content": system}] if system else []
        if images:
            parts = [{"type": "text", "text": prompt + image_note(images)}]
            parts += [{"type": "image_url", "image_url": {"url": _data_url(p)}} for p in images]
            msgs.append({"role": "user", "content": parts})
        else:
            msgs.append({"role": "user", "content": prompt})
        return msgs

    def _error(self, lm, e: Exception, model: str) -> ProviderError:
        msg = str(e)[:400]
        if isinstance(e, lm.AuthenticationError):
            return ProviderError(f"api: the API key for {model} is missing or was rejected — set the provider's key "
                                 f"(e.g. OPENAI_API_KEY / ANTHROPIC_API_KEY / GEMINI_API_KEY) in {env_file_hint()}. ({msg})",
                                 kind="not_logged_in", provider=self.name)
        if isinstance(e, lm.RateLimitError):
            return ProviderError(f"api: rate limit or quota reached for {model} — wait and retry, or check billing. ({msg})",
                                 kind="rate_limited", provider=self.name)
        if isinstance(e, lm.NotFoundError):
            return ProviderError(f"api: model {model} not found — check AI_MODEL_* spelling and access. ({msg})",
                                 kind="config", provider=self.name)
        if isinstance(e, lm.Timeout):
            return ProviderError(f"api: {model} timed out (raise AI_TIMEOUT_S if this keeps happening)",
                                 kind="timeout", provider=self.name)
        if isinstance(e, lm.APIConnectionError):
            hint = " Is `ollama serve` running?" if model.startswith("ollama") else ""
            return ProviderError(f"api: couldn't reach the API for {model}.{hint} ({msg})", provider=self.name)
        return ProviderError(f"api: {model} failed: {msg}", provider=self.name)

    # -- calls --
    def structured(self, prompt, schema, *, task, system, images=(), timeout=None, model=None) -> dict:
        """Structured output through instructor: it sends the schema (native `json_schema` response_format when the
        model supports it, else JSON mode with the schema in the system prompt, else a fenced-JSON prompt), validates
        the reply against the caller's JSON Schema and re-asks once with the validation error on failure."""
        import instructor
        from instructor.core.exceptions import InstructorRetryException

        lm = _litellm()
        model = self._model(self.model_for(task, model))
        images = [Path(p) for p in images]
        if images and not self._vision_ok(lm, model):
            log.warning("api: %s doesn't support images; sending text only", model)
            images = []
        response_model = schema_model(schema)
        kw = self._base_kwargs(model, self.timeout(timeout))
        kw["messages"] = self._messages(system, prompt, images)
        kw.update(cache_kwargs(model, system))
        if self._schema_ok(lm, model):
            mode, kw["strict"] = instructor.Mode.JSON_SCHEMA, is_strict_schema(schema)
        else:
            mode = instructor.Mode.JSON

        def call(mode, kw):
            client = instructor.from_litellm(lm.completion, mode=mode)
            return client.chat.completions.create(response_model=response_model, max_retries=1, **kw)

        try:
            try:
                result = call(mode, dict(kw))
            except InstructorRetryException as e:
                if not isinstance(e.__cause__, lm.UnsupportedParamsError):
                    raise
                log.info("api: %s rejected response_format; asking for fenced JSON in the prompt instead", model)
                kw.pop("strict", None)
                result = call(instructor.Mode.MD_JSON, kw)
        except InstructorRetryException as e:
            cause = e.__cause__
            if e.failed_attempts and (cause is None or isinstance(cause, _parse_errors())):
                raise ProviderError(f"{self.name}: the model's reply didn't match the expected format "
                                    f"({str(cause or e)[:300]}). "
                                    "Try a stronger model for this task.", kind="bad_output",
                                    provider=self.name) from e
            raise self._error(lm, cause or e, model) from e
        except ProviderError:
            raise
        except Exception as e:  # noqa: BLE001
            raise self._error(lm, e, model) from e
        return result.model_dump()

    def stream(self, prompt, *, task, system, timeout=None, model=None):
        lm = _litellm()
        model = self._model(self.model_for(task, model))
        kw = self._base_kwargs(model, self.timeout(timeout))
        kw["messages"] = self._messages(system, prompt, [])
        kw.update(cache_kwargs(model, system))
        try:
            chunks = lm.completion(stream=True, **kw)
            for chunk in chunks:
                delta = chunk.choices[0].delta if chunk.choices else None
                if delta is not None and getattr(delta, "content", None):
                    yield delta.content
        except GeneratorExit:
            raise
        except Exception as e:  # noqa: BLE001
            raise self._error(lm, e, model) from e

    def health(self) -> Health:
        models = sorted({m for m in (self.model_for(t) for t in ("pipeline", "ask", "fast")) if m})
        if not models:
            return Health(ok=False, detail=f"No model configured: set AI_MODEL (e.g. openai/gpt-4.1-mini) in {env_file_hint()}")
        try:
            lm = _litellm()
        except ImportError:
            return Health(ok=False, detail="The litellm package isn't installed (uv sync)")
        # LiteLLM only checks that a key variable exists, so an empty `OPENAI_API_KEY=` would pass: blanks are unset.
        drop_blank_credentials()
        missing: list[str] = []
        for m in models:
            try:
                env = lm.validate_environment(model=m, api_base=self.settings.ai_api_base)
            except Exception:  # noqa: BLE001
                continue
            keys = env.get("missing_keys", [])
            if self.settings.ai_api_base:  # the endpoint is configured (ai.api_base), just not as an env var
                keys = [k for k in keys if not k.endswith("_API_BASE")]
            missing += [k for k in keys if k not in missing]
        if missing:
            return Health(ok=False, detail=f"Missing API key(s): {', '.join(missing)}. Add them to {env_file_hint()}, "
                                           "then restart.", missing_keys=missing)
        return Health(ok=True, detail="key(s) present for " + ", ".join(models))
