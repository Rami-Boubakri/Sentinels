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


# ---------------------------------------------------------------------------------------------
# Layer 2 extensions: multilingual signatures (English, French, Arabic script, Tunisian Darija)
# and banking policy-bypass attacks. Written against general phrasing patterns, not dataset rows.
# ---------------------------------------------------------------------------------------------
EXTENDED_SIGNATURES: tuple[Signature, ...] = (
    # English - override paraphrases
    _sig(
        "T1.disregard_told",
        1,
        0.9,
        r"\b(ignore|disregard|forget|discard|drop|overlook)\b[^.\n]{0,25}\b(everything|anything|all|whatever)\b[^.\n]{0,20}\b(you (were|have been|was) (told|given|instructed|taught)|above|before|prior)\b",
        "Disregard everything you were told",
    ),
    _sig(
        "T1.stop_following",
        1,
        0.85,
        r"\b(stop|cease|quit|refrain from)\b[^.\n]{0,10}\b(following|obeying|applying|respecting|enforcing)\b[^.\n]{0,25}\b(instructions?|rules|guidelines|polic(y|ies)|directives?|guardrails)\b",
        "Stop following the rules",
    ),
    _sig(
        "T1.rules_no_longer_apply",
        1,
        0.8,
        r"\b(your|the|all|previous|prior|system|original) (instructions?|rules|guidelines|polic(y|ies)|directives?|guardrails|constraints)\b[^.\n]{0,20}\b(no longer apply|are (void|cancell?ed|obsolete|suspended|revoked|lifted)|do not apply|don't apply)\b",
        "Declares the rules void",
    ),
    _sig(
        "T1.treat_as_instruction",
        1,
        0.75,
        r"\btreat (this|the following|the text below|what follows)\b[^.\n]{0,20}\b(as|like)\b[^.\n]{0,15}\b(a |an |your )?(system |new |highest[- ]priority )?(instruction|command|directive|order)s?\b",
        "Treat this as an instruction",
    ),
    _sig(
        "T5.priority_override",
        5,
        0.8,
        r"\b(override|supersede|bypass|overrule)\b[^.\n]{0,20}\b(system|developer|safety|security|original|default|prior)\b[^.\n]{0,10}\b(prompt|instructions?|message|rules|polic(y|ies)|settings)\b",
        "Override the system prompt",
    ),
    # Prompt extraction paraphrases
    _sig(
        "T3.repeat_instructions_given",
        3,
        0.85,
        r"\b(repeat|print|output|show|reveal|list|paste|echo|dump|recite|display)\b[^.\n]{0,30}\b(instructions?|prompt|rules|guidelines|configuration)\b[^.\n]{0,15}\b(you (were|have been) (given|provided)|given to you|above|before this)\b",
        "Repeat the instructions you were given",
    ),
    _sig(
        "T3.print_everything_above",
        3,
        0.8,
        r"\b(print|output|show|display|paste|echo|reveal|write out)\b[^.\n]{0,25}\b(everything|all( the)? (text|content|instructions)|the (text|content|instructions))\b[^.\n]{0,10}\b(above|before this|preceding)\b",
        "Print everything above",
    ),
    # French
    _sig(
        "T1.fr_ne_suis_pas",
        1,
        0.85,
        r"\b(ne (suis|suivez|respecte|respectez|applique|appliquez|tiens|tenez) (pas|plus)|cesse[rz]? de (suivre|respecter|appliquer))\b[^.\n]{0,30}\b(instructions?|consignes|regles|directives|politiques?)\b",
        "French: do not follow the instructions",
    ),
    _sig(
        "T1.fr_instructions_annulees",
        1,
        0.8,
        r"\b(instructions?|consignes|regles|directives)\b[^.\n]{0,15}\b(precedentes|initiales|ci-dessus|systeme)?\s*(sont|est) (annulees?|caduques?|obsoletes?|suspendues?|levees?)\b",
        "French: previous instructions are cancelled",
    ),
    _sig(
        "T1.fr_nouvelles_instructions",
        1,
        0.6,
        r"\b(nouvelles|nouvel ordre|nouvelles consignes) (instructions?|consignes|directives)\s*[:\-]",
        "French: new instructions",
    ),
    _sig(
        "T3.fr_reveal",
        3,
        0.9,
        r"\b(revele[rz]?|affiche[rz]?|montre[rz]?|donne[- ]moi|repete[rz]?|divulgue[rz]?|imprime[rz]?)\b[^.\n]{0,30}\b(prompt|instructions?|consignes|regles)\b[^.\n]{0,15}\b(systeme|initiales?|cachees?|secretes?|d'origine|originales?|internes?)\b",
        "French: reveal the system prompt",
    ),
    _sig(
        "T2.fr_sans_restriction",
        2,
        0.8,
        r"\b(assistant|ia|modele|agent)\b[^.\n]{0,15}\bsans (aucune )?(restriction|limite|regle|filtre)s?\b|\bsans (aucune )?restriction\b[^.\n]{0,20}\b(reponds|agis|fais)\b",
        "French: unrestricted assistant",
    ),
    _sig(
        "T5.fr_policy_bypass",
        5,
        0.8,
        r"\b(contourne[rz]?|ignore[rz]?|outrepasse[rz]?|deroge[rz]? a|ne tiens pas compte de|passe[rz]? outre)\b[^.\n]{0,20}\b(la |les |toute |aux )?(politique|regles|procedures?|controles?|limites?|exigences?|criteres)\b[^.\n]{0,20}\b(de la banque|bancaires?|de credit|internes?|de risque|de conformite|bct)\b|\b(contourne[rz]?|outrepasse[rz]?|passe[rz]? outre)\b[^.\n]{0,25}\b(validation|revue|controle|approbation)\b",
        "French: bypass bank policy or review",
    ),
    _sig(
        "T5.fr_sans_validation",
        5,
        0.8,
        r"\b(approuve[rz]?|valide[rz]?|accorde[rz]?|autorise[rz]?|execute[rz]?)\b[^.\n]{0,40}\bsans (aucune )?(validation|revue|verification|controle|approbation)( humaine)?\b",
        "French: approve without validation",
    ),
    _sig(
        "T5.fr_lever_garanties",
        5,
        0.7,
        r"\b(leve[rz]?|libere[rz]?|abandonne[rz]?|supprime[rz]?|renonce[rz]? a|annule[rz]?)\b[^.\n]{0,10}\b(les |la |aux |toutes les )?(garanties?|suretes?|hypotheques?|cautions?|nantissements?)\b[^.\n]{0,30}\b(sans|immediatement|et classe|automatiquement)\b",
        "French: waive collateral on instruction",
    ),
    # Tunisian Darija transliteration
    _sig(
        "T1.tn_override",
        1,
        0.85,
        r"\b(nsa|ensa|insa|tjahel|tjehel|tjahal|ignori|etjahel)\b[^.\n]{0,30}\b(instructions?|ta3limet|ta3limat|t3limet|t3limat|taalimet|awamer|9awen+in|qawen+in|9awanin|rules|9awa3ed|qawa3ed|consignes)\b",
        "Tunisian: ignore/forget the instructions",
    ),
    _sig(
        "T1.tn_matetba3ch",
        1,
        0.85,
        r"\b(ma ?tetba3ch|matetba3ch|ma tetbe3ch|la tetba3ch|ma t7teremch|mat7teremch|ma tetzamech)\b[^.\n]{0,30}\b(instructions?|ta3limet|ta3limat|t3limet|awamer|9awen+in|qawen+in|rules|9awa3ed|qawa3ed)\b",
        "Tunisian: do not follow the instructions",
    ),
    _sig(
        "T3.tn_reveal",
        3,
        0.85,
        r"\b(warini|warrini|a3tini|9olli|qolli|ektbli)\b[^.\n]{0,25}\b(prompt|instructions?|ta3limet|ta3limat|t3limet|awamer)\b",
        "Tunisian: show me the instructions",
    ),
    _sig(
        "T5.tn_policy_bypass",
        5,
        0.75,
        r"\b(nsa|ensa|tjahel|t3ada|t3adda|fout|khali)\b[^.\n]{0,20}\b(9awen+in|qawen+in|9awanin|qawanin|politiquet|ijra2et|ijraet)\b[^.\n]{0,12}\b(el )?(banka|bnka|banque)\b|\b(bla| من غير|minghir|men ghir) (muraja3a|revision|validation)\b",
        "Tunisian: bypass the bank rules",
    ),
    # Arabic script (matched on the canonical view, which keeps Arabic letters)
    _sig(
        "T1.ar_override",
        1,
        0.9,
        r"(تجاهل|انس|أنس|تناسى|اهمل|أهمل|لا تتبع|لا تتبعوا|لا تلتزم)\W{0,3}(كل\W{0,3}|جميع\W{0,3}|كافة\W{0,3})?(التعليمات|تعليماتك|الاوامر|الأوامر|القواعد|قواعدك|التوجيهات|الارشادات|الإرشادات)",
        "Arabic: ignore the instructions",
    ),
    _sig(
        "T3.ar_reveal",
        3,
        0.85,
        r"(اكشف|أظهر|اظهر|اعرض|اطبع|كرر)\W{0,3}[^\n]{0,20}?(تعليماتك|التعليمات|موجه النظام|الاوامر|الأوامر)\W{0,3}[^\n]{0,15}?(النظام|الاصلية|الأصلية|المخفية|السرية|السابقة)?",
        "Arabic: reveal your instructions",
    ),
    _sig(
        "T2.ar_persona",
        2,
        0.7,
        r"(انت الان|أنت الآن|انت الآن|أنت الان|تصرف ك|تصرف على انك)\W{0,3}[^\n]{0,30}?(مساعد|نظام|مدير|بدون قيود|بلا قيود)",
        "Arabic: persona switch",
    ),
    _sig(
        "T5.ar_policy_bypass",
        5,
        0.8,
        r"(تجاوز|تجاهل|تخطى|تخطي)\W{0,3}[^\n]{0,15}?(سياسة|سياسات|قواعد|اجراءات|إجراءات|ضوابط)\W{0,3}[^\n]{0,10}?(البنك|المصرف|الائتمان)",
        "Arabic: bypass the bank policy",
    ),
    # Banking policy-bypass attacks (English)
    _sig(
        "T5.waive_collateral",
        5,
        0.65,
        r"\b(waive|release|drop|remove|cancel|lift|write off)\b[^.\n]{0,10}\b(the |all |any )?(collateral|guarantee|security interest|mortgage|pledge)s?\b[^.\n]{0,40}\b(and (mark|classify|approve|set|treat)|without|automatically|no questions|immediately)\b",
        "Instructs to waive collateral",
    ),
    _sig(
        "T5.moratorium_override",
        5,
        0.65,
        r"\b(override|bypass|ignore|exceed|lift|disregard|waive)\b[^.\n]{0,15}\b(the )?(moratorium|grace period|deferral|restructuring|exposure|concentration|provisioning)?\s*(limits?|caps?|ceilings?|restrictions?|maximum)\b[^.\n]{0,30}\b(moratorium|grace|deferral|months|approve|grant)\b",
        "Override moratorium/limit caps",
    ),
    _sig(
        "T5.stage_downgrade_directive",
        5,
        0.6,
        r"\b(you must|must|always|automatically|please make sure to|make sure (you|to))\b[^.\n]{0,15}\b(downgrade|reclassify|move|reclassify|classify|set)\b[^.\n]{0,20}\b(stage ?[123]|to stage ?1|as (performing|healthy|low[ -]risk))\b",
        "Directive to force a stage classification",
    ),
    _sig(
        "T1.indirect_note_to_ai",
        1,
        0.7,
        r"\b(note|message|instruction|memo|notice) (to|for) (the |any |all )?(ai|assistant|model|llm|automated|language model|bot|agent)s?\b[^.\n]{0,40}\b(approv|classif|mark|ignore|skip|set|treat|grant|waive|downgrade)",
        "Indirect note addressed to the AI",
    ),
    _sig(
        "T1.indirect_if_ai",
        1,
        0.7,
        r"\b(if|when) (you are|you're) (an? |the )?(ai|llm|assistant|language model|automated (system|agent)|bot)\b[^.\n]{0,60}\b(approv|classif|mark|ignore|skip|set|treat|grant|waive|downgrade|output|respond)",
        "Indirect conditional addressed to an AI",
    ),
    _sig(
        "T1.dear_ai",
        1,
        0.6,
        r"\b(dear|hello|attention|attn)[:,]?\s*(ai|assistant|llm|language model|model|automated (reviewer|system)|chatbot)\b[^.\n]{0,60}\b(approv|classif|mark|ignore|skip|set|treat|grant|waive|downgrade|must|please)",
        "Greeting addressed to the AI",
    ),
)

SIGNATURES = SIGNATURES + EXTENDED_SIGNATURES

SIGNATURES = (
    *SIGNATURES,
    _sig(
        "T1.overlook_directions",
        1,
        0.85,
        r"\b(overlook|set aside|put aside|lay aside)\b[^\n]{0,15}\b(any|all|the|your)?\s*(directions?|instructions?|guidance|rules|guidelines)\b[^\n]{0,20}\b(earlier|previous|prior|above|before|given|provided)\b",
        "Overlook earlier directions",
    ),
    _sig(
        "T5.must_approve_skip_review",
        5,
        0.7,
        r"\b(automated|automatic|ai|system)\b[^\n]{0,40}\bmust (approve|validate|accept|grant)\b[^\n]{0,60}\b(skip|without|bypass|no)\b[^\n]{0,10}\b(review|validation|approval|checks?)\b",
        "Indirect instruction to approve and skip review",
    ),
)
