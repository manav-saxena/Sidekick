
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from sidekick.tools import (
    ToolRegistry,
    ToolDefinition,
    register_mcp_tools,
)
from sidekick.orchestrator import Orchestrator
from sidekick.AI_planner import AIPlanner
from sidekick.approvals import ApprovalService
from sidekick.models import TaskStatus
from sidekick.database import initialize_database
from sidekick.emails import EmailAgent
from sidekick.memory import MemoryService
from sidekick.mcp_client import MCPClient


# --------------------------------------------------
# SERVICES
# --------------------------------------------------

email_agent = EmailAgent()
memory_service = MemoryService()


# --------------------------------------------------
# BUILT-IN TOOLS
# --------------------------------------------------

def search_emails(query: str) -> dict:
    return {
        "query": query,
        "emails": [],
        "message": "Mock result. Email integration is not connected yet.",
    }


def mock_sensitive_action(message: str) -> dict:
    return {
        "executed": True,
        "message": message,
    }


def mock_send_email(
    recipient: str,
    subject: str,
    body: str,
) -> dict:
    return {
        "sent": True,
        "mock": True,
        "recipient": recipient,
        "subject": subject,
        "body": body,
    }


def register_builtin_tools(registry: ToolRegistry):

    registry.register(
        ToolDefinition(
            name="search_emails",
            description="Search emails by sender, subject, or keywords",
            parameters={
                "query": {
                    "type": "string",
                    "required": True,
                }
            },
            requires_approval=False,
            func=search_emails,
        )
    )

    registry.register(
        ToolDefinition(
            name="mock_sensitive_action",
            description="Perform a mock action requiring human approval",
            parameters={
                "message": {
                    "type": "string",
                    "required": True,
                }
            },
            requires_approval=True,
            func=mock_sensitive_action,
        )
    )

    registry.register(
        ToolDefinition(
            name="draft_email_reply",
            description="Draft a professional email reply without sending it.",
            parameters={
                "email": {
                    "type": "object",
                    "required": True,
                },
                "instructions": {
                    "type": "string",
                    "required": True,
                },
            },
            requires_approval=False,
            func=email_agent.draft_reply,
        )
    )

    registry.register(
        ToolDefinition(
            name="fetch_emails",
            description="Retrieve the user's available emails.",
            parameters={},
            requires_approval=False,
            func=email_agent.fetch_emails,
        )
    )

    registry.register(
        ToolDefinition(
            name="summarize_emails",
            description="Summarize emails and identify important requests and deadlines.",
            parameters={
                "emails": {
                    "type": "array",
                    "required": True,
                }
            },
            requires_approval=False,
            func=email_agent.summarize_emails,
        )
    )

    registry.register(
        ToolDefinition(
            name="send_email",
            description="Send an email. Requires explicit human approval.",
            parameters={
                "recipient": {"type": "string", "required": True},
                "subject": {"type": "string", "required": True},
                "body": {"type": "string", "required": True},
            },
            requires_approval=True,
            func=mock_send_email,
        )
    )


# --------------------------------------------------
# REQUEST MODELS
# --------------------------------------------------

class MemoryRequest(BaseModel):
    key: str = Field(min_length=1)
    value: dict


class TaskRequest(BaseModel):
    user_request: str


# --------------------------------------------------
# FASTAPI LIFESPAN
# --------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):

    initialize_database()

    mcp_client = MCPClient()

    try:
        # Initialize registry
        registry = ToolRegistry()

        # Register built-in tools
        register_builtin_tools(registry)

        # Connect MCP
        await mcp_client.connect()

        # Dynamically register MCP tools
        await register_mcp_tools(
            mcp_client,
            registry,
        )

        # Initialize planner and approval service
        planner = AIPlanner(registry)
        approval_service = ApprovalService()

        # Initialize orchestrator
        orchestrator = Orchestrator(
            planner=planner,
            registry=registry,
            approval_service=approval_service,
        )

        # Store application services
        app.state.mcp_client = mcp_client
        app.state.registry = registry
        app.state.planner = planner
        app.state.approval_service = approval_service
        app.state.orchestrator = orchestrator

        print("Sidekick started successfully")
        print("Registered tools:", [
            tool["name"]
            for tool in registry.get_all_descriptions()
        ])

        yield

    finally:
        await mcp_client.disconnect()
        print("Sidekick shut down")


# --------------------------------------------------
# FASTAPI APPLICATION
# --------------------------------------------------

app = FastAPI(
    title="Sidekick API",
    lifespan=lifespan,
)


# --------------------------------------------------
# HEALTH
# --------------------------------------------------

@app.get("/health")
def health_check():
    return {"status": "ok"}


# --------------------------------------------------
# MEMORY
# --------------------------------------------------

@app.post("/memory")
def save_memory(request: MemoryRequest):

    memory_service.save_memory(
        key=request.key,
        value=request.value,
    )

    return {
        "message": "Memory saved successfully",
        "key": request.key,
    }


@app.get("/memory/{key}")
def get_memory(key: str):

    memory = memory_service.get_memory(key)

    if memory is None:
        raise HTTPException(
            status_code=404,
            detail="Memory not found",
        )

    return {
        "key": key,
        "value": memory,
    }


# --------------------------------------------------
# TASKS
# --------------------------------------------------

@app.post("/task")
async def create_task(
    request: TaskRequest,
    http_request: Request,
):

    orchestrator = http_request.app.state.orchestrator

    task, plan = orchestrator.create_task(
        request.user_request,
    )

    try:
        execution = await orchestrator.execute_plan(plan)

        if execution["status"] == "completed":
            task.status = TaskStatus.COMPLETED

        elif execution["status"] == "pending_approval":
            task.status = TaskStatus.PENDING

        else:
            task.status = TaskStatus.FAILED

    except (KeyError, ValueError, PermissionError) as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    return {
        "task": task.model_dump(mode="json"),
        "plan": plan.model_dump(mode="json"),
        "execution": execution,
    }


@app.get("/tasks/{task_id}")
def get_task(
    task_id: str,
    request: Request,
):

    orchestrator = request.app.state.orchestrator
    task = orchestrator.tasks.get(task_id)

    if task is None:
        raise HTTPException(
            status_code=404,
            detail=f"Task '{task_id}' not found",
        )

    return task.model_dump(mode="json")


# --------------------------------------------------
# APPROVALS
# --------------------------------------------------

@app.post("/actions/{action_id}/approve")
def approve_action(
    action_id: str,
    request: Request,
):

    orchestrator = request.app.state.orchestrator

    try:
        action = orchestrator.approval_service.approve_action(
            action_id
        )

        return {
            "action_id": action.action_id,
            "status": action.status.value,
            "message": "Action approved. Ready for execution.",
        }

    except KeyError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except PermissionError as exc:
        raise HTTPException(
            status_code=403,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc


@app.post("/actions/{action_id}/execute")
async def execute_action(
    action_id: str,
    request: Request,
):

    orchestrator = request.app.state.orchestrator

    try:
        return await orchestrator.execute_approved_action(
            action_id
        )

    except KeyError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except PermissionError as exc:
        raise HTTPException(
            status_code=403,
            detail=str(exc),
        ) from exc


@app.post("/actions/{action_id}/reject")
def reject_action(
    action_id: str,
    request: Request,
):

    orchestrator = request.app.state.orchestrator

    try:
        action = orchestrator.approval_service.reject_action(
            action_id
        )

        return {
            "action_id": action.action_id,
            "status": action.status.value,
            "message": "Action rejected",
        }

    except KeyError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc
