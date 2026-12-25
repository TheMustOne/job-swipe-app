// Récupération des VIE / VIA Business France — à exécuter (javascript_tool) dans un onglet Chrome
// ouvert sur https://mon-vie-via.businessfrance.fr/offres/recherche : le site refuse les serveurs de GitHub.
// Le script construit l'instantané complet (offres data / IA / informatique / cyber / aéro, description incluse),
// le met dans une zone de texte sélectionnée en haut de la page et renvoie un court résumé.
// Étapes suivantes (voir vie/LISEZMOI.md) : Ctrl+C, puis coller dans l'éditeur GitHub de vie/vie.json et valider.
await (async () => {
  const RX = /(data|donn[ée]e|machine learning|\bia\b|\bai\b|intelligence artificielle|python|cyber|s[ée]curit[ée] (informatique|des syst)|scientist|analyst|analyste|business intelligence|\bbi\b|informatique|\bit\b|software|logiciel|d[ée]velopp|developer|digital|num[ée]rique|a[ée]ro|spatial|space|automation|automatisation|robot)/i;
  const corps = s => ({ limit: 100, skip: s, query: null, activitySectorId: [], missionsTypesIds: [], missionsDurations: [],
    gerographicZones: [], countriesIds: [], studiesLevelId: [], companiesSizes: [], specializationsIds: [], entreprisesIds: [0], missionStartDate: null });
  const clean = t => String(t || '').replace(/<[^>]+>/g, ' ').replace(/[ \t]+/g, ' ').replace(/\n{3,}/g, '\n\n').trim();
  let skip = 0, total = null; const offres = {};
  while (total === null || skip < total) {
    const r = await fetch('https://api-mon-vie-via.businessfrance.fr/api/Offers/search',
      { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corps(skip)) });
    if (!r.ok) return 'ERREUR HTTP ' + r.status;
    const p = await r.json(); total = p.count || 0; const it = p.result || []; if (!it.length) break; skip += it.length;
    for (const j of it) {
      if (!RX.test(j.missionTitle || '')) continue;
      offres[j.id] = { id: j.id, titre: j.missionTitle, entreprise: j.organizationName, ville: j.cityNameEn || j.cityName,
        pays: j.countryNameEn || j.countryName, type: j.missionType, duree_mois: j.missionDuration,
        debut: (j.missionStartDate || '').slice(0, 10), publiee: (j.startBroadcastDate || '').slice(0, 10),
        indemnite: j.indemnite || null, teletravail: !!j.teleworkingAvailable,
        description: (() => { const pr = clean(j.missionProfile).slice(0, 1500), m = clean(j.missionDescription).slice(0, 3000 - pr.length); return [m, pr && '**Profil recherché**\n\n' + pr].filter(Boolean).join('\n\n'); })() };
    }
  }
  const data = JSON.stringify({ maj: new Date().toISOString(), total_site: total, ids_en_ligne: Object.keys(offres).map(Number), offres });
  const ta = document.createElement('textarea');
  ta.id = 'vie-export'; ta.style.cssText = 'position:fixed;top:0;left:0;width:320px;height:90px;z-index:99999';
  ta.value = data; document.body.appendChild(ta); ta.focus(); ta.select();
  return `OK ${Object.keys(offres).length} offres, ${data.length} caractères, sélection ${ta.selectionEnd - ta.selectionStart}`;
})()
