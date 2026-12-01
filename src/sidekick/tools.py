from pydantic import BaseModel, Field
from typing import Callable, Any
import inspect
from enum import Enum
from sidekick.database import save_action
from sidekick.models import ActionStatus


class PermissionLevel(str, Enum):
    READ = "read"
    WRITE = "write"
    CRITICAL = "critical"
class ToolDefinition(BaseModel):
    name: str
    description: str
    parameters: dict = Field(default_factory=dict)
    requires_approval: bool = False
    func: Callable[..., Any] | None = None
    permission_level: PermissionLevel | None = None


class ToolRegistry:
    def __init__(self,approval_service):
        self._tools = {}
        self.approval_service = approval_service

        self.allowed_mcp_tools = {
            "search_emails",
            "read_ticket",
            "update_ticket",
            "send_email"

        }
        self.mcp_permissions = {
            "search_emails": PermissionLevel.READ,
        "read_ticket": PermissionLevel.READ,
        "update_ticket": PermissionLevel.WRITE,
        "send_email": PermissionLevel.CRITICAL,
        }




    def register(self, tool: ToolDefinition):
        if tool.name in self._tools:
            raise ValueError(f"Tool '{tool.name}' is already registered")

        if tool.permission_level is None:
            raise PermissionError("Tool permission is missing")

        tool.requires_approval = requires_approval_for(
            tool.permission_level
        )
        self._tools[tool.name] = tool

    def get(self, name: str) -> ToolDefinition:
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found")
        return self._tools[name]

    def get_all_descriptions(self) -> list[dict]:
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
                "requires_approval": tool.requires_approval,
                "permission_level": (

                    tool.permission_level.value
                    if tool.permission_level else None
                    ),
            }
            for tool in self._tools.values()
        ]

    # Keep your existing validate_arguments() here.

    async def execute(self, name: str, arguments: dict) -> Any:
        tool = self.get(name)
        self.validate_arguments(name, arguments)

        if tool.func is None:
            raise ValueError(f"Tool '{name}' has no executable function")

        if tool.requires_approval:
            raise PermissionError("This tool requires an approved action")

        result = tool.func(**arguments)

        if inspect.isawaitable(result):
            result = await result

        return result

    async def _execute_tool(self, name: str, arguments: dict) -> Any:
        tool = self.get(name)
        self.validate_arguments(name, arguments)

        if tool.func is None:
            raise ValueError(f"Tool '{name}' has no executable function")

        result = tool.func(**arguments)

        if inspect.isawaitable(result):
            result = await result

        return result

    async def _run_tool(self, name: str, arguments: dict):
        tool = self.get(name)
        self.validate_arguments(name, arguments)
        if tool.func is None:
            raise ValueError(
            f"Tool '{name}' has no executable function"
        )
        result = tool.func(**arguments)
        if inspect.isawaitable(result):
            result = await result
        return tool

    async def execute(self, name: str, arguments: dict):
        tool = self.get(name)
        if tool.permission_level is None:
            raise PermissionError("Tool permission is missing")

        if tool.permission_level != PermissionLevel.READ:
            raise PermissionError(
            "This tool requires human approval"
        )


        return await self._run_tool(name, arguments)
    async def execute_approved(
    self,
    name: str,
    arguments: dict,
    action_id: str,
    task_id: str,
    ):
        tool = self.get(name)
        if tool.permission_level not in (
        PermissionLevel.WRITE,
        PermissionLevel.CRITICAL,
    ):
            raise PermissionError(
            "This tool does not use approved execution"
        )

        self.validate_arguments(name, arguments)
        action = self.approval_service.claim_approved_action(
        action_id=action_id,
        task_id=task_id,
        action_type=name,
        payload=arguments,
    )
        try:
            result = await self._run_tool(name, arguments)
            action.status = ActionStatus.COMPLETED
            save_action(action)
            return result

        except Exception as exc:
            action.status = ActionStatus.FAILED
            action.resolution_note = str(exc)
            save_action(action)
            raise

    


    async def register_mcp_tools(self,mcp_client):
            tools = await mcp_client.list_tools()
            registered = []
            rejected = []

    
            for mcp_tool in tools:

                if mcp_tool.name not in self.allowed_mcp_tools:
                    rejected.append(mcp_tool.name)
                    continue

                permission = self.mcp_permissions.get(mcp_tool.name)

                if permission is None:
                    rejected.append(mcp_tool.name)
                    continue

                if mcp_tool.name in self._tools:
                    continue
                tool_definition = ToolDefinition(
                    name=mcp_tool.name,
                    description=mcp_tool.description or "",
                    parameters=mcp_tool.inputSchema,
                    permission_level=permission,
                    requires_approval=requires_approval_for(permission),
                    func=create_mcp_adapter(mcp_client, mcp_tool.name),
                )
    
                self.register(tool_definition)
                registered.append(mcp_tool.name)

            return {

                "registered": registered,
                "rejected": rejected,
            }

    


def create_mcp_adapter(mcp_client, tool_name):
    async def adapter(**arguments):
        return await mcp_client.call_tool(tool_name, arguments)

    return adapter


def requires_approval_for(permission: PermissionLevel | None) -> bool:
    if permission == PermissionLevel.READ:
        return False

    if permission in (PermissionLevel.WRITE, PermissionLevel.CRITICAL):
        return True

    raise PermissionError("Unknown or missing permission level")

