import streamlit as st
import requests
import pandas as pd

BACKEND_URL = "http://127.0.0.1:8000"

st.set_page_config(page_title="AI Recruiter Dashboard", page_icon="💼", layout="wide")

# Persistent memory tracker across layout tabs
if "active_job_id" not in st.session_state:
    st.session_state["active_job_id"] = ""

st.title("💼 AI Resume Screening & Ranking Dashboard")
st.markdown("Transforming raw applicant profiles into smart ranked pipelines.")

# Sidebar System Reset Tool with Explicit Success Message Feedback
with st.sidebar:
    st.header("⚙️ System Utilities")
    st.write("Wipe old evaluation data from your local database collection instantly:")
    if st.button("🚨 Flush Entire Database", type="secondary"):
        try:
            res = requests.delete(f"{BACKEND_URL}/system/clear")
            if res.status_code == 200:
                st.session_state["active_job_id"] = ""
                # Display your requested explicit complete success response toast notification
                st.success("Database wiped clean! All documents deleted successfully.")
        except Exception as e:
            st.error(f"Failed to clear database: {e}")

tab1, tab2, tab3 = st.tabs(["🎯 1. Create Job Profile", "📁 2. Upload Resumes", "📊 3. Rank & Screen"])

# -------------------------------------------------------------------------
# TAB 1: CREATE JOB PROFILE
# -------------------------------------------------------------------------
with tab1:
    st.header("Create a New Job Description")
    title = st.text_input("Job Title", placeholder=" ")
    description = st.text_area("Job Description", placeholder=" ")
    
    if st.button("Generate & Save Job Profile", type="primary"):
        if not title or not description:
            st.error("Please fill in both fields!")
        else:
            payload = {"title": title, "description": description, "required_skills": ["string"]}
            try:
                response = requests.post(f"{BACKEND_URL}/jobs", json=payload)
                if response.status_code == 200:
                    data = response.json()
                    st.session_state["active_job_id"] = data["job_id"]
                    st.success(data["message"])
                    st.info(f"**Generated Job ID:** `{data['job_id']}` (Automatically loaded into screening tab!)")
                    st.write("**AI Auto-Extracted Skills Blueprint:**")
                    st.json(data["auto_extracted_skills"])
            except Exception as e:
                st.error(f"Connection Error: {e}")

# -------------------------------------------------------------------------
# TAB 2: UPLOAD RESUMES (SIMPLE TRACKING)
# -------------------------------------------------------------------------
with tab2:
    st.header("Add Candidate Resumes to Database")
    upload_type = st.radio("Select Upload Mode:", ["Single Resume Upload", "Batch/Bulk Resume Upload"])
    
    if upload_type == "Single Resume Upload":
        single_file = st.file_uploader("Choose an individual candidate PDF resume", type=["pdf"], key="single")
        if st.button("Process Single Resume", type="primary"):
            if single_file is not None:
                files = {"file": (single_file.name, single_file.getvalue(), "application/pdf")}
                with st.spinner("Parsing individual profile..."):
                    try:
                        response = requests.post(f"{BACKEND_URL}/resumes", files=files)
                        if response.status_code == 200:
                            st.success(response.json()["message"])
                        else:
                            st.error(response.json().get("detail", "Error processing file."))
                    except Exception as e:
                        st.error(f"Connection Error: {e}")
            else:
                st.warning("Please upload a PDF file first.")
                
    else:
        batch_files = st.file_uploader("Select multiple candidate PDF resumes", type=["pdf"], accept_multiple_files=True, key="batch")
        if st.button("Process Batch Upload", type="primary"):
            if batch_files:
                files_payload = [("files", (f.name, f.getvalue(), "application/pdf")) for f in batch_files]
                with st.spinner(f"Processing batch of {len(batch_files)} resumes..."):
                    try:
                        response = requests.post(f"{BACKEND_URL}/resumes/batch", files=files_payload)
                        if response.status_code == 200:
                            data = response.json()
                            st.success(data["message"])
                            st.metric("Successful Saved Entries", data["successful_uploads"])
                        else:
                            st.error(response.text)
                    except Exception as e:
                        st.error(f"Connection Error: {e}")
            else:
                st.warning("Please select at least two PDF files for batch processing.")

# -------------------------------------------------------------------------
# TAB 3: RANK & SCREEN CANDIDATES (CLEAN COMPACT GRAPH LAYOUT)
# -------------------------------------------------------------------------
with tab3:
    st.header("Rank & Screen Applicants")
    rank_job_id = st.text_input("Execute Ranking For Job Profile ID", value=st.session_state["active_job_id"], placeholder="Paste UUID here...")
    
    if st.button("Calculate Rankings", type="primary"):
        if not rank_job_id.strip():
            st.error("Please enter a valid Job ID.")
        else:
            with st.spinner("Analyzing candidate alignments..."):
                try:
                    response = requests.get(f"{BACKEND_URL}/rank/{rank_job_id.strip()}")
                    if response.status_code == 200:
                        rankings = response.json()
                        if not rankings:
                            st.warning("No candidate records found in the database. Please go to Tab 2 first!")
                        else:
                            st.balloons()
                            
                            # Restored Clean Table Overview
                            st.subheader("🏆 Leaderboard Overview")
                            df_data = []
                            for r in rankings:
                                df_data.append({
                                    "Rank": r["rank"],
                                    "Candidate File": r["filename"],
                                    "Overall Score (%)": r["score"],
                                    "Skill Score (%)": r["skill_score"],
                                    "Semantic Context Score (%)": r["semantic_score"],
                                    "Email ID": r["email"]
                                })
                            st.dataframe(pd.DataFrame(df_data), use_container_width=True)
                            
                            # Clean profile drop-downs from your dashboard screenshots
                            st.subheader("🔍 Individual Applicant Skill Breakdown")
                            for person in rankings:
                                with st.expander(f"Rank #{person['rank']} — {person['filename']} Details"):
                                    col1, col2 = st.columns(2)
                                    with col1:
                                        st.markdown("✅ **Matched Competencies:**")
                                        if person["matched_skills"]:
                                            st.write(", ".join([f"`{sk}`" for sk in person["matched_skills"]]))
                                        else:
                                            st.caption("No matching skills identified.")
                                    with col2:
                                        st.markdown("❌ **Missing Skills Gaps:**")
                                        if person["missing_skills"]:
                                            st.write(", ".join([f" :red[`{sk}`]" for sk in person["missing_skills"]]))
                                        else:
                                            st.caption("Perfect checklist match!")
                except Exception as e:
                    st.error(f"Connection Error: {e}")