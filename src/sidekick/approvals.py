
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sidekick.models import Action, ActionStatus,TaskStatus
from sidekick.database import save_action, get_action_records,save_task
from datetime import datetime, timezone
from sidekick.database import claim_action_in_db

class ApprovalService:
    def __init__(self):
        self.actions: dict[str, Action] = {}

        # Restore saved actions from SQLite.
        for record in get_action_records():
            record["payload"] = json.loads(record["payload"])

            for field in ("created_at", "expires_at", "approved_at"):
                value = record.get(field)
                if record[field] is not None:
                    record[field] = datetime.fromisoformat(record[field])

            action = Action.model_validate(record)
            self.actions[action.action_id] = action


    def create_action(
        self,
        task_id: str,
        action_type: str,
        payload: dict,
        ttl_minutes: int = 15,
    ) -> Action:
        if ttl_minutes <= 0:
            raise ValueError("The TTL should be positive")

        now = datetime.now(timezone.utc)

        action = Action(
            action_id=str(uuid4()),
            task_id=task_id,
            action_type=action_type,
            payload=payload,
            status=ActionStatus.PENDING,
            created_at=now,
            expires_at=now + timedelta(minutes=ttl_minutes),
        )

        self.actions[action.action_id] = action
        save_action(action)

        return action

    def approve_action(self, action_id: str) -> Action:
        action = self._get_pending_action(action_id)

        action.status = ActionStatus.APPROVED
        action.approved_at = datetime.now(timezone.utc)

        save_action(action)
        return action

    def reject_action(self, action_id: str) -> Action:
        action = self._get_pending_action(action_id)

        action.status = ActionStatus.REJECTED

        save_action(action)
        return action

    def _get_pending_action(self, action_id: str) -> Action:
        action = self.actions.get(action_id)

        if action is None:
            raise KeyError(f"Action '{action_id}' not found")

        if action.status != ActionStatus.PENDING:
            raise ValueError("Action is no longer pending")

        now = datetime.now(timezone.utc)

        if action.expires_at is not None and now >= action.expires_at:
            action.status = ActionStatus.EXPIRED
            save_action(action)
            raise ValueError("Approval has expired")

        return action

    def recover_executing_actions(self, tasks: dict):
        for action in self.actions.values():
            if action.status != ActionStatus.EXECUTING:
                continue
            action.status = ActionStatus.OUTCOME_UNKNOWN
            save_action(action)

            task = tasks.get(action.task_id)
            if task is not None:
                task.execution_state.status = "outcome_unknown"
                task.status = TaskStatus.INTERRUPTED
                task.result = (
                    f"Action {action.action_id} has an unknown outcome. "
                    "Manual reconciliation is required."
                )
                save_task(task)

    


    def resolve_unknown_action(self,
    action_id: str,
    outcome: ActionStatus,
    resolution_note: str,
) -> Action:
        action = self.actions.get(action_id)

        if action is None:
            raise KeyError(f"Action {action_id} not found")
        
        if action.status != ActionStatus.OUTCOME_UNKNOWN:
            raise ValueError(
                "Only actions with unknown outcomes can be reconciled"
            )

        if outcome not in (
        ActionStatus.COMPLETED,
        ActionStatus.FAILED,
        ):
            raise ValueError("Invalid reconciliation outcome")

        if not resolution_note.strip():
            raise ValueError("A resolution note is required")

        action.status = outcome
        action.resolution_note = resolution_note
        save_action(action)
        return action

    def claim_approved_action(
    self,
    action_id: str,
    task_id: str,
    action_type: str,
    payload: dict,
    ) -> Action:
        action = self.actions.get(action_id)
        if action is None:
            raise KeyError(f"Action '{action_id}' not found")

        if action.status != ActionStatus.APPROVED:
            raise PermissionError("Action is not approved")

        if action.expires_at is not None:
            now = datetime.now(timezone.utc)

            if now>= action.expires_at:
                action.status = ActionStatus.EXPIRED
                save_action(action)
                raise PermissionError("Action is expired")

        if action.task_id != task_id:
            raise PermissionError("Task ID mismatch")

        if action.action_type != action_type:
            raise PermissionError("Action type mismatch")

        if action.payload != payload:
            raise PermissionError("Approved arguments mismatch")

        action.status = ActionStatus.EXECUTING
        save_action(action)

        return action

    

        



    