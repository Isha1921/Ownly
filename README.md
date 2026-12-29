# OWNLY

OWNLY is a React receipt scanner and warranty vault with a FastAPI backend.

## Run locally

Install the Python dependencies once:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Activate the virtual environment, then start the API in one terminal:

```powershell
.\.venv\Scripts\Activate.ps1
npm run backend
```

Start the frontend in a second terminal:

```powershell
npm install
npm run dev
```

Open the Vite URL shown in the terminal (usually `http://localhost:5173`). The frontend connects to the API at port 8000 by default. Set `VITE_API_BASE_URL` in a root `.env` file if the API is hosted elsewhere. Optional settings are documented in `.env.example`.

## Email reminders

Copy `.env.example` to `.env` and fill in your email provider's SMTP host, port, sender address, and credentials. For Gmail, use `smtp.gmail.com`, port `587`, TLS enabled, and a Google App Password. Use a sender address authorized by the provider. Keep `.env` private and restart the backend after changing it.

When SMTP is configured, OWNLY sends one reminder seven days before each saved warranty expires. The background job checks hourly and processes at most 100 reminders per pass; successful sends are recorded so they are not sent again. In the scanner, choose a warranty period and use **Send a test email** to check the SMTP setup before relying on reminders. If settings are missing or invalid, the app displays that delivery error.

Receipt scanning uses Tesseract when it is installed. Set `TESSERACT_CMD` if its executable is not on `PATH`. The app can still start without an OCR installation, but scanning needs Tesseract available.

## Production frontend

```powershell
npm run build
npm run preview
```
