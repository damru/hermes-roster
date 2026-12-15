# roster : choisir les modèles de Hermes

- `engine.py` : moteur de sélection (CLI)
- `server.py` + `roster.html` : `roster serve` sert la page et l'API ; le moteur n'existe qu'en Python
- `data.json` : instantané catalogue Nous + scores LLM-Stats (14 déc. 2026)
- `roster.py` : CLI Python, sans dépendance
- `test_cli.py` : test de la CLI, sans toucher à Hermes
- `data/weights.example.json` : format du fichier de poids (export de la page)

## Deux niveaux de sauvegarde

- **live** (défaut) : `update` écrit `live.json` (poids + sélection). Ne touche pas à Hermes.
- **définitif** : `update --apply` écrit dans Hermes via `hermes config set`, seulement si la CLI hermes est détectée
  (PATH, `--hermes`, `HERMES_BIN`, `<HERMES_HOME>/bin`). Chaque `config.yaml` est sauvegardé avant écriture.
  - `model_aliases.<alias>.{model,provider}` par profil ; liste d'alias = section `aliases` du fichier de poids (défaut : `free` + small 25, medium 40, deep 50, frontier 58 ; `{"free":{}, "tiny":{"floor":30}}`). Un alias retiré n'est pas supprimé de Hermes.
  - `auxiliary.<slot>.{model,provider}` (`web_extract` ignoré : plus de LLM auxiliaire dans Hermes)

```
python src/roster.py update --weights data/weights.example.json
python src/roster.py update --weights data/weights.example.json --apply --dry-run --profile default --profile ada
python src/roster.py update --weights data/weights.example.json --apply --profile ada
python src/roster.py select --format hermes
python src/roster.py profiles --out hermes-profiles.json   # profils Hermes détectés + description
```

`profiles` lit `<racine Hermes>/profiles/*` (+ default) ; description = `profile.yaml` (`description:`) sinon 1er paragraphe de `SOUL.md`.
Importer `hermes-profiles.json` dans la page (« Importer un fichier ») : la liste des profils devient celle de Hermes.
`update --all` cible les profils détectés. Un profil absent de `data.json` part des poids du profil default.

Format du fichier de poids : `{version:2, delta, aliases, profiles:{id:{weights:[…8]}}, aux:{slot:{weights:[…8], sat}}}`. Les 8 poids : raisonnement (indices Reasoning + Math), préférence (score global), coding, agents & outils (Agents + Tools + Search), vision, contexte long (Long Ctx), domaines (Writing + Finance + Legal + Health), économie. Chaque indice LLM-Stats est aligné sur l'échelle du score global, puis moyenné au sein de son axe ; un indice absent pour un modèle est ignoré. Les fichiers `version:1` (4 poids : raisonnement, préférence, agents, économie) restent lus ; vision remplace raisonnement pour le slot `vision`. Données : `llmstats.txt` (13 colonnes, relevé du 15 décembre 2026).
Absent = défaut. Poids renormalisés à somme 1.

## Slots auxiliaires dynamiques

- La section `aux` du fichier de réglages est la liste des slots : une clé = `auxiliary.<clé>` dans config.yaml
- `aux` absent : liste initiale (vision, approval, tts_audio_tags, compression, title_generation, mcp, triage_specifier)
- `aux: {}` : aucun slot écrit
- Clé : `^[a-z][a-z0-9_]{0,63}$`
- Clé hors catalogue (13 préréglages connus) : poids génériques, plancher 25, Q suffisant 40, part d'entrée 0,75
- `--apply` écrit aussi `auxiliary.<slot>.fallback_chain` (liste d'un modèle de repli, provider nous), passée en JSON à `hermes config set`
- Repli : meilleur modèle du plateau d'équivalence d'un autre éditeur que le titulaire

## Providers (Nous, OpenRouter) et refresh

- `--provider nous|openrouter` sur `select` et `update` (défaut : champ `provider` du fichier de poids, sinon `nous`)
- Données : `data.json` (nous), `data-openrouter.json`
- Les écritures Hermes utilisent le provider choisi : `auxiliary.<slot>.provider` et `model_aliases.<alias>.provider` = `openrouter`
- `refresh --provider P` régénère `data-P.json` : catalogue du provider + scores LLM-Stats (`llmstats.txt`)
  - OpenRouter : `GET https://openrouter.ai/api/v1/models?limit=500`, en-tête `Authorization: Bearer $OPENROUTER_API_KEY` seulement si la variable existe (le catalogue se lit aussi sans clé)
  - `--catalog-file f.json` : utilise un catalogue déjà téléchargé
- Les scores LLM-Stats restent un fichier d'entrée (`llmstats.txt`) : aucune API de récupération automatique

## Plusieurs providers à la fois

- Les providers activés se cumulent : tous leurs modèles sont candidats ensemble, chacun garde son prix
- Fichier de poids : `"providers": ["nous", "openrouter"]` (l'ancien `"provider": "nous"` reste lu)
- CLI : `--provider nous --provider openrouter` ou `--provider all` ; défaut = providers du fichier, sinon `nous`
- Chaque titulaire et chaque repli porte son provider : `model_aliases.<alias>.provider` et `auxiliary.<slot>.provider` / `fallback_chain` reçoivent le provider du modèle retenu
- Un même modèle proposé par deux providers : le moins cher domine (tolérance de coût 1,25)
- Ne cocher que les providers dont Hermes a la clé : sinon `--apply` écrirait un modèle inutilisable

## Interface web : `roster serve`

```
python src/roster.py serve [--port 8765] [--weights data/roster-weights.json] [--hermes-home DIR]
```

- Sert `roster.html` et une API JSON sur `127.0.0.1` uniquement (un seul fil, hôte et origine vérifiés, `application/json` exigé en POST).
- Tous les calculs sont faits par le moteur Python (`engine.py`) : la page ne contient plus de moteur, elle envoie l'état (poids, alias, providers) à `POST /api/bundle` et affiche le résultat.
- Routes : `GET /api/state` (providers, profils et slots Hermes détectés, poids enregistrés), `POST /api/bundle`, `POST /api/config` (validation d'un fichier de poids), `POST /api/save` (écrit le fichier de poids, c'est le niveau « live »).
- Les profils et slots auxiliaires de Hermes sont détectés au démarrage ; l'écriture dans Hermes reste réservée à `update --apply`.
- Tests sans socket : `python tests/test_api.py`.
- Tests : `python tests/test_cli.py`, `python tests/test_api.py`, `node tests/uitest13.js` (page servie, `fetch` branché sur Python).
