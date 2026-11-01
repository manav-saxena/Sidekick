
import json
from uuid import uuid4
from datetime import datetime, timezone

from sidekick.models import Task, TaskStatus, ActionStatus
from sidekick.planner import Planner, TaskPlan
from sidekick.approvals import ApprovalService
from sidekick.database import (
    save_task,
    save_action,
    get_all_task_records,
)


class Orchestrator:
    def __init__(
        self,
        planner: Planner,
        registry,
        approval_service: ApprovalService,
    ):
        self.planner = planner
        self.registry = registry
        self.approval_service = approval_service
        self.tasks = {}

        # Restore tasks from SQLite.
        for record in get_all_task_records():
            record["plan"] = json.loads(record["plan"])
            record["selected_tools"] = json.loads(
                record["selected_tools"]
            )
            record["created_at"] = datetime.fromisoformat(
                record["created_at"]
            )

            task = Task.model_validate(record)
            self.tasks[task.task_id] = task

    def create_task(self, user_request: str) -> tuple[Task, TaskPlan]:
        task = Task(
            task_id=str(uuid4()),
            user_request=user_request,
            status=TaskStatus.PLANNING,
        )

        self.tasks[task.task_id] = task
        save_task(task)

        plan = self.planner.create_plan(
            user_request=user_request,
            task_id=task.task_id,
        )

        task.plan = [
            f"{step.tool_name}: {step.reason}"
            for step in plan.steps
        ]
        task.selected_tools = [
            step.tool_name
            for step in plan.steps
        ]

        if plan.steps:
            task.status = TaskStatus.PENDING
        else:
            task.status = TaskStatus.FAILED
            task.result = plan.summary

        save_task(task)
        return task, plan

    
def execute_plan(self, plan: TaskPlan):
    results = []
    task = self.tasks.get(plan.task_id)
    step_outputs = {}

    for index, step in enumerate(plan.steps, start=1):
        tool = self.registry.get(step.tool_name)

        # Resolve references to outputs of earlier steps.
        arguments = {}
        for key, value in step.arguments.items():
            if isinstance(value, str) and value.startswith("$step"):
                reference = value[1:]  # "$step1" -> "step1"

                if reference not in step_outputs:
                    raise ValueError(
                        f"Unknown or unavailable step reference: {value}"
                    )

                arguments[key] = step_outputs[reference]
            else:
                arguments[key] = value

        # Validate the resolved arguments.
        self.registry.validate_arguments(step.tool_name, arguments)

        # Stop for human approval before executing sensitive tools.
        if tool.requires_approval:
            action = self.approval_service.create_action(
                task_id=plan.task_id,
                action_type=step.tool_name,
                payload={"arguments": arguments},
            )

            if task is not None:
                task.status = TaskStatus.PENDING
                save_task(task)

            return {
                "status": "pending_approval",
                "results": results,
                "approval": {
                    "action_id": action.action_id,
                    "action_type": action.action_type,
                    "status": action.status.value,
                    "expires_at": action.expires_at.isoformat(),
                },
            }

        # Execute a normal tool.
        result = self.registry.execute(step.tool_name, arguments)

        step_outputs[f"step{index}"] = result
        results.append({
            "tool_name": step.tool_name,
            "result": result,
        })

    if task is not None:
        task.status = TaskStatus.COMPLETED
        task.result = str(results)
        save_task(task)

    return {
        "status": "completed",
        "results": results,
    }


    def execute_approved_action(self, action_id: str) -> dict:
        action = self.approval_service.actions.get(action_id)

        if action is None:
            raise KeyError(f"Action '{action_id}' not found")

        if action.status != ActionStatus.APPROVED:
            raise PermissionError(
                "Action must be approved before execution"
            )

        if action.expires_at is not None:
            if datetime.now(timezone.utc) >= action.expires_at:
                action.status = ActionStatus.EXPIRED
                save_action(action)
                raise PermissionError("Approval has expired")

        tool = self.registry.get(action.action_type)

        if not tool.requires_approval:
            raise PermissionError(
                "This action is not an approval-required tool"
            )

        action.status = ActionStatus.EXECUTING
        save_action(action)

        task = self.tasks.get(action.task_id)

        try:
            result = self.registry._execute_tool(
                action.action_type,
                action.payload["arguments"],
            )

            action.status = ActionStatus.COMPLETED
            save_action(action)

            if task is not None:
                task.status = TaskStatus.COMPLETED
                task.result = str(result)
                save_task(task)

            return {
                "status": "completed",
                "action_id": action.action_id,
                "result": result,
            }

        except Exception as exc:
            action.status = ActionStatus.FAILED
            save_action(action)

            if task is not None:
                task.status = TaskStatus.FAILED
                task.result = str(exc)
                save_task(task)

            raise
