import os
import re
import time
import random
import logging
from typing import List, Dict, Any
import streamlit as st
from instagrapi import Client
from instagrapi.exceptions import (
    ClientError, 
    ClientThrottledError, 
    PleaseWaitFewMinutes, 
    ChallengeRequired, 
    RateLimitError
)

# ==========================================
# PAGE CONFIGURATION (MOBILE OPTIMIZED)
# ==========================================
st.set_page_config(
    page_title="Insta Filter",
    page_icon="📸",
    layout="centered",
    initial_sidebar_state="collapsed"
)

SESSION_FILE = "ig_session.json"

# Streamlit Custom Styling for Mobile Dark UI
st.markdown("""
    <style>
    .stButton>button {
        width: 100%;
        border-radius: 10px;
        height: 3em;
        background-color: #0095f6;
        color: white;
        font-weight: bold;
    }
    .user-card {
        background-color: #1e1e1e;
        padding: 15px;
        border-radius: 12px;
        margin-bottom: 12px;
        border: 1px solid #333;
    }
    .ig-link-btn {
        display: inline-block;
        background-color: #E1306C;
        color: white !important;
        padding: 8px 16px;
        text-decoration: none;
        border-radius: 8px;
        font-weight: bold;
        margin-top: 8px;
        text-align: center;
    }
    </style>
""", unsafe_allow_html=True)

# ==========================================
# HELPERS & AUTHENTICATION
# ==========================================
def human_delay(min_s=3.0, max_s=6.0):
    time.sleep(random.uniform(min_s, max_s))

def extract_username_from_url(url_or_handle: str) -> str:
    match = re.search(r"instagram\.com/([^/?#&]+)", url_or_handle)
    return match.group(1) if match else url_or_handle.strip("@").strip()

def extract_media_pk_from_url(client: Client, post_url_or_code: str) -> str:
    """Safely converts Instagram Reel or Post URLs to Media PK."""
    # Ensure full URL format
    clean_url = post_url_or_code.strip()
    if not clean_url.startswith("http"):
        clean_url = f"https://www.instagram.com/p/{clean_url}/"

    try:
        # Direct conversion via instagrapi helper
        return str(client.media_pk_from_url(clean_url))
    except Exception:
        # Fallback regex extraction for shortcode
        match = re.search(r"instagram\.com/(?:p|reel|tv)/([^/?#&]+)", clean_url)
        if match:
            shortcode = match.group(1)
            return str(client.media_pk_from_code(shortcode))
        raise ValueError(f"Could not parse valid post shortcode from '{post_url_or_code}'")
def get_ig_client(username: str, passw: str) -> Client:
    cl = Client()
    cl.delay_range = [2, 4]
    if os.path.exists(SESSION_FILE):
        try:
            cl.load_settings(SESSION_FILE)
            cl.login(username, passw)
            return cl
        except Exception:
            pass
    cl.login(username, passw)
    cl.dump_settings(SESSION_FILE)
    return cl

# ==========================================
# UPDATED FILTER LOGIC
# ==========================================
def evaluate_user(followers: int, following: int) -> bool:
    """
    STRICT FILTER:
    - Following >= Followers
    - AND Following >= 100
    """
    return (following >= followers) and (following >= 100)

def process_candidates(cl: Client, candidate_ids: List[int], limit: int, status_placeholder) -> List[Dict[str, Any]]:
    matched = []
    
    for idx, user_id in enumerate(candidate_ids, start=1):
        if len(matched) >= limit:
            break

        status_placeholder.text(f"Inspecting profile {idx}/{len(candidate_ids)}... Matched: {len(matched)}/{limit}")

        try:
            info = cl.user_info_v1(user_id)
            human_delay()

            followers = info.follower_count
            following = info.following_count

            # Apply new criteria
            if evaluate_user(followers, following):
                matched.append({
                    "username": info.username,
                    "followers": followers,
                    "following": following,
                    "url": f"https://instagram.com/{info.username}"
                })

        except (ClientThrottledError, PleaseWaitFewMinutes, RateLimitError):
            status_placeholder.warning("Rate limit hit! Cooling down for 3 minutes...")
            time.sleep(180)
        except Exception:
            human_delay(4.0, 7.0)

    return matched

# ==========================================
# STREAMLIT MOBILE INTERFACE
# ==========================================
st.title("📸 IG Profile Filter")
st.caption("Find users where Following ≥ Followers AND Following ≥ 100")

# Input Form
with st.form("extractor_form"):
    st.subheader("1. Instagram Login")
    ig_user = st.text_input("Username", placeholder="your_ig_username")
    ig_pass = st.text_input("Password", type="password")

    st.subheader("2. Target & Source")
    mode = st.radio("Source Mode", ["Profile Followers", "Post Likes"])
    target_input = st.text_input("Target URL / Handle", placeholder="https://instagram.com/target_user")
    max_count = st.number_input("Max Users to Return", min_value=1, max_value=50, value=10)

    submit_btn = st.form_submit_button("🚀 Start Extraction")

# Action Handler
if submit_btn:
    if not ig_user or not ig_pass or not target_input:
        st.error("Please fill in all input fields.")
    else:
        status_box = st.empty()
        status_box.info("Connecting to Instagram...")

        try:
            cl = get_ig_client(ig_user, ig_pass)
            status_box.success("Authenticated successfully!")

            candidate_ids = []
            if mode == "Profile Followers":
                handle = extract_username_from_url(target_input)
                target_uid = cl.user_id_from_username(handle)
                followers_dict = cl.user_followers(target_uid, amount=max_count * 5)
                candidate_ids = list(followers_dict.keys())
            else:
                media_pk = extract_media_pk_from_url(cl, target_input)
                likers = cl.media_likers(media_pk)
                candidate_ids = [u.pk for u in likers]

            results = process_candidates(cl, candidate_ids, max_count, status_box)
            status_box.empty()

            st.subheader(f"Matched Users ({len(results)})")

            if not results:
                st.warning("No users met the criteria in this batch.")

            for user in results:
                st.markdown(f"""
                <div class="user-card">
                    <h3>@{user['username']}</h3>
                    <p>👥 <b>Followers:</b> {user['followers']} | <b>Following:</b> {user['following']}</p>
                    <a href="{user['url']}" target="_blank" class="ig-link-btn">👉 Open IG Profile</a>
                </div>
                """, unsafe_allow_html=True)

        except Exception as e:
            status_box.error(f"Error: {e}")