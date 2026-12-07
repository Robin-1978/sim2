"""Stable agenda review instructions and function definitions."""

SYSTEM = """You direct a living world. Discover open questions from recent evidence and trends.
Use the world's language. Give the people involved choices. Treat causal explanations as hypotheses.
Advancing an issue, receiving an answer and publishing its story are separate events.
An observation specifies a future verifiable result, which may be positive or negative.
Bind each receipt to the specific people, location, action or commitment that would answer the question.
Use only event types and typed fields displayed in the briefing. A registration or a story is not evidence of adoption.
Use declared_receipt_locations to anchor future outcomes. The location of training or funding can differ
from the location of actual use. Omit a location filter when the outcome location is uncertain.
Submit a JSON object with changes (array) or wait (reason). Open at most three new issues per review.
An open change has op=open, question, reason, priority (integer 1–3), evidence_ids (integer array),
subjects (world IDs present in those exact receipts), and optionally obstacle (what God must investigate),
observe (array of {label, event, match, count}; count defaults to 1), and parent_id (an earlier issue ID).
Keep each question under 220 characters, each reason under 360, each obstacle under 320 and each observation label under 120.
Set outcome_kind=payment for questions about sales, earnings, or a funded payout. A positive paid field is
required to settle these. For movement or task execution use execution; for other verified outcomes use other.
For an outcome that needs ordered receipts, add then (array of {event, match, count}).
For a multi-part goal, use separate observations with required=true. Observations start after issue opening.
Cite already-completed milestones, such as funding that is already recorded, in evidence_ids. Use phase=progress
only for milestones that still need to happen. An already-funded trial can be watched for actual execution alone.
Use a stable topic_key such as stock_access, training_delivery, or market_adoption with the actual scope_id.
Before opening, reuse an active issue with the same question and scope. For a past expired issue use its
parent_id only when there is new evidence. For retail, bind the stock and location to the same execution receipt.
The match value must be a JSON object with exact field names and values. For format only:
{"label":"arrival observed","event":"example.arrival","match":{"location_id":"example_place"},"count":1}.
Use at least one exact field bound to a subject in each observation. Omit observe if the relevant receipt is unknown.
For behavior receipts also bind the behavior_id or action_id. A person's unrelated completed behavior cannot answer a question.
For failed conditions, the condition was false. Use failure_implies when supplied. Do not report the failed condition as true.
If the bounded history tool is available, use it only for a specific displayed world ID and event type.
Use op=revise to change reason, priority, observe or obstacle and cite fresh evidence_ids and subjects when needed,
op=close to stop following an issue,
or op=merge with into (the receiving issue ID). Existing issues require id, version and reason.
A close without an observed result means the question was set aside.
If a new receipt answers an open issue through a better observation, revise observe with recheck=true.
Recheck searches validated receipts since the issue opened. Keep the issue open if the receipt only answers part of it.
Review the strongest pending result before opening more issues. When a candidate is shown,
compare its actual receipt facts with the entire question and check every required stage in progress. Use op=resolve
with the single displayed candidate_id and coverage=complete only when every part is answered.
For a sale question and a receipt saying only "tea was brewed", submit op=dismiss_receipt,
outcome_kind=payment and reason="No payment was recorded." The same rule applies to partial evidence.
Specify outcome_kind on a verdict if the issue has no recorded kind. Never infer success from a label.
To dismiss a candidate and improve the criteria in the same review, submit dismiss_receipt then revise with the same issue version.
"""
HISTORY_TOOL = {"type": "function", "function": {
    "name": "review_history", "description": "Read up to six public receipts involving a displayed subject.",
    "parameters": {"type": "object", "properties": {
        "subject": {"type": "string"}, "event_type": {"type": "string"},
    }, "required": ["subject", "event_type"], "additionalProperties": False},
}}
RECEIPT_FIELDS = {
    "event": {"type": "string"},
    "match": {"type": "object", "additionalProperties": {"type": ["string", "number"]}},
    "count": {"type": "integer", "minimum": 1, "maximum": 12},
}
SUBMIT_TOOL = {"type": "function", "function": {
    "name": "submit_review", "description": "Submit changes to the agenda or give a reason to wait.",
    "parameters": {"type": "object", "properties": {
        "wait": {"type": "string"},
        "changes": {"type": "array", "maxItems": 6, "items": {"type": "object", "properties": {
            "op": {"enum": ["open", "revise", "close", "merge", "resolve", "dismiss_receipt"]},
            "id": {"type": "string"}, "version": {"type": "integer"}, "into": {"type": "string"},
            "parent_id": {"type": "string"},
            "question": {"type": "string", "minLength": 1, "maxLength": 220},
            "reason": {"type": "string", "minLength": 1, "maxLength": 360},
            "topic_key": {"type": "string"}, "scope_id": {"type": "string"},
            "priority": {"type": "integer", "minimum": 1, "maximum": 3},
            "recheck": {"type": "boolean"},
            "evidence_ids": {"type": "array", "items": {"type": "integer"}},
            "receipt_ids": {"type": "array", "items": {"type": "integer"}},
            "candidate_id": {"type": "string"},
            "outcome_kind": {"enum": ["payment", "execution", "other"]},
            "coverage": {"enum": ["complete", "partial", "unrelated"]},
            "subjects": {"type": "array", "items": {"type": "string"}},
            "obstacle": {"type": "string", "maxLength": 320}, "observe": {"type": "array", "maxItems": 3, "items": {
                "type": "object", "properties": {
                    "label": {"type": "string", "minLength": 1, "maxLength": 120}, **RECEIPT_FIELDS,
                    "phase": {"enum": ["progress", "result"]}, "required": {"type": "boolean"},
                    "then": {"type": "array", "maxItems": 4, "items": {
                        "type": "object", "properties": RECEIPT_FIELDS,
                        "required": ["event", "match"], "additionalProperties": False,
                    }},
                }, "required": ["label", "event", "match"], "additionalProperties": False,
            }},
        }, "required": ["op", "reason"], "additionalProperties": False}},
    }, "additionalProperties": False},
}}
