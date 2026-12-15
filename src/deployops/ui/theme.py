"""Présentation de l'IHM : base PawCare, palette plus tech.

Structure PawCare (Nunito, cartes blanches de 18 px, badges et CTA orange en
pilule, bandeau en biais avec tuile inclinée), recolorée : bleu nuit pour la
structure, bleu #2563EB pour l'action, sarcelle pour la réussite. Valeurs
techniques en JetBrains Mono. Icônes Lucide (licence ISC) ; logo : icône
« cube-focus » de Phosphor Icons (licence MIT, phosphoricons.com) ;
illustration du bandeau : « server-cluster » d'unDraw (undraw.co).

Tout texte qui vient de l'agent, du LLM ou du cluster est échappé avec
`html.escape` avant d'être inséré dans du HTML : un nom de fichier ou un
résumé généré ne doit jamais pouvoir injecter de balise dans la page.
"""

from __future__ import annotations

import base64
from html import escape
from pathlib import Path
from typing import Any, Iterable

ASSETS = Path(__file__).parent / "assets"

# Les 8 étapes du pipeline (cf. rapport, figure 4) et les nœuds du graphe
# LangGraph qui les composent.
PIPELINE: list[tuple[str, tuple[str, ...]]] = [
    ("Soumission", ("extract",)),
    ("Analyse", ("analyze",)),
    ("Données", ("store_assets",)),
    ("Génération", ("plan", "generate")),
    ("Dry-run", ("dry_run",)),
    ("Validation", ("human_review",)),
    ("Déploiement", ("build_images", "apply", "observe", "diagnose", "prepare_repair")),
    ("Rapport", ("success_report", "failure_report", "blocked")),
]

BLUE = "#2563EB"
WHITE = "#FFFFFF"
MUTED = "#6B7280"

# Icônes Lucide (https://lucide.dev, licence ISC), tracés repris tels quels.
_ICONS = {
    "rocket": '<path d="M4.5 16.5c-1.5 1.26-2 5-2 5s3.74-.5 5-2c.71-.84.7-2.13-.09-2.91a2.18 2.18 0 0 0-2.91-.09z"/><path d="m12 15-3-3a22 22 0 0 1 2-3.95A12.88 12.88 0 0 1 22 2c0 2.72-.78 7.5-6 11a22.35 22.35 0 0 1-4 2z"/><path d="M9 12H4s.55-3.03 2-4c1.62-1.08 5 0 5 0"/><path d="M12 15v5s3.03-.55 4-2c1.08-1.62 0-5 0-5"/>',
    "upload": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" x2="12" y1="3" y2="15"/>',
    "clipboard": '<rect width="8" height="4" x="8" y="2" rx="1" ry="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><path d="m9 14 2 2 4-4"/>',
    "activity": '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
    "file": '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M10 9H8"/><path d="M16 13H8"/><path d="M16 17H8"/>',
    "shield": '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/>',
    "package": '<path d="m7.5 4.27 9 5.15"/><path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/>',
    "database": '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5V19A9 3 0 0 0 21 19V5"/><path d="M3 12A9 3 0 0 0 21 12"/>',
    "server": '<rect width="20" height="8" x="2" y="2" rx="2" ry="2"/><rect width="20" height="8" x="2" y="14" rx="2" ry="2"/><line x1="6" x2="6.01" y1="6" y2="6"/><line x1="6" x2="6.01" y1="18" y2="18"/>',
    "workflow": '<rect width="8" height="8" x="3" y="3" rx="2"/><path d="M7 11v4a2 2 0 0 0 2 2h4"/><rect width="8" height="8" x="13" y="13" rx="2"/>',
    "terminal": '<polyline points="4 17 10 11 4 5"/><line x1="12" x2="20" y1="19" y2="19"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "x": '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    "alert": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
    "info": '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
}


def icon(name: str, size: int = 20, color: str = BLUE) -> str:
    """Icône Lucide en <img> (data URI) : st.html retire les balises <svg>."""

    paths = _ICONS.get(name, _ICONS["info"])
    safe_color = color if color.startswith("#") and len(color) in (4, 7) else BLUE
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 24 24" fill="none" stroke="{safe_color}" stroke-width="2" '
        f'stroke-linecap="round" stroke-linejoin="round">{paths}</svg>'
    )
    data = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return (
        f'<img class="ui-icon" src="data:image/svg+xml;base64,{data}" '
        f'width="{size}" height="{size}" alt="">'
    )


