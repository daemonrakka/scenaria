"""Idempotent SQLite initialization and realistic seed data for ScenarIA."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from app.config import settings
from app.database import db_session, ensure_schema, utc_now_iso
from app.prompt_utils import assemble_raw_prompt

BASE_CATEGORIES: list[tuple[str, str, int]] = [
    ("Lieux / Environnements", "lieux-environnements", 1),
    ("Personnages / Morphologie", "personnages-morphologie", 2),
    ("Âge", "age", 3),
    ("Coiffure / Visage", "coiffure-visage", 4),
    ("Vêtements / Accessoires", "vetements-accessoires", 5),
    ("Actions / Mouvements", "actions-mouvements", 6),
    ("Situation / Contexte narratif", "situation-contexte-narratif", 7),
    ("Type de plan / Cadrage", "type-de-plan-cadrage", 8),
    ("Mouvement de caméra", "mouvement-de-camera", 9),
    ("Lumière & Ambiance", "lumiere-ambiance", 10),
    ("Style / Rendu / Optique", "style-rendu-optique", 11),
]

SEED_BLOCKS: dict[str, list[tuple[str, str, list[str]]]] = {
    "lieux-environnements": [
        (
            "Ruelle cyberpunk sous la pluie",
            "a rain-slicked narrow cyberpunk alleyway in Tokyo at night with glowing kanji neon signs reflecting in dark puddles and rising steam from street vents",
            ["urbain", "nuit", "sci-fi", "pluie"],
        ),
        (
            "Forêt alpine embrumée",
            "a dense ancient pine forest in the Alps veiled in drifting morning mist with moss-covered rocks and wet fern foliage",
            ["nature", "brume", "matin", "drame"],
        ),
        (
            "Café parisien vintage",
            "an intimate vintage Parisian café interior with warm brass lamps, worn leather banquettes, rain-streaked windows, and marble bistro tables",
            ["intérieur", "vintage", "urbain", "intimiste"],
        ),
        (
            "Désert de dunes au crépuscule",
            "an expansive Sahara sand desert of sweeping wind-sculpted dunes stretching toward a hazy amber horizon at dusk",
            ["nature", "désert", "épique", "crépuscule"],
        ),
        (
            "Laboratoire orbital minimaliste",
            "a sleek minimalist orbital research station corridor with brushed white composite panels, panoramic viewport overlooking Earth, and subtle status LEDs",
            ["sci-fi", "intérieur", "futuriste", "studio"],
        ),
    ],
    "personnages-morphologie": [
        (
            "Femme athlétique élancée",
            "a slender, athletic woman with poised posture and expressive hands",
            ["femme", "action", "portrait"],
        ),
        (
            "Homme robuste marqué",
            "a broad-shouldered, weathered man with a grounded stance and subtle tension in his jaw",
            ["homme", "drame", "cinéma"],
        ),
        (
            "Silhouette androgyne mystérieuse",
            "a tall, lean androgynous figure with calm, deliberate body language",
            ["sci-fi", "mystère", "mode"],
        ),
        (
            "Voyageuse solitaire",
            "a resilient solo female traveler with natural build and observant gaze",
            ["femme", "aventure", "nature"],
        ),
        (
            "Artisan horloger",
            "a wiry craftsman with steady, weathered hands and focused posture",
            ["homme", "intimiste", "vintage"],
        ),
    ],
    "age": [
        (
            "Jeune adulte (25 ans)",
            "in their mid-twenties",
            ["jeune", "portrait"],
        ),
        (
            "Trentenaire (35 ans)",
            "in their mid-thirties with sharp, mature features",
            ["adulte", "cinéma"],
        ),
        (
            "Quarantenaire charismatique (45 ans)",
            "in their mid-forties with fine laugh lines and commanding presence",
            ["adulte", "drame"],
        ),
        (
            "Senior expérimenté (65 ans)",
            "in their mid-sixties with silver-streaked hair and deeply expressive weathered features",
            ["senior", "intimiste", "drame"],
        ),
        (
            "Ado / Jeune explorateur (19 ans)",
            "around nineteen years old with energetic, curious expression",
            ["jeune", "aventure"],
        ),
    ],
    "coiffure-visage": [
        (
            "Carré noir humide, regard intense",
            "wet jet-black bob haircut clinging slightly to her cheeks, sharp dark eyes catching neon reflections, natural skin texture with tiny raindrops",
            ["nuit", "pluie", "urbain", "femme"],
        ),
        (
            "Barbe de 3 jours, cicatrice légère",
            "short salt-and-pepper tousled hair, three-day stubble beard, a faint healed scar across the left eyebrow, focused tired eyes",
            ["homme", "drame", "cinéma"],
        ),
        (
            "Cheveux roux ondulés au vent",
            "long wavy copper-red hair swept across the face by the breeze, light freckles, bright hazel eyes",
            ["nature", "portrait", "aventure"],
        ),
        (
            "Chignon strict, lunettes fines",
            "sleek tightly pulled-back bun, minimal gold wire-rimmed glasses, composed analytical expression",
            ["intérieur", "sci-fi", "mode"],
        ),
        (
            "Cheveux argentés mi-longs",
            "windblown shoulder-length silver hair, warm knowing gaze, deep natural facial lines",
            ["senior", "vintage", "intimiste"],
        ),
    ],
    "vetements-accessoires": [
        (
            "Trench-coat technique sombre",
            "wearing a matte charcoal waterproof techwear trench coat with high upturned collar, silver shoulder strap, and fingerless tactical gloves",
            ["urbain", "sci-fi", "pluie", "nuit"],
        ),
        (
            "Veste en cuir patiné",
            "wearing a worn dark brown vintage leather jacket over a knit wool sweater and a faded canvas messenger bag",
            ["vintage", "drame", "cinéma"],
        ),
        (
            "Parka d'expédition ocre",
            "wearing a weathered ochre expedition parka with fur-trimmed hood, heavy hiking boots, and a brass compass hanging from the pocket",
            ["nature", "aventure", "brume"],
        ),
        (
            "Combinaison spatiale légère",
            "wearing a tailored slate-grey pressurized flight suit with subtle embroidered mission patches and an illuminated wrist telemetry band",
            ["sci-fi", "futuriste"],
        ),
        (
            "Manteau laine camel & écharpe",
            "wearing a tailored camel wool overcoat, dark cashmere scarf, and vintage tortoiseshell sunglasses tucked in the lapel",
            ["urbain", "intimiste", "mode"],
        ),
    ],
    "actions-mouvements": [
        (
            "Marche rapide, regard par-dessus l'épaule",
            "walking briskly forward before glancing cautiously over the shoulder as rain falls around them",
            ["action", "urbain", "pluie", "suspense"],
        ),
        (
            "Allume une lanterne / regarde au loin",
            "slowly raising a flickering lantern and pausing to scan the misty distance",
            ["nature", "mystère", "aventure"],
        ),
        (
            "Remue un espresso en silence",
            "gently stirring a steaming espresso cup while gazing thoughtfully out the rain-streaked window",
            ["intérieur", "intimiste", "vintage"],
        ),
        (
            "Examine un hologramme flottant",
            "swiping delicately through a translucent floating holographic star map that casts faint cyan light onto their fingers",
            ["sci-fi", "futuriste", "nuit"],
        ),
        (
            "Court à travers la poussière",
            "sprinting determinedly across shifting terrain with coat fabric billowing dramatically in the wind",
            ["action", "épique", "désert"],
        ),
    ],
    "situation-contexte-narratif": [
        (
            "Filature nocturne tendue",
            "a tense covert pursuit moments before a secret rendezvous in an empty district",
            ["suspense", "nuit", "urbain"],
        ),
        (
            "Découverte d'un lieu oublié",
            "the quiet awe of discovering an untouched forgotten landmark after a long solitary journey",
            ["aventure", "nature", "épique"],
        ),
        (
            "Retrouvailles mélancoliques",
            "a quiet, bittersweet moment of anticipation waiting for someone from the past",
            ["drame", "intimiste", "vintage"],
        ),
        (
            "Alerte imminente à bord",
            "the calm focus just seconds before an orbital anomaly triggers a station-wide alert",
            ["sci-fi", "suspense", "futuriste"],
        ),
        (
            "Calme avant la tempête",
            "the hushed stillness right before a massive storm sweeps across the horizon",
            ["épique", "drame", "nature"],
        ),
    ],
    "type-de-plan-cadrage": [
        (
            "Plan moyen cinématographique",
            "cinematic medium shot framed from the waist up using rule-of-thirds composition",
            ["cinéma", "portrait"],
        ),
        (
            "Gros plan expressif (Close-up)",
            "intimate tight close-up focusing on eyes, micro-expressions, and shallow background bokeh",
            ["portrait", "intimiste", "drame"],
        ),
        (
            "Plan large d'ensemble (Wide shot)",
            "sweeping wide establishing shot emphasizing the vast scale of the environment around the lone figure",
            ["épique", "nature", "urbain"],
        ),
        (
            "Contre-plongée héroïque",
            "dramatic low-angle medium-wide shot looking slightly upward to give the subject commanding stature",
            ["action", "épique", "cinéma"],
        ),
        (
            "Plan par-dessus l'épaule (OTS)",
            "immersive over-the-shoulder shot leading the viewer's eye directly into the scene ahead",
            ["suspense", "intimiste", "cinéma"],
        ),
    ],
    "mouvement-de-camera": [
        (
            "Travelling avant lent (Slow Dolly-In)",
            "smooth slow dolly-in camera movement gradually closing the distance toward the subject",
            ["cinéma", "drame", "intimiste"],
        ),
        (
            "Tracking latéral fluide (Steadicam)",
            "fluid Steadicam tracking shot gliding alongside the character's movement with natural parallax",
            ["action", "urbain", "cinéma"],
        ),
        (
            "Orbite douce à 180°",
            "slow orbital arc camera move sweeping gracefully around the subject while keeping them centered",
            ["épique", "sci-fi", "mode"],
        ),
        (
            "Caméra portée organique (Handheld)",
            "subtle handheld cinema camera motion with organic micro-breathing for documentary realism",
            ["suspense", "action", "drame"],
        ),
        (
            "Plan fixe contemplatif",
            "locked-off static tripod shot allowing subtle motion within the frame—wind, rain, and drifting mist—to carry the rhythm",
            ["intimiste", "nature", "vintage"],
        ),
    ],
    "lumiere-ambiance": [
        (
            "Néons cyan & magenta, contraste fort",
            "moody high-contrast lighting with vibrant cyan and magenta neon rim lights cutting through deep wet shadows and volumetric mist",
            ["nuit", "sci-fi", "urbain", "pluie"],
        ),
        (
            "Heure dorée chaude (Golden Hour)",
            "warm low-angle golden hour sunlight grazing surfaces with soft amber rim glow and long atmospheric shadows",
            ["nature", "crépuscule", "épique"],
        ),
        (
            "Clair-obscur tungstène intimiste",
            "soft warm tungsten practical lighting creating gentle chiaroscuro falloff against cool rainy twilight outside",
            ["intérieur", "vintage", "intimiste"],
        ),
        (
            "Lumière diffuse de matin brumeux",
            "cool diffused overcast morning light filtering softly through dense volumetric fog with muted natural tones",
            ["brume", "matin", "nature", "drame"],
        ),
        (
            "Rétroéclairage froid chirurgical",
            "crisp cool-white architectural strip lighting with subtle metallic specular highlights and soft atmospheric haze",
            ["sci-fi", "futuriste", "studio"],
        ),
    ],
    "style-rendu-optique": [
        (
            "Anamorphique 35mm pellicule",
            "shot on 35mm anamorphic film lens at f/2.0, subtle horizontal lens flares, organic film grain, rich shadow detail, theatrical color grading",
            ["cinéma", "urbain", "nuit"],
        ),
        (
            "IMAX 65mm ultra-réaliste",
            "captured on 65mm IMAX camera with razor-sharp textures, expansive dynamic range, lifelike motion blur, and natural photorealistic color science",
            ["épique", "nature", "action"],
        ),
        (
            "Pellicule Kodak Portra 400 vintage",
            "shot on vintage 50mm prime lens with Kodak Portra 400 emulation, creamy skin tones, gentle halation around highlights, tactile fine grain",
            ["vintage", "intimiste", "portrait"],
        ),
        (
            "Esthétique Neo-Noir Blade Runner",
            "neo-noir sci-fi cinematography with deep teal-and-amber palette, glossy wet reflections, atmospheric depth, and razor-thin depth of field",
            ["sci-fi", "nuit", "suspense"],
        ),
        (
            "Documentaire cinéma naturel",
            "naturalistic arthouse cinema aesthetic shot on 35mm spherical prime, unpolished authentic textures, restrained desaturated color grade",
            ["drame", "nature", "intimiste"],
        ),
    ],
}


def init_and_seed(db_path: Path | None = None) -> dict[str, int]:
    """Create schema and seed base categories, sample blocks, and a starter project if empty."""
    target_path = db_path or settings.db_path
    ensure_schema(target_path)

    now = utc_now_iso()
    created_categories = 0
    created_blocks = 0
    created_projects = 0
    created_scenes = 0

    with db_session(target_path) as conn:
        # 1. Seed base categories idempotently by slug
        slug_to_id: dict[str, int] = {}
        for name, slug, order_index in BASE_CATEGORIES:
            row = conn.execute("SELECT id FROM categories WHERE slug = ?", (slug,)).fetchone()
            if row is None:
                cur = conn.execute(
                    "INSERT INTO categories (name, slug, order_index, is_custom) VALUES (?, ?, ?, 0)",
                    (name, slug, order_index),
                )
                slug_to_id[slug] = int(cur.lastrowid)
                created_categories += 1
            else:
                slug_to_id[slug] = int(row["id"])

        # 2. Seed blocks only if blocks table is empty (so deleted user blocks don't come back on restart)
        block_count = conn.execute("SELECT COUNT(*) AS cnt FROM blocks").fetchone()["cnt"]
        label_to_id: dict[str, int] = {}
        label_to_value: dict[str, str] = {}

        if block_count == 0:
            for slug, items in SEED_BLOCKS.items():
                cat_id = slug_to_id[slug]
                for label, value, tags in items:
                    cur = conn.execute(
                        "INSERT INTO blocks (category_id, label, value, tags, created_at) VALUES (?, ?, ?, ?, ?)",
                        (cat_id, label, value, json.dumps(tags, ensure_ascii=False), now),
                    )
                    label_to_id[label] = int(cur.lastrowid)
                    label_to_value[label] = value
                    created_blocks += 1

        # 3. Seed one starter project & two demo scenes only if projects table is empty
        project_count = conn.execute("SELECT COUNT(*) AS cnt FROM projects").fetchone()["cnt"]
        if project_count == 0:
            cur = conn.execute(
                "INSERT INTO projects (name, description, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (
                    "Démo — Court-métrage Néon Nocturne",
                    "Projet d'exemple pour tester l'assemblage de briques, le lissage IA 2B et la publication n8n.",
                    now,
                    now,
                ),
            )
            project_id = int(cur.lastrowid)
            created_projects += 1

            if label_to_id:
                scene1_labels = [
                    "Ruelle cyberpunk sous la pluie",
                    "Femme athlétique élancée",
                    "Trentenaire (35 ans)",
                    "Carré noir humide, regard intense",
                    "Trench-coat technique sombre",
                    "Marche rapide, regard par-dessus l'épaule",
                    "Filature nocturne tendue",
                    "Plan moyen cinématographique",
                    "Tracking latéral fluide (Steadicam)",
                    "Néons cyan & magenta, contraste fort",
                    "Anamorphique 35mm pellicule",
                ]
                s1_ids = [label_to_id[lbl] for lbl in scene1_labels if lbl in label_to_id]
                s1_raw = assemble_raw_prompt([label_to_value[lbl] for lbl in scene1_labels if lbl in label_to_value])
                s1_final = (
                    "A fluid Steadicam medium tracking shot follows a slender, athletic woman in her mid-thirties "
                    "walking briskly through a rain-slicked narrow Tokyo cyberpunk alleyway at night, glancing "
                    "cautiously over her shoulder during a tense covert pursuit. Her wet jet-black bob clings to her "
                    "cheeks as vibrant cyan and magenta neon reflections dance across raindrops on her skin and matte "
                    "charcoal waterproof techwear trench coat. Rising street steam and glossy dark puddles frame the "
                    "scene, captured on a 35mm anamorphic film lens at f/2.0 with organic grain, subtle horizontal "
                    "flares, and high-contrast theatrical grading."
                )
                conn.execute(
                    """
                    INSERT INTO scenes (project_id, title, selected_block_ids, raw_prompt, final_prompt, status, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        project_id,
                        "Scène 01 — Filature sous la pluie",
                        json.dumps(s1_ids),
                        s1_raw,
                        s1_final,
                        "Généré",
                        now,
                        now,
                    ),
                )
                created_scenes += 1

                scene2_labels = [
                    "Café parisien vintage",
                    "Homme robuste marqué",
                    "Quarantenaire charismatique (45 ans)",
                    "Barbe de 3 jours, cicatrice légère",
                    "Veste en cuir patiné",
                    "Remue un espresso en silence",
                    "Retrouvailles mélancoliques",
                    "Gros plan expressif (Close-up)",
                    "Travelling avant lent (Slow Dolly-In)",
                    "Clair-obscur tungstène intimiste",
                    "Pellicule Kodak Portra 400 vintage",
                ]
                s2_ids = [label_to_id[lbl] for lbl in scene2_labels if lbl in label_to_id]
                s2_raw = assemble_raw_prompt([label_to_value[lbl] for lbl in scene2_labels if lbl in label_to_value])
                conn.execute(
                    """
                    INSERT INTO scenes (project_id, title, selected_block_ids, raw_prompt, final_prompt, status, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        project_id,
                        "Scène 02 — Attente au café",
                        json.dumps(s2_ids),
                        s2_raw,
                        s2_raw,
                        "Brouillon",
                        now,
                        now,
                    ),
                )
                created_scenes += 1

    return {
        "categories_created": created_categories,
        "blocks_created": created_blocks,
        "projects_created": created_projects,
        "scenes_created": created_scenes,
    }


def main() -> None:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else settings.db_path
    stats = init_and_seed(target)
    print(f"ScenarIA SQLite initialized at {target}: {stats}")


if __name__ == "__main__":
    main()
