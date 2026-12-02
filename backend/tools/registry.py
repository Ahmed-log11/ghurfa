"""
registry.py

Owner: Ahmed
Purpose: One way to declare a tool (name, description, input/output schema) so agents can call it.

How to declare a tool (in your own tools file):

    from pydantic import BaseModel
    from backend.tools.registry import tool

    class FindProductIn(BaseModel):
        category: str
        max_width_cm: float

    class FindProductOut(BaseModel):
        product_id: str
        w_cm: float
        price_sar: float

    @tool(
        name="find_product",
        description="Find a catalog product of a category that fits a width.",
        input=FindProductIn,
        output=FindProductOut,
    )
    def find_product(args: FindProductIn) -> FindProductOut:
        ...

Then an agent gets the tools it is allowed to use:

    tools = registry.as_langchain(["find_product", "get_budget"])
    llm.bind_tools(tools)            # and ToolNode(tools) in the graph

Rules this file enforces:
- Input from the LLM is validated against `input` before the function runs.
  A bad input goes back to the LLM as an error message so it can retry.
- Output is validated against `output`. A bad output is our bug, so it raises.
  This is how prices and sizes reach the LLM only through tools, in a checked shape.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from pydantic import BaseModel, ValidationError

TOOL_NAME_PATTERN = r"^[a-z][a-z0-9_]{1,63}$"  # LLM providers accept snake_case names


class ToolInputError(ValueError):
    """The LLM (or a caller) sent arguments that do not match the tool's input schema."""


class ToolOutputError(RuntimeError):
    """The tool function returned something that does not match its output schema."""


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    fn: Callable[[BaseModel], Any]

    def __post_init__(self) -> None:
        if not re.match(TOOL_NAME_PATTERN, self.name):
            raise ValueError(f"tool name {self.name!r} must be snake_case")
        if not self.description.strip():
            raise ValueError(f"tool {self.name!r} needs a description (the LLM reads it)")
        for label, model in (("input", self.input_model), ("output", self.output_model)):
            if not (isinstance(model, type) and issubclass(model, BaseModel)):
                raise TypeError(f"tool {self.name!r}: {label} must be a Pydantic model class")

    def run(self, args: BaseModel | dict[str, Any]) -> BaseModel:
        """Validate input, call the function, validate output."""
        try:
            parsed = (
                args if isinstance(args, self.input_model)
                else self.input_model.model_validate(
                    args.model_dump() if isinstance(args, BaseModel) else args
                )
            )
        except ValidationError as e:
            raise ToolInputError(f"{self.name}: invalid arguments: {e}") from e

        result = self.fn(parsed)

        try:
            if isinstance(result, self.output_model):
                return result
            raw = result.model_dump() if isinstance(result, BaseModel) else result
            return self.output_model.model_validate(raw)
        except ValidationError as e:
            raise ToolOutputError(f"{self.name}: output does not match schema: {e}") from e

    def input_schema(self) -> dict[str, Any]:
        """JSON schema of the input, as the LLM sees it."""
        return self.input_model.model_json_schema()

    def as_langchain(self):
        """A LangChain StructuredTool: works with llm.bind_tools(...) and LangGraph's ToolNode."""
        from langchain_core.tools import StructuredTool, ToolException

        def _call(**kwargs: Any) -> str:
            try:
                return self.run(kwargs).model_dump_json()
            except ToolInputError as e:
                raise ToolException(str(e)) from e

        return StructuredTool.from_function(
            func=_call,
            name=self.name,
            description=self.description,
            args_schema=self.input_model,
            # LangChain validates args_schema itself first; both kinds of input error
            # go back to the LLM as text so it can retry.
            handle_validation_error=lambda e: f"{self.name}: invalid arguments: {e}",
            handle_tool_error=True,
        )


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, t: Tool) -> Tool:
        if t.name in self._tools:
            raise ValueError(f"tool {t.name!r} is already registered")
        self._tools[t.name] = t
        return t

    def tool(
        self,
        *,
        name: str,
        description: str,
        input: type[BaseModel],
        output: type[BaseModel],
    ) -> Callable[[Callable[[Any], Any]], Tool]:
        """Decorator: the one way to declare a tool."""

        def wrap(fn: Callable[[Any], Any]) -> Tool:
            return self.register(Tool(name, description, input, output, fn))

        return wrap

    def get(self, name: str) -> Tool:
        try:
            return self._tools[name]
        except KeyError:
            raise KeyError(f"unknown tool {name!r}; registered: {sorted(self._tools)}") from None

    def names(self) -> list[str]:
        return sorted(self._tools)

    def select(self, names: Iterable[str] | None = None) -> list[Tool]:
        """Tools for one agent or one /assist screen. None means all."""
        return [self.get(n) for n in names] if names is not None else list(self._tools.values())

    def call(self, name: str, args: BaseModel | dict[str, Any]) -> BaseModel:
        return self.get(name).run(args)

    def as_langchain(self, names: Iterable[str] | None = None) -> list:
        return [t.as_langchain() for t in self.select(names)]

    def __contains__(self, name: object) -> bool:
        return name in self._tools

    def __len__(self) -> int:
        return len(self._tools)


# The app-wide registry. Tool files use `@tool(...)`; agents use `registry.as_langchain([...])`.
registry = ToolRegistry()
tool = registry.tool
