"""Retention and deletion, used on two pages."""
import streamlit as st

from dashboard import state, ui


def retention(where):
    with state.store() as store:
        current = store.retention_days
    with st.container(horizontal=True, vertical_alignment="bottom", gap="small"):
        days = st.number_input("Delete events after (days)", 0, 3650, current, key=f"days_{where}",
                               help="0 keeps events until you delete them.", width=200)
        if st.button("Save", key=f"save_{where}", disabled=days == current):
            with state.store() as store:
                removed = store.set_retention(days)
            st.toast(f"Saved. {removed} older event(s) deleted.", icon=":material/check:")
            st.rerun()


def delete_all(where):
    name = "simulated" if state.is_demo() else "recorded"
    with state.store() as store:
        total = store.count()
    sure = st.checkbox(f"I want to delete all {total} {name} events, their notifications and "
                       "session statistics", key=f"sure_{where}")
    if st.button("Delete everything", key=f"delete_{where}", disabled=not (sure and total),
                 icon=":material/delete:"):
        with state.store() as store:
            store.delete_all()
        st.session_state.pop(f"sure_{where}")
        st.toast("Everything was deleted.", icon=":material/delete:")
        st.rerun()
    ui.note("Deleting cannot be undone. In demo mode it only affects your own demo.")
