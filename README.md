# ScenarIA — Studio Open-Source de Prompts Vidéo (Docker · Ollama · n8n · PWA)

**ScenarIA** est une application web auto-hébergée (installable en **PWA** sur Android et fluide sur Desktop) conçue pour assembler des briques de scénario catégorisées en prompts de génération vidéo cinématographiques cohérents à l'aide de votre instance **Ollama** locale, avec persistance **SQLite**, gestion multi-projets, historique modifiable et publication vers **n8n**.

## Fonctionnalités clés

- **Pot commun global de briques (`blocks`)** : 11 catégories cinéma pré-remplies (Lieux, Personnages, Âge, Coiffure/Visage, Vêtements, Actions, Situation narrative, Cadrage, Mouvement de caméra, Lumière & Ambiance, Style/Optique) + 55 briques d'exemple réalistes prêtes à l'emploi. Toute nouvelle brique créée depuis n'importe quel projet rejoint automatiquement le pot commun réutilisable partout.
- **Catégories personnalisées & tags libres** : filtrage instantané par tags cliquables et recherche plein texte.
- **Constructeur créatif avec verrous (Lock) & Aléatoire (Random)** : verrouillez une catégorie ou une brique précise et générez des variations sur le reste en un clic.
- **Lissage cohérent via Ollama local (modèle 2B+)** : assemble vos briques en un seul paragraphe descriptif fluide (toggle **EN / FR**), sans intro ni guillemets, compatible avec les modèles *thinking* (Gemma 4 avec `think: false` pour des générations rapides sur CPU).
- **Multi-projets & historique modifiable** : chaque scène sauvegarde à la fois `selected_block_ids` et `final_prompt` — rouvrez une scène plus tard, toutes ses briques restent cochées et modifiables, avec bouton **Resynchroniser** et **Dupliquer**.
- **Publication webhook n8n sécurisée** : envoi `POST` JSON signé par `X-API-Key` exclusivement côté backend ; passage automatique au statut `Publié` sur réponse `2xx`.
- **Sécurité & PWA** : authentification par mot de passe **bcrypt** (`ADMIN_PASSWORD_HASH` ou `ADMIN_PASSWORD`), session par cookie `HttpOnly` / `SameSite=Lax`, interface **dark mode** responsive (2 colonnes Desktop / 3 onglets tactiles Mobile `min-height: 44px`).

## Démarrage rapide (Docker Compose)

### 1. Cloner et configurer `.env`

```bash
git clone https://github.com/daemonrakka/scenaria.git
cd scenaria
cp .env.example .env
```

Générez un secret de session et un hash bcrypt (recommandé) :

```bash
openssl rand -hex 32
python3 -m app.hash_password   # ou via Docker après le build
```

Renseignez `.env` (entourez toujours `ADMIN_PASSWORD_HASH` de guillemets simples `'...'` pour éviter l'interpolation des `$` par Docker Compose).

### 2. Lancer en mode autonome

```bash
docker compose up -d --build
```

L'application écoute sur `http://127.0.0.1:3080` (configurable via `PORT` et `HOST_BIND`). La base SQLite est initialisée et peuplée automatiquement dans `./data/scenaria.db`.

### 3. Déploiement derrière Traefik + réseau Docker Ollama existant

Si Ollama tourne déjà sur votre serveur dans un conteneur Docker (ex: `ollama`) sur un réseau externe, utilisez l'overlay fourni :

```bash
# Inspecter le réseau de votre conteneur Ollama
docker inspect <nom-conteneur-ollama> --format '{{json .NetworkSettings.Networks}}'

# Renseigner OLLAMA_DOCKER_NETWORK, OLLAMA_BASE_URL et SCENARIA_DOMAIN dans .env, puis :
docker compose -f docker-compose.yml -f docker-compose.traefik.yml up -d --build
```

> **Note PWA Android :** Chrome exige **HTTPS** (ex. via Traefik + Let's Encrypt, Caddy ou Nginx Proxy Manager) pour proposer l'installation native sur l'écran d'accueil.

## Payload envoyé au webhook n8n

Lors du clic sur **« Envoyer vers n8n »**, le backend envoie un `POST` vers `N8N_WEBHOOK_URL` avec le header `X-API-Key: ${N8N_API_KEY}` :

```json
{
  "project_id": "1",
  "project_name": "Court-métrage Néon Nocturne",
  "scene_id": "1",
  "title": "Scène 01 — Filature sous la pluie",
  "final_prompt": "A fluid Steadicam medium tracking shot...",
  "raw_blocks": {
    "Lieux / Environnements": ["a rain-slicked narrow cyberpunk alleyway..."],
    "Lumière & Ambiance": ["moody high-contrast lighting..."]
  },
  "status": "Publié",
  "timestamp": "2026-12-20T16:00:00Z"
}
```

## Arborescence

```text
scenaria/
├── Dockerfile
├── entrypoint.sh
├── docker-compose.yml
├── docker-compose.traefik.yml
├── .env.example
├── requirements.txt
├── data/                       # Volume persistant SQLite (scenaria.db)
├── app/                        # Backend FastAPI, Auth bcrypt, SQLite & Seed, Ollama/n8n
├── frontend/                   # Interface PWA Dark Mode (HTML/CSS/JS, manifest.json, sw.js)
└── tests/                      # Tests unitaires
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Licence

Distribué sous licence **MIT** — voir [LICENSE](LICENSE).
