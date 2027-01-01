"""AppTest exercises the normal Streamlit entry point without provider credentials."""

from streamlit.testing.v1 import AppTest


def _button(app, label):
    return next(button for button in app.button if button.label == label)


def test_ui_search_select_review_confirm_history_and_reset(monkeypatch):
    monkeypatch.setenv("SKYBOT_MODE", "llm")
    monkeypatch.setenv("GEMINI_API_KEY", "unused-synthetic-test-key")
    app = AppTest.from_file("streamlit_app.py", default_timeout=20).run()
    assert not app.exception
    assert "Offline" in app.info[0].value

    app.chat_input[0].set_value("Find flights from JFK to LAX tomorrow").run()
    assert not app.exception and len(app.radio[0].options) == 2
    assert not any(button.label == "Confirm simulated booking" for button in app.button)

    _button(app, "Review selected flight").click().run()
    assert _button(app, "Confirm simulated booking")
    assert not app.session_state.skybot.bookings
    app.radio[0].set_value(2).run()
    assert not any(button.label == "Confirm simulated booking" for button in app.button)

    _button(app, "Review selected flight").click().run()
    _button(app, "Confirm simulated booking").click().run()
    assert not app.exception
    assert "Simulated booking complete · DEMO-" in app.success[0].value
    booking = next(iter(app.session_state.skybot.bookings.values()))
    assert booking.offer == app.session_state.skybot.flights[1]
    app.chat_input[0].set_value("I prefer an aisle seat").run()
    assert app.session_state.skybot.preferences == {"seat": "aisle"}

    other = AppTest.from_file("streamlit_app.py", default_timeout=20).run()
    assert not other.session_state.skybot.bookings and not other.session_state.skybot.preferences
    _button(app, "Reset session").click().run()
    assert not app.exception
    session = app.session_state.skybot
    assert not (session.flights or session.bookings or session.preferences or session.messages)
    assert not session.routes


def test_structured_flight_search_form_works():
    app = AppTest.from_file("streamlit_app.py", default_timeout=20).run()
    _button(app, "Search demo flights").click().run()
    assert not app.exception and len(app.radio[0].options) == 2
    next(widget for widget in app.text_input if widget.label == "To").set_value("ZZZ")
    _button(app, "Search demo flights").click().run()
    assert not app.exception and not app.radio
