import re
from typing import Any

from pydantic import ConfigDict, Field, SecretStr, ValidationError, model_validator

from nanobot.channels.contracts import ChannelValidationContext
from nanobot.config_base import Base

_CLOUD_SITE = re.compile(r"https://[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.zulipchat\.com")
_BINDING = re.compile(r"[a-z][a-z0-9-]{0,31}")
_USER_ID = re.compile(r"[1-9][0-9]{0,18}")


class ZulipConfig(Base):
    model_config = ConfigDict(hide_input_in_errors=True)

    enabled: bool = False
    site: str = ""
    bot_email: str = ""
    api_key: SecretStr = SecretStr("")
    stream_id: int = 0
    topic_bindings: dict[str, str] = Field(default_factory=dict)
    allow_from: list[str] = Field(default_factory=list)
    devin_topic_binding: str = ""
    omp_topic_binding: str = ""
    codex_topic_binding: str = ""
    claude_topic_binding: str = ""
    kirocrew_topic_binding: str = ""

    @model_validator(mode="after")
    def validate_enabled(self) -> "ZulipConfig":
        if self.enabled:
            self.validate_pilot()
        return self

    def validate_pilot(self) -> None:
        self.site = self.site.strip().rstrip("/").lower()
        if not _CLOUD_SITE.fullmatch(self.site):
            raise ValueError("Use a Zulip Cloud HTTPS origin under zulipchat.com")
        if not self.bot_email.strip() or not self.api_key.get_secret_value().strip():
            raise ValueError("A dedicated Zulip bot email and API key are required")
        if not 0 < self.stream_id < 2**63:
            raise ValueError("Use the numeric ID of a private Zulip stream")
        if len(self.allow_from) != 1 or not _USER_ID.fullmatch(self.allow_from[0]):
            raise ValueError("Allowed users must contain exactly one numeric Zulip User ID")
        topics = self.topic_bindings.values()
        if (
            not topics
            or not all(_BINDING.fullmatch(binding) for binding in self.topic_bindings)
            or any(not topic or topic != topic.strip() or topic == "(no topic)" for topic in topics)
            or len({topic.casefold() for topic in topics}) != len(topics)
        ):
            raise ValueError("Use unique binding IDs and distinct, nonempty Zulip topic names")
        for binding in (
            self.claude_topic_binding, self.codex_topic_binding, self.devin_topic_binding, self.omp_topic_binding,
            self.kirocrew_topic_binding,
        ):
            if binding and binding not in self.topic_bindings:
                raise ValueError("ACP dispatch needs an existing Zulip topic binding ID")


def validate_setup(values: dict[str, Any], _context: ChannelValidationContext) -> dict[str, Any]:
    from nanobot.channels.validation import check, required_checks, status_from_checks

    checks, missing = required_checks("zulip", values)
    try:
        ZulipConfig.model_validate({**values, "enabled": True})
    except ValidationError as exc:
        message = "; ".join(row["msg"] for row in exc.errors(include_input=False))
        checks.append(check("pilot", "Zulip pilot settings", "fail", message))
    else:
        checks.append(check("pilot", "Zulip pilot settings", "pass", "Format validated"))
    checks.append(check("connection", "Zulip connection", "skipped", "Verified when the channel starts"))
    return status_from_checks("zulip", checks, missing)
