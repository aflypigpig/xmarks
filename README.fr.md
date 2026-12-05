# xMarks

[简体中文](README.md) | [English](README.en.md) | [日本語](README.ja.md) | **Français** | [Deutsch](README.de.md) | [العربية](README.ar.md) | [हिन्दी](README.hi.md)

## Présentation

xMarks s’appuie sur [birdseed](https://github.com/kirozeng/birdseed) pour synchroniser progressivement vos signets X (Twitter) sous forme de notes Markdown locales dans Obsidian. Les images sont également enregistrées en local, sous forme de pièces jointes. Aucune clé d’API d’IA n’est nécessaire.

## Principales améliorations par rapport à birdseed

- **Mise en forme et emplacement des illustrations préservés.** La présentation des notes reprend celle d’Obsidian Web Clipper. xMarks lit directement les données Draft.js `article.content_state` des articles X et utilise les positions UTF-16 pour restituer la mise en forme autour des émojis. Il conserve les niveaux de titre (`#`, `##`, `###`, etc.), le **gras**, l’italique, le texte barré, le code en ligne, les listes numérotées ou à puces, les citations et les liens. Il garde aussi les prompts et blocs de code `MARKDOWN` et les publications intégrées `TWEET` que `plain_text` ferait disparaître. La couverture apparaît en tête ; les images du corps du texte et leurs légendes (`caption`) restent à leur place. Chaque image d’un fil reste associée à sa publication, et celles d’une publication citée restent dans le bloc de citation.
- **Emplacement des pièces jointes au choix.** Les images et miniatures vidéo sont enregistrées dans l’ordre de lecture, selon les règles d’Obsidian, à côté de leurs notes Markdown ou dans un dossier personnalisé. xMarks tente d’abord de récupérer l’image originale (`name=orig`, l’équivalent de `:orig`) et utilise le lien d’origine en cas d’échec. Par défaut, les fichiers suivent le modèle `{noteFileName}-{YYYYMMDD-HHmm}[ numéro].{ext}`, avec un numéro de série facultatif. Les notes les intègrent via `![[filename]]`. Pour les vidéos, seuls les liens et les miniatures sont conservés. Les MP4 ne sont pas téléchargés, ce qui évite d’alourdir les sauvegardes Git.
- **Filtrage par date de publication et prise en compte des captures manuelles.** Par défaut, xMarks retient les publications des 180 derniers jours selon l’heure locale de votre système, sans limite de nombre. Une synchronisation courante peut s’arrêter dès qu’elle rencontre une série de signets déjà enregistrés (`--stop-after-seen`). L’historique de synchronisation et les champs `tweet_id`, `source` et `tweet_url` du dossier de notes permettent de repérer les doublons, y compris les publications déjà enregistrées avec Obsidian Web Clipper.
- **Nouvelles tentatives en cas d’erreur temporaire et reprise de la synchronisation.** `XClient` réessaie avec un délai croissant en cas d’erreur réseau ou SSL temporaire, ou de réponse HTTP 429 ou 5xx. Après sélection des signets, xMarks complète et écrit chaque note intégralement, puis met immédiatement à jour `state.json`. Si `TweetDetail` n’est pas disponible pour une publication, xMarks conserve son texte d’origine et poursuit la synchronisation. Si la session n’est plus valide, il s’arrête. Pour un article X dont le texte est déjà complet, il ne récupère pas le texte des pages externes liées.
- **Compatibilité macOS et synchronisation quotidienne facultative.** Les noms de fichiers excluent les caractères des plans supplémentaires et les points de code Unicode non attribués susceptibles de déclencher l’erreur APFS `Errno 92`, sans modifier la propriété `title` ni le contenu des notes. Les nouveaux fichiers Markdown ont les permissions `0644`. xMarks propose une connexion dans une fenêtre Chrome distincte, une rotation du journal à 2 Mio, un modèle `launchd` et des notifications en cas d’échec.
- **Propriétés de note uniformes, sans IA.** L’en-tête YAML (frontmatter) enregistre le titre, le lien d’origine, l’auteur, l’identifiant de la publication, les dates de publication et de synchronisation et les compteurs d’interactions. Chaque note reçoit les étiquettes `x`, `Twitter` et `bookmark`. xMarks ne recourt pas à l’IA pour produire des résumés, des traductions ou des étiquettes.

## Prise en main

Il vous faut Python 3.9 ou une version ultérieure, ainsi que Google Chrome ou Chromium. Les commandes suivantes fonctionnent sous macOS et Linux :

```sh
git clone https://github.com/aflypigpig/xmarks.git
cd xmarks
python3 -m venv .venv
.venv/bin/python -m pip install '.[login]'
test -f data/config.json || cp config.example.json data/config.json
```

Dans `data/config.json`, indiquez la racine de votre coffre Obsidian dans `vault_dir`. À défaut, xMarks utilise `~/Documents/Obsidian Vault`. La valeur par défaut de `output_dir` est `Clippings`. Les chemins relatifs partent de la racine du coffre ; les chemins absolus sont aussi acceptés. Si vous laissez `proxy` vide, xMarks utilise les variables d’environnement telles que `HTTP_PROXY` et `HTTPS_PROXY`. Si aucune n’est définie, il se connecte directement.

Si `attachment_dir` est vide (valeur par défaut), xMarks consulte en priorité les réglages de l’extension Custom Attachment Location dans `.obsidian/plugins/obsidian-custom-attachment-location/data.json`. Si l’extension ne définit pas de dossier ou suit les réglages d’Obsidian, xMarks utilise `attachmentFolderPath` dans `.obsidian/app.json`. En l’absence de règle, y compris hors d’un coffre Obsidian, les pièces jointes sont enregistrées à côté de leurs notes Markdown.

Choisissez un dossier avec `attachment_dir` ou, pour une seule synchronisation, avec `--attachment-dir` : `.` place les pièces jointes à côté de la note, `./assets` dans un sous-dossier `assets` du dossier de la note, et `Attachments/{YYYY-MM}` les classe dans le coffre par mois de synchronisation. Les chemins absolus et les variables telles que `{YYYY}`, `{MM}`, `{DD}`, `{YYYY-MM}`, `{note}`, `{{date:YYYY-MM}}` et `{{noteFileName}}` sont aussi acceptés.

```sh
./scripts/login.sh
```

Connectez-vous à X dans la fenêtre Chrome qui s’ouvre séparément. Lorsque la page des signets s’affiche, revenez au terminal et appuyez sur Entrée. Vos données de connexion sont stockées localement dans `data/storage_state.json` : ne partagez pas ce fichier. Si Chrome n’est pas détecté, indiquez le chemin absolu de l’exécutable du navigateur dans `CHROME_BIN`.

## Synchronisation manuelle

```sh
.venv/bin/xmarks
.venv/bin/xmarks --full-scan --since-days 30
```

Pour enregistrer la sortie dans un journal, utilisez plutôt ce script :

```sh
./scripts/run-sync.sh
```

Le script écrit les résultats dans `logs/sync.log`. Si ce fichier dépasse déjà 2 Mio au démarrage, il le déplace vers `logs/sync.log.1`. En exécutant directement `xmarks`, vous verrez les résultats dans le terminal. `fetched` indique le nombre de signets examinés avant l’arrêt, `skipped_seen` ne compte que les doublons compris dans la période choisie et `wrote` indique le nombre de nouvelles notes écrites.

| Option | Description |
| --- | --- |
| `--since-days N` | Filtre par date de publication selon l’heure locale de votre système. Par défaut, couvre les 180 derniers jours, date de début incluse. `0` désactive le filtre. |
| `--limit N` | Examine au plus N signets. Par défaut, `0` signifie qu’il n’y a pas de limite de nombre. |
| `--max-pages N` | Examine au plus N pages. La valeur par défaut est 100. |
| `--stop-after-seen N` | S’arrête après N signets consécutifs déjà synchronisés. La valeur par défaut est 5 ; `0` désactive cette règle. |
| `--stop-after-old N` | S’arrête après N signets consécutifs dont la date de publication est trop ancienne. Désactivé par défaut (`0`). X trie par date d’ajout aux signets, et non par date de publication : cette règle peut faire manquer des publications récentes. |
| `--full-scan` | Désactive les deux règles d’arrêt anticipé. Le filtre par date, la détection des doublons et les limites de signets et de pages restent actifs. Utile pour compléter la première synchronisation ou rechercher des signets manquants. |
| `--fetch-articles` / `--no-fetch-articles` | Active ou désactive l’extraction du texte des pages externes. Activée par défaut, sans effet sur les articles X. |
| `--download-media` / `--no-download-media` | Active ou désactive le téléchargement des images et miniatures vidéo. Activé par défaut. |
| `--vault-dir PATH` / `--output-dir PATH` | Change le chemin du coffre Obsidian ou du dossier des notes pour cette exécution. |
| `--attachment-dir PATH` | Change le dossier des pièces jointes pour cette exécution. `.` les place à côté de la note ; une chaîne vide suit les règles d’Obsidian ou, à défaut, les place à côté de la note. |
| `--generate-moc` | Génère `X Bookmarks Index.md` dans le dossier des notes, avec un classement par mois. Désactivé par défaut. |
| `--no-notify` | Désactive les notifications d’échec sous macOS. |
| `--verbose` / `-v` | Affiche les informations de diagnostic. |
| `--cookie COOKIE` | Fournit le cookie de connexion manuellement. Préférez la connexion dans une fenêtre distincte du navigateur pour ne pas laisser vos données de connexion dans l’historique des commandes. |
| `--no-delay` | Supprime les délais entre les requêtes et avant les nouvelles tentatives. Réservé aux tests. |
| `--help` / `-h` | Affiche l’aide complète. |

## Synchronisation planifiée sous macOS (launchd)

Après vous être connecté et avoir vérifié la synchronisation manuelle, copiez le [modèle de planification](launchd/com.xmarks.sync.plist.example) dans le dossier `LaunchAgents` de votre compte :

```sh
mkdir -p logs "$HOME/Library/LaunchAgents"
cp launchd/com.xmarks.sync.plist.example "$HOME/Library/LaunchAgents/com.xmarks.sync.plist"
```

Dans le fichier copié, remplacez `/path/to/xMarks` dans le chemin du script et les deux chemins de journaux par le chemin absolu du projet affiché par `pwd`. Le modèle prévoit une exécution quotidienne à `09:00`, selon l’heure locale du Mac, à titre d’exemple. Modifiez `Hour` et `Minute` dans `StartCalendarInterval` pour choisir l’heure qui vous convient. Enregistrez le fichier, puis vérifiez et activez la tâche :

```sh
plutil -lint "$HOME/Library/LaunchAgents/com.xmarks.sync.plist" &&
  launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.xmarks.sync.plist"
```

Les tâches planifiées n’héritent généralement pas des réglages de proxy du terminal. Si vous avez besoin d’un proxy, renseignez `proxy` dans `data/config.json`. Consultez `logs/sync.log` pour les résultats de la synchronisation. Si le script ne démarre pas, consultez `logs/launchd.err.log`.

La suppression de la tâche planifiée ne supprime ni les notes ni leurs pièces jointes :

```sh
launchctl bootout "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.xmarks.sync.plist"
rm "$HOME/Library/LaunchAgents/com.xmarks.sync.plist"
```

## Questions fréquentes et précautions

- **xMarks modifie-t-il mes signets sur X ?** Non. Il lit uniquement les signets du compte connecté et leur contenu. Il ne publie rien, ne retire aucun signet et ne modifie pas votre compte X. Par défaut, il tente d’extraire le texte de certains liens externes. Utilisez `--no-fetch-articles` pour désactiver cette fonction.
- **Que signifie le code de sortie `2` ?** Le cookie de connexion est manquant, a expiré ou a été refusé. Relancez `./scripts/login.sh`. Le code `1` signale un autre échec de synchronisation ; consultez le journal.
- **Pourquoi certains signets n’ont-ils pas été enregistrés ?** Vérifiez que la publication date de la période choisie et qu’elle n’a pas déjà été synchronisée ou capturée manuellement. Si vous pensez que la synchronisation s’est arrêtée trop tôt, utilisez `--full-scan`. Les notes existantes ne sont pas réécrites. Seuls les fichiers `.md` situés directement dans le dossier de destination sont examinés pour détecter les doublons.
- **Les vidéos sont-elles téléchargées ?** Non. Les notes contiennent les liens vidéo et, si elles sont disponibles, les miniatures sont sauvegardées. `--no-download-media` désactive le téléchargement local des médias.
- **Pourquoi certains articles ou fils sont-ils incomplets ?** L’API web de X peut changer. Pour reconstituer un fil, xMarks utilise uniquement les publications que l’API a renvoyées et qu’un même auteur a reliées en répondant à ses propres publications. Il ne peut pas récupérer celles que l’API n’a pas renvoyées.
- **Quels fichiers doivent rester privés ?** `data/storage_state.json`, `data/chrome-profile/`, `data/state.json`, `data/config.json` et `logs/` contiennent des données locales. Avant de partager un rapport d’erreur, retirez les cookies, les identifiants du proxy et les chemins personnels.

---

## Licence

[MIT](./LICENSE)

- Projet d’origine (`birdseed`) : Copyright (c) 2026 Kiro Zeng
- Modifications et améliorations (`xMarks`) : Copyright (c) 2026 aflypigpig

## Crédits

xMarks est basé sur [birdseed](https://github.com/kirozeng/birdseed) de **Kiro Zeng** (licence MIT). Pour son usage de l’API GraphQL, birdseed s’inspire de [x2o](https://github.com/kiki123124/x2o).
