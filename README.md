# job-swipe-app

Appli perso « Swipe offres » : tri des offres d'emploi façon Tinder, Claude prépare les candidatures.
Dépôt public : il ne contient que le code et des offres d'emploi publiques. Les swipes, la file de candidatures et les réponses personnelles sont dans un dépôt privé séparé.

- `robot/` + `config/recherches.yaml` : collecte quotidienne (JobSpy : LinkedIn, Indeed ; pages carrières Greenhouse / Lever / Ashby ; Business France). Workflow `robot.yml`.
- Branche `donnees` : `data/jobs.json`, `data/rapport.json`, `data/app/` (cartes + descriptions), réécrite à chaque passage.
- `pwa/` : l'appli installable, publiée sur GitHub Pages avec les offres par `pages.yml`.
- `app/` : ancienne version en page Claude (sert de relais pour déclencher Claude).
