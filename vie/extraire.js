// Récupération des VIE / VIA Business France, exécutée dans un onglet ouvert sur
// https://mon-vie-via.businessfrance.fr/offres/recherche (le site refuse les serveurs de GitHub).
// Avant de l'exécuter, remplacer :
//   __CONNUS__   par la liste JSON des ids déjà présents dans vie/vie.json (ex. [249156, 249160])
//   __MAXDESC__  par la longueur de description gardée (800)
//   __DEBUT__ / __NOMBRE__ par la tranche de nouvelles offres à renvoyer (0 / 40), pour garder une réponse courte
// Renvoie un petit JSON : total du site, ids pertinents encore en ligne, nombre de nouvelles, et la tranche demandée.
(async () => {
  const CONNUS = new Set(__CONNUS__), MAXDESC = __MAXDESC__, DEBUT = __DEBUT__, NOMBRE = __NOMBRE__;
  const RX = /(data|donn[ée]e|machine learning|\bia\b|\bai\b|intelligence artificielle|python|cyber|s[ée]curit[ée] (informatique|des syst)|scientist|analyst|analyste|business intelligence|\bbi\b|informatique|\bit\b|software|logiciel|d[ée]velopp|developer|digital|num[ée]rique|a[ée]ro|spatial|space|automation|automatisation|robot)/i;
  const corps = skip => ({ limit: 100, skip, query: null, activitySectorId: [], missionsTypesIds: [], missionsDurations: [],
    gerographicZones: [], countriesIds: [], studiesLevelId: [], companiesSizes: [], specializationsIds: [], entreprisesIds: [0], missionStartDate: null });
  const clean = t => String(t || '').replace(/<[^>]+>/g, ' ').replace(/[ \t]+/g, ' ').replace(/\n{3,}/g, '\n\n').trim();
  let skip = 0, total = null; const ids = [], nouvelles = [];
  while (total === null || skip < total) {
    const r = await fetch('https://api-mon-vie-via.businessfrance.fr/api/Offers/search',
      { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corps(skip)) });
    if (!r.ok) return JSON.stringify({ erreur: 'HTTP ' + r.status, skip });
    const p = await r.json(); total = p.count || 0; const items = p.result || [];
    if (!items.length) break; skip += items.length;
    for (const j of items) {
      if (!RX.test(j.missionTitle || '')) continue;
      ids.push(j.id);
      if (CONNUS.has(j.id)) continue;
      const desc = [clean(j.missionDescription), clean(j.missionProfile)].filter(Boolean).join('\n\n');
      nouvelles.push({ id: j.id, titre: j.missionTitle, entreprise: j.organizationName, ville: j.cityNameEn || j.cityName,
        pays: j.countryNameEn || j.countryName, type: j.missionType, duree_mois: j.missionDuration,
        debut: (j.missionStartDate || '').slice(0, 10), publiee: (j.startBroadcastDate || '').slice(0, 10),
        indemnite: j.indemnite || null, teletravail: !!j.teleworkingAvailable, description: desc.slice(0, MAXDESC) });
    }
  }
  return JSON.stringify({ total, ids, nb_nouvelles: nouvelles.length, nouvelles: nouvelles.slice(DEBUT, DEBUT + NOMBRE) });
})()
