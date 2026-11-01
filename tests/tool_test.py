
import pytest

from sidekick.tools import ToolDefinition, ToolRegistry


def test_normal_tool_executes_without_approval():
    registry = ToolRegistry()

    registry.register(
        ToolDefinition(
            name="greet",
            description="Return a greeting",
            parameters={
                "name": {"type": "string", "required": True}
            },
            requires_approval=False,
            func=lambda name: f"Hello, {name}!",
        )
    )

    result = registry.execute("greet", {"name": "Manav"})

    assert result == "Hello, Manav!"


def test_sensitive_tool_requires_approval():
    registry = ToolRegistry()

    registry.register(
        ToolDefinition(
            name="sensitive_action",
            description="Perform a sensitive action",
            parameters={
                "message": {"type": "string", "required": True}
            },
            requires_approval=True,
            func=lambda message: {"executed": True, "message": message},
        )
    )

    with pytest.raises(PermissionError):
        registry.execute(
            "sensitive_action",
            {"message": "hello"},
        )
