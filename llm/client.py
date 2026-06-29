from typing import Literal

from openai import AsyncOpenAI

from config.settings import Settings

Role = Literal["orchestrator", "assembler", "vision", "processor", "meanings", "ideate", "final_ideas"]


class LLMClient:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = AsyncOpenAI(
            api_key=settings.openrouter_api_key,
            base_url=settings.openrouter_base_url,
            timeout=settings.llm_timeout,
            max_retries=settings.llm_max_retries,
        )

    def _model_for(self, role: Role) -> str:
        return {
            "orchestrator": self._settings.model_orchestrator,
            "assembler": self._settings.model_assembler,
            "vision": self._settings.model_vision,
            "processor": self._settings.model_processor,
            "meanings": self._settings.model_ideation,
            "ideate": self._settings.model_ideation,
            "final_ideas": self._settings.model_ideation,
        }[role]

    async def complete(
        self,
        role: Role,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> dict:
        kwargs: dict = {"model": self._model_for(role), "messages": messages}
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        resp = await self._client.chat.completions.create(**kwargs)
        message = resp.choices[0].message
        tool_calls = None
        if getattr(message, "tool_calls", None):
            tool_calls = [
                {
                    "id": tc.id,
                    "name": tc.function.name,
                    "arguments": tc.function.arguments,
                }
                for tc in message.tool_calls
            ]
        return {"content": message.content, "tool_calls": tool_calls}
