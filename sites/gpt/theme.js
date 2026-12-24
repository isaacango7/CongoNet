/* Applique le thème choisi avant le premier affichage, pour éviter un éclair blanc en mode sombre. */
(() => {
  let choice = 'auto';
  try { choice = (JSON.parse(localStorage.getItem('congogpt.prefs.v1') || '{}').theme) || 'auto'; } catch (error) { /* stockage indisponible */ }
  const dark = choice === 'dark' || (choice === 'auto' && window.matchMedia && matchMedia('(prefers-color-scheme: dark)').matches);
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.content = dark ? '#0E141C' : '#FFFFFF';
})();
