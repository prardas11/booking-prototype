"""Small Streamlit helpers shared by the pages. Presentation only."""

import re
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path

import streamlit as st

import config
from models.errors import BookingError, PermissionDenied, ValidationError
from models.booking import Booking
from models.date_range import DateRange

_FLASH_KEY = "_flash"
_TIME_FORMAT_KEY = "time_display_format"
_SCHEDULED_SORT = "Booking schedule date"
_CREATED_SORT = "Created on"

ASSETS = Path(__file__).resolve().parent / "assets"
LOGO = ASSETS / "logo.svg"
ICON = ASSETS / "icon.svg"
LOGO_LIGHT = ASSETS / "logo-light.svg"  # dark text, for white cards
APP_NAME = "Learning Resource Booking"
ROLE_LABELS = {
    "Student": "Student",
    "Staff": "Staff",
    "Manager": "Learning Resources Manager",
}

# Status colours: text + tinted background, always shown with the status word.
_STATUS_STYLES = {
    "Booked": ("#0A5F52", "#E2F0EC"),
    "Attended": ("#2F5D1E", "#E7F0DF"),
    "No-show": ("#8A5A12", "#F8ECD6"),
    "Cancelled": ("#5B6573", "#ECEAE5"),
}

_UNAVAILABLE_SUFFIX = " · resource unavailable"

_CSS = """
<style>
/* Top padding clears the fixed app header (60px). Locally it is empty and transparent,
   but on Streamlit Community Cloud it carries Fork / GitHub and covers anything above it. */
.block-container {padding-top: 4.75rem; padding-bottom: 3rem; max-width: 1240px;}
[data-testid="stHeader"] {background: rgba(248, 246, 250, .92); backdrop-filter: blur(6px);}

/* Bordered containers read as raised white cards rather than flat outlines. */
.stMainBlockContainer [data-testid="stVerticalBlock"][overflow="visible"] {background: #fff;
  border-radius: 14px; box-shadow: 0 1px 2px rgba(16,24,40,.04), 0 4px 14px rgba(59,31,69,.05);}
[data-testid="stMetric"] {background: #FAF8FB; border: 1px solid #EEE7F1; border-radius: 12px;
  padding: .8rem 1rem;}
[data-testid="stMetricLabel"] p {font-size: .78rem; font-weight: 600; color: #665E6B;
  text-transform: uppercase; letter-spacing: .04em;}
[data-testid="stMetricValue"] {font-weight: 700; color: #2B2630;}
.stMainBlockContainer [data-baseweb="tab-list"] {gap: .35rem; border-bottom: 1px solid #E4DCE8;}
.stMainBlockContainer [data-baseweb="tab"] {padding: .5rem .9rem; border-radius: 8px 8px 0 0;
  font-weight: 600;}
.stMainBlockContainer [data-baseweb="tab"][aria-selected="true"] {background: #F1EAF4;}
[data-testid="stAlert"] > div {border-radius: 12px;}
[data-testid="stDecoration"] {display: none;}
footer {visibility: hidden;}
h1, h2, h3 {letter-spacing: -0.01em;}
[data-testid="stSidebar"] {border-right: 1px solid #E4DCE8;}

.lrb-header {display:flex; gap:1rem; align-items:center; margin-bottom: 1.5rem;
  padding: 1.25rem 1.5rem; border-radius: 16px; border: 1px solid #E4DCE8;
  background: linear-gradient(120deg, #FFFFFF 0%, #FFFFFF 55%, #F1EAF4 100%);
  box-shadow: 0 1px 2px rgba(16,24,40,.04);}
.lrb-header-icon {flex: 0 0 52px; height: 52px; border-radius: 14px; display:flex;
  align-items:center; justify-content:center; color:#fff;
  background: linear-gradient(135deg, #3B1F45 0%, #552D62 60%, #6E3D7E 100%);
  box-shadow: 0 6px 16px rgba(85,45,98,.25);}
.lrb-msym {font-family: "Material Symbols Rounded"; font-weight: normal; font-style: normal;
  line-height: 1; letter-spacing: normal; text-transform: none; white-space: nowrap;
  font-feature-settings: "liga"; -webkit-font-smoothing: antialiased; font-size: 28px;}

.lrb-tile {display:flex; flex-direction:column; gap:.55rem; padding:.25rem .1rem .35rem;}
.lrb-tile-icon {width:44px; height:44px; border-radius:12px; display:flex; align-items:center;
  justify-content:center; background:#F1EAF4; color:#552D62;}
.lrb-tile-icon .lrb-msym {font-size: 24px;}
.lrb-tile.primary .lrb-tile-icon {background: linear-gradient(135deg, #3B1F45, #6E3D7E); color:#fff;}
.lrb-tile-title {font-size:1.12rem; font-weight:700; color:#2B2630; line-height:1.25;}
.lrb-tile-text {font-size:.9rem; color:#665E6B; line-height:1.45; min-height: 2.6rem;}
.lrb-eyebrow {font-size: .75rem; font-weight: 700; letter-spacing: .08em; text-transform: uppercase;
  color: #552D62; margin-bottom: .25rem;}
.lrb-title {font-size: 1.85rem; font-weight: 700; color: #2B2630; line-height: 1.2; margin: 0;}
.lrb-subtitle {color: #665E6B; font-size: .98rem; margin-top: .35rem;}

.lrb-hero {background: linear-gradient(135deg, #3B1F45 0%, #552D62 55%, #6E3D7E 100%);
  color: #fff; border-radius: 16px; padding: 1.75rem 2rem; margin-bottom: 1.5rem;
  box-shadow: 0 10px 30px rgba(59, 31, 69, .18);}
.lrb-hero h1 {color:#fff; font-size: 1.9rem; margin: 0 0 .35rem 0; padding: 0;}
.lrb-hero p {color: rgba(255,255,255,.86); margin: 0; font-size: 1rem;}
.lrb-chip {display:inline-block; background: rgba(255,255,255,.16); color:#fff;
  border: 1px solid rgba(255,255,255,.28); border-radius: 999px; padding: .15rem .7rem;
  font-size: .78rem; font-weight: 600; margin-bottom: .8rem;}

.lrb-kpis {display:grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: .9rem;
  margin: .25rem 0 1.25rem 0;}
.lrb-kpi {background:#fff; border:1px solid #E4DCE8; border-radius: 14px; padding: 1rem 1.15rem;
  box-shadow: 0 1px 2px rgba(16,24,40,.04);}
.lrb-kpi-label {font-size:.78rem; color:#665E6B; font-weight:600; text-transform: uppercase;
  letter-spacing:.04em;}
.lrb-kpi-value {font-size:1.7rem; font-weight:700; color:#2B2630; margin-top:.2rem; line-height:1.15;}
.lrb-kpi-hint {font-size:.82rem; color:#665E6B; margin-top:.25rem;}

.lrb-badge {display:inline-block; border-radius:999px; padding:.12rem .6rem; font-size:.75rem;
  font-weight:600; white-space:nowrap;}
.lrb-date {display:inline-block; min-width:52px; text-align:center; background:#F1EAF4; color:#552D62;
  border-radius:10px; padding:.3rem .2rem; line-height:1.1;}
.lrb-date .d {font-size:1.2rem; font-weight:700;}
.lrb-date .m {font-size:.68rem; font-weight:700; text-transform:uppercase; letter-spacing:.06em;}


.st-key-auth_card {background: #fff; border-radius: 16px !important; padding: 1.5rem 1.6rem 1.25rem !important;
  box-shadow: 0 12px 32px rgba(59, 31, 69, .10), 0 2px 6px rgba(59, 31, 69, .05);}
.lrb-auth-title {font-size: 1.75rem; font-weight: 700; color: #2B2630; margin-top: .75rem;
  letter-spacing: -0.01em;}
.lrb-auth-subtitle {color: #665E6B; font-size: .95rem; margin: .3rem 0 .4rem 0;}
.st-key-auth_card [data-testid="stFormSubmitButton"] button {min-height: 2.75rem; font-weight: 600;}

.lrb-user {display:flex; gap:.7rem; align-items:center; padding:.75rem; border:1px solid #E4DCE8;
  border-radius:12px; background:#FAF8FB;}
.lrb-avatar {flex:0 0 40px; height:40px; border-radius:50%; background:#552D62; color:#fff;
  display:flex; align-items:center; justify-content:center; font-weight:700; font-size:.95rem;}
.lrb-user-name {font-weight:600; color:#2B2630; line-height:1.2;}
.lrb-user-meta {font-size:.78rem; color:#665E6B;}
.lrb-section {font-size:1.1rem; font-weight:700; color:#2B2630; margin: 1.2rem 0 .6rem 0;}
.lrb-code {display:inline-flex; flex-direction:column; align-items:flex-start; gap:.15rem;
  background:#552D62; color:#fff; border-radius:12px; padding:.55rem 1rem; margin:.35rem 0;
  box-shadow:0 2px 8px rgba(85,45,98,.25);}
.lrb-code-label {font-size:.68rem; font-weight:600; letter-spacing:.08em; text-transform:uppercase;
  opacity:.8;}
.lrb-code-value {font-family:ui-monospace, SFMono-Regular, Menlo, monospace; font-size:1.6rem;
  font-weight:700; letter-spacing:.3em; line-height:1.1;}
</style>
"""

