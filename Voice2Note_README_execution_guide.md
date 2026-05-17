# Voice2Note – Execution Guide (Updated)

## 🚀 Daily Use (Fastest Way)

### Option 1 – One Command (Recommended)

Create a launcher script:

run_voice2note.ps1

```powershell
& "C:\Users\micha\Documents\DEV\envs\main-venv\Scripts\python.exe" `
"C:\Users\micha\Documents\DEV\voice2note\watch_intake.py"
```

Run it:

```powershell
.un_voice2note.ps1
```

---

## 🧠 Two Ways to Run the Program

### 1. VS Code Session (Development Mode)

Use this when:
- debugging
- installing packages
- editing code

Steps:

```powershell
cd C:\Users\micha\Documents\DEV\voice2note
..\envs\main-venv\Scripts\Activate.ps1
python .\watch_intake.py
```

Notes:
- Activation ensures `python` and `pip` point to the virtual environment
- Best for development work

---

### 2. Direct Execution (Production Mode)

Use this for:
- automation
- reliability
- avoiding environment issues

```powershell
& "C:\Users\micha\Documents\DEV\envs\main-venv\Scripts\python.exe" `
"C:\Users\micha\Documents\DEV\voice2note\watch_intake.py"
```

Key Insight:
- No environment activation required
- Fully deterministic execution
- Preferred for real usage

---

## ⚙️ One-Time Setup

Install dependency:

```powershell
python -m pip install faster-whisper
```

Only required when:
- setting up new environment
- dependency changes

---

## 🔁 Processing Flow

Phone → Google Drive → Local Sync → watch_intake.py → main.py → Notion

---

## 📁 Key Folders

- inbox_audio → intake queue  
- processed_inbox_audio → completed  
- failed_inbox_audio → errors  

---

## ⚠️ Notes

- inbox_audio should remain empty after processing
- watcher prevents duplicate execution
- FFmpeg is local (no PATH dependency)

---

## 🧩 Recommendation

Use the PowerShell launcher script for daily use.

- fastest workflow
- no environment activation
- reduces human error