def illustration(name: str) -> str:
    """Illustration unDraw (undraw.co, licence libre) intégrée en base64."""

    path = ASSETS / name
    if not path.is_file():
        return ""
    mime = "image/svg+xml" if path.suffix == ".svg" else "image/png"
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f'<img src="data:{mime};base64,{data}" alt="">'


def brand_mark(size: int = 22) -> str:
    """Logo de la barre du haut : « cube-focus » (Phosphor, duotone) en blanc."""

    path = ASSETS / "icons" / "cube-focus-duotone.svg"
    if not path.is_file():
        return icon("rocket", size, WHITE)
    svg = path.read_text(encoding="utf-8").replace("currentColor", WHITE)
    data = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f'<img class="ui-icon" src="data:image/svg+xml;base64,{data}" width="{size}" height="{size}" alt="">'


CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Nunito:wght@400;500;600;700;800;900&family=JetBrains+Mono:wght@400;500;600&display=swap');

/* Base PawCare (Nunito, cartes 18 px, pilules, CTA orange), palette plus tech */
:root {
  --night: #0F1B2D;        /* bandeau et barre du haut (remplace le vert PawCare) */
  --night-2: #16263F;
  --blue: #2563EB;         /* action principale */
  --blue-light: #60A5FA;
  --teal: #0F9D8A;         /* réussite */
  --orange-cta: #F4A261;   /* CTA PawCare conservé */
  --orange-cta-hover: #e8935a;
  --bg: #F3F6FA;
  --text: #1a1a1a;
  --text-gray: #6B7280;
  --mono: 'JetBrains Mono', Consolas, monospace;
}

html, body, .stApp, button, input, textarea, select, p, label, span, div { font-family: 'Nunito', sans-serif; }
code, pre, code *, pre *, .mono { font-family: var(--mono) !important; }
.stApp { background: var(--bg); color: var(--text); }

