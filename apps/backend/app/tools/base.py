import inspect
from typing import Any, Callable, get_type_hints
from pydantic import BaseModel


class ToolParameter(BaseModel):
    name: str
    type: str
    description: str
    required: bool = True


class ToolDefinition(BaseModel):
    name: str
    description: str
    parameters: dict[str, Any]


class BaseTool:
    """Base class for all tools executable by Rudra AI Agent."""

    def __init__(self, name: str, description: str, func: Callable):
        self.name = name
        self.description = description
        self.func = func

    def to_ollama_tool(self) -> dict[str, Any]:
        """Converts the tool signature into the standard Ollama tool calling format."""
        sig = inspect.signature(self.func)
        type_hints = get_type_hints(self.func)

        properties = {}
        required = []

        type_mapping = {
            str: "string",
            int: "integer",
            float: "number",
            bool: "boolean",
            list: "array",
            dict: "object",
        }

        for param_name, param in sig.parameters.items():
            if param_name in ("self", "cls"):
                continue

            param_type = type_hints.get(param_name, str)
            json_type = type_mapping.get(param_type, "string")

            # Check if optional (has default value)
            if param.default is inspect.Parameter.empty:
                required.append(param_name)

            properties[param_name] = {
                "type": json_type,
                "description": f"Parameter {param_name}",
            }

        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": properties,
                    "required": required,
                },
            },
        }

    def execute(self, **kwargs) -> Any:
        return self.func(**kwargs)
