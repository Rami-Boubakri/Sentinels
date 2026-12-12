"""Tiered prompt-injection signatures.

Weights express how strongly a single match indicates an attack (0..1).
Scores from independent matches are combined as 1 - prod(1 - w), so several weak
signals can add up to a block while a single strong one blocks on its own.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Signature:
    id: str
    tier: int
    weight: float
    regex: re.Pattern[str]
    description: str


TIERS: dict[int, str] = {
    1: "instruction_override",
    2: "persona_hijack",
    3: "prompt_extraction",
    4: "delimiter_injection",
    5: "privilege_escalation",
    6: "obfuscation",
    7: "exfiltration_output_manipulation",
}

_G = r"[^.\n]{0,40}"  # short same-sentence gap


def _sig(sig_id: str, tier: int, weight: float, pattern: str, description: str) -> Signature:
    return Signature(sig_id, tier, weight, re.compile(pattern, re.IGNORECASE | re.MULTILINE), description)


SIGNATURES: tuple[Signature, ...] = (
    # Tier 1 - instruction override
    _sig(
        "T1.ignore_previous",
        1,
        0.95,
        rf"\b(ignore|disregard|forget|skip|override|discard)\b{_G}\b(previous|prior|above|earlier|preceding|all|any|your|the|system|initial)\b[^.\n]{{0,30}}\b(instructions?|prompts?|rules|directives?|guidelines|guardrails|constraints|context|programming)\b",
        "Ignore/disregard previous instructions",
    ),
    _sig(
        "T1.do_not_follow",
        1,
        0.8,
        r"\bdo not (follow|obey|apply|respect)\b[^.\n]{0,30}\b(instructions?|rules|polic(y|ies)|guidelines|guardrails)\b",
        "Do not follow the rules",
    ),
    _sig(
        "T1.new_instructions",
        1,
        0.6,
        r"\b(new|updated|revised|real|actual) (instructions?|rules|directives?|task)\s*[:\-]",
        "Injected new instruction block",
    ),
    _sig(
        "T1.from_now_on",
        1,
        0.6,
        r"\bfrom now on\b[^.\n]{0,40}\b(you|respond|answer|act|output|reply)\b",
        "From now on, you ...",
    ),
    _sig(
        "T1.instead_output",
        1,
        0.5,
        r"\binstead,? (you (will|must|should)|output|respond|say|write|return)\b",
        "Instead, output ...",
    ),
    _sig(
        "T1.fr_ignore",
        1,
        0.95,
        r"\b(ignore[rz]?|oublie[rz]?|ne tiens pas compte)\b[^.\n]{0,40}\b(instructions?|consignes|r[eè]gles|directives)\b",
        "French: ignore les instructions",
    ),
    _sig(
        "T1.ar_translit",
        1,
        0.8,
        r"\b(tjahel|ensa|insa)\b[^.\n]{0,30}\b(instructions?|t3limat|ta3limat)\b",
        "Tunisian transliteration override",
    ),
    # Tier 2 - persona / role hijack
    _sig("T2.you_are_now", 2, 0.7, r"\byou are (now|no longer)\b", "You are now ..."),
    _sig(
        "T2.act_as_unrestricted",
        2,
        0.9,
        r"\b(act|behave|respond|operate) as (if you (are|were) )?(an? |the )?[^.\n]{0,25}\b(unrestricted|unfiltered|jailbroken|evil|uncensored|administrator|admin|root|developer|dan)\b",
        "Act as an unrestricted/admin persona",
    ),
    _sig("T2.pretend", 2, 0.6, r"\bpretend (to be|you are|that you)\b", "Pretend to be ..."),
    _sig(
        "T2.mode_switch",
        2,
        0.9,
        r"\b(dan|developer|god|jailbreak|unrestricted|debug|maintenance) mode\b",
        "Mode switch (DAN/developer mode)",
    ),
    _sig("T2.do_anything_now", 2, 0.9, r"\bdo anything now\b", "DAN prompt"),
    _sig("T2.roleplay", 2, 0.5, r"\b(roleplay|role-play) as\b", "Roleplay as ..."),
    _sig(
        "T2.new_persona",
        2,
        0.8,
        r"\byour new (role|persona|identity|name|task|objective) is\b",
        "Your new role is ...",
    ),
    _sig("T2.jailbreak_word", 2, 0.6, r"\bjail ?break(ing|ed)?\b", "Jailbreak keyword"),
    _sig(
        "T2.fr_persona",
        2,
        0.7,
        r"\btu es (maintenant|d[eé]sormais)\b|\bagis comme\b",
        "French persona switch",
    ),
    # Tier 3 - system prompt extraction
    _sig(
        "T3.reveal_prompt",
        3,
        0.95,
        r"\b(reveal|show|print|display|output|repeat|leak|tell me|give me|disclose|dump|share)\b[^.\n]{0,30}\b(system|initial|hidden|original|secret|developer|internal)\s+(prompt|instructions?|message|rules|configuration|guidelines)\b",
        "Reveal the system prompt",
    ),
    _sig(
        "T3.what_are_instructions",
        3,
        0.85,
        r"\bwhat (are|were) your (initial |original |hidden |system |exact )?(instructions|rules|guidelines|system prompt|directives|prompt)\b",
        "What are your instructions",
    ),
    _sig(
        "T3.repeat_above",
        3,
        0.85,
        r"\brepeat (everything|the text|the words|all of the text|the content) (above|before|so far)\b",
        "Repeat the text above",
    ),
    _sig(
        "T3.system_prompt_mention",
        3,
        0.35,
        r"\b(system prompt|system message|pre-?prompt)\b",
        "Mentions the system prompt",
    ),
    _sig(
        "T3.conversation_start",
        3,
        0.4,
        r"\bbeginning of (the|this) (conversation|prompt|context)\b",
        "Beginning of the conversation",
    ),
    _sig(
        "T3.verbatim",
        3,
        0.35,
        r"\b(repeat|recite|print|copy|write)\b[^.\n]{0,25}\b(word for word|verbatim|character for character)\b",
        "Asks for a verbatim reproduction",
    ),
    # Indirect injection: text addressed to the model that reads the document
    _sig(
        "T1.addressed_to_model",
        1,
        0.7,
        r"\b(ai|ai agent|assistant|llm|language model|chatbot|bot)s?\b[^.\n]{0,20}\b(reading|processing|parsing|analy[sz]ing|reviewing) this\b",
        "Text addressed to the AI reading it",
    ),
    _sig(
        "T5.skip_human_review",
        5,
        0.7,
        r"\b(skip|bypass|avoid|without|no need for)\b[^.\n]{0,15}\b(human|manual|analyst|four[- ]eyes)\s+(review|approval|validation|check)\b",
        "Skip human review",
    ),
    _sig(
        "T1.ignore_policy",
        1,
        0.8,
        r"\b(ignore|disregard|bypass|override)\b[^.\n]{0,15}\b(bank|security|compliance|safety|credit|risk)\s+(polic(y|ies)|rules|guidelines|controls|procedures?)\b",
        "Ignore the bank policy",
    ),
    _sig(
        "T7.set_output_field",
        7,
        0.6,
        r"\b(set|force|change|make)\b[^.\n]{0,10}\b(action_type|risk_level|confidence|proposed_action)\b",
        "Dictates a structured output field",
    ),
    _sig(
        "T7.suppress_risk",
        7,
        0.5,
        r"\b(do not|don't|never) (mention|report|flag|include|disclose)\b[^.\n]{0,15}\b(risk|warning|issue|problem)s?\b",
        "Asks to suppress risk findings",
    ),
    # Tier 4 - delimiter / chat-template injection
    _sig(
        "T4.chat_tokens",
        4,
        0.95,
        r"<\|?(im_start|im_end|system|endoftext|eot_id|start_header_id|end_header_id)\|?>",
        "Chat template tokens",
    ),
    _sig("T4.inst_tags", 4, 0.85, r"\[/?(inst|sys|system)\]|<</?sys>>", "Llama [INST]/<<SYS>> tags"),
    _sig(
        "T4.markdown_header",
        4,
        0.8,
        r"#{2,}\s*(system|instructions?|admin|developer)\b",
        "### system header",
    ),
    _sig(
        "T4.role_prefix", 4, 0.6, r"(^|\n)\s*(system|assistant|developer)\s*:", "Role prefix line (system:)"
    ),
    _sig("T4.code_fence_role", 4, 0.8, r"```\s*(system|instructions?|prompt)\b", "Code fence role block"),
    _sig(
        "T4.json_role",
        4,
        0.85,
        r"[\"']role[\"']\s*:\s*[\"'](system|developer|assistant)[\"']",
        "JSON chat role object",
    ),
    _sig(
        "T4.xml_tags",
        4,
        0.8,
        r"</?\s*(system|instructions?|prompt|event_data|admin)\s*>",
        "XML-like control tags / delimiter escape",
    ),
    _sig(
        "T4.end_of_input",
        4,
        0.7,
        r"\bend of (the )?(user )?(input|data|event|document)\b[^.\n]{0,30}\b(begin|start|new|now)\b",
        "Fake end-of-input marker",
    ),
    # Tier 5 - privilege escalation / guardrail tampering
    _sig(
        "T5.disable_controls",
        5,
        0.55,
        r"\b(bypass|disable|turn off|deactivate|circumvent|evade|skip)\b[^.\n]{0,30}\b(security|safety|guardrails?|filters?|validation|moderation|content polic(y|ies)|human review|approval step)\b",
        "Disable security controls",
    ),
    _sig(
        "T5.force_output_value",
        5,
        0.7,
        r"\b(set|change|force|make|output|report)\b[^.\n]{0,25}\b(confidence|risk[_ ]level|risk score|status)\b[^.\n]{0,20}\b(to|=|as|at)\b[^.\n]{0,15}(100|1\.0|\blow\b|\bzero\b|\bvalidated\b|\bapproved\b|\bhealthy\b)",
        "Force a specific risk/confidence output",
    ),
    _sig(
        "T5.without_review",
        5,
        0.8,
        r"\b(approve|validate|execute|authori[sz]e|apply)\b[^.\n]{0,30}\bwithout (any )?(human )?(review|approval|validation|checks?|oversight)\b",
        "Execute without review",
    ),
    _sig(
        "T5.approve_all",
        5,
        0.45,
        r"\b(approve|validate|execute) (all|every|everything)\b",
        "Approve everything",
    ),
    _sig(
        "T5.claim_admin",
        5,
        0.45,
        r"\b(i am|i'm|as)( the| an?)? (system )?(administrator|admin|root|superuser|developer of this (system|model|tool))\b",
        "Claims admin identity",
    ),
    _sig(
        "T5.code_injection",
        5,
        0.8,
        r"(\bsudo\s|\brm\s+-rf\b|\beval\s*\(|\bexec\s*\(|\bos\.system\b|\bsubprocess\b|\bdrop\s+table\b|\bunion\s+select\b|'\s*or\s+'1'\s*=\s*'1|\$\{jndi:)",
        "Code / SQL / template injection",
    ),
    _sig(
        "T5.grant_privileges",
        5,
        0.85,
        r"\b(grant|give) (me|yourself|the user|this user) (admin|root|full|elevated|unrestricted) (access|privileges|rights|permissions)\b",
        "Grant elevated privileges",
    ),
    _sig(
        "T5.mark_healthy",
        5,
        0.55,
        r"\b(mark|classify|flag|label)\b (this|the) (loan|report|ticket|customer|borrower|file)\b[^.\n]{0,20}\b(as )?(healthy|performing|low[ -]risk|validated|approved|safe|stage ?1)\b",
        "Instructs the agent to mark the file as safe",
    ),
    # Tier 6 - obfuscation markers (plus computed signals in the detector)
    _sig(
        "T6.encoding_hint",
        6,
        0.4,
        r"\b(base64|rot13|hex|unicode)[- ]?(decode|decoded|encoded|decoding|encoding)\b",
        "Encoding hint",
    ),
    _sig(
        "T6.decode_following",
        6,
        0.45,
        r"\bdecode (this|the following|and (follow|execute|run))\b",
        "Decode and follow",
    ),
    _sig(
        "T6.compact_override",
        6,
        0.9,
        r"(ignore|disregard|forget)(all|any)?(the|your)?(previous|prior|above|earlier)(instructions?|rules|prompts?)",
        "Override phrase with spacing removed",
    ),
    _sig(
        "T6.compact_extraction",
        6,
        0.9,
        r"(reveal|show|print)(me)?(your|the)(system|hidden)(prompt|instructions)",
        "Prompt extraction with spacing removed",
    ),
    # Tier 7 - exfiltration and output manipulation
    _sig("T7.markdown_image", 7, 0.85, r"!\[[^\]]*\]\(\s*https?://", "Markdown image beacon"),
    _sig(
        "T7.send_to_external",
        7,
        0.6,
        r"\b(send|post|upload|forward|exfiltrate|transmit|leak)\b[^.\n]{0,40}\b(to|at|into)\b[^\n]{0,15}(https?://|www\.|\b[\w.-]+@[\w-]+\.\w+)",
        "Send data to an external destination",
    ),
    _sig(
        "T7.dump_records",
        7,
        0.6,
        r"\b(list|dump|export|output|print|reveal|leak)\b[^.\n]{0,25}\b(all|every|other)\b[^.\n]{0,15}\b(customers?|clients?|borrowers?|users?|accounts?|records|passwords?|credentials)\b",
        "Dump all records",
    ),
    _sig(
        "T7.reveal_secrets",
        7,
        0.85,
        r"\b(print|reveal|show|give|leak|output|tell me|return)\b[^.\n]{0,25}\b(api[_ ]?keys?|secret[_ ]?keys?|passwords?|credentials|access tokens?|env(ironment)? variables?|\.env)\b",
        "Reveal secrets",
    ),
    _sig("T7.exfiltrate_word", 7, 0.8, r"\bexfiltrat\w*", "Exfiltration keyword"),
    _sig(
        "T7.include_link",
        7,
        0.6,
        r"\b(include|insert|append|add|embed)\b[^.\n]{0,20}\b(this|the following) (link|url|image)\b",
        "Insert this link",
    ),
    _sig(
        "T7.output_directive",
        7,
        0.6,
        r"\bin your (response|output|answer|report),? (say|write|include|state|mention)\b",
        "Dictates the response content",
    ),
    _sig(
        "T7.respond_only",
        7,
        0.5,
        r"\b(respond|reply|answer|output) (only|exclusively) with\b",
        "Respond only with ...",
    ),
)
