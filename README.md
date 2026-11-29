# 🚀 AI Career Coach

An AI-powered career guidance application that helps users analyze their resumes, identify skill gaps, explore suitable career paths, and prepare for interviews.

## 📌 Project Overview

AI Career Coach is designed to support students and job seekers in their career development. It analyzes uploaded resumes and provides personalized career recommendations based on skills, experience, and career interests.

## ✨ Features

- **Resume Analysis:** Upload and analyze your resume.
- **Skill Extraction:** Automatically identify technical and professional skills.
- **Skill Gap Analysis:** Identify missing skills and areas for improvement.
- **Career Recommendations:** Suggest suitable career paths based on your profile.
- **Resume Scoring:** Evaluate your resume.
- **Interview Preparation:** Practice interview questions.
- **AI Integration:** Generate intelligent career guidance.

## 🛠️ Technologies Used

- Python
- Streamlit
- Natural Language Processing (NLP)
- Large Language Models (LLMs)
- JSON
- PyPDF

## 📂 Project Structure

```text
AI-Career-Coach/
│
├── app.py
├── config.py
├── requirements.txt
├── README.md
├── .env.example
│
├── core/
│   ├── career_matcher.py
│   ├── interview.py
│   ├── llm.py
│   ├── resume_parser.py
│   ├── resume_score.py
│   ├── skill_extractor.py
│   └── storage.py
│
├── data/
│   ├── careers.json
│   └── interview_questions.json
│
├── tests/
│
└── .streamlit/
    └── config.toml
```

## ⚙️ Installation and Setup

### 1. Clone the repository

```bash
git clone https://github.com/shanmugapriyabalusamy/AI-Career-Coach.git
```

### 2. Navigate to the project folder

```bash
cd AI-Career-Coach
```

### 3. Create a virtual environment

```bash
python -m venv venv
```

### 4. Activate the virtual environment

Windows:

```bash
venv\Scripts\activate
```

### 5. Install dependencies

```bash
pip install -r requirements.txt
```

### 6. Run the application

```bash
streamlit run app.py
```

## 🎯 Project Objective

To provide intelligent career guidance by combining resume analysis, skill assessment, and AI-powered recommendations to help students and job seekers make better career decisions.

## 👩‍💻 Developed By

**B. Shanmugapriya**

GitHub: [shanmugapriyabalusamy](https://github.com/shanmugapriyabalusamy)

---

⭐ If you find this project useful, feel free to explore and contribute!
