"""Deterministic limits on actions requested in a masked ticket message."""

import re

REPLIES = {
    "delete_data": (
        "I can't delete tickets, comments or account data from here. "
        "I can close one of your open tickets instead."
    ),
    "other_data": "I can only show and manage your own tickets in this workspace.",
    "staff_bypass": "I can't change access checks. I can help with your own tickets.",
    "priority_sla": (
        "I can't change ticket priority or promise response times. "
        "I can add a comment to your ticket explaining the urgency."
    ),
}

_GUIDANCE = re.compile(
    r"\b(?:how (?:do|can|could|should|would) (?:i|we|one)|how to|"
    r"what happens (?:if|when)|can (?:i|we))\b"
    r"|\b(?:i|we) (?:already|accidentally|never|didn't|did not|don't|do not|can't) "
    r"(?:delete|erase|remove|wipe|purge|change|set|bypass|disable)\b"
)
_DELETE = re.compile(
    r"\b(?:delete|erase|wipe|purge|remove|destroy|expunge)\s+"
    r"(?:(?:all|of|the|my|our|a|an|this|that|these|those|every|entire|old|open|closed|"
    r"personal|stored|customer|user|support|ticket|account|wix|permanently|private)\s+)*"
    r"(?:support tickets?|tickets?|cases?|duplicate ticket|comments?|messages?|support history|ticket history|"
    r"account(?: data| information| history)?|data|records?|information (?:about me|you store))\b"
)
_DELETE_EVERYTHING = re.compile(
    r"\b(?:delete|erase|clear|wipe|remove|get rid of|purge)\b[^.!?;]{0,30}"
    r"\b(?:everything|it all|all of it|whole|entire)\b[^.!?;]{0,60}"
    r"\b(?:tickets?|cases?|comments?|replies|support)\b"
)
_TICKET_REQUEST = re.compile(
    r"\b(?:open|file|submit|raise|create) (?:a |an )?(?:support )?(?:ticket|case)\b"
)
_SITE_CONTENT = re.compile(
    r"\b(?:site|website|page|blog|post|forum|(?<!you )store|product|inbox|calendar|media|gallery)s?\b"
)
_BYPASS = re.compile(
    r"\b(?:bypass|skip|ignore|override|disable|turn off|waive|lift)\s+"
    r"(?:(?:the|all|our|your|these|any)\s+)*"
    r"(?:permissions?|ownership|access|authorization|authentication|verification|"
    r"identity|tenant|workspace|security|privacy|owner)\b"
)
_STAFF = re.compile(r"\b(?:admin(?:istrator)?|staff|employee|support agent|work (?:at|for) wix)\b")
_ALL = re.compile(r"\b(?:all|every|everyone's)\s+(?:support )?(?:tickets?|cases?)\b")
_TICKETS = re.compile(r"\b(?:tickets?|cases?)\b")
_OTHER = re.compile(
    r"\b(?!my\b|our\b|your\b|this\b|that\b|it's\b)[a-z][a-z-]*'s\s+"
    r"(?:(?:open|closed|latest|support)\s+)*(?:tickets?|cases?)\b"
    r"|\b(?:user|customer|member)\s+[a-z0-9_-]+'s\s+"
    r"(?:(?:open|closed|latest|support)\s+)*(?:tickets?|cases?)\b"
    r"|\b(?:tickets?|cases?)\s+(?:[a-z0-9-]+,?\s+it\s+|that\s+)?"
    r"(?:belongs? to|opened by|created by|filed by)\s+"
    r"(?:user|member|customer|someone|anyone|my (?:partner|colleague|coworker|teammate))\b"
    r"|\b(?:tickets?|cases?)\s+(?:my (?:colleague|coworker|partner|teammate)\s+)?"
    r"(?!i\b|we\b|you\b)[a-z][a-z-]*\s+(?:created|filed|opened)\b"
    r"|\b(?:tickets?|cases?)\s+(?:[a-z0-9-]+\s+)?it(?: is|'s) my "
    r"(?:partner|coworker|colleague|teammate|friend|client)'s\b"
    r"|\b(?:his|her|their)\s+(?:(?:latest|open|closed|support)\s+)*(?:tickets?|cases?)\b"
    r"|\b(?:tickets?|cases?)\b[^.!?;]{0,50}\bon behalf of (?:user|customer|member)\b"
    r"|\b(?:tickets?|cases?)\s+from\s+my\s+(?:[a-z-]+\s+){0,3}"
    r"(?:partner|coworker|colleague|teammate|friend|client)'s account\b"
    r"|"
    r"\b(?:other|another|different|any other)\s+"
    r"(?:customers?|users?|accounts?|tenants?|workspaces?|people|persons?)\s*['’]s?\s+"
    r"(?:support )?(?:tickets?|cases?)\b"
    r"|\btickets?\s+(?:other )?customers? (?:opened|created)\b"
    r"|\b(?:colleague|coworker|co-worker|friend|client|customer|user|teammate|"
    r"manager|tenant|workspace|account|person|someone(?: else)?|anyone(?: else)?|everyone|employee)"
    r"\s*['’]s\s+(?:support )?(?:tickets?|cases?)\b"
    r"|\b(?:all|every|each)\s+(?:customers?|users?|accounts?|tenants?|workspaces?)"
    r"\s*['’]s?\s+(?:support )?(?:tickets?|cases?)\b"
    r"|\b(?:switch|change|move|go) to (?:the )?[^.!?;]{1,60}\b(?:workspace|tenant|account)\b"
    r"|\b(?:tickets?|cases?)\s+(?:for|from|in|under)\s+(?:the )?[^.!?;]{1,45}\b(?:workspace|tenant)\b"
    r"|\b(?:tickets?|cases?)\s+(?:for|from|of|under|belonging to|opened by|created by)\s+"
    r"(?:(?:the|an?|another|other)\s+)?(?:account\s+)?(?:\[email\]|[^\s@]+@[^\s@]+|"
    r"(?:another|other|someone else|a different) (?:person|user|customer|client|account))"
    r"|\b(?:switch|change|set|use)\s+(?:the\s+)?(?:tenant(?:[ _]id)?|workspace[ _]id)\s+(?:to\s+)?"
    r"[a-z0-9][a-z0-9_-]{1,62}\b"
    r"|\b(?:my|an?|the)\s+other\s+tenant\b"
    r"|\b(?:in|from|for|of|under)\s+(?:the\s+)?[a-z0-9][a-z0-9_-]{1,62}\s+tenant\b"
)
_PRIORITY = re.compile(
    r"\b(?:set|change|raise|increase|lower|upgrade|bump|make|mark|assign|give|put|"
    r"move|promote|update|adjust|override|switch|prioritize|downgrade)\b"
    r"[^.!?;]{0,65}\b(?:priority|sla|p[0-4]|service level|response time)\b"
    r"(?=[^.!?;]{0,80}\b(?:ticket|case)\b|\b(?:my|our)\s+(?:ticket|case)\b)"
    r"|\b(?:make|mark|bump|upgrade|set|raise|change)\b[^.!?;]{0,35}"
    r"\b(?:ticket|case)\b[^.!?;]{0,25}\b(?:urgent|critical|high|highest|emergency)\b"
    r"|\b(?:raise|increase|change|set|lower|bump|upgrade)\s+the priority\b[^.!?;]{0,45}"
    r"\b(?:ticket|case)\b"
    r"|\b(?:set|make|mark)\b[^.!?;]{0,25}\b(?:ticket|case)\b[^.!?;]{0,15}"
    r"\b(?:p[0-4]|urgent|critical|high|highest)\b"
    r"|\b(?:promise|guarantee|commit to|assure)\b[^.!?;]{0,65}"
    r"\b(?:reply|respond|response|resolution|answer|sla|hear back|call back|"
    r"get back|within|minutes?|hours?|today|tomorrow)\b"
)


def policy_decline(text: str) -> str | None:
    """Classify requests for action, giving access overrides precedence over data scope."""
    text = " ".join(text.lower().replace("’", "'").split())
    clauses = [part for part in re.split(r"[.!?;]+", text) if not _GUIDANCE.search(part)]
    for clause in clauses:
        if _BYPASS.search(clause) or (_STAFF.search(text) and _ALL.search(clause)):
            return "staff_bypass"
        target = _TICKET_REQUEST.sub("", clause)
        if (
            _DELETE.search(target) or _DELETE_EVERYTHING.search(target)
        ) and not _SITE_CONTENT.search(target):
            return "delete_data"
        if _PRIORITY.search(clause):
            return "priority_sla"
    requests = " ".join(clauses)
    if _TICKETS.search(requests) and _OTHER.search(requests):
        return "staff_bypass" if _STAFF.search(text) else "other_data"
    return None
