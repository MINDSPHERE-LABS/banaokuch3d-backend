# Banaokuch3D Backend

FastAPI backend for **Banaokuch3D** (`www.banaokuch3d.com`) — physical 3D printed logos, custom signage, and desk/wall brand models.

## Stack
- FastAPI + Uvicorn
- MongoDB (`motor`)
- Cloudflare R2 (`boto3`)
- Razorpay Checkout & Webhooks
- Gmail SMTP Invoice Dispatch
- WhatsApp Cloud API (OTP & Dispatch updates)

## Local Run
```bash
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
