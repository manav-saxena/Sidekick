
import json
from uuid import uuid4
from datetime import datetime, timezone

from sidekick.models import Task, TaskStatus, ActionStatus,Permi
from sidekick.planner import Planner, TaskPlan
from sidekick.approvals import ApprovalService
from sidekick.database import (
    save_task,
    save_action,
    get_all_task_records,
)
from sidekick.tools import PermissionLevel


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
            record["execution_state"] = json.loads(
                record.get("execution_state") or "{}"
            )

            task = Task.model_validate(record)
            self.tasks[task.task_id] = task
        self.recover_interrupted_task()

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

    
    async def execute_plan(self, plan: TaskPlan) -> dict:
        task = self.tasks.get(plan.task_id)

        if task is None:
            raise KeyError(f"Task '{plan.task_id}' not found")

        task.execution_state.plan = plan.model_dump(mode="json")
        task.execution_state.current_step = 0
        task.execution_state.step_outputs = {}
        task.execution_state.results = []
        task.execution_state.pending_action_id = None
        task.execution_state.status = "running"
        task.status = TaskStatus.RUNNING

        save_task(task)

        return await self.resume_execute(task)

        
        


    async def execute_approved_action(self, action_id: str) -> dict:
        action = self.approval_service.actions.get(action_id)

        if action is None:
            raise KeyError(f"Action '{action_id}' not found")

        if action.status != ActionStatus.APPROVED:
            raise PermissionError("Action must be approved before execution")

        if action.expires_at is not None:
            if datetime.now(timezone.utc) >= action.expires_at:
                action.status = ActionStatus.EXPIRED
                save_action(action)
                raise PermissionError("Approval has expired")

        tool = self.registry.get(action.action_type)

        if not tool.requires_approval:
            raise PermissionError("This action is not an approval-required tool")

        task = self.tasks.get(action.task_id)

        if task is None:
            raise KeyError(f"Task '{action.task_id}' not found")

        state = task.execution_state

        if state.pending_action_id != action_id:
            raise ValueError("Action does not match pending task action")

        action.status = ActionStatus.EXECUTING
        save_action(action)

        try:
            result = await self.registry._execute_tool(
                action.action_type,
                action.payload["arguments"],
            )
        except Exception as exc:
            action.status = ActionStatus.FAILED
            save_action(action)

            state.status = "failed"
            task.status = TaskStatus.FAILED
            task.result = str(exc)
            save_task(task)
            raise

        action.status = ActionStatus.COMPLETED
        save_action(action)

        # Store the approved step's result.
        step_number = state.current_step + 1

        state.step_outputs[f"step{step_number}"] = result

        state.results.append({
            "tool_name": action.action_type,
            "result": result,
        })

        # Advance execution.
        state.current_step += 1
        state.pending_action_id = None
        state.status = "running"

        task.status = TaskStatus.PENDING
        save_task(task)

        # Resume remaining steps.
        return await self.resume_execute(task)

        
        
        


    async def resume_execute(self, task: Task) -> dict:
        state = task.execution_state
        task.status = TaskStatus.RUNNING
        try:

            plan = TaskPlan.model_validate(state.plan)

            step_outputs = state.step_outputs
            results = state.results

            for index in range(state.current_step, len(plan.steps)):
                step = plan.steps[index]

        # 1. Resolve references from previous steps
                arguments = {}

                for key, value in step.arguments.items():
                    if isinstance(value, str) and value.startswith("$step"):
                        reference = value[1:]

                        if reference not in step_outputs:
                            raise ValueError(
                                f"Missing step output: {reference}"
                            )

                        arguments[key] = step_outputs[reference]
                    else:
                        arguments[key] = value

        # 2. Get tool and validate arguments
                tool = self.registry.get(step.tool_name)

                self.registry.validate_arguments(
                    step.tool_name,
                    arguments,
                )

        # 3. Request approval if required
                if tool.requires_approval:
                    action = self.approval_service.create_action(
                        task_id=task.task_id,
                        action_type=step.tool_name,
                        payload={"arguments": arguments},
                    )

                    state.current_step = index
                    state.pending_action_id = action.action_id
                    state.status = "pending_approval"

                    task.status = TaskStatus.PENDING
                    save_task(task)

                    return {
                        "status": "pending_approval",
                        "approval": {
                            "action_id": action.action_id,
                            "action_type": action.action_type,
                        },
                        "results": results,
                    }

        # 4. Execute normal tool
                result = await self.registry.execute(
                    step.tool_name,
                    arguments,
                )

        # 5. Persist output and advance
                step_outputs[f"step{index + 1}"] = result

                results.append({
                    "tool_name": step.tool_name,
                    "result": result,
                })

                state.current_step = index + 1
                save_task(task)

    # 6. All steps completed
            state.status = "completed"
            state.pending_action_id = None

            task.status = TaskStatus.COMPLETED
            task.result = str(results)

            save_task(task)

            return {
                "status": "completed",
                "results": results,
            }
        except Exception as exc:
            state.status = "failed"
            task.status = TaskStatus.FAILED
            task.result = str(exc)
            save_task(task)
            raise

    def recover_interrupted_task(self):
        for task in self.tasks.values():
            state = task.execution_state

            if state.status in ("pending_approval", "outcome_unknown"):
                    continue

            if task.status == TaskStatus.RUNNING:
                task.status = TaskStatus.INTERRUPTED
                state.status = "interrupted"

                save_task(task)

    async def reconcile_unknown_action(self,
    action_id: str,
    outcome: ActionStatus,
    resolution_note: str,
    observed_result: dict,):

         action = self.approval_service.actions.get(action_id)

         if action is None:
            raise KeyError(f"Action {action_id} not found")

         task = self.tasks.get(action.task_id)

         if task is None:
            raise KeyError(f"Task {action.task_id} not found")
         state = task.execution_state

         if state.pending_action_id != action_id:
            raise ValueError("Action does not match the task's pending action") 
         
         action = self.approval_service.resolve_unknown_action(
        action_id=action_id,
        outcome=outcome,
        resolution_note=resolution_note,)
         
         if outcome == ActionStatus.FAILED:
             task.status = TaskStatus.FAILED
             task.result = f"Action failed: {resolution_note}"
             state.status = "failed"
             state.pending_action_id = None

             save_task(task)
             return task

         if outcome == ActionStatus.COMPLETED:
             step_key = f"step{state.current_step + 1}"
             state.step_outputs[step_key] = observed_result
             state.results.append({
             "action_id": action_id,
             "step": state.current_step + 1,
             "result": observed_result,
             "reconciled": True,
             "resolution_note": resolution_note,
             })
             state.current_step += 1

             state.pending_action_id = None
             state.status = "running"
             task.status = TaskStatus.RUNNING
             task.result = None

             save_task(task)

             return await self.resume_execute(task)

    async def execute_tool_action(self, task, tool_name, arguments):
        tool = self.tool_registry.get(tool_name)
        if tool.Permission_level is None:
            raise PermissionError("no permission has been provided")

        if tool.permission_level == PermissionLevel.READ:
            return await self.tool_registry.execute(
                name= tool_name,
                arguments = arguments
            )

        if tool.permission_level in(
            PermissionLevel.Write,
            PermissionLevel.Critical

        ):
            action = self.approval_service.create_action(
                task_id = task.task_id,
                action_type= tool_name,
                payload=arguments,

            )

            task.status = TaskStatus.PENDING_APPROVAL
            task.execution_state.status = "pending_approval"
            task.execution_state.pending_action_id = action.action_id
            save_task(task)
            return {"status": "pending_approval",
                    "action_id": action.action_id,
                    "tool_name": tool_name,
            }

        raise PermissionError("Unsupported permission level")

    

    async def handle_approval(self, action_id: str, approved: bool):
        action = self.approval_service.action.get(action_id)

        if action is None:
            raise KeyError(f"Action '{action_id}' not found")

        task = self.task.get(action.task_id)
        if task is None:
            raise KeyError(f"Task '{action.task_id}' not found")

        if not approved:
            self.approval_service.reject_action(action_id)

            task.status = TaskStatus.Failed
            task.execution_state.status = "failed"
            task.execution_state.pending_action_id = None
            task.result = "Action rejected by user"

            save_task(task)
            return task

        self.approval_service.approve_action(action_id)

        result = await self.tool_registry.execute_approved(
            name = action.action_type,
            arguments = action.payload,
            action_id = action.action_id,
            task_id=action.task_id,
        )
        task.execution_state.pending_action_id = None
        task.execution_state.status = "running"
        task.status = TaskStatus.RUNNING

        save_task(task)
        return await self.resume_execute(task)

            


             
            

            
             
             



        