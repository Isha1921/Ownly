import asyncio
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from html import escape
import hashlib
import hmac
import logging
import os
import re
import secrets
import shutil
import smtplib
import ssl

from dotenv import load_dotenv

from database import SessionLocal, User, UserSession, VaultItem
import cv2
from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
import numpy as np
import pytesseract
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
import spacy
import uvicorn

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ownly.warranty")

TEXT_CLEANUP_PATTERNS = [
    (r'\r+', '\n'),
    (r'[ \t]+', ' '),
    (r'[^A-Za-z0-9\s/.,:()₹$#%&+-]+', ''),
]

REMINDER_DAYS_BEFORE_EXPIRY = 7
REMINDER_CHECK_INTERVAL_SECONDS = max(60, int(os.getenv("REMINDER_CHECK_INTERVAL_SECONDS", "3600")))
REMINDER_BATCH_SIZE = max(1, min(500, int(os.getenv("REMINDER_BATCH_SIZE", "100"))))
SESSION_COOKIE_NAME = "ownly_session"
SESSION_DURATION_DAYS = 30
PASSWORD_HASH_ITERATIONS = 310_000
FRONTEND_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "FRONTEND_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() in {"true", "1", "yes"}


def utc_now_naive() -> datetime:
  return datetime.now(timezone.utc).replace(tzinfo=None)

# Common India customer-care directories used to enrich scanned products.
# OWNLY stores these as editable suggestions; they are not invented OCR values.
BRAND_CUSTOMER_CARE = {
    "sony": "1800 103 7799",
    "samsung": "1800 40 7267864",
    "lg": "1800 315 9999",
    "whirlpool": "1800 208 1800",
    "bosch": "1800 266 1880",
    "haier": "1800 419 9999",
    "panasonic": "1800 103 1333",
    "philips": "1800 102 2929",
    "godrej": "1800 209 5511",
    "voltas": "9650694555",
    "blue star": "1800 209 1177",
    "hitachi": "1800 419 2666",
    "daikin": "1860 180 3900",
    "carrier": "1800 3001 2345",
    "croma": "1800 572 2200",
    "bajaj": "1800 233 8899",
}


def smtp_settings_configured() -> bool:
  username = os.getenv("SMTP_USER", "").strip()
  password = os.getenv("SMTP_PASSWORD", "").strip()
  credentials_are_valid = bool(username) == bool(password)
  return bool(os.getenv("SMTP_HOST", "").strip() and os.getenv("SMTP_FROM", "").strip()) and credentials_are_valid


def add_warranty_years(start_date: date, years: int) -> date:
  try:
    return start_date.replace(year=start_date.year + years)
  except ValueError:
    return start_date.replace(year=start_date.year + years, day=28)


def parse_purchase_date(value: str) -> date:
  formats = (
      "%Y-%m-%d",
      "%d/%m/%Y",
      "%d/%m/%y",
      "%d-%m-%Y",
      "%d-%m-%y",
      "%m/%d/%Y",
      "%m/%d/%y",
      "%m-%d-%Y",
      "%m-%d-%y",
      "%B %d, %Y",
      "%b %d, %Y",
  )
  for date_format in formats:
    try:
      return datetime.strptime(value.strip(), date_format).date()
    except ValueError:
      continue
  raise ValueError("Use YYYY-MM-DD or DD/MM/YYYY for the purchase date.")


def open_smtp_connection():
  host = os.environ["SMTP_HOST"]
  port = int(os.getenv("SMTP_PORT", "587"))
  username = os.getenv("SMTP_USER", "").strip()
  password = os.getenv("SMTP_PASSWORD", "").strip()
  use_tls = os.getenv("SMTP_USE_TLS", "true").lower() in {"true", "1", "yes"}

  if port == 465:
    server = smtplib.SMTP_SSL(host, port, timeout=20, context=ssl.create_default_context())
  else:
    server = smtplib.SMTP(host, port, timeout=20)
    if use_tls:
      server.starttls(context=ssl.create_default_context())
  if username and password:
    server.login(username, password)
  return server


