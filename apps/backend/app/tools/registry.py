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

    def execute_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        approved: bool = False,
    ) -> dict[str, Any]:
        """Executes a tool by name through the central safety policy engine (no bypasses)."""
        tool = self.get_tool(name)
        if not tool:
            return {
                "success": False,
                "error": f"Tool '{name}' is not registered.",
            }

        from app.safety.policy import safety_policy_engine

        decision = safety_policy_engine.evaluate_tool_call(
            name,
            arguments,
            approved=approved,
        )
        if not decision.allowed:
            logger.warning(
                f"Policy BLOCKED tool '{name}' (risk={decision.risk_tier.value}, scope={decision.scope}): {decision.reason}"
            )
            return {
                "success": False,
                "blocked": True,
                "risk_tier": decision.risk_tier.value,
                "scope": decision.scope,
                "requires_approval": decision.requires_approval,
                "error": decision.reason,
                "result": {
                    "status": "blocked",
                    "error": decision.reason,
                    "risk_tier": decision.risk_tier.value,
                    "requires_approval": decision.requires_approval,
                },
            }

        try:
            from app.services.laptop_bridge_service import LAPTOP_REMOTE_TOOLS, laptop_bridge_service

            if name in LAPTOP_REMOTE_TOOLS and laptop_bridge_service.is_cloud_relay_mode():
                from app.gateway.device_gateway import device_gateway

                online_ws_device = device_gateway.get_first_online_device_id()
                if online_ws_device:
                    logger.info(f"Forwarding laptop tool '{name}' via authenticated WebSocket device '{online_ws_device[:8]}'")
                    ws_res = device_gateway.dispatch_command(
                        device_id=online_ws_device,
                        tool_name=name,
                        arguments=arguments,
                        timeout_seconds=float(decision.timeout_seconds if hasattr(decision, "timeout_seconds") else 20.0),
                    )
                    return {
                        "success": bool(ws_res.get("success", False)),
                        "risk_tier": decision.risk_tier.value,
                        "result": ws_res.get("result") or {"status": "error", "message": ws_res.get("error")},
                        "error": ws_res.get("error"),
                    }

                logger.info(f"Forwarding laptop tool '{name}' to remote Windows agent")
                result = laptop_bridge_service.dispatch_command(name, arguments)
                return {
                    "success": True,
                    "risk_tier": decision.risk_tier.value,
                    "result": result,
                }

            logger.info(f"Executing tool '{name}' (risk={decision.risk_tier.value}, scope={decision.scope})")
            result = tool.execute(**arguments)
            return {
                "success": True,
                "risk_tier": decision.risk_tier.value,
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
