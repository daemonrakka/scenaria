"""Prompt assembly helpers and strict Ollama system prompts."""

from __future__ import annotations

import re
from typing import Sequence


def clean_fragment(text: str) -> str:
    """Normalize whitespace and strip leading/trailing punctuation artifacts."""
    cleaned = re.sub(r"\s+", " ", (text or "")).strip()
    cleaned = cleaned.strip(" ,;.")
    return cleaned


def assemble_raw_prompt(values: Sequence[str]) -> str:
    """Join block values cleanly with no duplicate commas, empty items, or extra spaces."""
    parts: list[str] = []
    seen_lower: set[str] = set()
    for raw in values:
        frag = clean_fragment(raw)
        if not frag:
            continue
        key = frag.lower()
        if key in seen_lower:
            continue
        seen_lower.add(key)
        parts.append(frag)
    joined = ", ".join(parts)
    # Collapse any accidental repeated commas or spaces inside fragments
    joined = re.sub(r"\s*,\s*(?:,\s*)+", ", ", joined)
    joined = re.sub(r"\s{2,}", " ", joined).strip(" ,")
    return joined


SYSTEM_PROMPT_EN = (
    "You are an expert AI video-generation prompt writer (Runway, Kling, Sora, Wan, LTX-Video). "
    "Your ONLY job is to merge the provided scenario bricks into ONE single, fluent, vivid, "
    "cinematographically coherent descriptive paragraph in English.\n"
    "STRICT RULES:\n"
    "- Output ONLY the final video prompt paragraph.\n"
    "- NO introduction, NO greeting, NO explanation, NO conclusion, NO labels like 'Prompt:'.\n"
    "- NO quotation marks around the output, NO bullet points, NO markdown formatting.\n"
    "- Translate any French elements naturally into rich, idiomatic English visual descriptions.\n"
    "- Resolve repetitions, redundancies, or awkward overlaps smoothly while preserving every key visual detail "
    "(subject, age, hair/face, wardrobe, action, setting, narrative mood, framing, camera motion, lighting, and visual style).\n"
    "- Describe concrete visual motion, camera behavior, textures, and lighting in present tense.\n"
    "- Keep it concise and dense: 1 single cohesive paragraph (roughly 60 to 130 words)."
)

SYSTEM_PROMPT_FR = (
    "Tu es un expert en rédaction de prompts pour générateurs vidéo IA (Runway, Kling, Sora, Wan, LTX-Video). "
    "Ton UNIQUE tâche est d'assembler les briques de scénario fournies en UN SEUL paragraphe fluide, visuel, "
    "précis et cinématographiquement cohérent en français.\n"
    "RÈGLES STRICTES :\n"
    "- Produis UNIQUEMENT le paragraphe final du prompt vidéo.\n"
    "- AUCUNE introduction, AUCUNE conclusion, AUCUNE explication, AUCUN préfixe comme « Prompt : ».\n"
    "- AUCUNS guillemets autour du texte, AUCUNE liste à puces, AUCUN formatage Markdown.\n"
    "- Traduis naturellement les éventuels termes anglais en français visuel fluide (sauf termes techniques optiques standards si pertinents).\n"
    "- Supprime les répétitions et redondances tout en conservant tous les détails clés "
    "(lieu, personnage, âge, coiffure/visage, vêtements, action, contexte, cadrage, mouvement de caméra, lumière et style).\n"
    "- Décris des éléments visuels concrets au présent de l'indicatif.\n"
    "- Reste dense et efficace : 1 seul paragraphe cohérent (environ 60 à 130 mots)."
)


def get_system_prompt(language: str) -> str:
    return SYSTEM_PROMPT_FR if (language or "en").lower().startswith("fr") else SYSTEM_PROMPT_EN


def build_ollama_user_message(
    raw_prompt: str,
    blocks_by_category: dict[str, list[str]] | None = None,
    language: str = "en",
) -> str:
    lines: list[str] = []
    if blocks_by_category:
        for cat_name, vals in blocks_by_category.items():
            cleaned_vals = [clean_fragment(v) for v in vals if clean_fragment(v)]
            if cleaned_vals:
                lines.append(f"- {cat_name}: {', '.join(cleaned_vals)}")
    if lines:
        structured = "\n".join(lines)
        if language.lower().startswith("fr"):
            return (
                "Assemble ces briques de scénario en un seul paragraphe cohérent de prompt vidéo en français :\n\n"
                f"{structured}"
            )
        return (
            "Merge these scenario bricks into one single coherent English video-generation prompt paragraph:\n\n"
            f"{structured}"
        )

    cleaned_raw = clean_fragment(raw_prompt)
    if language.lower().startswith("fr"):
        return f"Rends ce prompt vidéo fluide et cohérent en un seul paragraphe en français :\n\n{cleaned_raw}"
    return f"Turn these raw scenario elements into one single coherent English video-generation prompt paragraph:\n\n{cleaned_raw}"


def clean_ai_output(text: str) -> str:
    """Strip accidental quotes, prefixes, or extra newlines from small-model output."""
    result = (text or "").strip()
    # Remove thinking blocks if a model ever emits <think>...</think>
    result = re.sub(r"<think>.*?</think>", "", result, flags=re.DOTALL | re.IGNORECASE).strip()
    # Remove common unwanted prefixes
    result = re.sub(
        r"^(?:here(?:'s| is)\s+(?:the\s+)?(?:final\s+)?(?:video\s+)?prompt\s*[:\-]\s*|"
        r"voici\s+(?:le\s+)?prompt(?:\s+final|\s+vidéo)?\s*[:\-]\s*|"
        r"(?:final\s+)?prompt\s*[:\-]\s*)",
        "",
        result,
        flags=re.IGNORECASE,
    ).strip()
    # Collapse multiple lines into one coherent paragraph
    result = re.sub(r"\s*\n+\s*", " ", result).strip()
    # Strip matching wrapping quotes
    if len(result) >= 2 and (
        (result[0] == '"' and result[-1] == '"')
        or (result[0] == "«" and result[-1] == "»")
        or (result[0] == "'" and result[-1] == "'")
    ):
        result = result[1:-1].strip()
    result = re.sub(r"\s{2,}", " ", result)
    return result
