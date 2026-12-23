"""Separate planned future dates from gaps in historical rule coverage."""

from datetime import date, timedelta

import streamlit as st

from thirdcheck.periods import engagement_period as catalog_period


def today():
    return date.today()


def future_notice(engagement):
    end = engagement["end"]
    if end > today():
        st.info(f"Your audit end date of {end:%B} {end.day}, {end.year} is in the future.")


def engagement_period(test, engagement):
    """Only assess coverage through today. Keep the full engagement dates intact."""
    as_of = today()
    start, end = engagement["start"], engagement["end"]
    if end <= as_of:
        return catalog_period(test, engagement)
    if start > as_of:
        info = {"status": "Future period", "versions": [], "unverified_periods": []}
    else:
        info = catalog_period(test, {**engagement, "end": as_of})
    return {**info, "as_of": as_of.isoformat(),
            "future_period": {"from": max(start, as_of + timedelta(days=1)).isoformat(),
                              "through": end.isoformat()}}
