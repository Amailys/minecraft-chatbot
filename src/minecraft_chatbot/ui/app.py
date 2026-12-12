"""Streamlit frontend for the Minecraft RAG chatbot.

It contains no RAG code: it sends the question to the backend API (POST /ask) and displays the reply.

Run:  minecraft-chatbot serve     (terminal 1, the API)
      minecraft-chatbot app       (terminal 2, this interface)
The API address is read from the API_URL environment variable (default http://localhost:8000).
"""
import requests
import streamlit as st

from minecraft_chatbot import config

API_URL = config.API_URL

st.set_page_config(page_title="Minecraft wiki chatbot", page_icon="⛏️")
st.title("⛏️ Minecraft wiki chatbot")
st.caption("Local RAG over a subset of the English Minecraft Wiki (tools, armor, basic blocks, some mobs). "
           "It answers only from the retrieved wiki excerpts and says so when it does not know.")

engine = st.sidebar.radio(
    "Engine",
    ["Plain Python (no framework)", "LangChain"],
    help="Both engines use the same index, prompt and model; the LangChain one is the same pipeline rebuilt with LCEL.",
)
st.sidebar.markdown(f"Model: `{config.CHAT_MODEL}`")


def call_api(question, engine_name):
    r = requests.post(f"{API_URL}/ask",
                      json={"question": question, "engine": "langchain" if engine_name == "LangChain" else "python"},
                      timeout=900)
    if not r.ok:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text
        raise RuntimeError(f"API error {r.status_code}: {detail}")
    data = r.json()
    return data["answer"], data["sources"]


with st.form("question_form"):
    question = st.text_input("Your question", placeholder="How do I craft a bow?")
    submitted = st.form_submit_button("Ask")

if submitted and question.strip():
    try:
        with st.spinner("Searching the wiki and generating the answer..."):
            answer, sources = call_api(question.strip(), engine)
    except requests.exceptions.ConnectionError:
        st.error(f"Cannot reach the API at {API_URL}. Start it with: minecraft-chatbot serve")
        st.stop()
    except Exception as e:
        st.error(str(e))
        st.stop()

    st.subheader("Answer")
    st.write(answer)

    st.subheader("Sources")
    st.caption("[n] matches the citations in the answer. ✅ = cited in the answer.")
    for s in sources:
        mark = "✅" if s.get("cited") else "▫️"
        st.markdown(f"{mark} **[{s['n']}]** [{s['page']} > {s['section']}]({s['url']})")

st.divider()
st.caption("Content from [minecraft.wiki](https://minecraft.wiki), licensed under "
           "[CC BY-NC-SA 3.0](https://creativecommons.org/licenses/by-nc-sa/3.0/). "
           "This project is non-commercial and not affiliated with Mojang or Microsoft.")
