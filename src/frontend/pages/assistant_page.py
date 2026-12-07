"""Booking assistant: a chat page that books, cancels and lists bookings (offline)."""

from __future__ import annotations

import streamlit as st

from frontend.ui import Ui
from frontend.assistant.booking_assistant import BookingAssistant, Reply, new_state

_HISTORY = "_assistant_history"
_STATE = "_assistant_state"
_OWNER = "_assistant_user"
_QUEUED = "_assistant_queued"


def _reset(user) -> None:
    st.session_state[_HISTORY] = []
    st.session_state[_STATE] = new_state()
    st.session_state[_OWNER] = user.user_id


class AssistantPage:
    @staticmethod
    def render(api, user) -> None:
        if st.session_state.get(_OWNER) != user.user_id:
            _reset(user)  # never show one person's chat to another
        Ui.page_header(
            "Booking assistant",
            "Book, cancel and check rooms by typing plain English. "
            "Everything runs on this computer, and nothing is sent anywhere.",
            icon=":material/smart_toy:",
            eyebrow="Assistant",
        )
        history: list[dict] = st.session_state[_HISTORY]
        top = st.columns([6, 1])
        with top[1]:
            if st.button("New chat", icon=":material/restart_alt:", width="stretch"):
                _reset(user)
                st.rerun()

        if not history:
            first = user.display_name.split()[0]
            history.append({
                "role": "assistant",
                "text": (
                    f"Hi {first}! Tell me what you need, for example:\n"
                    "- *Book a study room tomorrow 2-4pm to revise*\n"
                    "- *What bookings do I have next week?*\n"
                    "- *Cancel my computer lab booking on Friday*\n"
                    "- *Is group space 1 free tomorrow afternoon?*"
                ),
                "chips": ["Show my upcoming bookings", "Book a study room tomorrow at 2pm", "Help"],
            })

        for i, msg in enumerate(history):
            with st.chat_message(msg["role"], avatar=":material/smart_toy:" if msg["role"] == "assistant" else ":material/person:"):
                st.markdown(msg["text"])
                if msg.get("chips") and i == len(history) - 1:
                    cols = st.columns(len(msg["chips"]))
                    for col, chip in zip(cols, msg["chips"]):
                        if col.button(chip, key=f"chip_{i}_{chip}", width="stretch"):
                            st.session_state[_QUEUED] = chip
                            st.rerun()

        typed = st.chat_input("Type a request, e.g. book computer lab 1 on Friday at 10 for 2 hours")
        message = typed or st.session_state.pop(_QUEUED, None)
        if not message:
            return
        history.append({"role": "user", "text": message})
        assistant = BookingAssistant(api, user, st.session_state[_STATE])
        try:
            reply = assistant.respond(message)
        except Exception as error:  # noqa: BLE001 - keep the chat alive, show what failed
            st.session_state[_STATE] = new_state()
            reply = Reply(f"Something went wrong on my side ({type(error).__name__}: {error}). "
                          "I've reset this conversation; please try again.")
        history.append({"role": "assistant", "text": reply.text, "chips": reply.suggestions})
        if reply.changed:
            st.cache_data.clear()  # other pages show the new state straight away
        st.rerun()