[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"],
[data-testid="stHeader"], [data-testid="stToolbar"] { display: none !important; }
.block-container { padding-top: 64px !important; padding-bottom: 64px; max-width: 1240px; }

/* ── Barre du haut (navbar PawCare, couleur nuit) ── */
.ui-top { position: fixed; top: 0; left: 0; right: 0; height: 64px; z-index: 999990;
  background: var(--night); box-shadow: 0 2px 12px rgba(0,0,0,0.15); }
.ui-top__inner { max-width: 1240px; margin: 0 auto; height: 100%; padding: 0 24px;
  display: flex; align-items: center; justify-content: space-between; }
.ui-brand { display: flex; align-items: center; gap: 10px; font-weight: 800; color: white; font-size: 1.15rem; letter-spacing: -0.02em; }
.ui-brand__mark { width: 38px; height: 38px; border-radius: 11px; background: var(--blue);
  display: flex; align-items: center; justify-content: center; }
.ui-brand__path { font-family: var(--mono); font-size: 0.78rem; color: rgba(255,255,255,0.45); font-weight: 400; letter-spacing: 0; }
.ui-top__right { display: flex; align-items: center; gap: 8px; }
.ui-status { display: flex; align-items: center; gap: 7px; font-family: var(--mono); font-size: 0.76rem;
  color: rgba(255,255,255,0.88); padding: 6px 12px; border-radius: 999px; background: rgba(255,255,255,0.08); }
.ui-status:last-child { background: var(--orange-cta); color: white; font-weight: 600; }
.ui-dot { width: 7px; height: 7px; border-radius: 50%; background: #94A3B8; }
.ui-dot.ok { background: #34D399; } .ui-dot.warn { background: #FBBF24; } .ui-dot.run { background: white; }

/* ── Bandeau : biais et tuile inclinée de PawCare, fond nuit + grille ── */
.ui-hero { position: relative; overflow: hidden; color: white; padding: 40px 24px 96px;
  width: 100vw; margin-left: calc(50% - 50vw); margin-bottom: -40px;
  clip-path: polygon(0 0, 100% 0, 100% 88%, 0 100%);
  background-color: var(--night);
  background-image: radial-gradient(rgba(255,255,255,0.09) 1px, transparent 1px); background-size: 20px 20px; }
.ui-hero__grid { max-width: 1192px; margin: 0 auto; display: grid; grid-template-columns: 1fr 200px; gap: 32px; align-items: center; }
.ui-hero__kicker { font-family: var(--mono); font-size: 0.8rem; color: var(--blue-light); }
.ui-hero__title { font-size: 3.4rem; font-weight: 900; letter-spacing: -0.045em; line-height: 1; margin: 10px 0 12px; color: white; }
.ui-hero__sub { color: rgba(255,255,255,0.6); font-size: 0.98rem; max-width: 58ch; margin-bottom: 24px; }
.ui-metrics { display: flex; gap: 22px; }
.ui-metric__v { font-family: var(--mono); font-size: 1.7rem; font-weight: 600; line-height: 1; color: white; }
.ui-metric__k { font-size: 0.65rem; color: rgba(255,255,255,0.45); text-transform: uppercase; letter-spacing: 0.08em; font-weight: 700; margin-top: 4px; }
.ui-hero__deco { width: 100%; aspect-ratio: 1; background: #BFDBFE; border-radius: 32px; overflow: hidden;
  transform: rotate(8deg); box-shadow: 0 12px 40px rgba(0,0,0,0.3); }
.ui-hero__deco img { width: 100%; height: 100%; object-fit: contain; padding: 18px; box-sizing: border-box; mix-blend-mode: multiply; }

/* ── Rail de gauche : cartes PawCare ── */
.ui-rail { background: white; border-radius: 18px; padding: 18px 20px; margin-bottom: 14px;
  box-shadow: 0 2px 16px rgba(0,0,0,0.06); border: 1px solid #eef0f4; position: relative; z-index: 2; }
.ui-rail__title { font-size: 0.68rem; text-transform: uppercase; letter-spacing: 0.1em; color: #9ca3af; font-weight: 800; margin-bottom: 12px; }
.ui-steps { list-style: none; margin: 0; padding: 0; }
.ui-step { display: flex; gap: 12px; align-items: flex-start; position: relative; padding-bottom: 12px; }
.ui-step:last-child { padding-bottom: 0; }
.ui-step:not(:last-child)::before { content: ""; position: absolute; left: 13px; top: 30px; bottom: 2px;
  width: 2px; background: #e5e7eb; border-radius: 2px; }
.ui-step.done:not(:last-child)::before { background: var(--teal); }
.ui-step__dot { flex: 0 0 28px; height: 28px; border-radius: 50%; background: #f3f4f6; color: #9ca3af;
  display: flex; align-items: center; justify-content: center; font-weight: 800; font-size: 0.78rem; }
.ui-step__lbl { font-size: 0.9rem; font-weight: 700; color: #9ca3af; padding-top: 3px; }
.ui-step__state { font-family: var(--mono); font-size: 0.68rem; color: #9ca3af; }
.ui-step.done .ui-step__dot { background: var(--teal); }
.ui-step.done .ui-step__lbl { color: var(--text); }
.ui-step.current .ui-step__dot { background: var(--orange-cta); color: white; box-shadow: 0 0 0 4px #fff7ed; }
.ui-step.current .ui-step__lbl { color: var(--text); }
.ui-step.current .ui-step__state { color: #c2410c; }
.ui-step.failed .ui-step__dot { background: #dc2626; }
.ui-step.failed .ui-step__lbl { color: #991b1b; }
.ui-kv { display: flex; justify-content: space-between; align-items: center; gap: 10px; padding: 8px 0;
  border-bottom: 1px solid #f3f4f6; font-size: 0.85rem; }
.ui-kv:last-child { border-bottom: none; }
.ui-kv__k { color: var(--text-gray); font-weight: 600; display: flex; align-items: center; gap: 7px; }
.ui-kv__v { font-family: var(--mono); font-size: 0.76rem; color: var(--night); font-weight: 500; text-align: right; overflow-wrap: anywhere; }

/* ── Onglets : pilules PawCare ── */
[data-testid="stTabs"] [role="tablist"] { gap: 6px; background: white; border-radius: 14px; padding: 6px;
  box-shadow: 0 2px 16px rgba(0,0,0,0.06); border: 1px solid #eef0f4; position: relative; z-index: 2; }
[data-testid="stTab"] { font-weight: 700; color: var(--text-gray); padding: 8px 16px !important; border-radius: 9px; }
[data-testid="stTab"][aria-selected="true"], [data-testid="stTab"][data-selected] { background: var(--night); color: white !important; }
[data-testid="stTab"][aria-selected="true"] *, [data-testid="stTab"][data-selected] * { color: white !important; }

/* ── Sections ── */
.ui-section { display: flex; gap: 12px; align-items: flex-start; margin: 26px 0 16px; }
.ui-section__icon { flex: 0 0 40px; height: 40px; border-radius: 12px; background: #DBEAFE;
  display: flex; align-items: center; justify-content: center; }
.ui-section__title { font-size: 1.15rem; font-weight: 800; color: var(--night); }
.ui-section__desc { color: var(--text-gray); font-size: 0.92rem; margin-top: 2px; max-width: 70ch; }
.ui-sub { display: flex; align-items: center; gap: 7px; font-size: 1rem; font-weight: 700; color: var(--text); margin: 22px 0 10px; }

/* ── Badges PawCare ── */
.hp-badge { display: inline-block; padding: 4px 11px; border-radius: 100px; font-size: 0.74rem; font-weight: 700; letter-spacing: 0.02em; white-space: nowrap; }
.hp-badge--pending   { background: #fff7ed; color: #c2410c; border: 1px solid #fed7aa; }
.hp-badge--confirmed { background: #f0fdfa; color: #0f766e; border: 1px solid #99f6e4; }
.hp-badge--cancelled { background: #fef2f2; color: #991b1b; border: 1px solid #fecaca; }
.hp-badge--completed { background: #eff6ff; color: #1e40af; border: 1px solid #bfdbfe; }
.hp-badge--neutral   { background: #f9fafb; color: #6b7280; border: 1px solid #e5e7eb; }

/* ── Bandeaux ── */
.hp-banner { display: flex; gap: 14px; align-items: flex-start; border-radius: 18px; padding: 16px 20px; margin: 6px 0 14px; border: 1.5px solid; }
.hp-banner__icon { flex: 0 0 36px; height: 36px; border-radius: 10px; display: flex; align-items: center; justify-content: center; }
.hp-banner__title { font-weight: 800; font-size: 0.98rem; }
.hp-banner__desc { font-size: 0.88rem; color: #4b5563; margin-top: 2px; line-height: 1.5; }
.hp-banner.ok   { background: #f0fdfa; border-color: #99f6e4; } .hp-banner.ok .hp-banner__icon { background: var(--teal); } .hp-banner.ok .hp-banner__title { color: #0f766e; }
.hp-banner.warn { background: #fff7ed; border-color: #fed7aa; } .hp-banner.warn .hp-banner__icon { background: var(--orange-cta); } .hp-banner.warn .hp-banner__title { color: #c2410c; }
.hp-banner.bad  { background: #fef2f2; border-color: #fecaca; } .hp-banner.bad .hp-banner__icon { background: #dc2626; } .hp-banner.bad .hp-banner__title { color: #991b1b; }
.hp-banner.info { background: #eff6ff; border-color: #bfdbfe; } .hp-banner.info .hp-banner__icon { background: var(--blue); } .hp-banner.info .hp-banner__title { color: #1e40af; }

/* ── Chiffres clés : cartes PawCare, valeurs en mono ── */
.hp-facts { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr); gap: 12px; }
.hp-facts > div { background: white; border-radius: 18px; padding: 16px 18px; min-width: 0;
  box-shadow: 0 2px 16px rgba(0,0,0,0.06); border: 1px solid #eef0f4; }
.hp-facts .k { font-size: 0.68rem; color: #9ca3af; text-transform: uppercase; letter-spacing: 0.08em; font-weight: 800; }
.hp-facts .v { font-family: var(--mono); font-size: 1.25rem; font-weight: 600; color: var(--night); margin-top: 4px; overflow-wrap: anywhere; }
.hp-facts .v.mono { font-size: 0.84rem; font-weight: 500; }

/* ── Listes ── */
.hp-list { display: flex; flex-direction: column; gap: 8px; }
.hp-list > div { background: white; border-radius: 12px; padding: 11px 16px; border: 1px solid #eef0f4;
  box-shadow: 0 2px 10px rgba(0,0,0,0.04); font-family: var(--mono); font-size: 0.82rem; color: var(--text); }
.hp-list > div::before { content: "› "; color: var(--blue); font-weight: 600; }

/* ── État vide ── */
.hp-empty { background: white; border-radius: 18px; padding: 28px; text-align: center;
  box-shadow: 0 2px 16px rgba(0,0,0,0.06); border: 1px solid #eef0f4; }
.hp-empty__icon { width: 52px; height: 52px; margin: 0 auto 10px; border-radius: 14px; background: #DBEAFE;
  display: flex; align-items: center; justify-content: center; }
.hp-empty__text { color: var(--text-gray); font-size: 0.95rem; font-weight: 600; }
.hp-footnote { color: #9ca3af; font-size: 0.78rem; margin-top: 8px; }
.ui-icon { display: inline-block; vertical-align: middle; flex: 0 0 auto; }

/* ── Composants Streamlit ── */
.stButton > button { border-radius: 9px; font-weight: 700; font-size: 0.86rem; box-shadow: none; }
.stButton > button[kind="primary"], .st-key-refresh button, .st-key-load_audit button, .st-key-send_modification button {
  background: var(--blue) !important; border: none !important; color: white !important; }
.stButton > button[kind="primary"]:hover { opacity: 0.88; }
/* CTA orange en pilule (navbar__register de PawCare) */
.st-key-launch button, .st-key-new_session button { background-color: var(--orange-cta) !important;
  border: none !important; color: white !important; border-radius: 999px !important; padding: 9px 24px !important; }
.st-key-launch button:hover, .st-key-new_session button:hover { background-color: var(--orange-cta-hover) !important; }
.st-key-reject button { background: white !important; color: #dc2626 !important; border: 1.5px solid #fecaca !important; }
[data-testid="stVerticalBlockBorderWrapper"] { background: white !important; border-radius: 18px !important;
  box-shadow: 0 2px 16px rgba(0,0,0,0.06); border: 1px solid #eef0f4 !important; }
[data-testid="stTextAreaRootElement"], [data-testid="stTextInputRootElement"], [data-baseweb="select"] > div {
  background: white !important; border-radius: 10px !important; }
[data-testid="stFileUploaderDropzone"] { background: white; border: 2px dashed #bfdbfe; border-radius: 14px; }
[data-testid="stWidgetLabel"] p { font-weight: 600; color: #374151; font-size: 0.85rem; }
[data-testid="stExpander"] details { background: white; border-radius: 14px; border: 1px solid #eef0f4; }
[data-testid="stCode"] pre { border-radius: 12px; background: #0F1B2D !important; }
[data-testid="stCode"] pre, [data-testid="stCode"] code { color: #E2E8F0; }
</style>
"""


def css() -> str:
    return CSS


def navbar(links: list[tuple[str, str, bool]], cta: str) -> str:
    """Barre du haut. `links` : (icône, texte, état ok) ; `cta` : état de la session."""

    items = "".join(
        f'<span class="ui-status"><span class="ui-dot {"ok" if ok else "warn"}"></span>'
        f"{escape(text)}</span>"
        for _, text, ok in links
    )
    return (
        '<div class="ui-top"><div class="ui-top__inner">'
        f'<div class="ui-brand"><div class="ui-brand__mark">{brand_mark(24)}</div>'
        'DeployOps <span class="ui-brand__path">/ agent / console</span></div>'
        f'<div class="ui-top__right">{items}'
        f'<span class="ui-status"><span class="ui-dot run"></span>{escape(cta)}</span></div>'
        "</div></div>"
    )


def header(kicker: str, title: str, subtitle: str, metrics: list[tuple[Any, str]]) -> str:
    cells = "".join(
        f'<div class="ui-metric"><div class="ui-metric__v">{escape(str(v))}</div>'
        f'<div class="ui-metric__k">{escape(k)}</div></div>'
        for v, k in metrics
    )
    return (
        '<div class="ui-hero"><div class="ui-hero__grid"><div>'
        f'<div class="ui-hero__kicker">{escape(kicker)}</div>'
        f'<div class="ui-hero__title">{escape(title)}</div>'
        f'<div class="ui-hero__sub">{escape(subtitle)}</div>'
        f'<div class="ui-metrics">{cells}</div></div>'
        f'<div class="ui-hero__deco">{illustration("server-cluster.svg")}</div></div></div>'
    )


def rail_card(title: str, body: str) -> str:
    """Carte du rail de gauche ; `body` est du HTML déjà construit et échappé."""

    return f'<div class="ui-rail"><div class="ui-rail__title">{escape(title)}</div>{body}</div>'


def key_values(rows: list[tuple[str, str, str]]) -> str:
    """Lignes clé / valeur du rail. `rows` : (icône, libellé, valeur)."""

    return "".join(
        f'<div class="ui-kv"><span class="ui-kv__k">{icon(ico, 14, MUTED)}{escape(k)}</span>'
        f'<span class="ui-kv__v">{escape(v)}</span></div>'
        for ico, k, v in rows
    )


def section(number: str, title: str, description: str = "", icon_name: str = "info") -> str:
    """Titre de section. `number` est conservé pour l'API, non affiché."""

    desc = f'<div class="ui-section__desc">{escape(description)}</div>' if description else ""
    return (
        f'<div class="ui-section"><div class="ui-section__icon">{icon(icon_name, 19)}</div>'
        f'<div><div class="ui-section__title">{escape(title)}</div>{desc}</div></div>'
    )


def subheading(text: str, icon_name: str | None = None) -> str:
    ico = icon(icon_name, 15, MUTED) if icon_name else ""
    return f'<div class="ui-sub">{ico}{escape(text)}</div>'


_BADGE = {"ok": "confirmed", "warn": "pending", "bad": "cancelled", "info": "completed", "idle": "neutral"}


def tag(text: str, kind: str = "idle") -> str:
    variant = _BADGE.get(kind, "neutral")
    return f'<span class="hp-badge hp-badge--{variant}">{escape(text)}</span>'


_BANNER_ICON = {"ok": "check", "warn": "alert", "bad": "x", "info": "info"}


def banner(title: str, description: str = "", kind: str = "info") -> str:
    kind = kind if kind in _BANNER_ICON else "info"
    desc = f'<div class="hp-banner__desc">{escape(description)}</div>' if description else ""
    return (
        f'<div class="hp-banner {kind}"><div class="hp-banner__icon">{icon(_BANNER_ICON[kind], 16, WHITE)}</div>'
        f'<div><div class="hp-banner__title">{escape(title)}</div>{desc}</div></div>'
    )


def facts(items: Iterable[tuple[str, Any]], mono: bool = False) -> str:
    cls = "v mono" if mono else "v"
    cells = "".join(
        f'<div><div class="k">{escape(str(k))}</div><div class="{cls}">{escape(str(v))}</div></div>'
        for k, v in items
    )
    return f'<div class="hp-facts">{cells}</div>'


def plain_list(lines: Iterable[str]) -> str:
    rows = "".join(f"<div>{escape(str(line))}</div>" for line in lines)
    return f'<div class="hp-list">{rows}</div>' if rows else ""


def empty(text: str, icon_name: str = "info") -> str:
    return (
        f'<div class="hp-empty"><div class="hp-empty__icon">{icon(icon_name, 20, MUTED)}</div>'
        f'<div class="hp-empty__text">{escape(text)}</div></div>'
    )


def footnote(text: str) -> str:
    return f'<div class="hp-footnote">{escape(text)}</div>'


def pipeline_states(
    nodes: list[str], stage: str, report_status: str | None, has_error: bool
) -> list[str]:
    """Calcule l'état de chacune des 8 étapes : done, current, failed ou todo."""

    seen = set(nodes)
    states = ["done" if seen.intersection(members) else "todo" for _, members in PIPELINE]

    if stage == "review":
        index = 5  # Validation humaine
        states[index] = "current"
        for i in range(index + 1, len(states)):
            states[i] = "todo"
    elif stage == "done":
        if report_status in {"failure", "blocked"}:
            states[-1] = "failed"
        elif has_error:
            last = max((i for i, s in enumerate(states) if s == "done"), default=-1)
            states[min(last + 1, len(states) - 1)] = "failed"
    return states


_STATE_LABEL = {"done": "ok", "current": "en attente", "failed": "échec", "todo": ""}


def pipeline(states: list[str]) -> str:
    """Pipeline vertical pour le rail de gauche."""

    items = []
    for i, ((label, _), state) in enumerate(zip(PIPELINE, states), start=1):
        mark = {"done": icon("check", 14, WHITE), "failed": icon("x", 14, WHITE)}.get(state, str(i))
        status = _STATE_LABEL[state]
        status_html = f'<div class="ui-step__state">{escape(status)}</div>' if status else ""
        items.append(
            f'<li class="ui-step {state}"><div class="ui-step__dot">{mark}</div>'
            f'<div><div class="ui-step__lbl">{escape(label)}</div>{status_html}</div></li>'
        )
    return f'<ul class="ui-steps">{"".join(items)}</ul>'


def code_language(path: str) -> str:
    name = path.lower().rsplit("/", 1)[-1]
    if name.startswith("dockerfile"):
        return "docker"
    if name.endswith((".yaml", ".yml")):
        return "yaml"
    if name.endswith(".py"):
        return "python"
    if name.endswith(".md"):
        return "markdown"
    if name.endswith(".json"):
        return "json"
    return "text"


def file_group(path: str) -> str:
    name = path.lower()
    if "dockerfile" in name.rsplit("/", 1)[-1] or name.endswith(".dockerignore"):
        return "Images"
    if name.startswith(".github/") or "workflows/" in name:
        return "CI"
    if name.endswith((".yaml", ".yml")):
        return "Kubernetes"
    return "Autres"
