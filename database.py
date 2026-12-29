import datetime
from sqlalchemy import Column, Date, DateTime, Float, ForeignKey, Index, Integer, String, create_engine, inspect, text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

# Local database file banegi (ownly_vault.db)
SQLALCHEMY_DATABASE_URL = "sqlite:///./ownly_vault.db"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class VaultItem(Base):
  __tablename__ = "digital_vault"

  id = Column(Integer, primary_key=True, index=True)
  user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
  product_name = Column(String)
  serial_number = Column(String, nullable=True)
  product_brand = Column(String, nullable=True)
  customer_care = Column(String, nullable=True)
  purchase_date = Column(String, nullable=True)
  total_amount = Column(Float, nullable=True)
  warranty_email = Column(String, nullable=True)
  warranty_years = Column(Integer, nullable=False, default=0)
  warranty_duration = Column(String, nullable=True)
  warranty_expiry = Column(Date, nullable=True)
  warranty_reminder_sent_at = Column(DateTime, nullable=True)
  created_at = Column(DateTime, default=datetime.datetime.utcnow)


REMINDER_DUE_INDEX = Index(
    "ix_digital_vault_reminder_due",
    VaultItem.warranty_expiry,
    VaultItem.warranty_reminder_sent_at,
)


class User(Base):
  __tablename__ = "users"

  id = Column(Integer, primary_key=True, index=True)
  email = Column(String, nullable=False, unique=True, index=True)
  password_salt = Column(String, nullable=False)
  password_hash = Column(String, nullable=False)
  created_at = Column(DateTime, default=datetime.datetime.utcnow)


class UserSession(Base):
  __tablename__ = "user_sessions"

  token_hash = Column(String, primary_key=True)
  user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
  expires_at = Column(DateTime, nullable=False, index=True)
  created_at = Column(DateTime, default=datetime.datetime.utcnow)


Base.metadata.create_all(bind=engine)

with engine.begin() as connection:
  existing_vault_columns = {
      column["name"] for column in inspect(connection).get_columns("digital_vault")
  }
  if "user_id" not in existing_vault_columns:
    connection.execute(
        text("ALTER TABLE digital_vault ADD COLUMN user_id INTEGER REFERENCES users(id)")
    )

  existing_columns = {
      column["name"] for column in inspect(connection).get_columns("digital_vault")
  }
  warranty_columns = {
      "product_brand": "VARCHAR",
      "customer_care": "VARCHAR",
      "warranty_email": "VARCHAR",
      "warranty_years": "INTEGER NOT NULL DEFAULT 0",
      "warranty_duration": "VARCHAR",
      "warranty_expiry": "DATE",
      "warranty_reminder_sent_at": "DATETIME",
  }
  for column_name, column_type in warranty_columns.items():
    if column_name not in existing_columns:
      connection.execute(
          text(f"ALTER TABLE digital_vault ADD COLUMN {column_name} {column_type}")
      )

REMINDER_DUE_INDEX.create(bind=engine, checkfirst=True)
