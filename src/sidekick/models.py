
from enum import Enum
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field
from typing import Optional


class ActionStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    EXECUTING = "executing"
    COMPLETED = "completed"
    FAILED = "failed"
    OUTCOME_UNKNOWN = "outcome_unknown"
    REJECTED = "rejected"
    EXPIRED = "expired"


class TaskStatus(str, Enum):
    PENDING = "pending"
    PLANNING = "planning"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"


class ExecutionState(BaseModel):
    plan: dict = Field(default_factory=dict)
    current_step: int = 0
    step_outputs: dict[str, Any] = Field(default_factory=dict)
    results: list[dict] = Field(default_factory=list)
    pending_action_id: str | None = None
    status: str = "running"


class Task(BaseModel):
    task_id: str
    user_request: str
    status: TaskStatus = TaskStatus.PENDING
    plan: list[str] = Field(default_factory=list)
    selected_tools: list[str] = Field(default_factory=list)
    result: str | None = None

    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    execution_state: ExecutionState = Field(
        default_factory=ExecutionState
    )


class Action(BaseModel):
    action_id: str
    task_id: str
    action_type: str
    payload: dict = Field(default_factory=dict)
    status: ActionStatus = ActionStatus.PENDING
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    expires_at: datetime | None = None
    approved_at: datetime | None = None
    resolution_note: str | None = None
    created_at: datetime
    expires_at: Optional[datetime] = None
    approved_at: Optional[datetime] = None

    resolution_note: Optional[str] = None
