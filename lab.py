"""Standalone PoC V0.1 Streamlit interface (Page 04)."""

import streamlit as st
from openai import APIError, APITimeoutError, AuthenticationError, RateLimitError

from app.llm import DEFAULT_INSTRUCTIONS, generate

st.title("AI Advisors Lab — V0.1")
st.caption("Internal experiment only. Synthetic data only; not professional advice.")

question = st.text_area("Question", max_chars=8000)
instructions = st.text_area(
    "Instructions",
    value=DEFAULT_INSTRUCTIONS,
    max_chars=4000,
)

if st.button("Generate response"):
    if not question.strip():
        st.warning("Enter a question.")
    else:
        try:
            with st.spinner("Requesting model response..."):
                result = generate(question, instructions)
            if result["status"] != "completed" or not result["text"].strip():
                st.warning("Response incomplete or empty. Do not treat as a pass.")
            if result["text"]:
                st.markdown(result["text"])
            st.json({k: v for k, v in result.items() if k != "text"})
        except AuthenticationError:
            st.error("Authentication failed. Check authorized configuration.")
        except RateLimitError:
            st.error("Rate or quota limit reached. Review budget and provider settings.")
        except APITimeoutError:
            st.error("Request timed out. Review network and timeout before retrying.")
        except ValueError:
            st.error("Invalid input or local configuration.")
        except APIError:
            st.error("Provider request failed. Review sanitized diagnostics.")
