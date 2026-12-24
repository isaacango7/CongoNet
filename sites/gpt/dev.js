/* Page des développeurs de Congo GPT : le guide (écrit en Markdown, mis en forme par le moteur du site)
   et un essai en direct de l'API. Rien n'est chargé d'ailleurs que de ce serveur.
   Le moteur rend « # » en titre de niveau 2 : chaque « # » du guide ouvre une partie du sommaire. */
(() => {
  'use strict';
  const M = window.CongoMarkdown;
  const el = M.el;
  const port = location.port ? ':' + location.port : '';
  const base = location.origin + '/v1';
  const consoleUrl = 'https://console.congo.cd' + port + '/';
  document.getElementById('console-link').href = consoleUrl;

  const guide = (server) => `# API Congo GPT

Utilisez Congo GPT depuis vos programmes, vos sites et vos applications. L’API suit le format des API de discussion les plus répandues (« compatible OpenAI ») : une bibliothèque existante fonctionne en changeant seulement l’adresse et la clé.

- **Adresse** : \`${base}\`
- **Modèle** : \`congo-gpt\`
- **Clé** : en-tête \`Authorization: Bearer VOTRE_CLÉ\`

Tout reste sur le réseau CongoNet : aucun appel ne sort vers Internet, et le serveur ne garde pas le texte des demandes ni des réponses.

# Obtenir une clé

1. Ouvrez [la console](${consoleUrl}) et connectez-vous avec votre Compte Congolais.
2. Onglet **API Congo GPT**, puis **Créer la clé**.
3. Copiez la clé tout de suite : elle n’est affichée qu’une fois. Elle commence par \`cgpt_\`.

Créez une clé par application. Une clé retirée cesse de fonctionner aussitôt. Ne la mettez pas dans une page web publique : gardez-la sur votre serveur.

L’administrateur du serveur peut aussi créer une clé sans compte : \`./congo ia cle creer "Nom"\`.

# Premier appel

\`\`\`sh
curl ${base}/chat/completions \\
  --cacert CongoNet-CA.crt \\
  -H "Authorization: Bearer VOTRE_CLÉ" \\
  -H "Content-Type: application/json" \\
  -d '{
    "model": "congo-gpt",
    "messages": [
      {"role": "system", "content": "Tu réponds en une phrase."},
      {"role": "user", "content": "Quelle est la capitale de la RDC ?"}
    ]
  }'
\`\`\`

Réponse :

\`\`\`json
{
  "id": "chatcmpl-3f1c…",
  "object": "chat.completion",
  "model": "congo-gpt",
  "choices": [
    {
      "index": 0,
      "message": {"role": "assistant", "content": "La capitale de la RDC est Kinshasa."},
      "finish_reason": "stop"
    }
  ],
  "usage": {"prompt_tokens": 31, "completion_tokens": 11, "total_tokens": 42}
}
\`\`\`

# Python

Sans rien installer, avec la bibliothèque standard :

\`\`\`python
import json, ssl, urllib.request

demande = urllib.request.Request(
    "${base}/chat/completions",
    data=json.dumps({
        "model": "congo-gpt",
        "messages": [{"role": "user", "content": "Donne trois idées de noms pour une boulangerie."}],
    }).encode(),
    headers={"Authorization": "Bearer VOTRE_CLÉ", "Content-Type": "application/json"},
)
confiance = ssl.create_default_context(cafile="CongoNet-CA.crt")
with urllib.request.urlopen(demande, context=confiance) as reponse:
    resultat = json.load(reponse)
print(resultat["choices"][0]["message"]["content"])
\`\`\`

Avec la bibliothèque \`openai\` (\`pip install openai\`), seules l’adresse et la clé changent :

\`\`\`python
import ssl
from openai import OpenAI, DefaultHttpx2Client

confiance = ssl.create_default_context(cafile="CongoNet-CA.crt")
client = OpenAI(
    base_url="${base}",
    api_key="VOTRE_CLÉ",
    http_client=DefaultHttpx2Client(verify=confiance),
)
flux = client.chat.completions.create(
    model="congo-gpt",
    messages=[{"role": "user", "content": "Explique la photosynthèse simplement."}],
    stream=True,
)
for morceau in flux:
    if morceau.choices and morceau.choices[0].delta.content:
        print(morceau.choices[0].delta.content, end="", flush=True)
\`\`\`

Sur une version plus ancienne de cette bibliothèque, \`DefaultHttpx2Client\` s’appelle \`DefaultHttpxClient\`.

# JavaScript

Réponse en flux, mot à mot, avec \`fetch\` (Node.js 18 et plus, ou navigateur) :

\`\`\`js
const reponse = await fetch("${base}/chat/completions", {
  method: "POST",
  headers: { "Authorization": "Bearer VOTRE_CLÉ", "Content-Type": "application/json" },
  body: JSON.stringify({
    model: "congo-gpt",
    stream: true,
    messages: [{ role: "user", content: "Écris un slogan pour un taxi-moto." }],
  }),
});
const lecteur = reponse.body.getReader();
const decodeur = new TextDecoder();
let reste = "";
for (;;) {
  const { value, done } = await lecteur.read();
  if (done) break;
  reste += decodeur.decode(value, { stream: true });
  const lignes = reste.split("\\n");
  reste = lignes.pop();
  for (const ligne of lignes) {
    if (!ligne.startsWith("data: ") || ligne === "data: [DONE]") continue;
    const morceau = JSON.parse(ligne.slice(6));
    process.stdout.write(morceau.choices[0]?.delta?.content || "");
  }
}
\`\`\`

Avec Node.js, lancez le programme ainsi pour qu’il fasse confiance au réseau : \`NODE_EXTRA_CA_CERTS=CongoNet-CA.crt node programme.js\`. Dans un navigateur où le certificat CongoNet est installé, rien de plus n’est nécessaire (remplacez \`process.stdout.write\` par votre affichage).

# Référence

## POST /v1/chat/completions

| Champ | Type | Rôle |
| --- | --- | --- |
| \`messages\` | liste, obligatoire | Messages \`{"role", "content"}\`. Rôles : \`system\`, \`user\`, \`assistant\`. Le dernier est un \`user\`. |
| \`model\` | texte | \`congo-gpt\` (valeur par défaut). |
| \`stream\` | booléen | \`true\` : réponse en flux (\`text/event-stream\`). Défaut : \`false\`. |
| \`max_tokens\` | entier | Longueur maximale de la réponse, en jetons. Défaut 512, maximum 2048. |
| \`temperature\` | nombre, 0 à 2 | Variété des réponses. Défaut 0,7. |
| \`top_p\` | nombre, 0 à 1 | Autre réglage de variété. Défaut 0,8. |
| \`stop\` | texte ou liste | Jusqu’à 4 textes qui arrêtent la réponse. |
| \`seed\` | entier | Même graine et mêmes réglages : même réponse. |
| \`presence_penalty\`, \`frequency_penalty\` | nombre, -2 à 2 | Limitent les répétitions. |
| \`think\` | booléen | Propre à Congo GPT. \`true\` : le modèle raisonne d’abord ; plus lent, souvent plus juste. Le raisonnement arrive dans \`reasoning_content\`. |
| \`stream_options\` | objet | \`{"include_usage": true}\` : le flux se termine par le décompte des jetons. |

Le message \`system\` est le vôtre : l’API n’ajoute aucune consigne. Sans lui, le modèle répond librement.

## Réponse en flux

Chaque ligne \`data:\` porte un morceau ; la dernière est \`data: [DONE]\`.

\`\`\`text
data: {"id":"chatcmpl-…","object":"chat.completion.chunk","model":"congo-gpt","choices":[{"index":0,"delta":{"role":"assistant","content":""},"finish_reason":null}]}

data: {"id":"chatcmpl-…","object":"chat.completion.chunk","model":"congo-gpt","choices":[{"index":0,"delta":{"content":"Bon"},"finish_reason":null}]}

data: {"id":"chatcmpl-…","object":"chat.completion.chunk","model":"congo-gpt","choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}

data: [DONE]
\`\`\`

\`finish_reason\` vaut \`stop\` (réponse terminée) ou \`length\` (coupée par \`max_tokens\`).

## GET /v1/models

Rend la liste des modèles : un seul, \`congo-gpt\`, avec sa mémoire de travail (\`context_window\`) et sa longueur maximale de réponse.

# Erreurs

Toute erreur a la même forme : \`{"error": {"message": "…", "type": "…", "code": "…"}}\`.

| Code HTTP | \`code\` | Cause |
| --- | --- | --- |
| 400 | \`invalid_messages\`, \`invalid_role\`… | Demande mal formée : le message dit quoi corriger. |
| 400 | \`context_length_exceeded\` | Demande trop longue pour le modèle. |
| 401 | \`missing_api_key\`, \`invalid_api_key\` | Clé absente, inconnue ou retirée. |
| 404 | \`model_not_found\`, \`not_found\` | Modèle ou adresse inconnus. |
| 429 | \`rate_limit_exceeded\` | Trop d’appels avec cette clé : attendez (\`Retry-After\`). |
| 503 | \`engine_unavailable\`, \`engine_error\` | Le modèle démarre, ou trop de demandes attendent. |

# Limites

- **Débit** : 60 appels par 5 minutes et par clé.
- **Mémoire de travail** : 4 096 jetons, demande et réponse comprises (environ 2 500 mots).
- **Une réponse à la fois** sur un petit serveur : les appels suivants attendent leur tour, puis reçoivent 503 si la file est pleine.
- **Petit modèle** (Qwen3 0.6B) : rapide, mais il se trompe sur les faits et les chiffres. Vérifiez ce qu’il affirme, et guidez-le avec un message \`system\` précis.
- **Texte seulement** : pas d’images, pas d’appel d’outils (\`tools\`), une seule réponse par appel.

# Joindre le serveur

Votre machine doit connaître le réseau CongoNet :

1. **Nom** : réglez son DNS sur l’adresse du serveur${server ? ' (`' + server + '`)' : ''}, pour que \`gpt.congo.cd\` soit trouvé.
2. **Certificat** : téléchargez \`CongoNet-CA.crt\` sur \`http://${server || 'ADRESSE-DU-SERVEUR'}/CongoNet-CA.crt\` et donnez-le à votre programme, comme dans les exemples.

Sans toucher au DNS, \`curl\` sait viser le serveur directement : ajoutez \`--resolve gpt.congo.cd:443:${server || 'ADRESSE-DU-SERVEUR'}\`.

# Essayer

Collez une clé et envoyez une demande : elle part de cette page vers \`${base}/chat/completions\`. La clé reste dans cette page, elle n’est gardée nulle part.
`;

  // ------------------------------------------------------------------ essai en direct
  function playground() {
    const key = el('input', { type: 'password', autocomplete: 'off', spellcheck: 'false', placeholder: 'cgpt_…' });
    const system = el('input', { type: 'text', maxlength: 500, placeholder: 'Facultatif. Exemple : Tu réponds en une phrase.' });
    const prompt = el('textarea', { maxlength: 4000 });
    prompt.value = 'Donne trois conseils pour bien réviser un examen.';
    const stream = el('input', { type: 'checkbox' });
    stream.checked = true;
    const think = el('input', { type: 'checkbox' });
    const send = el('button', { type: 'button', class: 'try-send', text: 'Envoyer' });
    const out = el('div', { class: 'try-out md' });
    const note = el('p', { class: 'try-note' });
    const say = (text, bad) => { note.textContent = text; note.classList.toggle('bad', Boolean(bad)); };
    let running = null;

    async function run() {
      if (running) { running.abort(); return; }
      if (!key.value.trim()) { say('Collez d’abord une clé (elle commence par cgpt_).', true); key.focus(); return; }
      if (!prompt.value.trim()) { say('Écrivez un message.', true); prompt.focus(); return; }
      const messages = [];
      if (system.value.trim()) messages.push({ role: 'system', content: system.value.trim() });
      messages.push({ role: 'user', content: prompt.value.trim() });
      running = new AbortController();
      send.textContent = 'Arrêter';
      out.replaceChildren();
      say('Envoi…');
      const started = performance.now();
      let text = '', first = 0, usage = null;
      try {
        const response = await fetch('/v1/chat/completions', {
          method: 'POST', signal: running.signal,
          headers: { 'Authorization': 'Bearer ' + key.value.trim(), 'Content-Type': 'application/json' },
          body: JSON.stringify({ model: 'congo-gpt', messages, stream: stream.checked, think: think.checked, stream_options: { include_usage: true } }),
        });
        if (!response.ok) {
          const failure = await response.json().catch(() => ({}));
          throw new Error((failure.error && failure.error.message) || 'Erreur ' + response.status);
        }
        if (!stream.checked) {
          const result = await response.json();
          text = result.choices[0].message.content;
          usage = result.usage;
          M.render(out, text);
        } else {
          const reader = response.body.getReader();
          const decoder = new TextDecoder();
          let rest = '';
          for (;;) {
            const { value, done } = await reader.read();
            if (done) break;
            rest += decoder.decode(value, { stream: true });
            const lines = rest.split('\n');
            rest = lines.pop();
            for (const line of lines) {
              if (!line.startsWith('data: ') || line === 'data: [DONE]') continue;
              const chunk = JSON.parse(line.slice(6));
              if (chunk.error) throw new Error(chunk.error.message);
              if (chunk.usage) usage = chunk.usage;
              const piece = chunk.choices && chunk.choices[0] && chunk.choices[0].delta && chunk.choices[0].delta.content;
              if (piece) { first = first || performance.now(); text += piece; M.render(out, text); }
            }
          }
        }
        const seconds = ((performance.now() - started) / 1000).toFixed(1);
        say('Terminé en ' + seconds + ' s' + (first ? ', premier mot après ' + Math.round(first - started) + ' ms' : '')
          + (usage ? ' — ' + usage.prompt_tokens + ' jetons lus, ' + usage.completion_tokens + ' écrits.' : '.'));
      } catch (error) {
        if (error.name === 'AbortError') say('Arrêté.');
        else say(error.message || 'Appel impossible.', true);
      } finally {
        running = null;
        send.textContent = 'Envoyer';
      }
    }
    send.addEventListener('click', run);
    prompt.addEventListener('keydown', event => { if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) run(); });
    return el('div', { class: 'try' },
      el('label', {}, el('span', { text: 'Clé' }), key),
      el('label', {}, el('span', { text: 'Consigne (message system)' }), system),
      el('label', {}, el('span', { text: 'Message' }), prompt),
      el('div', { class: 'try-row' },
        el('label', {}, stream, el('span', { text: 'En flux' })),
        el('label', {}, think, el('span', { text: 'Réflexion' })),
        send),
      out, note);
  }

  // ------------------------------------------------------------------ mise en page
  function build(server) {
    const doc = document.getElementById('doc');
    M.render(doc, guide(server));
    doc.append(playground());
    const nav = document.getElementById('nav');
    const links = [];
    doc.querySelectorAll('h2').forEach((title, index) => {
      title.id = 'partie-' + (index + 1);
      const link = el('a', { href: '#' + title.id, text: index ? title.textContent : 'Présentation' });
      links.push([title, link]);
      nav.append(link);
    });
    const mark = () => {
      let current = links[0];
      for (const pair of links) if (pair[0].getBoundingClientRect().top < 120) current = pair;
      for (const pair of links) pair[1].classList.toggle('on', pair === current);
    };
    addEventListener('scroll', mark, { passive: true });
    mark();
    if (location.hash) { const target = document.getElementById(location.hash.slice(1)); if (target) target.scrollIntoView(); }
  }

  fetch('/api/health').then(response => response.json()).then(data => build(data.address || ''), () => build(''));
})();
