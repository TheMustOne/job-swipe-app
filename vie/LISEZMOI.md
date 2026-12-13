# VIE Business France

Business France refuse les serveurs de GitHub : les VIE sont récupérés dans le Chrome de Mustapha
(tâche programmée « VIE Business France », sur son PC, rattrapée au démarrage si le PC était éteint).

1. Ouvrir https://mon-vie-via.businessfrance.fr/offres/recherche et exécuter `vie/extraire.js` (javascript_tool).
   Il renvoie « OK N offres, X caractères, sélection X » : la zone de texte en haut de page est sélectionnée.
2. Appuyer sur Ctrl+C dans cet onglet.
3. Ouvrir https://github.com/TheMustOne/job-swipe-app/edit/main/vie/vie.json, cliquer dans l'éditeur,
   Ctrl+A puis Ctrl+V, attendre 3 s.
4. « Commit changes… » puis « Commit changes » (message : « VIE du AAAA-MM-JJ »).

Le robot lit `vie/vie.json` à son passage suivant et garde chaque VIE tant qu'il est dans `ids_en_ligne`.