# "Ink & Paper" theme (navy frame, paper canvas, teal actions, amber accents) and the
# grouped sidebar. Fonts and base colours live in .streamlit/config.toml [theme].
_THEME_CSS = """
<style>
/* ---------- seamless reruns ----------
   Streamlit dims ("stale") the old page while a click reruns the script, and fades
   new elements in. Keep everything fully visible and still, so clicks feel instant. */
[data-stale="true"], .stale-element, [data-stale="true"] * {opacity: 1 !important;
  filter: none !important; transition: none !important;}
.element-container, [data-testid="stElementContainer"], [data-testid="stVerticalBlock"] > div {
  animation: none !important; transition: opacity 0s !important;}
[data-testid="stStatusWidget"], [data-testid="stSkeleton"] {visibility: hidden !important;}

.stApp, .stApp button, .stApp input, .stApp textarea {
  font-family: "Inter", "Segoe UI", system-ui, -apple-system, sans-serif;
  font-feature-settings: "ss03", "cv05"; -webkit-font-smoothing: antialiased;}
.stApp p, .stApp li {letter-spacing: -0.006em; line-height: 1.6;}
[data-testid="stIconMaterial"], .lrb-msym {font-family: "Material Symbols Rounded" !important;}

/* Headings: tight grotesk, semibold, negative tracking (product-site style). */
h1, h2, h3, .lrb-title, .lrb-auth-title, .lrb-hero h1, .lrb-kpi-value, .lrb-tile-title,
.lrb-section, .lrbx-name {font-family: "Inter Tight", "Inter", "Segoe UI", sans-serif !important;
  font-weight: 650 !important; letter-spacing: -0.015em;}
.lrb-title {font-size: 2.1rem !important; line-height: 1.15 !important;}
.lrb-hero h1 {font-size: 2.2rem !important; line-height: 1.15 !important;}
.lrb-auth-title {font-size: 1.9rem !important;}
.lrb-kpi-value {font-size: 2rem !important; line-height: 1.1 !important; font-weight: 700 !important;
  font-variant-numeric: tabular-nums;}
.lrb-tile-title {font-size: 1.1rem !important;}
.lrb-section {font-size: 1.15rem !important; margin-top: 1.4rem !important;}
.lrbx-name {font-size: 1rem !important; line-height: 1.2 !important;}

/* Labels: small, medium-tracked capitals. */
.lrb-eyebrow, .lrb-kpi-label, [data-testid="stMetricLabel"] p, .lrb-chip {
  font-family: "Inter", sans-serif; font-weight: 600; letter-spacing: .08em !important;
  font-size: .7rem !important; text-transform: uppercase;}
.stApp label p {font-weight: 600; letter-spacing: .01em;}
code, .lrb-code-value {font-family: "JetBrains Mono", ui-monospace, Consolas, monospace !important;}

/* ---------- canvas & layout ---------- */
.stApp {background:
  radial-gradient(1200px 400px at 100% -10%, rgba(14,124,107,.06), transparent 60%),
  #F6F4EF;}
.block-container {max-width: 1180px; padding-top: 4.25rem;}
[data-testid="stHeader"] {background: rgba(246,244,239,.85); backdrop-filter: blur(8px);
  border-bottom: 1px solid #E2DDD2;}

/* Cards: flat paper sheets with a hairline edge, no purple glow. */
.stMainBlockContainer [data-testid="stVerticalBlock"][overflow="visible"] {background: #FFFFFF;
  border-radius: 10px; box-shadow: 0 1px 0 rgba(15,30,46,.04);}
[data-testid="stVerticalBlockBorderWrapper"] {border-color: #E2DDD2 !important;}

/* ---------- sidebar: ink rail ---------- */
[data-testid="stSidebar"] {border-right: none; box-shadow: 4px 0 24px rgba(15,30,46,.12);}
[data-testid="stSidebar"] hr {border-color: #24384D;}
[data-testid="stSidebar"] .stCaption, [data-testid="stSidebar"] small {color: #8696A7 !important;}
.lrb-user {background: #17293D; border-color: #24384D;}
.lrb-user-name {color: #fff;}
.lrb-user-meta {color: #93A3B4;}
.lrb-avatar {background: #C8892B; color: #0F1E2E;}

/* ---------- page header: editorial, no boxed gradient ---------- */
.lrb-header {background: transparent; border: none; box-shadow: none; padding: .25rem 0 1.1rem;
  border-bottom: 1px solid #E2DDD2; border-radius: 0; margin-bottom: 1.6rem;}
.lrb-header-icon {flex-basis: 46px; height: 46px; border-radius: 10px; background: #0F1E2E;
  color: #7FD8C6; box-shadow: none;}
.lrb-eyebrow {color: #0E7C6B; letter-spacing: .14em;}
.lrb-title {color: #0F1E2E; font-size: 2.05rem;}
.lrb-subtitle {color: #5B6573;}

/* ---------- hero bands ---------- */
.lrb-hero {background-color: #0F1E2E;
  background-image:
    linear-gradient(rgba(255,255,255,.04) 1px, transparent 1px),
    linear-gradient(90deg, rgba(255,255,255,.04) 1px, transparent 1px),
    linear-gradient(120deg, #0F1E2E 0%, #17293D 70%, #12403A 100%);
  background-size: 28px 28px, 28px 28px, 100% 100%;
  border-radius: 12px; box-shadow: 0 18px 40px rgba(15,30,46,.18);
  border-top: 3px solid #C8892B;}
.lrb-hero p {color: rgba(226,233,240,.85);}
.lrb-chip {background: rgba(200,137,43,.16); border-color: rgba(200,137,43,.5); color: #F2CE92;
  letter-spacing: .04em;}

/* ---------- tiles, KPIs, metrics ---------- */
.lrb-tile-icon {background: #E2F0EC; color: #0A5F52; border-radius: 8px;}
.lrb-tile.primary .lrb-tile-icon {background: #0F1E2E; color: #7FD8C6;}
.lrb-tile-title {color: #0F1E2E;}
.lrb-tile-text, .lrb-kpi-hint, .lrb-kpi-label {color: #5B6573;}
.lrb-kpi {border-color: #E2DDD2; border-radius: 10px; border-top: 3px solid #0E7C6B;
  box-shadow: none;}
.lrb-kpi:nth-child(2) {border-top-color: #C8892B;}
.lrb-kpi:nth-child(3) {border-top-color: #0F1E2E;}
.lrb-kpi-value {color: #0F1E2E; font-size: 1.9rem;}
[data-testid="stMetric"] {background: #FFFFFF; border: 1px solid #E2DDD2; border-radius: 10px;
  border-left: 3px solid #0E7C6B;}
[data-testid="stMetricLabel"] p {color: #5B6573;}
[data-testid="stMetricValue"] {color: #0F1E2E; font-family: "Inter Tight", "Inter", sans-serif; font-weight: 700;}

/* ---------- tabs, dates, codes, sections ---------- */
.stMainBlockContainer [data-baseweb="tab-list"] {border-bottom-color: #E2DDD2;}
.stMainBlockContainer [data-baseweb="tab"][aria-selected="true"] {background: transparent;
  color: #0A5F52;}
.stMainBlockContainer [data-baseweb="tab-highlight"] {background-color: #0E7C6B;}
.lrb-date {background: #0F1E2E; color: #fff; border-radius: 8px;}
.lrb-date .m {color: #F2CE92;}
.lrb-code {background: #0F1E2E; border-left: 4px solid #C8892B; border-radius: 8px;
  box-shadow: 0 6px 18px rgba(15,30,46,.18);}
.lrb-section {color: #0F1E2E; padding-left: .7rem; border-left: 3px solid #C8892B;}

/* ---------- auth ---------- */
.st-key-auth_card {border-radius: 12px !important;
  box-shadow: 0 20px 44px rgba(15,30,46,.10), 0 2px 6px rgba(15,30,46,.05);}
.lrb-auth-title {color: #0F1E2E;}

/* ---------- buttons & inputs ---------- */
.stMainBlockContainer button[kind="primary"], [data-testid="stFormSubmitButton"] button[kind="primaryFormSubmit"] {
  background: #0E7C6B; border-color: #0E7C6B; font-weight: 600;}
.stMainBlockContainer button[kind="primary"]:hover {background: #0A5F52; border-color: #0A5F52;}
.stMainBlockContainer button[kind="secondary"] {background: #FFFFFF;}
[data-baseweb="input"]:focus-within, [data-baseweb="select"] > div:focus-within {
  box-shadow: 0 0 0 3px rgba(14,124,107,.15);}

/* ---------- tables & chat ---------- */
.stMainBlockContainer table thead th {background: #EFEBE3; color: #0F1E2E; font-weight: 600;}
[data-testid="stChatMessage"] {background: #FFFFFF; border: 1px solid #E2DDD2; border-radius: 10px;}
[data-testid="stChatMessageAvatarAssistant"] {background: #0F1E2E; color: #7FD8C6;}
[data-testid="stChatMessageAvatarUser"] {background: #C8892B; color: #0F1E2E;}

/* ---------- grouped sidebar ---------- */
[data-testid="stSidebarUserContent"] {padding-top: .5rem;}
.lrbx-profile {display:flex; align-items:center; gap:.75rem; padding:.85rem .9rem;
  border-radius:12px; background:linear-gradient(135deg,#17293D 0%,#12403A 140%);
  border:1px solid #24384D; margin-bottom:.9rem;}
.lrbx-avatar {flex:0 0 42px; height:42px; border-radius:11px; background:#C8892B; color:#0F1E2E;
  display:flex; align-items:center; justify-content:center; font-weight:800; font-size:1rem;
  font-family:"Inter Tight", "Inter", sans-serif; font-size:.95rem; font-weight:700;}
.lrbx-name {color:#fff; font-weight:600; font-size:.95rem; line-height:1.2;}
.lrbx-role {display:inline-block; margin-top:.3rem; font-size:.66rem; font-weight:700;
  letter-spacing:.08em; text-transform:uppercase; color:#7FD8C6; background:rgba(63,191,168,.14);
  border:1px solid rgba(63,191,168,.3); border-radius:999px; padding:.05rem .5rem;}
.lrbx-meta {color:#8696A7; font-size:.72rem; margin-top:.25rem;}
.lrbx-group {font-size:.66rem; font-weight:700; letter-spacing:.16em; text-transform:uppercase;
  color:#6F8193; margin:1.05rem 0 .35rem .35rem; display:flex; align-items:center; gap:.5rem;}
.lrbx-group::after {content:""; flex:1; height:1px; background:#24384D;}

/* primary action */
[class*="st-key-navcta"] a {background:#0E7C6B !important; justify-content:center !important;
  min-height:2.7rem; border-radius:10px !important; box-shadow:0 6px 16px rgba(14,124,107,.35);
  transition: background .12s ease;}
[class*="st-key-navcta"] a:hover {background:#11937F !important;}
[class*="st-key-navcta"] a *, [class*="st-key-navcta"] a p {color:#fff !important; font-weight:600 !important;}
.st-key-navcta_on a {outline:2px solid #F2CE92; outline-offset:1px;}

/* group links (page links: one script run per click) */
[data-testid="stSidebar"] [class*="st-key-nav_"] {margin-bottom:-0.95rem;}
[data-testid="stSidebar"] [class*="st-key-nav_"] a {padding:.45rem .7rem; min-height:2.2rem;
  border-radius:8px; background:transparent; gap:.65rem; transition: background .12s ease;}
[data-testid="stSidebar"] [class*="st-key-nav_"] a p, [data-testid="stSidebar"] [class*="st-key-nav_"] a span
  {color:#C5CFD9; font-weight:500;}
[data-testid="stSidebar"] [class*="st-key-nav_"] a:hover {background:#17293D;}
[data-testid="stSidebar"] [class*="st-key-nav_"] a:hover p {color:#fff;}
[data-testid="stSidebar"] [class*="_on"][class*="st-key-nav_"] a {background:#F6F4EF !important;
  box-shadow:0 2px 0 #C8892B;}
[data-testid="stSidebar"] [class*="_on"][class*="st-key-nav_"] a p {color:#0F1E2E !important;
  font-weight:650 !important;}
[data-testid="stSidebar"] [class*="_on"][class*="st-key-nav_"] a [data-testid="stIconMaterial"]
  {color:#0E7C6B !important;}

.st-key-navwarm {position:absolute !important; width:1px !important; height:1px !important;
  overflow:hidden !important; opacity:0 !important; pointer-events:none; margin:0 !important;}

/* footer */
.st-key-navfoot {margin-top:1.2rem; padding-top:.9rem; border-top:1px solid #24384D;}
.st-key-navfoot [data-testid="stSelectbox"] label {display:none;}
.st-key-navlogout button {background:transparent !important; border:1px solid #24384D !important;
  color:#C5CFD9 !important;}
.st-key-navlogout button:hover {border-color:#C8892B !important; color:#F2CE92 !important;}
.lrbx-note {color:#6F8193; font-size:.7rem; text-align:center; margin-top:.6rem;}
/* ---------- landing ---------- */
.block-container:has(.st-key-landing) {padding-top: 4.4rem; padding-bottom: 1rem;}
.stMainBlockContainer .st-key-landing, .stMainBlockContainer .st-key-auth_shell,
.stMainBlockContainer .st-key-auth_shell_wide {background: transparent !important; box-shadow: none !important;}
.st-key-lp_nav {gap: .4rem;}
.st-key-lp_nav button {min-height: 2.4rem; padding: 0 1rem; font-weight: 600;}
.lp-hero {padding: .5rem 0 0;}
.lp-eyebrow {display: inline-flex; align-items: center; gap: .45rem; padding: .3rem .7rem;
  border-radius: 999px; background: #E2F0EC; color: #0A5F52; font-size: .74rem; font-weight: 700;
  letter-spacing: .06em; text-transform: uppercase;}
.lp-hero h1 {font-family: "Inter Tight", "Inter", sans-serif; font-size: clamp(2.1rem, 3.4vw, 3rem);
  line-height: 1.04; letter-spacing: -.035em; font-weight: 700; color: #0F1E2E;
  margin: 1rem 0 .9rem; padding: 0;}
.lp-hero h1 em {font-style: normal; color: #0E7C6B;}
.lp-hero p {font-size: 1.06rem; line-height: 1.6; color: #4A5563; max-width: 33rem; margin: 0;}
.st-key-lp_cta {gap: .6rem; margin-top: .35rem;}
.st-key-lp_cta button {min-height: 2.9rem; padding: 0 1.3rem; font-weight: 600; font-size: .98rem;}
.lp-proof {display: flex; align-items: center; gap: .4rem; color: #5B6573; font-size: .85rem;}
.lp-proof .lrb-msym {font-size: 17px; color: #0E7C6B;}

.lp-preview {background: #FFFFFF; border: 1px solid #E2DDD2; border-radius: 16px; overflow: hidden;
  box-shadow: 0 30px 60px -20px rgba(15,30,46,.25), 0 2px 6px rgba(15,30,46,.06);
  transform: rotate(-1deg);}
.lp-preview-head {display: flex; justify-content: space-between; align-items: center;
  padding: .85rem 1.2rem; background: #0F1E2E; color: #DCE3EA; font-size: .85rem; font-weight: 600;}
.lp-live {display: inline-flex; align-items: center; gap: .4rem; color: #7FD8C6; font-size: .75rem;
  text-transform: uppercase; letter-spacing: .08em;}
.lp-live i {width: 7px; height: 7px; border-radius: 50%; background: #3FBFA8;
  box-shadow: 0 0 0 4px rgba(63,191,168,.18);}
.lp-row {display: flex; justify-content: space-between; align-items: center; gap: 1rem;
  padding: .8rem 1.2rem; border-bottom: 1px solid #EFEBE3;}
.lp-res {font-weight: 600; color: #0F1E2E; font-size: .9rem;}
.lp-kind {color: #8A93A0; font-size: .75rem; margin-top: .1rem;}
.lp-slots {display: flex; gap: .3rem; flex-wrap: wrap; justify-content: flex-end;}
.lp-slot {font-family: "JetBrains Mono", ui-monospace, monospace; font-size: .72rem; font-weight: 600;
  padding: .28rem .45rem; border-radius: 6px; border: 1px solid #BFE0D8; color: #0A5F52;
  background: #F2F9F7;}
.lp-slot.busy {border-color: #E7E2D8; color: #A8ADB4; text-decoration: line-through;
  background: repeating-linear-gradient(135deg, #F6F4EF 0 4px, #EFEBE3 4px 8px);}
.lp-slot.picked {background: #0E7C6B; border-color: #0E7C6B; color: #fff;}
.lp-ticket {display: flex; align-items: center; gap: .75rem; margin: .9rem 1.2rem 1.1rem;
  padding: .75rem .9rem; border-radius: 10px; background: #F6F4EF; border-left: 4px solid #C8892B;}
.lp-ticket .lrb-msym {font-size: 24px; color: #0E7C6B;}
.lp-ticket-title {font-weight: 700; color: #0F1E2E; font-size: .88rem;}
.lp-ticket-text {color: #5B6573; font-size: .78rem;}
.lp-code {margin-left: auto; font-family: "JetBrains Mono", ui-monospace, monospace; font-size: .72rem;
  font-weight: 700; color: #0F1E2E; background: #fff; border: 1px solid #E2DDD2; border-radius: 6px;
  padding: .25rem .45rem;}

.lp-features {display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: .9rem;
  margin-top: 1.2rem;}
.lp-feature {background: rgba(255,255,255,.7); border: 1px solid #E2DDD2; border-radius: 12px;
  padding: 1rem 1.05rem;}
.lp-feature .lrb-msym {font-size: 22px; color: #0E7C6B; display: block; margin-bottom: .45rem;}
.lp-feature-title {font-weight: 700; color: #0F1E2E; font-size: .93rem;}
.lp-feature-text {color: #5B6573; font-size: .82rem; line-height: 1.45; margin-top: .2rem;}
.lp-foot {text-align: center; color: #8A93A0; font-size: .76rem; padding-top: .25rem;}
@media (max-width: 900px) {
  .lp-features {grid-template-columns: repeat(2, minmax(0, 1fr));}
  .lp-preview {transform: none;}
}
@media (max-width: 640px) {
  .st-key-lp_nav {display: none;}
  .lp-eyebrow {font-size: .66rem; letter-spacing: .04em;}
}
@media (max-width: 520px) {
  .lp-features {grid-template-columns: 1fr;}
  .lp-row {flex-direction: column; align-items: flex-start;}
  .lp-slots {justify-content: flex-start;}
}

/* ---------- sign-in / registration: one centred card ---------- */
.st-key-auth_shell, .st-key-auth_shell_wide {width: 100%; max-width: 440px; margin: 0 auto;}
.st-key-auth_shell_wide {max-width: 540px;}
.block-container:has(.st-key-auth_shell), .block-container:has(.st-key-auth_shell_wide) {
  padding-top: 3.9rem; padding-bottom: 1.5rem;}
.st-key-auth_shell, .st-key-auth_shell_wide {gap: .5rem;}
.st-key-auth_card [data-testid="stForm"] [data-testid="stVerticalBlock"] {gap: .7rem;}
.st-key-auth_back button {color: #5B6573; padding-left: 0; font-weight: 600;}
.st-key-auth_back button:hover {color: #0E7C6B;}
</style>
"""



