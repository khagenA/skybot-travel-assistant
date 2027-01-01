"""SkyBot's Streamlit demo and application-controlled booking workflow."""

from datetime import date, timedelta

import streamlit as st

from app.agent import MAX_MESSAGE, chat
from app.config import read_settings
from app.debug import configure_logging, event
from app.memory import DEMO_PASSENGER, Session
from app.mock_flights import ROUTES, SyntheticFlights
from app.offline import HELP
from app.tools import ToolDispatcher, search_flights

st.set_page_config(page_title="SkyBot · Travel Assistant", page_icon="✈", layout="wide")
configure_logging()
settings = read_settings()
if "skybot" not in st.session_state:
    st.session_state.skybot = Session()
    st.session_state.notice = ""

session = st.session_state.skybot
tools = ToolDispatcher(session, SyntheticFlights())
st.title("SkyBot")
st.write("Agentic AI travel assistant")
st.caption("Independent portfolio demonstration · US domestic flight scenarios")
if settings.provider:
    st.info(f"LLM-assisted · {settings.provider.title()} · {settings.model}")
    st.caption("This mode sends chat and selected tool observations to the configured provider.")
else:
    st.info("Offline demonstration · no provider connection")
if settings.notice:
    st.warning(settings.notice)
st.caption(
    "Fictional airlines, schedules, fares, seats, deals, and reviews. "
    "All bookings are local simulations. Use synthetic details only."
)

with st.sidebar:
    st.header("Your session")
    if st.button("Reset session", key="reset"):
        event("session_reset")
        for key in list(st.session_state):
            if key.startswith("skybot_") or key in ("skybot", "notice"):
                del st.session_state[key]
        st.rerun()
    st.subheader("Preferences")
    if session.preferences:
        for key, value in session.preferences.items():
            st.text(f"{key.replace('_', ' ').title()}: {value}")
    else:
        st.caption("Ask in chat to save a seat, departure time, or budget preference.")
    if session.routes:
        st.subheader("Saved demo routes")
        for route, count in session.routes.most_common(5):
            st.text(f"{route} · {count}")
    st.subheader("Simulated booking history")
    for booking in reversed(list(session.bookings.values())):
        offer = booking.offer
        st.text(f"{offer.origin} → {offer.destination} · {offer.date}\n{booking.reference}")
    if not session.bookings:
        st.caption("No simulated bookings in this session.")

chat_col, flights_col = st.columns((1, 1), gap="large")
with chat_col:
    st.header("Travel chat")
    if not session.messages:
        st.caption(HELP)
    if message := st.chat_input(
        "Ask about demo flights or deals", max_chars=MAX_MESSAGE, key="skybot_chat"
    ):
        st.session_state.notice = ""
        with st.spinner("Checking your request…"):
            chat(message, tools, settings)
        st.rerun()
    for role, content in session.messages:
        with st.chat_message(role):
            st.text(content)

with flights_col:
    st.header("Flight search")
    st.caption("Synthetic demo data · " + ", ".join(f"{a}–{b}" for a, b in ROUTES))
    with st.form("skybot_search"):
        left, right = st.columns(2)
        origin = left.text_input("From", value="JFK", max_chars=3, key="skybot_origin")
        destination = right.text_input("To", value="LAX", max_chars=3, key="skybot_destination")
        today = date.today()
        departure = st.date_input(
            "Departure",
            value=today + timedelta(days=1),
            min_value=today,
            max_value=today + timedelta(days=365),
            key="skybot_date",
        )
        if st.form_submit_button("Search demo flights", type="primary"):
            result = search_flights(
                session, tools.flights, origin, destination, departure.isoformat(), today
            )
            st.session_state.notice = result.message
            st.rerun()
    if st.session_state.notice:
        st.write(st.session_state.notice)

    if session.flights:
        first = session.flights[0]
        st.subheader(f"{first.origin} → {first.destination} · {first.date}")
        st.caption("Simulated flight options")
        labels = {
            index: flight.display(index) for index, flight in enumerate(session.flights, start=1)
        }
        choice = st.radio(
            "Choose a simulated flight",
            options=list(labels),
            format_func=labels.__getitem__,
            key=f"skybot_offer_{session.search_id}",
        )
        if session.pending and session.pending.offer != session.flights[choice - 1]:
            session.pending = None
        if st.button("Review selected flight", key="skybot_review"):
            session.select(session.search_id, choice)
        if pending := session.pending:
            st.subheader("Confirm simulated booking")
            st.text(f"{pending.offer.display(choice)}\nPassenger: {DEMO_PASSENGER}")
            existing = session.bookings.get((pending.search_id, pending.offer.id))
            if existing:
                st.success(f"Simulated booking complete · {existing.reference}")
            elif st.button(
                "Confirm simulated booking", type="primary", key=f"skybot_confirm_{pending.token}"
            ):
                booking = session.confirm_simulated(pending.token)
                if booking:
                    st.rerun()
                st.warning("That offer changed. Review the current selection again.")
