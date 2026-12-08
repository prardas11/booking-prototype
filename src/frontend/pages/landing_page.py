"""Public landing page: what the product is, then a way into sign-in or registration."""

from html import escape

import streamlit as st

from frontend.pages.sign_in_page import OIDC_ERROR_KEY, PENDING_KEY
from frontend.ui import LOGO_LIGHT, Ui

_FEATURES = (
    (":material/event_available:", "Live availability",
     "Only free times are offered, re-checked before every booking is saved."),
    (":material/meeting_room:", "Rooms, labs and kit",
     "Study rooms, computer labs, equipment and support sessions in one place."),
    (":material/badge:", "Built for every role",
     "Students book, staff run sessions, managers review access and usage."),
    (":material/insights:", "Insight for planning",
     "Utilisation, peak times and privacy-safe exports for the resources team."),
)

# The mock "today" panel: (resource, kind, [(time, state)]); state is free / busy / picked.
_PREVIEW = (
    ("Library group room 2", "Study room",
     (("09:00", "busy"), ("10:00", "free"), ("11:00", "picked"), ("12:00", "free"))),
    ("Computer lab B0.06", "Computer lab",
     (("09:00", "free"), ("10:00", "busy"), ("11:00", "busy"), ("12:00", "free"))),
    ("VR headset kit", "Equipment",
     (("09:00", "free"), ("10:00", "free"), ("11:00", "busy"), ("12:00", "free"))),
)


class LandingPage:
    @staticmethod
    def _preview_html() -> str:
        rows = "".join(
            '<div class="lp-row">'
            f'<div><div class="lp-res">{escape(name)}</div>'
            f'<div class="lp-kind">{escape(kind)}</div></div>'
            '<div class="lp-slots">'
            + "".join(f'<span class="lp-slot {state}">{time}</span>' for time, state in slots)
            + "</div></div>"
            for name, kind, slots in _PREVIEW
        )
        return (
            '<div class="lp-preview" aria-hidden="true">'
            '<div class="lp-preview-head"><span>Today · Thursday</span>'
            '<span class="lp-live"><i></i>Live</span></div>'
            f"{rows}"
            '<div class="lp-ticket">'
            '<span class="lrb-msym">check_circle</span>'
            '<div><div class="lp-ticket-title">Booking confirmed</div>'
            '<div class="lp-ticket-text">Library group room 2 · 11:00–12:00</div></div>'
            '<span class="lp-code">LRB-4F2A</span></div></div>'
        )

    @staticmethod
    def _features_html() -> str:
        cards = "".join(
            '<div class="lp-feature">'
            f'<span class="lrb-msym" aria-hidden="true">{Ui.material_symbol(icon)}</span>'
            f'<div class="lp-feature-title">{escape(title)}</div>'
            f'<div class="lp-feature-text">{escape(text)}</div></div>'
            for icon, title, text in _FEATURES
        )
        return f'<div class="lp-features">{cards}</div>'

    @staticmethod
    def render(pages: dict[str, object]) -> None:
        # Mid-sign-in (emailed code, or a Google sign-in that failed the directory
        # check) belongs on the sign-in page, which shows that step.
        if st.session_state.get(PENDING_KEY) is not None or st.session_state.get(OIDC_ERROR_KEY):
            st.switch_page(pages["sign_in"])

        with st.container(key="landing"):
            brand, nav = st.columns([1, 1], vertical_alignment="center")
            brand.image(str(LOGO_LIGHT), width=210)
            with nav, st.container(horizontal=True, horizontal_alignment="right", key="lp_nav"):
                if st.button("Sign in", key="lp_nav_sign_in", type="tertiary"):
                    st.switch_page(pages["sign_in"])
                if st.button("Create account", key="lp_nav_register"):
                    st.switch_page(pages["create_account"])

            Ui.show_flash()
            copy, preview = st.columns([1.05, 1], gap="large", vertical_alignment="center")
            with copy:
                st.html(
                    '<div class="lp-hero">'
                    '<span class="lp-eyebrow">University of Warwick · Learning resources</span>'
                    "<h1>Book the space you need, <em>when you need it.</em></h1>"
                    "<p>Find a free study room, lab seat, piece of equipment or support "
                    "session, book it in a few clicks, and manage everything from one "
                    "dashboard.</p></div>"
                )
                with st.container(horizontal=True, key="lp_cta"):
                    if st.button(
                        "Sign in", key="lp_cta_sign_in", type="primary",
                        icon=":material/arrow_forward:",
                    ):
                        st.switch_page(pages["sign_in"])
                    if st.button("Create an account", key="lp_cta_register"):
                        st.switch_page(pages["create_account"])
                st.html(
                    '<div class="lp-proof"><span class="lrb-msym">lock</span>'
                    "Sign in with your university ID, Google, or a demo account.</div>"
                )
            with preview:
                st.html(LandingPage._preview_html())

            st.html(LandingPage._features_html())
            st.html(
                '<div class="lp-foot">Prototype · demo accounts use synthetic data only</div>'
            )