class Ui:
    @staticmethod
    def inject_styles() -> None:
        st.html(_CSS + _THEME_CSS)

    @staticmethod
    def hide_sidebar() -> None:
        """Remove the sidebar and its open/close control (signed-out pages)."""
        st.html(
            "<style>[data-testid='stSidebar'], [data-testid='stSidebarCollapsedControl'],"
            " [data-testid='stExpandSidebarButton'] {display: none !important;}</style>"
        )

    @staticmethod
    def hero(title: str, text: str, chip: str = "") -> None:
        st.html(
            '<div class="lrb-hero">'
            + (f'<span class="lrb-chip">{escape(chip)}</span>' if chip else "")
            + f"<h1>{escape(title)}</h1><p>{escape(text)}</p></div>"
        )

    @staticmethod
    def auth_header(title: str, description: str) -> None:
        """Heading inside the sign-in / registration card (no rule underneath)."""
        st.html(
            f'<div class="lrb-auth-title">{escape(title)}</div>'
            f'<div class="lrb-auth-subtitle">{escape(description)}</div>'
        )

    @staticmethod
    def kpi_cards(items: list[tuple[str, str, str]]) -> None:
        """Render (label, value, hint) tuples as a responsive row of cards."""
        cards = "".join(
            f'<div class="lrb-kpi"><div class="lrb-kpi-label">{escape(label)}</div>'
            f'<div class="lrb-kpi-value">{escape(value)}</div>'
            + (f'<div class="lrb-kpi-hint">{escape(hint)}</div>' if hint else "")
            + "</div>"
            for label, value, hint in items
        )
        st.html(f'<div class="lrb-kpis">{cards}</div>')

    @staticmethod
    def section(title: str) -> None:
        st.html(f'<div class="lrb-section">{escape(title)}</div>')

    @staticmethod
    def booking_code_badge(code: str) -> str:
        """Large white-on-purple badge for a booking's six-digit code."""
        return (
            '<div class="lrb-code"><span class="lrb-code-label">Booking code</span>'
            f'<span class="lrb-code-value">{escape(code)}</span></div>'
        )

    @staticmethod
    def status_badge(status: str) -> str:
        color, background = _STATUS_STYLES.get(status, ("#2B2630", "#EFECF1"))
        return (
            f'<span class="lrb-badge" style="color:{color};background:{background}">'
            f"{escape(status)}</span>"
        )

    @staticmethod
    def status_with_availability(status: str, unavailable: bool) -> str:
        """Plain-text status for tables and buttons, flagged when the resource is unavailable."""
        return f"{status}{_UNAVAILABLE_SUFFIX}" if unavailable else status

    @staticmethod
    def unavailable_badge() -> str:
        """Amber badge for a booking whose resource was closed or taken out of service."""
        return (
            '<span class="lrb-badge" style="color:#8A5A12;background:#F8ECD6">'
            "Resource unavailable</span>"
        )

    @staticmethod
    def status_cell_style(status: str) -> str:
        """CSS for a status cell in a pandas Styler."""
        if _UNAVAILABLE_SUFFIX in status:
            status = "No-show"  # same amber as the "Resource unavailable" badge
        color, background = _STATUS_STYLES.get(status, ("#2B2630", "#EFECF1"))
        return f"color: {color}; background-color: {background}; font-weight: 600;"

    @staticmethod
    def date_tile(value: str | date) -> str:
        day = date.fromisoformat(value[:10]) if isinstance(value, str) else value
        return f'<div class="lrb-date"><div class="d">{day.day}</div><div class="m">{day:%b}</div></div>'

    @staticmethod
    def initials(name: str) -> str:
        return "".join(part[0] for part in name.split()[:2]).upper() or "?"

    @staticmethod
    def sidebar_profile(user) -> None:
        """Profile card at the top of the sidebar: initials, name, ID, role tag."""
        st.html(
            '<div class="lrbx-profile">'
            f'<div class="lrbx-avatar">{escape(Ui.initials(user.display_name))}</div>'
            f'<div><div class="lrbx-name">{escape(user.display_name)}</div>'
            f'<div class="lrbx-meta">{escape(user.institutional_id)} · {escape(user.department)}</div>'
            f'<span class="lrbx-role">{escape(ROLE_LABELS.get(user.role, user.role))}</span>'
            "</div></div>"
        )

    @staticmethod
    def sidebar_group(title: str) -> None:
        st.html(f'<div class="lrbx-group">{escape(title)}</div>')

    @staticmethod
    def user_card(user) -> None:
        st.html(
            '<div class="lrb-user">'
            f'<div class="lrb-avatar">{escape(Ui.initials(user.display_name))}</div>'
            f'<div><div class="lrb-user-name">{escape(user.display_name)}</div>'
            f'<div class="lrb-user-meta">{escape(ROLE_LABELS.get(user.role, user.role))}<br>'
            f"{escape(user.institutional_id)} · {escape(user.department)}</div></div></div>"
        )

    @staticmethod
    def _window_total(counts: dict[date, int], end: date, days: int) -> int:
        start = end - timedelta(days=days - 1)
        return sum(n for day, n in counts.items() if start <= day <= end)

    @staticmethod
    def _busiest_window(counts: dict[date, int], days: int) -> DateRange | None:
        """The ``days``-long window with the most bookings (latest wins a tie)."""
        if not counts:
            return None
        best_end = max(counts, key=lambda day: (Ui._window_total(counts, day, days), day))
        return DateRange(best_end - timedelta(days=days - 1), best_end)

    @staticmethod
    def period_options(api) -> tuple[dict[str, DateRange | None], int]:
        """Analytics period presets and the index of the default.

        The default is the last 30 days, unless that window holds under a quarter of
        the bookings of the most active 30 days on record (e.g. a past semester).
        """
        today = date.today()
        days = config.DEFAULT_ANALYTICS_DAYS
        counts = api.daily_booking_counts()
        recent = DateRange(today - timedelta(days=days - 1), today)
        options: dict[str, DateRange | None] = {f"Last {days} days": recent}
        default = 0
        busiest = Ui._busiest_window(counts, days)
        if busiest and busiest != recent:
            label = (
                f"Most active {days} days ({Ui.format_date(busiest.start)} – "
                f"{Ui.format_date(busiest.end)})"
            )
            options[label] = busiest
            if Ui._window_total(counts, today, days) * 4 < Ui._window_total(counts, busiest.end, days):
                default = 1
        if counts:
            first, last = min(counts), max(counts)
            options[f"All bookings ({Ui.format_date(first)} – {Ui.format_date(last)})"] = DateRange(first, last)
        options["Custom range"] = None
        return options, default

    @staticmethod
    def default_period(api) -> DateRange:
        options, default = Ui.period_options(api)
        return list(options.values())[default]

    @staticmethod
    def format_date(value: str | date | datetime) -> str:
        if isinstance(value, str):
            value = date.fromisoformat(value[:10])
        return value.strftime("%d/%b/%Y")

    @staticmethod
    def format_time(value: str, display: str | None = None) -> str:
        display = display or st.session_state.get(_TIME_FORMAT_KEY, "24-hour")
        if display == "24-hour":
            return value
        parsed = datetime.strptime(value, "%H:%M")
        hour = parsed.strftime("%I").lstrip("0") or "12"
        return f"{hour}:{parsed:%M} {parsed:%p}"

    @staticmethod
    def booking_category(booking: Booking, today: date | None = None) -> str:
        today = today or date.today()
        if booking.status == "Cancelled":
            return "cancelled"
        if (
            booking.status in ("Attended", "No-show")
            or date.fromisoformat(booking.booking_date) < today
        ):
            return "past"
        if booking.status == "Booked" and date.fromisoformat(booking.booking_date) >= today:
            return "active"
        return "past"

    @staticmethod
    def categorize_bookings(
        bookings: list[Booking], today: date | None = None
    ) -> dict[str, list[Booking]]:
        grouped = {"active": [], "cancelled": [], "past": []}
        for booking in bookings:
            grouped[Ui.booking_category(booking, today)].append(booking)
        return grouped

    @staticmethod
    def sort_bookings(bookings: list[Booking], sort_by: str = _SCHEDULED_SORT) -> list[Booking]:
        if sort_by == _CREATED_SORT:
            return sorted(
                bookings,
                key=lambda booking: (
                    booking.created_at,
                    booking.booking_date,
                    booking.start_time,
                    booking.booking_id,
                ),
                reverse=True,
            )
        return sorted(
            bookings,
            key=lambda booking: (
                booking.booking_date,
                booking.start_time,
                booking.booking_id,
            ),
        )

    @staticmethod
    def sort_picker(key: str) -> str:
        return st.selectbox(
            "Sort by",
            [_SCHEDULED_SORT, _CREATED_SORT],
            key=f"{key}_sort",
        )

    @staticmethod
    def navigate_to_booking(
        booking_id: int,
        *,
        mode: str = "view",
        tab: str = "Active bookings",
        confirm_cancel: bool = False,
    ) -> None:
        st.session_state["selected_booking_id"] = booking_id
        st.session_state["selected_booking_mode"] = mode
        st.session_state["manage_default_tab"] = tab
        if confirm_cancel:
            st.session_state["pending_cancel_booking_id"] = booking_id
        st.switch_page(st.session_state["_pages"]["manage"])

    @staticmethod
    def clear_booking_navigation_state() -> None:
        for key in (
            "create_success",
            "selected_booking_id",
            "selected_booking_mode",
            "manage_default_tab",
            "pending_cancel_booking_id",
            "pending_delete_booking_id",
            "manage_booking_tabs",
            "search_booking_tabs",
            "search_results_table",
            "manage_booking_lookup",
        ):
            st.session_state.pop(key, None)

    @staticmethod
    def booking_table_header(labels: list[str], widths: list[int]) -> None:
        columns = st.columns(widths)
        for column, label in zip(columns, labels):
            column.markdown(
                f"<span style='color: #552D62; font-weight: 700;'>{escape(label)}</span>",
                unsafe_allow_html=True,
            )

    @staticmethod
    def render_time_preference() -> None:
        st.session_state.setdefault(_TIME_FORMAT_KEY, "24-hour")
        st.selectbox(
            "Time format",
            ["24-hour", "12-hour"],
            key=_TIME_FORMAT_KEY,
        )

    @staticmethod
    def page_header(title: str, description: str, *, icon: str = "", eyebrow: str = "") -> None:
        """Page title card, with the page's Material icon in a branded tile."""
        symbol = Ui.material_symbol(icon)
        st.html(
            '<div class="lrb-header">'
            + (
                f'<div class="lrb-header-icon"><span class="lrb-msym" aria-hidden="true">'
                f"{escape(symbol)}</span></div>"
                if symbol
                else ""
            )
            + "<div>"
            + (f'<div class="lrb-eyebrow">{escape(eyebrow)}</div>' if eyebrow else "")
            + f'<div class="lrb-title">{escape(title)}</div>'
            + (f'<div class="lrb-subtitle">{escape(description)}</div>' if description else "")
            + "</div></div>"
        )

    @staticmethod
    def material_symbol(icon: str) -> str:
        """``":material/search:"`` -> ``"search"`` (the ligature name); anything else -> ``""``."""
        match = re.fullmatch(r":material/([a-z0-9_]+):", icon or "")
        return match.group(1) if match else ""

    @staticmethod
    def action_tile(title: str, description: str, icon: str, *, primary: bool = False) -> None:
        """Icon, title and description for a navigation card (the button goes underneath)."""
        symbol = Ui.material_symbol(icon)
        st.html(
            f'<div class="lrb-tile{" primary" if primary else ""}">'
            f'<div class="lrb-tile-icon"><span class="lrb-msym" aria-hidden="true">'
            f"{escape(symbol)}</span></div>"
            f'<div class="lrb-tile-title">{escape(title)}</div>'
            f'<div class="lrb-tile-text">{escape(description)}</div></div>'
        )

    @staticmethod
    def is_dark() -> bool:
        try:
            return st.context.theme.type == "dark"
        except AttributeError:
            return False

    @staticmethod
    def note(text: str, icon: str = "") -> None:
        """A quiet grey status line (empty states, "session is full"), not a coloured box."""
        st.caption(f"{icon} {text}" if icon else text)

    @staticmethod
    def flash(message: str, kind: str = "success") -> None:
        """Show a message after the next rerun."""
        st.session_state[_FLASH_KEY] = (kind, message)

    @staticmethod
    def show_flash() -> None:
        kind, message = st.session_state.pop(_FLASH_KEY, (None, None))
        if kind == "success":
            st.success(message, icon=":material/check_circle:")
        elif kind == "info":
            st.info(message, icon=":material/info:")
        elif kind == "error":
            st.error(message, icon=":material/error:")

    @staticmethod
    def show_error(error: Exception) -> None:
        if isinstance(error, ValidationError):
            st.error(
                "Please fix the following:\n\n"
                + "\n".join(f"- {Ui._format_error_display(m)}" for m in error.messages),
                icon=":material/error:",
            )
        elif isinstance(error, PermissionDenied):
            st.error(f"Not allowed: {Ui._format_error_display(str(error))}", icon=":material/block:")
        elif isinstance(error, BookingError):
            st.error(Ui._format_error_display(str(error)), icon=":material/error:")
        else:
            raise error

    @staticmethod
    def _format_error_display(message: str, display: str | None = None) -> str:
        date_pattern = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")

        def format_iso_date(match: re.Match[str]) -> str:
            try:
                return Ui.format_date(match.group())
            except ValueError:
                return match.group()

        message = date_pattern.sub(format_iso_date, message)
        display = display or st.session_state.get(_TIME_FORMAT_KEY, "24-hour")
        if display == "24-hour":
            return message
        pattern = re.compile(r"\b([01]\d|2[0-3]):([0-5]\d)\b")
        return pattern.sub(lambda match: Ui.format_time(match.group(), display), message)

    @staticmethod
    def period_picker(api, key: str) -> DateRange | None:
        """Choose an analytics period."""
        options, default = Ui.period_options(api)
        labels = list(options)
        choice = st.selectbox("Period", labels, index=default, key=f"{key}_preset")
        if options[choice] is not None:
            return options[choice]

        today = date.today()
        bounds = api.booking_date_bounds()
        start_default, end_default = bounds if bounds else (today - timedelta(days=29), today)
        picked = st.date_input(
            "Custom range (start and end dates)",
            value=(start_default, end_default),
            key=f"{key}_custom",
            format="DD/MM/YYYY",
        )
        if isinstance(picked, tuple) and len(picked) == 2:
            st.caption(f"Selected range: {Ui.format_date(picked[0])} – {Ui.format_date(picked[1])}")
        if not isinstance(picked, tuple) or len(picked) != 2:
            Ui.note("Choose both a start and an end date.")
            return None
        return DateRange(picked[0], picked[1])

    @staticmethod
    def percent(value: float) -> str:
        return f"{value:.1%}"