def send_warranty_email(server, item: VaultItem) -> None:
  product_name = item.product_name or "your product"
  expiry_label = item.warranty_expiry.strftime("%B %d, %Y")
  message = EmailMessage()
  message["Subject"] = f"Warranty reminder: {product_name} expires {expiry_label}"
  message["From"] = os.environ["SMTP_FROM"]
  message["To"] = item.warranty_email
  message.set_content(
      f"Hello,\n\nThis is a reminder from OWNLY that the warranty for "
      f"{product_name} is set to expire on {expiry_label}.\n\n"
      "Please keep your purchase receipt and warranty documents available "
      "if you need to contact the manufacturer.\n\n"
      "You can review this item in your OWNLY digital vault.\n\n"
      "Regards,\nThe OWNLY Team"
  )
  message.add_alternative(
      f"""<!doctype html><html><body style="margin:0;background:#f5f5ef;font-family:Arial,sans-serif;color:#25291f">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="padding:32px 12px"><tr><td align="center">
<table role="presentation" width="600" cellspacing="0" cellpadding="0" style="max-width:600px;background:#fffefa;border:1px solid #e9e8df;border-radius:14px">
<tr><td style="padding:28px 32px;background:#52634d;color:white;border-radius:14px 14px 0 0;font-size:20px;font-weight:700">OWNLY <span style="font-size:14px;font-weight:400">Warranty reminder</span></td></tr>
<tr><td style="padding:32px;line-height:1.65"><p>Hello,</p><p>The warranty for <strong>{escape(product_name)}</strong> is set to expire on <strong>{escape(expiry_label)}</strong>.</p><p>Please keep your purchase receipt and warranty documents available if you need to contact the manufacturer.</p><p>You can review this item in your OWNLY digital vault.</p></td></tr>
<tr><td style="padding:18px 32px;border-top:1px solid #e9e8df;color:#818477;font-size:12px">A helpful reminder from the OWNLY team.</td></tr></table></td></tr></table></body></html>""",
      subtype="html",
  )
  server.send_message(message)


def send_test_email(recipient: str) -> None:
  message = EmailMessage()
  message["Subject"] = "OWNLY email notifications are ready"
  message["From"] = os.environ["SMTP_FROM"]
  message["To"] = recipient
  message.set_content(
      "Hello,\n\nThis is a test message from OWNLY. Email delivery is configured. "
      "You will receive warranty reminders at this address.\n\nRegards,\nThe OWNLY Team"
  )
  message.add_alternative(
      "<html><body style='font-family:Arial,sans-serif;color:#25291f'>"
      "<h2 style='color:#52634d'>OWNLY notifications are ready</h2>"
      "<p>Email delivery is configured. You will receive warranty reminders at this address.</p>"
      "<p>Regards,<br>The OWNLY Team</p></body></html>",
      subtype="html",
  )
  with open_smtp_connection() as server:
    server.send_message(message)


def send_due_warranty_reminders() -> int:
  if not smtp_settings_configured():
    logger.warning(
        "Warranty reminders are not being sent: configure SMTP_HOST and SMTP_FROM, "
        "and provide SMTP_USER plus SMTP_PASSWORD together when authentication is required."
    )
    return 0

  today = date.today()
  reminder_deadline = today + timedelta(days=REMINDER_DAYS_BEFORE_EXPIRY)
  db = SessionLocal()
  sent_count = 0
  try:
    due_items = (
        db.query(VaultItem)
        .filter(
            VaultItem.warranty_email.isnot(None),
            VaultItem.warranty_email != "",
            VaultItem.warranty_expiry > today,
            VaultItem.warranty_expiry <= reminder_deadline,
            VaultItem.warranty_reminder_sent_at.is_(None),
        )
        .order_by(VaultItem.warranty_expiry.asc(), VaultItem.id.asc())
        .limit(REMINDER_BATCH_SIZE)
        .all()
    )
    if not due_items:
      return 0

    sent_items = []
    try:
      with open_smtp_connection() as server:
        for item in due_items:
          try:
            send_warranty_email(server, item)
            sent_items.append(item)
          except Exception:
            logger.exception("Failed to send warranty reminder for vault item id=%s.", item.id)
    except Exception:
      logger.exception("Could not connect to the configured SMTP server.")
      return 0

    if sent_items:
      sent_at = utc_now_naive()
      for item in sent_items:
        item.warranty_reminder_sent_at = sent_at
      db.commit()
      sent_count = len(sent_items)
      logger.info("Sent %s warranty reminder email(s).", sent_count)
  finally:
    db.close()

  return sent_count


