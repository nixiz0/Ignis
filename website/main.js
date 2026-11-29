/* Ignis website: language (browser default, saved choice), menu, copy buttons, reveal on scroll. No dependencies. */
(function () {
  "use strict";
  var root = document.documentElement;
  root.classList.add("js");

  /* English lives in the HTML; French is here, under the same keys. */
  var FR = {
    "meta.title": "Ignis — le meilleur modèle d'IA local pour votre PC, mesuré",
    "meta.desc": "Votre agent de code trouve, installe et teste les modèles d'IA open source sur votre propre machine, puis garde le meilleur. Des mesures, pas des opinions.",
    "skip": "Aller au contenu",
    "nav.how": "Comment ça marche",
    "nav.measures": "Ce qui est mesuré",
    "nav.start": "Démarrer",
    "nav.faq": "FAQ",
    "hero.motto": "le feu éprouve l'or",
    "hero.title": "La meilleure IA locale <em>pour votre PC</em>. Mesurée, pas devinée.",
    "hero.lead": "Votre agent de code (Claude Code, Codex, Gemini CLI…) trouve les modèles open source les plus récents, vérifie ce qui tient dans votre machine, les teste sur <b>votre</b> matériel dans <b>votre</b> appli, et garde le meilleur.",
    "hero.cta": "Démarrer",
    "hero.gh": "Voir sur GitHub",
    "hero.note": "Gratuit et open source · tourne sur votre machine · rien n'est téléchargé ni supprimé sans votre oui",
    "chat.example": "exemple",
    "chat.1": "Je veux un ChatGPT privé sur ce portable pour mes emails et mes PDF.",
    "chat.2": "RTX 4070 · 8 Go de mémoire graphique · 32 Go de RAM. Je propose 4 configurations à tester : 19 Go à télécharger, environ 1 h 30. J'y vais ?",
    "chat.3": "Vas-y.",
    "chat.4": "<span class=\"star\">✦</span> Gagnant : le modèle A, réflexion off. Aussi bon que réflexion on pour vos tâches, et 5× plus rapide. Prêt sur votre bureau ; le reste est supprimé.",
    "stats.q": "questions originales",
    "stats.c": "catégories de tâches",
    "stats.a": "applis : llama.cpp, Ollama, LM Studio",
    "stats.d": "téléchargement sans votre oui",
    "why.h": "Pourquoi Ignis ?",
    "why.1h": "Les classements ne testent pas votre PC",
    "why.1p": "Un modèle qui brille sur un GPU de data center peut ramer ou ne pas tenir sur le vôtre. Ignis vérifie avant de télécharger, y compris la quantité de texte qu'il peut lire d'un coup à pleine vitesse, puis mesure.",
    "why.2h": "Les réglages changent tout",
    "why.2p": "La « réflexion » vaut-elle l'attente ? Un fichier plus léger perd-il quelque chose sur <i>vos</i> tâches ? Ignis répond avec des chiffres et des marges honnêtes.",
    "why.3h": "De nouveaux modèles chaque mois",
    "why.3p": "L'agent cherche ce qui vient de sortir et le compare à ce que vous utilisez déjà. Revenez le mois prochain, comparez à nouveau.",
    "how.h": "Comment ça marche",
    "how.sub": "Vous parlez, l'agent fait le travail, vous décidez. Une première session prend une heure ou plus, surtout des téléchargements et des tests qui tournent seuls.",
    "role": "Votre rôle",
    "how.1h": "Discuter",
    "how.1p": "Pour quoi faire, qualité ou vitesse, quelle appli. L'agent lit votre carte graphique, votre mémoire et votre disque.",
    "how.1r": "répondre",
    "how.2h": "Proposer",
    "how.2p": "Les modèles les plus récents, les vrais fichiers, la place vérifiée à distance. 2 à 6 configurations, avec tailles et durée.",
    "how.2r": "valider",
    "how.3h": "Tester",
    "how.3p": "Chaque configuration répond 3 fois à chaque question dans l'appli que vous avez choisie ; le score est la moyenne. La progression est affichée.",
    "how.3r": "attendre",
    "how.4h": "Garder",
    "how.4p": "Un rapport visuel expliqué simplement. Le gagnant prêt à l'emploi, le reste supprimé.",
    "how.4r": "choisir",
    "how.mem": "<b>La prochaine fois, il se souvient.</b> Vos besoins, votre machine, les mesures et vos choix sont gardés sur votre ordinateur, jamais envoyés. Revenez le mois prochain, avec n'importe quel agent : <i>« Vous avez testé ces modèles le 28 novembre. Trois plus récents sont sortis et votre pilote a changé. On compare ? »</i>",
    "rep.h": "Un rapport qui répond à vos questions",
    "rep.1": "<b>Quel modèle ?</b> Score, vitesse et taille côte à côte, par catégorie.",
    "rep.2": "<b>Réflexion ou pas ?</b> Mesuré sur le même modèle, avec les mêmes questions.",
    "rep.3": "<b>Quelle quantization ?</b> Ce qu'un fichier plus léger coûte sur vos tâches, et ce qu'il fait gagner.",
    "rep.4": "<b>Vrai écart ou hasard ?</b> Des marges à 95 % ; « pas de différence mesurable » quand c'est la vérité.",
    "rep.alt": "Un rapport Ignis : modèles comparés par tâche, avec vitesse et marges de confiance",
    "rep.cap": "Exemple de rapport, données illustratives.",
    "m.h": "Ce qui est mesuré",
    "m.sub": "Des questions originales, absentes des jeux de données publics (donc pas apprises par cœur), notées par des programmes : le code est exécuté, le SQL lancé, le JSON comparé champ par champ.",
    "m.code": "Code", "m.code.g": "tests exécutés",
    "m.data": "Données &amp; SQL", "m.data.g": "lignes comparées",
    "m.tools": "Outils &amp; agents", "m.tools.g": "environnement scripté",
    "m.instr": "Consignes", "m.instr.g": "contraintes vérifiées",
    "m.extr": "Extraction", "m.extr.g": "champ par champ",
    "m.sum": "Résumés", "m.sum.g": "faits, rien d'inventé",
    "m.reas": "Raisonnement", "m.reas.g": "réponse exacte",
    "m.know": "Connaissances", "m.know.g": "et « ça n'existe pas »",
    "m.long": "Longs documents", "m.long.g": "~10 pages",
    "m.lang": "Langues", "m.lang.g": "FR · ES · DE · IT",
    "m.write": "Rédaction", "m.write.g": "notée à l'aveugle, à part",
    "m.not": "<b>Non mesuré :</b> les chaînes PDF/RAG, les images, le code à l'échelle d'un projet entier, les documents bien plus longs que ~10 pages. L'agent vous le dit quand votre besoin tombe là.",
    "apps.h": "Testé sur l'appli que vous utiliserez",
    "apps.sub": "Vitesse, réglages par défaut et outils changent d'une appli à l'autre. L'agent vous explique le choix, puis mesure celle que vous prenez.",
    "apps.l": "Le moteur sur lequel les autres sont construits. Le plus rapide, tous les réglages. Ignis l'installe et le pilote.",
    "apps.o": "Un petit service en arrière-plan. Simple au quotidien ; se branche à Open WebUI, AnythingLLM, n8n…",
    "apps.s": "Une appli de bureau avec des fenêtres. Pour ceux qui préfèrent cliquer plutôt que taper.",
    "s.h": "Démarrer en trois étapes",
    "s.1h": "Installer uv",
    "s.1p": "Il récupère Python tout seul.",
    "s.2h": "Récupérer Ignis",
    "s.2p": "L'autotest prouve que chaque question et sa correction fonctionnent sur votre machine.",
    "s.3h": "Parler à votre agent",
    "s.3p": "Lancez Claude Code, Codex, Gemini CLI, OpenCode ou Cursor <b>dans ce dossier</b>. Il charge ses instructions tout seul. Puis dites simplement ce que vous voulez :",
    "s.3q": "« Le meilleur modèle local pour coder avec des outils sur mon PC. J'ai l'après-midi. »",
    "copy": "Copier",
    "copied": "Copié",
    "safe.h": "Sûr par conception",
    "safe.1": "<b>Sur votre machine.</b> Modèles, tests et notes restent en local. Ignis ne se connecte qu'à Hugging Face et GitHub pour télécharger.",
    "safe.2": "<b>Vous décidez.</b> Chaque installation, gros téléchargement et suppression est demandé avant, avec tailles et durée.",
    "safe.3": "<b>Nettoyage prudent.</b> Ignis ne supprime que les fichiers qu'il a téléchargés dans son propre dossier, après un essai à blanc.",
    "safe.4": "<b>Votre système, intact.</b> Il ne change jamais les réglages système et n'arrête jamais un programme qu'il n'a pas lancé.",
    "faq.h": "Questions",
    "faq.1q": "Faut-il savoir coder ?",
    "faq.1a": "Non. Vous parlez à l'agent normalement ; il lance les commandes et explique chaque terme technique.",
    "faq.2q": "Combien ça coûte ?",
    "faq.2a": "Ignis et les modèles sont gratuits. Il vous faut un agent de code ; la plupart ont une offre gratuite ou utilisent un abonnement que vous avez peut-être déjà.",
    "faq.3q": "Quels ordinateurs ?",
    "faq.3a": "Windows, Linux et macOS. Testé de bout en bout sous Windows avec une carte NVIDIA (llama.cpp, Ollama, LM Studio) et sous Linux sans carte graphique. AMD, Intel et Apple sont détectés ; vos retours sont les bienvenus.",
    "faq.4q": "Mes documents quittent-ils mon PC ?",
    "faq.4a": "Les modèles tournent en local. Mais votre conversation avec l'agent part chez son fournisseur : n'y collez pas de documents confidentiels. Testez vos propres documents dans votre appli, une fois l'installation finie.",
    "faq.5q": "Ce sera aussi bon que ChatGPT ?",
    "faq.5a": "Sur un PC ordinaire, un modèle local est plus petit. Ignis trouve le meilleur pour <i>votre</i> machine et <i>vos</i> tâches, et vous montre exactement où il se situe.",
    "faq.6q": "Que garde-t-il sur moi ?",
    "faq.6a": "Seulement ce qui sert la prochaine fois : vos besoins, votre matériel, les résultats des tests et vos choix, dans de simples fichiers du dossier <code>my-data/</code> sur votre ordinateur. Jamais de mot de passe ni vos documents. Lisez-les, modifiez-les ou supprimez-les quand vous voulez.",
    "faq.7q": "Comment le désinstaller ?",
    "faq.7a": "Demandez-le à votre agent (« désinstalle Ignis », ou <code>/ignis-uninstall</code> dans Claude Code). Il liste tout ce qu'Ignis a mis sur votre ordinateur avec la taille, et vous choisissez ce qui reste : le modèle que vous avez aimé (il continue de marcher sans Ignis), vos notes, uv et son Python, ou rien du tout. Rien n'est supprimé sans votre accord.",
    "foot.method": "Méthodologie",
    "foot.lic": "licence MIT",
    "foot.by": "par"
  };

  var EN = {};
  var nodes = document.querySelectorAll("[data-i18n]");
  var alts = document.querySelectorAll("[data-i18n-alt]");
  var metaDesc = document.querySelector('meta[name="description"]');
  nodes.forEach(function (el) { EN[el.getAttribute("data-i18n")] = el.innerHTML; });
  alts.forEach(function (el) { EN[el.getAttribute("data-i18n-alt")] = el.getAttribute("alt"); });
  EN["meta.title"] = document.title;
  EN["meta.desc"] = metaDesc ? metaDesc.getAttribute("content") : "";
  EN["copied"] = "Copied";

  var lang = root.lang === "fr" ? "fr" : "en";
  function t(key) { var d = lang === "fr" ? FR : EN; return d[key] != null ? d[key] : EN[key]; }

  function apply(next, save) {
    lang = next;
    root.lang = next;
    nodes.forEach(function (el) { el.innerHTML = t(el.getAttribute("data-i18n")); });
    alts.forEach(function (el) { el.setAttribute("alt", t(el.getAttribute("data-i18n-alt"))); });
    document.title = t("meta.title");
    if (metaDesc) metaDesc.setAttribute("content", t("meta.desc"));
    document.querySelectorAll(".lang button").forEach(function (b) {
      b.setAttribute("aria-pressed", b.getAttribute("data-lang") === next ? "true" : "false");
    });
    if (save) { try { localStorage.setItem("ignis-lang", next); } catch (e) {} }
    root.classList.remove("i18n-pending");
  }
  document.querySelectorAll(".lang button").forEach(function (b) {
    b.addEventListener("click", function () { apply(b.getAttribute("data-lang"), true); });
  });
  apply(lang, false);

  /* Mobile menu */
  var burger = document.querySelector(".burger");
  var links = document.getElementById("links");
  function menu(open) { links.classList.toggle("open", open); burger.setAttribute("aria-expanded", open ? "true" : "false"); }
  burger.addEventListener("click", function () { menu(!links.classList.contains("open")); });
  links.addEventListener("click", function (e) { if (e.target.tagName === "A") menu(false); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") menu(false); });

  /* Copy buttons */
  document.querySelectorAll(".copy").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var text = btn.parentNode.querySelector("code").textContent;
      var done = function () {
        btn.textContent = t("copied"); btn.classList.add("done");
        setTimeout(function () { btn.textContent = t("copy"); btn.classList.remove("done"); }, 1600);
      };
      if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(text).then(done, function () {});
      } else {
        var ta = document.createElement("textarea");
        ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0";
        document.body.appendChild(ta); ta.select();
        try { document.execCommand("copy"); done(); } catch (e) {}
        document.body.removeChild(ta);
      }
    });
  });

  /* Reveal on scroll: sections and the example chat */
  var targets = document.querySelectorAll(".block, .stats, .chat");
  targets.forEach(function (el) { if (!el.classList.contains("chat")) el.classList.add("reveal"); });
  if ("IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (en.isIntersecting) { en.target.classList.add("on"); io.unobserve(en.target); }
      });
    }, { threshold: 0.12, rootMargin: "0px 0px -40px 0px" });
    targets.forEach(function (el) { io.observe(el); });
  } else {
    targets.forEach(function (el) { el.classList.add("on"); });
  }
})();
