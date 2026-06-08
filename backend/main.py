import io
import re
import uuid
from typing import List, Optional
from fastapi import FastAPI, UploadFile, File, HTTPException
from pydantic import BaseModel
import pymongo
import pypdf
from sentence_transformers import SentenceTransformer, util

app = FastAPI(
    title="AI Resume Screening & Ranking Engine",
    description="FastAPI Backend powered by MongoDB and Sentence-Transformers.",
    version="1.0.0"
)

# Database Connection
try:
    client = pymongo.MongoClient("mongodb://localhost:27017/", serverSelectionTimeoutMS=2000)
    db = client["resume_screener_db"]
    jobs_collection = db["jobs"]
    resumes_collection = db["resumes"]
    client.server_info()
except Exception:
    print("\n⚠️ WARNING: Could not connect to MongoDB. Ensure your MongoDB service is running!\n")

model = SentenceTransformer('all-MiniLM-L6-v2')

MASTER_SKILLS = [
    "aws", "gcp", "azure", "docker", "kubernetes", "python", "sql", "mongodb", 
    "git", "rest api", "cloud computing", "fastapi", "uvicorn", "pypdf", 
    "machine learning", "data science", "java", "javascript", "react", "node.js"
]

class JobCreate(BaseModel):
    title: str
    description: str
    required_skills: Optional[List[str]] = None

def extract_skills_from_text(text: str) -> List[str]:
    if not text:
        return []
    text_lower = text.lower()
    extracted = []
    for skill in MASTER_SKILLS:
        pattern = r'\b' + re.escape(skill) + r'\b'
        if re.search(pattern, text_lower):
            extracted.append(skill)
    return extracted

def extract_text_from_pdf(file_bytes: bytes) -> str:
    try:
        reader = pypdf.PdfReader(io.BytesIO(file_bytes))
        extracted_text = ""
        for page in reader.pages:
            page_text = page.extract_text()
            if page_text:
                extracted_text += page_text + " "
        return extracted_text.strip()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to read PDF: {str(e)}")

def extract_contact_info(text: str):
    email_match = re.search(r'[\w\.-]+@[\w\.-]+\.\w+', text)
    phone_match = re.search(r'\+?\d[\d\s-]{8,14}\d', text)
    email = email_match.group(0) if email_match else "unknown@gmail.com"
    phone = phone_match.group(0) if phone_match else "Not Mentioned"
    return email, phone

def process_and_save_resume(filename: str, file_bytes: bytes) -> List[str]:
    raw_text = extract_text_from_pdf(file_bytes)
    if not raw_text.strip():
        raise ValueError("PDF is blank or unreadable.")
        
    email, phone = extract_contact_info(raw_text)
    detected_skills = extract_skills_from_text(raw_text)
    
    resume_document = {
        "_id": str(uuid.uuid4()),
        "filename": filename,
        "email": email,
        "phone": phone,
        "raw_text": raw_text,
        "skills": detected_skills
    }
    
    resumes_collection.insert_one(resume_document)
    return detected_skills

@app.post("/jobs")
async def create_job(job: JobCreate):
    job_id = str(uuid.uuid4())
    if job.required_skills and job.required_skills != ["string"]:
        processed_skills = [s.lower().strip() for s in job.required_skills if s.strip()]
    else:
        processed_skills = extract_skills_from_text(job.description)
        processed_skills.extend(extract_skills_from_text(job.title))
        processed_skills = list(set(processed_skills))

    job_document = {
        "_id": job_id,
        "title": job.title,
        "description": job.description,
        "skills": processed_skills
    }
    jobs_collection.insert_one(job_document)
    return {"message": "Job profile created!", "job_id": job_id, "auto_extracted_skills": processed_skills}

@app.post("/resumes")
async def upload_single_resume(file: UploadFile = File(...)):
    if not file.filename.lower().endswith('.pdf'):
        raise HTTPException(status_code=400, detail="Only PDF documents are supported.")
    try:
        file_bytes = await file.read()
        detected_skills = process_and_save_resume(file.filename, file_bytes)
        return {"message": f"Successfully parsed and stored individual profile for {file.filename}!", "skills_extracted": detected_skills}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))

@app.post("/resumes/batch")
async def upload_batch_resumes(files: List[UploadFile] = File(...)):
    saved_count = 0
    failed_files = []
    
    for file in files:
        if not file.filename.lower().endswith('.pdf'):
            failed_files.append({"filename": file.filename, "reason": "Not a PDF file."})
            continue
        try:
            file_bytes = await file.read()
            process_and_save_resume(file.filename, file_bytes)
            saved_count += 1
        except Exception as e:
            failed_files.append({"filename": file.filename, "reason": str(e)})

    return {
        "message": f"Successfully processed batch upload of {saved_count} resumes.",
        "successful_uploads": saved_count,
        "failed_uploads_count": len(failed_files),
        "failed_files": failed_files
    }

@app.get("/rank/{job_id}")
async def rank_resumes(job_id: str):
    job = jobs_collection.find_one({"_id": job_id})
    if not job:
        raise HTTPException(status_code=404, detail="Job Profile ID does not exist.")
        
    target_skills = job.get("skills", [])
    job_description = job.get("description", "")
    
    all_resumes = list(resumes_collection.find({}))
    if not all_resumes:
        return []
        
    job_vector = model.encode(job_description, convert_to_tensor=True)
    compiled_rankings = []
    
    for cv in all_resumes:
        cv_skills = cv.get("skills", [])
        cv_text = cv.get("raw_text", "")
        
        matched = [sk for sk in target_skills if sk in cv_skills]
        missing = [sk for sk in target_skills if sk not in cv_skills]
        
        skill_score = (len(matched) / len(target_skills) * 100.0) if target_skills else 0.0
        
        if cv_text:
            cv_vector = model.encode(cv_text, convert_to_tensor=True)
            cosine_similarity = util.cos_sim(job_vector, cv_vector).item()
            semantic_score = max(0.0, min(100.0, cosine_similarity * 100.0))
        else:
            semantic_score = 0.0
            
        final_composite_score = (0.70 * skill_score) + (0.30 * semantic_score)
        
        compiled_rankings.append({
            "filename": cv.get("filename"),
            "email": cv.get("email"),
            "phone": cv.get("phone"),
            "score": round(final_composite_score, 1),
            "skill_score": round(skill_score, 1),
            "semantic_score": round(semantic_score, 1),
            "matched_skills": matched,
            "missing_skills": missing
        })
        
    compiled_rankings.sort(key=lambda item: item["score"], reverse=True)
    for index, record in enumerate(compiled_rankings):
        record["rank"] = index + 1
    return compiled_rankings

# SYSTEM FLUSH OPERATION: Drops all items entirely from the collections
@app.delete("/system/clear")
async def clear_database():
    jobs_collection.delete_many({})
    resumes_collection.delete_many({})
    return {"status": "success", "message": "Database wiped clean! All documents deleted successfully."}