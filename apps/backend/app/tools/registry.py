from typing import Any, Callable
from app.core.logger import logger
from app.tools.base import BaseTool


class ToolRegistry:
    """Central registry for all agent tools."""

    def __init__(self):
        self._tools: dict[str, BaseTool] = {}

    def register(self, name: str, description: str):
        """Decorator to register a function as an agent tool."""
        def decorator(func: Callable):
            tool = BaseTool(name=name, description=description, func=func)
            self._tools[name] = tool
            logger.info(f"Registered tool: {name}")
            return func
        return decorator

    def register_tool(self, tool: BaseTool):
        self._tools[tool.name] = tool
        logger.info(f"Registered tool: {tool.name}")

    def get_tool(self, name: str) -> BaseTool | None:
        return self._tools.get(name)

    def get_all_tools(self) -> list[BaseTool]:
        return list(self._tools.values())

    def get_ollama_tools_schema(self) -> list[dict[str, Any]]:
        """Returns the list of all registered tools in Ollama function format."""
        return [tool.to_ollama_tool() for tool in self._tools.values()]

    def execute_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Executes a tool by name with provided keyword arguments safely."""
        tool = self.get_tool(name)
        if not tool:
            return {
                "success": False,
                "error": f"Tool '{name}' is not registered.",
            }

        try:
            from app.services.laptop_bridge_service import LAPTOP_REMOTE_TOOLS, laptop_bridge_service

            if name in LAPTOP_REMOTE_TOOLS and laptop_bridge_service.is_cloud_relay_mode():
                logger.info(f"Forwarding laptop tool '{name}' to remote Windows agent with arguments: {arguments}")
                result = laptop_bridge_service.dispatch_command(name, arguments)
                return {
                    "success": True,
                    "result": result,
                }

            logger.info(f"Executing tool '{name}' with arguments: {arguments}")
            result = tool.execute(**arguments)
            return {
                "success": True,
                "result": result,
            }
        except Exception as e:
            logger.exception(f"Error executing tool '{name}': {str(e)}")
            return {
                "success": False,
                "error": str(e),
            }


# Singleton registry instance
tool_registry = ToolRegistry()