async def warranty_reminder_loop() -> None:
  while True:
    try:
      await asyncio.to_thread(send_due_warranty_reminders)
    except Exception:
      logger.exception("Warranty reminder check failed.")
    await asyncio.sleep(REMINDER_CHECK_INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(_app: FastAPI):
  reminder_task = asyncio.create_task(warranty_reminder_loop())
  try:
    yield
  finally:
    reminder_task.cancel()
    try:
      await reminder_task
    except asyncio.CancelledError:
      pass


app = FastAPI(title="OWNLY AI Engine", lifespan=lifespan)

# Frontend React se communication ke liye CORS enabled
app.add_middleware(
    CORSMiddleware,
    allow_origins=FRONTEND_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def configure_tesseract() -> None:
  candidates = [
      os.getenv("TESSERACT_CMD"),
      shutil.which("tesseract"),
      r"C:\Program Files\Tesseract-OCR\tesseract.exe",
      r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
      "/usr/local/bin/tesseract",
      "/usr/bin/tesseract",
  ]
  for candidate in candidates:
    if not candidate:
      continue
    if os.path.exists(candidate):
      pytesseract.pytesseract.tesseract_cmd = candidate
      return
  if shutil.which("tesseract"):
    pytesseract.pytesseract.tesseract_cmd = shutil.which("tesseract")


def load_spacy_model():
  for model_name in ("en_core_web_sm", "en_core_web_md"):
    try:
      return spacy.load(model_name)
    except OSError:
      continue
  logger.warning(
      "No spaCy English model is installed; using a blank English pipeline instead."
  )
  return spacy.blank("en")


configure_tesseract()
nlp = load_spacy_model()


def get_db():
  db = SessionLocal()
  try:
    yield db
  finally:
    db.close()


class AuthPayload(BaseModel):
  email: str
  password: str


def password_digest(password: str, salt: bytes) -> str:
  return hashlib.pbkdf2_hmac(
      "sha256", password.encode("utf-8"), salt, PASSWORD_HASH_ITERATIONS
  ).hex()


def session_token_hash(token: str) -> str:
  return hashlib.sha256(token.encode("utf-8")).hexdigest()


def check_trusted_origin(request: Request) -> None:
  origin = request.headers.get("origin")
  if origin and origin not in FRONTEND_ORIGINS:
    raise HTTPException(status_code=403, detail="Request origin is not allowed.")


def create_user_session(user: User, db: Session, response: Response) -> dict:
  token = secrets.token_urlsafe(32)
  expires_at = utc_now_naive() + timedelta(days=SESSION_DURATION_DAYS)
  db.add(UserSession(
      token_hash=session_token_hash(token),
      user_id=user.id,
      expires_at=expires_at,
  ))
  db.commit()
  response.set_cookie(
      SESSION_COOKIE_NAME,
      token,
      max_age=SESSION_DURATION_DAYS * 24 * 60 * 60,
      httponly=True,
      secure=COOKIE_SECURE,
      samesite="lax",
      path="/",
  )
  return {"id": user.id, "email": user.email}


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
  token = request.cookies.get(SESSION_COOKIE_NAME)
  if not token:
    raise HTTPException(status_code=401, detail="Please sign in to use your vault.")

  session = db.query(UserSession).filter_by(
      token_hash=session_token_hash(token)
  ).first()
  if not session or session.expires_at <= utc_now_naive():
    if session:
      db.delete(session)
      db.commit()
    raise HTTPException(status_code=401, detail="Your session expired. Please sign in again.")

  user = db.get(User, session.user_id)
  if not user:
    raise HTTPException(status_code=401, detail="Account not found. Please sign in again.")
  return user


def validate_auth_payload(payload: AuthPayload) -> tuple[str, str]:
  email = payload.email.strip().lower()
  if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
    raise HTTPException(status_code=422, detail="Enter a valid email address.")
  if len(payload.password) < 8 or len(payload.password) > 128:
    raise HTTPException(
        status_code=422,
        detail="Password must be between 8 and 128 characters.",
    )
  return email, payload.password


@app.post("/api/auth/signup")
def sign_up(
    payload: AuthPayload,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
  check_trusted_origin(request)
  email, password = validate_auth_payload(payload)
  is_first_account = db.query(User).count() == 0
  if db.query(User).filter_by(email=email).first():
    raise HTTPException(status_code=409, detail="An account with this email already exists.")

  salt = secrets.token_bytes(16)
  user = User(
      email=email,
      password_salt=salt.hex(),
      password_hash=password_digest(password, salt),
  )
  db.add(user)
  try:
    db.commit()
  except IntegrityError:
    db.rollback()
    if db.query(User).filter_by(email=email).first():
      raise HTTPException(
          status_code=409, detail="An account with this email already exists."
      )
    raise
  db.refresh(user)
  if is_first_account:
    db.query(VaultItem).filter(VaultItem.user_id.is_(None)).update(
        {VaultItem.user_id: user.id}, synchronize_session=False
    )
    db.commit()
  return {"status": "success", "user": create_user_session(user, db, response)}


@app.post("/api/auth/login")
def log_in(
    payload: AuthPayload,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
  check_trusted_origin(request)
  email, password = validate_auth_payload(payload)
  user = db.query(User).filter_by(email=email).first()
  if not user:
    raise HTTPException(status_code=401, detail="Email or password is incorrect.")
  expected_hash = password_digest(password, bytes.fromhex(user.password_salt))
  if not hmac.compare_digest(expected_hash, user.password_hash):
    raise HTTPException(status_code=401, detail="Email or password is incorrect.")
  return {"status": "success", "user": create_user_session(user, db, response)}


@app.get("/api/auth/me")
def current_account(user: User = Depends(get_current_user)):
  return {"id": user.id, "email": user.email}


@app.post("/api/notifications/test")
def send_notification_test(user: User = Depends(get_current_user)):
  if not smtp_settings_configured():
    raise HTTPException(
        status_code=503,
        detail="Email delivery is not configured. Add valid SMTP settings to the backend .env file.",
    )
  try:
    send_test_email(user.email)
  except Exception as exc:
    logger.exception("Test email delivery failed for account id=%s.", user.id)
    raise HTTPException(
        status_code=502,
        detail="OWNLY could not send the test email. Check the backend SMTP settings and server logs.",
    ) from exc
  return {"status": "success", "message": f"Test email sent to {user.email}."}


@app.post("/api/auth/logout")
def log_out(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
  check_trusted_origin(request)
  token = request.cookies.get(SESSION_COOKIE_NAME)
  if token:
    session = db.query(UserSession).filter_by(
        token_hash=session_token_hash(token)
    ).first()
    if session:
      db.delete(session)
      db.commit()
  response.delete_cookie(
      SESSION_COOKIE_NAME, httponly=True, secure=COOKIE_SECURE, samesite="lax", path="/"
  )
  return {"status": "success"}


@app.get("/api/vault")
def list_vault(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
  items = (
      db.query(VaultItem)
      .filter(VaultItem.user_id == user.id)
      .order_by(VaultItem.created_at.desc())
      .all()
  )
  return {"data": [
      {
          "id": item.id,
          "product_name": item.product_name,
          "product_brand": item.product_brand,
          "serial_number": item.serial_number,
          "customer_care": item.customer_care,
          "purchase_date": item.purchase_date,
          "total_amount": item.total_amount,
          "warranty_email": item.warranty_email,
          "warranty_duration": item.warranty_duration,
          "warranty_expiry": item.warranty_expiry.isoformat()
          if item.warranty_expiry else None,
      }
      for item in items
  ]}


def preprocess_image(image_bytes: bytes) -> list[np.ndarray]:
  nparr = np.frombuffer(image_bytes, np.uint8)
  img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
  if img is None:
    raise ValueError('Unable to decode image. Please upload a valid image file.')

  gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
  height, width = gray.shape[:2]
  scale = max(1.0, min(3.0, 1800 / max(height, width)))
  gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
  denoised = cv2.fastNlMeansDenoising(gray, h=10)
  contrast = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(denoised)
  _, otsu = cv2.threshold(
      contrast, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
  )
  adaptive = cv2.adaptiveThreshold(
      contrast, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 11
  )
  # Tesseract is a trained OCR model. Multiple local treatments help with
  # phone photos, shadows, and thermal paper without uploading receipt data.
  return [gray, otsu, adaptive]


def clean_ocr_text(text: str) -> str:
  cleaned = text or ''
  for pattern, replacement in TEXT_CLEANUP_PATTERNS:
    cleaned = re.sub(pattern, replacement, cleaned)
  return cleaned.strip()


def extract_dates(text: str):
  date_pattern = re.compile(
      r"(?<!\d)(?:"
      r"\d{4}[/-]\d{1,2}[/-]\d{1,2}"
      r"|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}"
      r"|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
      r"[a-z]*\s+\d{1,2},?\s+\d{4}"
      r")(?!\d)",
      re.IGNORECASE,
  )
  purchase_label = re.compile(
      r"\b(?:purchase|purchased|transaction|sale)\s+date\b|\bdate\s+of\s+purchase\b",
      re.IGNORECASE,
  )
  document_date_label = re.compile(
      r"\b(?:invoice|bill|receipt)\s+date\b|\bdate\s*[:=-]",
      re.IGNORECASE,
  )
  excluded_date_label = re.compile(
      r"\b(?:warranty|expiry|expires|expiration|delivery|dispatch|"
      r"return|due|birth)\b",
      re.IGNORECASE,
  )

  candidates = []
  for line_index, line in enumerate(text.splitlines()):
    for match in date_pattern.finditer(line):
      try:
        normalized_date = parse_purchase_date(match.group()).isoformat()
      except ValueError:
        continue

      context = line[max(0, match.start() - 55):match.end() + 30]
      if excluded_date_label.search(context) and not purchase_label.search(context):
        score = -10
      elif purchase_label.search(context):
        score = 30
      elif document_date_label.search(context):
        score = 20
      else:
        score = 0
      candidates.append((score, line_index, match.start(), normalized_date))

  if not candidates:
    return []
  best = max(candidates, key=lambda candidate: (candidate[0], -candidate[1], -candidate[2]))
  if best[0] < 0:
    return []
  return [best[3]]


def extract_amounts(text: str):
  amount = r"(?:INR\s*|RS\.?\s*|\$\s*)?([0-9][0-9,]*(?:\.\d{1,2})?)"
  label_pattern = re.compile(
      r"\b(?:grand\s+total|total\s+(?:amount|paid|due)|amount\s+paid|"
      r"net\s+(?:amount|payable)|balance\s+due|amount\s+due|bill\s+total|total)\b",
      re.IGNORECASE,
  )
  discouraged = re.compile(
      r"\b(?:sub\s*total|tax|gst|vat|discount|saving|change|cash\s+tendered|"
      r"amount\s+received|round\s*off)\b", re.IGNORECASE,
  )
  candidates = []
  lines = text.splitlines()
  for index, line in enumerate(lines):
    if discouraged.search(line):
      continue
    label = label_pattern.search(line)
    if not label:
      continue
    match = re.search(amount, line[label.end():], re.IGNORECASE)
    if not match and index + 1 < len(lines):
      match = re.search(amount, lines[index + 1], re.IGNORECASE)
    if match:
      value = match.group(1).replace(",", "").strip()
      if float(value) > 0:
        label_text = label.group(0).lower()
        score = 5 if "paid" in label_text or "grand total" in label_text else 4
        if label_text == "total":
          score = 2
        candidates.append((score, index, value))
  if candidates:
    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [candidates[0][2]]
  return []


def extract_serials(text: str):
  patterns = [
      r'(?:S/N|SERIAL NO|SERIAL|SN)\s*[:=#-]?\s*([A-Z0-9-]+)',
  ]
  seen = set()
  results = []
  for pattern in patterns:
    for match in re.findall(pattern, text, re.IGNORECASE):
      value = match.strip().upper()
      if len(value) >= 6 and value not in seen:
        results.append(value)
        seen.add(value)
  return results[:5]


def extract_brand_and_customer_care(text: str) -> tuple[str | None, str | None]:
  normalized = text.lower()
  for brand, customer_care in sorted(
      BRAND_CUSTOMER_CARE.items(), key=lambda entry: len(entry[0]), reverse=True
  ):
    if re.search(rf"(?<![a-z0-9]){re.escape(brand)}(?![a-z0-9])", normalized):
      display_name = " ".join(part.capitalize() for part in brand.split())
      return display_name, customer_care
  return None, None


def extract_product_name(doc, text: str):
  lines = [line.strip() for line in text.splitlines() if line.strip()]
  excluded_line = re.compile(
      r"\b(?:receipt|invoice|purchase|total|subtotal|tax|date|serial|s/?n|"
      r"warranty|guarantee|coverage|covered|expiry|expires|"
      r"bill\s+no|invoice\s+no|gst|vat|cashier|customer|address|phone\s*(?:no|number)|"
      r"thank\s+you|www\.|https?://)\b",
      re.IGNORECASE,
  )

  for line in lines[:20]:
    labelled = re.match(
        r"^\s*(?:item|product|description|particulars)\s*(?:name)?\s*[:=-]\s*(.+)$",
        line,
        re.IGNORECASE,
    )
    if labelled:
      candidate = labelled.group(1).strip()
      if re.search(r"[A-Za-z]", candidate) and not excluded_line.search(candidate):
        return candidate[:80]

  item_header = re.compile(
      r"\bITEMS?\b.*\b(?:QTY|QUANTITY)\b.*\b(?:RATE|AMOUNT)\b",
      re.IGNORECASE,
  )
  section_end = re.compile(
      r"\b(?:SUBTOTAL|TAXABLE AMOUNT|GRAND TOTAL|TOTAL AMOUNT|NOTES|"
      r"TERMS AND CONDITIONS|RECEIVED AMOUNT)\b",
      re.IGNORECASE,
  )
  row_totals = re.compile(
      r"\s+\d+(?:\.\d+)?\s*(?:pcs?|qty|units?)?\s+"
      r"[\d,]+(?:\.\d{1,2})?\s+[\d,]+(?:\.\d{1,2})?\s*$",
      re.IGNORECASE,
  )

  for index, line in enumerate(lines):
    header_match = item_header.search(line)
    if not header_match:
      continue
    rows = [line[header_match.end():].strip(), *lines[index + 1:]]
    for row in rows:
      candidate = section_end.split(row, maxsplit=1)[0].strip(" :|")
      candidate = row_totals.sub("", candidate).strip(" -|")
      if (
          len(candidate) > 2
          and len(candidate) <= 100
          and re.search(r"[A-Za-z]", candidate)
          and not excluded_line.search(candidate)
      ):
        return candidate

  # POS receipts often omit a table header. Score plausible description lines,
  # using nearby prices as evidence and filtering shop, payment, and footer text.
  noise = re.compile(
      r"\b(?:invoice|receipt|bill|cashier|customer|address|phone|mobile|"
      r"thank|welcome|gstin|pan\s+no|order\s+id|transaction|payment|upi|"
      r"cash|card|change|discount|subtotal|total|tax|date|time|qty|quantity|"
      r"rate|amount|terms|www\.|http)\b", re.IGNORECASE,
  )
  candidates = []
  for index, line in enumerate(lines[:35]):
    if excluded_line.search(line) or noise.search(line):
      continue
    candidate = row_totals.sub("", line)
    candidate = re.sub(
        r"\s+(?:INR|RS\.?|\$)?\s*[\d,]+(?:\.\d{1,2})?\s*$", "", candidate,
        flags=re.IGNORECASE,
    ).strip(" :|-")
    words = re.findall(r"[A-Za-z][A-Za-z0-9&+./-]*", candidate)
    if not (2 <= len(candidate) <= 80 and words):
      continue
    if len(words) == 1 and len(words[0]) < 4:
      continue
    nearby = " ".join(lines[index:index + 2])
    has_price = bool(re.search(r"\b\d+[.,]?\d{0,2}\b", nearby))
    score = 3 + min(len(words), 4) + (2 if has_price else 0)
    if any(brand in candidate.lower() for brand in BRAND_CUSTOMER_CARE):
      score += 1
    candidates.append((score, candidate[:80]))

  return max(candidates, key=lambda candidate: candidate[0])[1] if candidates else 'Unknown Product'


def extract_warranty_duration(text: str) -> str | None:
  if re.search(
      r"\b(?:no|without)\s+warranty\b|\bwarranty\s+(?:not included|not provided)\b",
      text,
      re.IGNORECASE,
  ):
    return None

  number_words = {
      "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
      "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
  }
  value = r"(one|two|three|four|five|six|seven|eight|nine|ten|\d{1,3})"
  unit = r"(years?|yrs?|months?|mos?|weeks?|wks?|days?)"
  duration = rf"{value}\s*{unit}"
  patterns = [
      rf"\b(?:warranty|guarantee|coverage|covered|warr\.?)\b.{{0,40}}?\b({duration})\b",
      rf"\b({duration})\b.{{0,40}}?\b(?:warranty|guarantee|coverage|covered|warr\.?)\b",
      rf"\b(?:warranty|guarantee|coverage|covered|warr\.?)\s*(?:period|for|of|:|-)\s*({duration})\b",
  ]
  for pattern in patterns:
    match = re.search(pattern, text, re.IGNORECASE)
    if not match:
      continue
    duration_text = match.group(1)
    parts = re.fullmatch(rf"{value}\s*{unit}", duration_text, re.IGNORECASE)
    if not parts:
      continue
    amount_text, unit_text = parts.groups()
    amount = number_words.get(
        amount_text.lower(),
        int(amount_text) if amount_text.isdigit() else 0,
    )
    if amount and amount <= 120:
      unit_name = unit_text.lower()
      normalized_unit = (
          "year" if unit_name.startswith(("year", "yr"))
          else "month" if unit_name.startswith(("month", "mo"))
          else "week" if unit_name.startswith(("week", "wk"))
          else "day"
      )
      return f"{amount} {normalized_unit}{'' if amount == 1 else 's'}"
  return None


def add_warranty_duration(start_date: date, duration: str) -> date:
  match = re.fullmatch(r"(\d+)\s+(year|years|month|months|week|weeks|day|days)", duration)
  if not match:
    raise ValueError("Warranty duration must include a number and a supported unit.")
  amount = int(match.group(1))
  unit = match.group(2).rstrip("s")
  if unit == "day":
    return start_date + timedelta(days=amount)
  if unit == "week":
    return start_date + timedelta(weeks=amount)

  months = amount * (12 if unit == "year" else 1)
  month_index = start_date.month - 1 + months
  year = start_date.year + month_index // 12
  month = month_index % 12 + 1
  day = min(start_date.day, (date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)).day)
  return date(year, month, day)


def extract_fields(text: str) -> dict:
  normalized_text = clean_ocr_text(text)
  doc = nlp(normalized_text)

  dates = extract_dates(normalized_text)
  amounts = extract_amounts(normalized_text)
  serials = extract_serials(normalized_text)
  product_name = extract_product_name(doc, normalized_text)
  product_brand, customer_care = extract_brand_and_customer_care(normalized_text)
  warranty_duration = extract_warranty_duration(normalized_text)

  found_fields = sum([
      bool(dates),
      bool(amounts),
      bool(serials),
      bool(product_name and product_name != 'Unknown Product')
  ])
  confidence = found_fields / 4.0

  total_amount = None
  if amounts:
    try:
      total_amount = float(amounts[0])
    except ValueError:
      total_amount = amounts[0]

  return {
      'product_name': product_name,
      'purchase_date': dates[0] if dates else None,
      'total_amount': total_amount,
      'serial_number': serials[0] if serials else None,
      'product_brand': product_brand,
      'customer_care': customer_care,
      'warranty_duration': warranty_duration,
      'confidence_score': round(confidence, 2),
      'needs_human_review': confidence < 0.75,
  }


@app.post('/api/ocr/process-receipt')
async def process_receipt(file: UploadFile = File(...)):
  if not file.content_type or not file.content_type.startswith('image/'):
    raise HTTPException(status_code=400, detail='Please upload a valid image file.')

  contents = await file.read()

  try:
    image_variants = preprocess_image(contents)
    best_result = None
    for image in image_variants:
      for page_mode in (6, 4, 11):
        ocr_data = pytesseract.image_to_data(
            image, config=f'--psm {page_mode} --oem 3',
            output_type=pytesseract.Output.DICT,
        )
        ocr_lines = {}
        for token_index, token in enumerate(ocr_data['text']):
          if not token.strip():
            continue
          line_key = tuple(
              ocr_data[level][token_index]
              for level in ('page_num', 'block_num', 'par_num', 'line_num')
          )
          ocr_lines.setdefault(line_key, []).append(token.strip())
        candidate_text = '\n'.join(
            ' '.join(tokens) for tokens in ocr_lines.values()
        )
        candidate_fields = extract_fields(candidate_text)
        token_confidences = [
            float(value) for value, token in zip(ocr_data['conf'], ocr_data['text'])
            if token.strip() and float(value) >= 0
        ]
        ocr_confidence = (
            sum(token_confidences) / len(token_confidences)
            if token_confidences else 0.0
        )
        candidate_fields['ocr_confidence'] = round(ocr_confidence, 1)
        field_confidence = candidate_fields['confidence_score']
        candidate_fields['confidence_score'] = round(
            field_confidence * 0.7 + (ocr_confidence / 100) * 0.3, 2
        )
        candidate_fields['needs_human_review'] = (
            candidate_fields['confidence_score'] < 0.75
        )
        words = re.findall(r"[A-Za-z0-9]+", candidate_text)
        # Prefer OCR passes that yield usable purchase fields, with a small
        # readability bonus so a noisy but plausible number does not dominate.
        field_count = sum((
            bool(candidate_fields.get('product_name'))
            and candidate_fields.get('product_name') != 'Unknown Product',
            bool(candidate_fields.get('purchase_date')),
            candidate_fields.get('total_amount') is not None,
            bool(candidate_fields.get('serial_number')),
        ))
        quality = field_count * 10 + ocr_confidence / 100 + min(len(words), 60) / 60
        if best_result is None or quality > best_result[0]:
          best_result = (quality, candidate_text, candidate_fields)
    if best_result is None or not best_result[1].strip():
      raise ValueError('No readable text found. Try a sharper, well-lit receipt photo.')
    _, raw_text, extracted_data = best_result
  except Exception as exc:
    raise HTTPException(
        status_code=400, detail=f'Image processing failed: {str(exc)}'
    ) from exc

  return {'status': 'success', 'raw_text': raw_text, 'data': extracted_data}


@app.post('/api/vault/save')
def save_to_vault(
    product_name: str,
    request: Request,
    purchase_date: str | None = None,
    serial_number: str | None = None,
    product_brand: str | None = None,
    customer_care: str | None = None,
    total_amount: float | None = None,
    warranty_duration: str | None = None,
    warranty_years: int | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
  check_trusted_origin(request)
  if warranty_duration and warranty_years is not None:
    raise HTTPException(
        status_code=422,
        detail="Pass warranty_duration or warranty_years, not both.",
    )
  if warranty_years is not None:
    if warranty_years < 1 or warranty_years > 10:
      raise HTTPException(
          status_code=422, detail="Warranty duration must be between 1 and 10 years."
      )
    warranty_duration = f"{warranty_years} year{'s' if warranty_years != 1 else ''}"
  if warranty_duration:
    try:
      add_warranty_duration(date.today(), warranty_duration)
    except ValueError as exc:
      raise HTTPException(status_code=422, detail=str(exc)) from exc

  warranty_expiry = None
  if warranty_duration and purchase_date and purchase_date.strip():
    try:
      parsed_purchase_date = parse_purchase_date(purchase_date)
    except ValueError as exc:
      raise HTTPException(status_code=422, detail=str(exc)) from exc
    warranty_expiry = add_warranty_duration(parsed_purchase_date, warranty_duration)

  item = VaultItem(
      user_id=user.id,
      product_name=product_name,
      purchase_date=purchase_date.strip() if purchase_date else None,
      serial_number=serial_number,
      product_brand=product_brand.strip() if product_brand else None,
      customer_care=customer_care.strip() if customer_care else None,
      total_amount=total_amount,
      warranty_email=user.email if warranty_duration else None,
      warranty_years=warranty_years or 0,
      warranty_duration=warranty_duration,
      warranty_expiry=warranty_expiry,
  )
  db.add(item)
  db.commit()
  db.refresh(item)
  reminder_scheduled = bool(
      item.warranty_email and item.warranty_expiry and smtp_settings_configured()
  )
  return {
      'status': 'success',
      'message': 'Product saved to vault!',
      'data': {
          'id': item.id,
          'product_name': item.product_name,
          'purchase_date': item.purchase_date,
          'serial_number': item.serial_number,
          'product_brand': item.product_brand,
          'customer_care': item.customer_care,
          'total_amount': item.total_amount,
          'warranty_email': item.warranty_email,
          'warranty_years': item.warranty_years,
          'warranty_duration': item.warranty_duration,
          'warranty_expiry': item.warranty_expiry.isoformat()
          if item.warranty_expiry
          else None,
          'reminder_scheduled': reminder_scheduled,
      },
  }


if __name__ == "__main__":
  port = int(os.getenv("PORT", "8000"))
  uvicorn.run(app, host="127.0.0.1", port=port)
