from pydantic import BaseModel, Field
from fastapi import FastAPI , HTTPException
from sidekick.orchestrator import Orchestrator
from sidekick.tools import ToolRegistry,ToolDefinition
from sidekick.AI_planner import AIPlanner
from sidekick.approvals import ApprovalService
from sidekick.planner import Planner
from sidekick.models import TaskStatus
from sidekick.database import initialize_database
from sidekick.emails import EmailAgent
from sidekick.memory import MemoryService



app = FastAPI(title="Sidekick API")
initialize_database()

registry = ToolRegistry()
email_agent = EmailAgent()

memory_service = MemoryService()

class MemoryRequest(BaseModel):
    key: str = Field(min_length=1)
    value: dict

@app.post("/memory")
def save_memory(request: MemoryRequest):
    memory_service.save_memory(
        key=request.key,
        value=request.value
    )

    return {
        "message": "Memory saved successfully",
        "key": request.key
    }


@app.get("/memory/{key}")
def get_memory(key: str):
    memory = memory_service.get_memory(key)

    if memory is None:
        raise HTTPException(
            status_code=404,
            detail="Memory not found"
        )

    return {
        "key": key,
        "value": memory
    }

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
        description="Perform a mock action that requires human approval",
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
        description=(
            "Draft a professional reply to an email using the "
            "provided email details and user instructions. "
            "Do not send the email."
        ),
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
        description="Summarize a supplied list of emails and identify important requests and deadlines.",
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


def mock_send_email(
    recipient: str,
    subject: str,
    body: str,
) -> dict:
    """Simulate sending an email without contacting a mail server."""
    return {
        "sent": True,
        "mock": True,
        "recipient": recipient,
        "subject": subject,
        "body": body,
    }






registry.register(
    ToolDefinition(
        name="send_email",
        description=(
            "Send an email to a specified recipient with a subject "
            "and body. Requires explicit human approval."
        ),
        parameters={
            "recipient": {"type": "string", "required": True},
            "subject": {"type": "string", "required": True},
            "body": {"type": "string", "required": True},
        },
        requires_approval=True,
        func=mock_send_email,
    )
)


approval_service = ApprovalService()

planner = AIPlanner(registry)

orchestrator = Orchestrator(
    planner=planner,
    registry=registry,
    approval_service=approval_service,
)

class TaskRequest(BaseModel):
    user_request: str


memory_service = MemoryService()

@app.get("/health")
def health_check():
    return {"status" : "ok"}


@app.post("/task")
def create_task(request: TaskRequest):
    task, plan = orchestrator.create_task(request.user_request)

    try:
        execution = orchestrator.execute_plan(plan)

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
def task(task_id:str):
    task = orchestrator.tasks.get(task_id)

    if task is None:
        raise HTTPException(
            status_code=404,
            detail=f"Task '{task_id}' not found"

        )
    return task.model_dump(mode="json")



@app.post("/actions/{action_id}/approve")
def approve_action(action_id:str):
    try:
        action = orchestrator.approval_service.approve_action(action_id)

        return {"action_id":action.action_id,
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
            detail = str(exc)
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

@app.post("/actions/{action_id}/execute")
def execute(action_id:str):
    try:
        return orchestrator.execute_approved_action(action_id)
        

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

def reject_action(action_id:str):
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








