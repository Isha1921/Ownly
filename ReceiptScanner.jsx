import React, { useEffect, useState } from 'react';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL
  || `http://${window.location.hostname}:8000`;

const emptyFields = {
  product_name: '',
  product_brand: '',
  serial_number: '',
  customer_care: '',
  purchase_date: '',
  total_amount: '',
};

function Icon({ name, size = 20 }) {
  const common = {
    width: size,
    height: size,
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 1.7,
    strokeLinecap: 'round',
    strokeLinejoin: 'round',
    'aria-hidden': true,
  };

  if (name === 'sparkle') {
    return <svg {...common}><path d="m12 3 1.9 5.8L20 11l-6.1 2.2L12 19l-1.9-5.8L4 11l6.1-2.2L12 3Z" /><path d="m19 14 .9 2.1L22 17l-2.1.9L19 20l-.9-2.1L16 17l2.1-.9L19 14Z" /></svg>;
  }
  if (name === 'upload') {
    return <svg {...common}><path d="M12 16V4m0 0L7.5 8.5M12 4l4.5 4.5" /><path d="M5 14v4a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-4" /></svg>;
  }
  if (name === 'receipt') {
    return <svg {...common}><path d="M6 3h12v18l-3-2-3 2-3-2-3 2V3Z" /><path d="M9 8h6M9 12h6M9 16h3" /></svg>;
  }
  if (name === 'lock') {
    return <svg {...common}><rect x="5" y="10" width="14" height="11" rx="2" /><path d="M8 10V7a4 4 0 0 1 8 0v3" /></svg>;
  }
  if (name === 'check') {
    return <svg {...common}><path d="m5 12 4 4L19 6" /></svg>;
  }
  return <svg {...common}><circle cx="12" cy="12" r="9" /><path d="M12 8v4m0 4h.01" /></svg>;
}

export default function ReceiptScanner() {
  const [file, setFile] = useState(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [data, setData] = useState(null);
  const [formData, setFormData] = useState(emptyFields);
  const [warrantyDuration, setWarrantyDuration] = useState('');
  const [savedWarranty, setSavedWarranty] = useState(null);
  const [user, setUser] = useState(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [authMode, setAuthMode] = useState('signup');
  const [authEmail, setAuthEmail] = useState('');
  const [authPassword, setAuthPassword] = useState('');
  const [authError, setAuthError] = useState('');
  const [authSubmitting, setAuthSubmitting] = useState(false);
  const [savedItems, setSavedItems] = useState([]);
  const [error, setError] = useState('');
  const [saveStatus, setSaveStatus] = useState('');
  const [emailTestBusy, setEmailTestBusy] = useState(false);
  const [emailTestStatus, setEmailTestStatus] = useState('');
  const [dragging, setDragging] = useState(false);
  const [showRawText, setShowRawText] = useState(false);
  const [previewUrl, setPreviewUrl] = useState('');

  useEffect(() => {
    let active = true;
    fetch(`${API_BASE_URL}/api/auth/me`, { credentials: 'include' })
      .then(async (response) => {
        if (response.status === 401) return null;
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || 'Could not load your account.');
        return result;
      })
      .then((account) => {
        if (active && account) {
          setUser(account);
          setAuthEmail(account.email);
        }
      })
      .catch(() => {
        if (active) setAuthError('Could not connect to OWNLY. Check that the backend is running.');
      })
      .finally(() => {
        if (active) setAuthChecked(true);
      });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!user) {
      setSavedItems([]);
      return undefined;
    }

    let active = true;
    fetch(`${API_BASE_URL}/api/vault`, { credentials: 'include' })
      .then(async (response) => {
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || 'Could not load your vault.');
        return result.data;
      })
      .then((items) => {
        if (active) setSavedItems(items);
      })
      .catch((err) => {
        if (active) setError(err.message || 'Could not load your vault.');
      });
    return () => { active = false; };
  }, [user]);

  useEffect(() => {
    if (!file) {
      setPreviewUrl('');
      return undefined;
    }

    const url = URL.createObjectURL(file);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  const chooseFile = (nextFile) => {
    if (!nextFile) return;
    if (!nextFile.type.startsWith('image/')) {
      setError('Please choose an image file, such as PNG or JPG.');
      return;
    }
    setFile(nextFile);
    setData(null);
    setFormData(emptyFields);
    setWarrantyDuration('');
    setSaveStatus('');
    setSavedWarranty(null);
    setError('');
  };

  const handleUpload = async (event) => {
    event.preventDefault();
    if (!file) {
      setError('Choose a receipt image first, then start the scan.');
      return;
    }

    setLoading(true);
    setError('');
    setSaveStatus('');
    const body = new FormData();
    body.append('file', file);

    try {
      const response = await fetch(`${API_BASE_URL}/api/ocr/process-receipt`, {
        method: 'POST',
        body,
      });
      const result = await response.json();
      if (!response.ok) {
        throw new Error(result.detail || 'The receipt could not be processed.');
      }
      if (!result.data) {
        throw new Error('The scan finished, but no receipt details were returned.');
      }

      setData(result);
      setFormData({
        product_name: result.data.product_name || '',
        product_brand: result.data.product_brand || '',
        serial_number: result.data.serial_number || '',
        customer_care: result.data.customer_care || '',
        purchase_date: result.data.purchase_date || '',
        total_amount: result.data.total_amount ?? '',
      });
      setWarrantyDuration(result.data.warranty_duration || '');
    } catch (err) {
      setError(err.message || 'Could not connect to OWNLY. Check that the backend is running.');
    } finally {
      setLoading(false);
    }
  };

  const handleFieldChange = (event) => {
    const { name, value } = event.target;
    setFormData((current) => ({ ...current, [name]: value }));
  };

  const handleAuthSubmit = async (event) => {
    event.preventDefault();
    setAuthSubmitting(true);
    setAuthError('');
    try {
      const response = await fetch(`${API_BASE_URL}/api/auth/${authMode}`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: authEmail, password: authPassword }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || 'Could not sign in.');
      setUser(result.user);
      setAuthEmail(result.user.email);
      setAuthPassword('');
      setData(null);
    } catch (err) {
      setAuthError(err.message || 'Could not connect to OWNLY. Check that the backend is running.');
    } finally {
      setAuthSubmitting(false);
    }
  };

  const handleLogout = async () => {
    setAuthError('');
    try {
      const response = await fetch(`${API_BASE_URL}/api/auth/logout`, {
        method: 'POST',
        credentials: 'include',
      });
      if (!response.ok) throw new Error('Could not sign out.');
      setUser(null);
      setData(null);
      setFile(null);
      setSavedItems([]);
    } catch (err) {
      setAuthError(err.message || 'Could not connect to OWNLY. Check that the backend is running.');
    }
  };

  const handleTestEmail = async () => {
    setEmailTestBusy(true);
    setEmailTestStatus('');
    try {
      const response = await fetch(`${API_BASE_URL}/api/notifications/test`, {
        method: 'POST',
        credentials: 'include',
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || 'Could not send a test email.');
      setEmailTestStatus(result.message || `Test email sent to ${user.email}.`);
    } catch (err) {
      setEmailTestStatus(err.message || 'Could not send a test email.');
    } finally {
      setEmailTestBusy(false);
    }
  };

  const handleSaveToVault = async () => {
    if (!data) return;
    setSaving(true);
    setError('');
    setSaveStatus('');
    setSavedWarranty(null);

    if (warrantyDuration && !formData.purchase_date.trim()) {
      setError('Add the purchase date so OWNLY can calculate the warranty expiry.');
      setSaving(false);
      return;
    }
    try {
      const params = new URLSearchParams({
        product_name: formData.product_name || 'Unknown',
        product_brand: formData.product_brand || '',
        serial_number: formData.serial_number || '',
        customer_care: formData.customer_care || '',
        purchase_date: formData.purchase_date || '',
        total_amount: formData.total_amount || '0',
      });
      if (warrantyDuration) {
        params.set('warranty_duration', warrantyDuration);
      }
      const response = await fetch(`${API_BASE_URL}/api/vault/save?${params}`, {
        method: 'POST',
        credentials: 'include',
      });
      const result = await response.json();
      if (!response.ok) {
        throw new Error(result.detail || 'Could not save this item to your vault.');
      }
      setSavedWarranty(result.data);
      setSavedItems((current) => [result.data, ...current]);
      setSaveStatus('Saved to your digital vault.');
    } catch (err) {
      setError(err.message || 'Could not connect to OWNLY. Check that the backend is running.');
    } finally {
      setSaving(false);
    }
  };

  const fields = [
    { name: 'product_name', label: 'Item name', placeholder: 'e.g. Double door refrigerator' },
    { name: 'product_brand', label: 'Brand', placeholder: 'e.g. Sony' },
    { name: 'serial_number', label: 'Serial / model number', placeholder: 'e.g. KDL-43X75K' },
    { name: 'customer_care', label: 'Brand customer care', placeholder: 'e.g. 1800 103 7799' },
    { name: 'purchase_date', label: 'Purchase date', type: 'date' },
    { name: 'total_amount', label: 'Total paid', placeholder: 'e.g. 1299.99', inputMode: 'decimal' },
  ];

  return (
    <main className="ownly-app">
      <style>{`
        @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Playfair+Display:wght@500;600;700&display=swap');
        .ownly-app, .ownly-app * { box-sizing: border-box; }
        .ownly-app {
          --ink: #25291f; --muted: #818477; --line: #e9e8df; --paper: #fffefa;
          --sage: #73836b; --sage-dark: #52634d; --sage-light: #e9eee5;
          min-height: 100vh; color: var(--ink); background: #f6f5ef;
          font-family: 'DM Sans', sans-serif; padding: 0 28px 72px;
        }
        .ownly-shell { max-width: 1120px; margin: 0 auto; }
        .ownly-nav {
          height: 84px; display: flex; align-items: center; justify-content: space-between;
          border-bottom: 1px solid rgba(37,41,31,.08);
        }
        .ownly-brand { display: flex; align-items: center; gap: 11px; color: inherit; text-decoration: none; }
        .ownly-brand-mark {
          width: 36px; height: 36px; display: grid; place-items: center; border-radius: 12px;
          color: white; background: var(--sage); box-shadow: 0 5px 14px #73836b33;
        }
        .ownly-brand-name { font-size: 17px; font-weight: 700; letter-spacing: .15em; }
        .ownly-nav-note { display: flex; align-items: center; gap: 8px; color: #777b70; font-size: 12px; }
        .ownly-nav-note svg { color: var(--sage); }
        .ownly-hero { max-width: 680px; margin: 64px auto 38px; text-align: center; }
        .ownly-kicker {
          display: inline-flex; align-items: center; gap: 7px; padding: 7px 12px;
          border: 1px solid #e1e5d9; border-radius: 999px; color: var(--sage-dark);
          background: #eff2e9; font-size: 11px; font-weight: 700; letter-spacing: .1em;
          text-transform: uppercase;
        }
        .ownly-kicker svg { width: 14px; height: 14px; }
        .ownly-hero h1 {
          margin: 20px 0 12px; font-family: 'Playfair Display', Georgia, serif;
          font-size: clamp(38px, 6vw, 58px); font-weight: 500; letter-spacing: -.045em; line-height: 1.1;
        }
        .ownly-hero p { margin: 0 auto; max-width: 510px; color: #777b70; font-size: 15px; line-height: 1.8; }
        .ownly-layout { display: grid; grid-template-columns: minmax(0, .92fr) minmax(0, 1.08fr); gap: 22px; align-items: start; }
        .ownly-card {
          background: var(--paper); border: 1px solid var(--line); border-radius: 20px;
          box-shadow: 0 12px 34px rgba(54,57,43,.045);
        }
        .ownly-auth-card { max-width: 470px; margin: 0 auto; padding: 27px; }
        .ownly-auth-form { display: grid; gap: 14px; }
        .ownly-auth-switch { margin: 17px 0 0; color: var(--muted); text-align: center; font-size: 12px; }
        .ownly-auth-switch button, .ownly-account-button {
          padding: 0; border: 0; color: var(--sage-dark); background: none;
          font: inherit; font-weight: 700; cursor: pointer;
        }
        .ownly-account-controls { display: flex; align-items: center; gap: 12px; color: #777b70; font-size: 12px; }
        .ownly-account-email { max-width: 220px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .ownly-vault { margin-top: 22px; padding: 25px; }
        .ownly-vault-list { display: grid; gap: 10px; }
        .ownly-vault-item { padding: 14px 16px; border: 1px solid var(--line); border-radius: 12px; background: #fff; }
        .ownly-vault-item strong { font-size: 13px; }
        .ownly-vault-item p { margin: 5px 0 0; color: var(--muted); font-size: 11px; }
        .ownly-upload-card { padding: 25px; }
        .ownly-card-heading { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 20px; }
        .ownly-card-heading h2 { margin: 0; font-size: 16px; font-weight: 700; letter-spacing: -.02em; }
        .ownly-card-heading p { margin: 5px 0 0; color: var(--muted); font-size: 12px; }
        .ownly-step { color: #a3a498; font-size: 11px; font-weight: 700; letter-spacing: .08em; }
        .ownly-drop {
          min-height: 245px; display: flex; flex-direction: column; align-items: center; justify-content: center;
          padding: 24px; border: 1px dashed #ccd3c4; border-radius: 15px; text-align: center;
          background: #fafbf7; cursor: pointer; transition: background .2s, border-color .2s, transform .2s;
        }
        .ownly-drop:hover, .ownly-drop.is-dragging { border-color: var(--sage); background: #f2f5ee; }
        .ownly-drop.is-dragging { transform: scale(1.01); }
        .ownly-upload-icon { width: 48px; height: 48px; display: grid; place-items: center; margin-bottom: 14px; color: var(--sage-dark); border-radius: 16px; background: var(--sage-light); }
        .ownly-drop-title { max-width: 100%; overflow: hidden; color: #363a31; font-size: 14px; font-weight: 700; text-overflow: ellipsis; white-space: nowrap; }
        .ownly-drop-copy { margin-top: 7px; color: #97998e; font-size: 12px; }
        .ownly-browse { margin-top: 17px; padding: 8px 13px; border: 1px solid #dfe3d9; border-radius: 9px; color: #53634d; background: #fff; font: inherit; font-size: 12px; font-weight: 700; }
        .ownly-button {
          width: 100%; min-height: 47px; display: inline-flex; justify-content: center; align-items: center; gap: 9px;
          margin-top: 14px; padding: 12px 18px; border: 0; border-radius: 11px; color: white;
          background: var(--sage); font: inherit; font-size: 13px; font-weight: 700;
          cursor: pointer; transition: background .2s, transform .2s, box-shadow .2s;
          box-shadow: 0 7px 16px rgba(82,99,77,.17);
        }
        .ownly-button:hover:not(:disabled) { background: var(--sage-dark); transform: translateY(-1px); box-shadow: 0 9px 20px rgba(82,99,77,.22); }
        .ownly-button:disabled { opacity: .62; cursor: not-allowed; }
        .ownly-button-secondary { color: var(--sage-dark); background: #edf1e9; box-shadow: none; }
        .ownly-button-secondary:hover:not(:disabled) { color: #fff; background: var(--sage-dark); }
        .ownly-privacy { display: flex; justify-content: center; align-items: center; gap: 6px; margin: 15px 0 0; color: #989a90; font-size: 11px; }
        .ownly-privacy svg { width: 14px; height: 14px; }
        .ownly-preview-card { padding: 25px; }
        .ownly-preview {
          min-height: 245px; display: grid; place-items: center; overflow: hidden; border-radius: 15px;
          background: radial-gradient(ellipse at 50% 45%, #f5f4ee 0, #eeeee7 72%);
        }
        .ownly-preview img { width: 100%; height: 245px; object-fit: contain; }
        .ownly-placeholder { display: flex; flex-direction: column; align-items: center; color: #a1a397; }
        .ownly-placeholder-icon { width: 54px; height: 54px; display: grid; place-items: center; margin-bottom: 12px; border: 1px solid #e2e3db; border-radius: 18px; color: #8d9484; background: rgba(255,255,255,.55); }
        .ownly-placeholder strong { color: #696e62; font-size: 13px; font-weight: 600; }
        .ownly-placeholder span { margin-top: 5px; font-size: 11px; }
        .ownly-preview-caption { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-top: 15px; color: #7e8177; font-size: 11px; }
        .ownly-file-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .ownly-ready { display: inline-flex; align-items: center; gap: 5px; color: var(--sage-dark); font-weight: 700; white-space: nowrap; }
        .ownly-result { grid-column: 1 / -1; padding: 25px; animation: ownly-appear .35s ease both; }
        @keyframes ownly-appear { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: translateY(0); } }
        .ownly-result-title { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 20px; }
        .ownly-result-title h2 { margin: 0; font-size: 16px; }
        .ownly-confidence { padding: 7px 10px; border-radius: 999px; color: #53634d; background: #edf2e9; font-size: 11px; font-weight: 700; }
        .ownly-confidence.low { color: #886b2b; background: #f8f1df; }
        .ownly-alert, .ownly-success, .ownly-error { display: flex; align-items: flex-start; gap: 9px; margin-bottom: 17px; padding: 12px 14px; border-radius: 11px; font-size: 12px; line-height: 1.55; }
        .ownly-alert { color: #82672b; background: #fbf6e8; border: 1px solid #eee4c8; }
        .ownly-success { margin: 15px 0 0; color: #526b4c; background: #edf4e9; border: 1px solid #dce8d6; }
        .ownly-error { color: #8a4a45; background: #fbefed; border: 1px solid #f0d8d4; }
        .ownly-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 15px; }
        .ownly-field { display: grid; gap: 7px; color: #666a60; font-size: 11px; font-weight: 700; }
        .ownly-field input {
          width: 100%; min-height: 43px; padding: 10px 12px; border: 1px solid #e6e6dd;
          border-radius: 9px; outline: none; color: #30342c; background: #fffefa;
          font: inherit; font-size: 13px; font-weight: 500; transition: border-color .2s, box-shadow .2s;
        }
        .ownly-field select {
          width: 100%; min-height: 43px; padding: 10px 12px; border: 1px solid #e6e6dd;
          border-radius: 9px; outline: none; color: #30342c; background: #fffefa;
          font: inherit; font-size: 13px; font-weight: 500; cursor: pointer;
        }
        .ownly-field input:focus { border-color: #9aa891; box-shadow: 0 0 0 3px rgba(115,131,107,.12); }
        .ownly-field select:focus { border-color: #9aa891; box-shadow: 0 0 0 3px rgba(115,131,107,.12); }
        .ownly-raw-toggle { margin-top: 18px; padding: 0; border: 0; color: #68745f; background: none; font: inherit; font-size: 11px; font-weight: 700; cursor: pointer; }
        .ownly-raw-text { max-height: 150px; overflow: auto; margin-top: 10px; padding: 12px; border-radius: 9px; color: #666a60; background: #f6f6f0; font: 12px/1.6 'DM Sans', sans-serif; white-space: pre-wrap; }
        .ownly-footer { margin: 27px 0 0; color: #a0a195; text-align: center; font-size: 11px; }
        .ownly-app button:focus-visible, .ownly-app [role="button"]:focus-visible { outline: 3px solid #a7b39f; outline-offset: 3px; }
        @media (max-width: 760px) {
          .ownly-app { padding: 0 16px 48px; }
          .ownly-nav { height: 70px; }
          .ownly-hero { margin: 45px auto 28px; }
          .ownly-layout { grid-template-columns: 1fr; gap: 16px; }
          .ownly-result { grid-column: auto; }
        }
        @media (max-width: 480px) {
          .ownly-nav-note { font-size: 0; gap: 0; }
          .ownly-nav-note svg { width: 18px; height: 18px; }
          .ownly-upload-card, .ownly-preview-card, .ownly-result { padding: 19px; }
          .ownly-fields { grid-template-columns: 1fr; }
          .ownly-drop, .ownly-preview { min-height: 210px; }
          .ownly-preview img { height: 210px; }
        }
      `}</style>

      <div className="ownly-shell">
        <nav className="ownly-nav" aria-label="Main navigation">
          <a className="ownly-brand" href="#" aria-label="OWNLY home">
            <span className="ownly-brand-mark"><Icon name="sparkle" size={19} /></span>
            <span className="ownly-brand-name">OWNLY</span>
          </a>
          {user ? (
            <div className="ownly-account-controls">
              <span className="ownly-account-email">{user.email}</span>
              <button className="ownly-account-button" type="button" onClick={handleLogout}>Sign out</button>
            </div>
          ) : (
            <div className="ownly-nav-note"><Icon name="lock" size={15} /> Your belongings, thoughtfully kept</div>
          )}
        </nav>

        <header className="ownly-hero">
          <span className="ownly-kicker"><Icon name="sparkle" /> YOUR PERSONAL DIGITAL VAULT</span>
          <h1>Keep what matters,<br />beautifully organized.</h1>
          <p>Turn a receipt into a keepsake. Scan your purchase and add its details to your personal vault in just a moment.</p>
        </header>

        {!authChecked ? (
          <div className="ownly-card ownly-auth-card" role="status">Checking your account…</div>
        ) : !user ? (
          <section className="ownly-card ownly-auth-card" aria-label="Account sign in">
            <div className="ownly-card-heading">
              <div>
                <h2>{authMode === 'signup' ? 'Create your OWNLY account' : 'Welcome back'}</h2>
                <p>Your email will be saved for warranty reminders.</p>
              </div>
            </div>
            <form className="ownly-auth-form" onSubmit={handleAuthSubmit}>
              <label className="ownly-field">
                Email address
                <input
                  type="email"
                  value={authEmail}
                  onChange={(event) => setAuthEmail(event.target.value)}
                  placeholder="you@example.com"
                  autoComplete="email"
                  required
                />
              </label>
              <label className="ownly-field">
                Password
                <input
                  type="password"
                  value={authPassword}
                  onChange={(event) => setAuthPassword(event.target.value)}
                  placeholder="At least 8 characters"
                  autoComplete={authMode === 'signup' ? 'new-password' : 'current-password'}
                  minLength={8}
                  maxLength={128}
                  required
                />
              </label>
              {authError && <div className="ownly-error" role="alert"><Icon name="info" size={17} />{authError}</div>}
              <button className="ownly-button" type="submit" disabled={authSubmitting}>
                {authSubmitting ? 'Please wait…' : authMode === 'signup' ? 'Create account' : 'Sign in'}
              </button>
            </form>
            <p className="ownly-auth-switch">
              {authMode === 'signup' ? 'Already have an account? ' : 'New to OWNLY? '}
              <button
                type="button"
                onClick={() => {
                  setAuthMode(authMode === 'signup' ? 'login' : 'signup');
                  setAuthError('');
                }}
              >
                {authMode === 'signup' ? 'Sign in' : 'Create an account'}
              </button>
            </p>
          </section>
        ) : (
        <>
        <section className="ownly-layout" aria-label="Receipt scanner">
          <div className="ownly-card ownly-upload-card">
            <div className="ownly-card-heading">
              <div><h2>Scan a receipt</h2><p>Let OWNLY take care of the details.</p></div>
              <span className="ownly-step">01 / 02</span>
            </div>
            <form onSubmit={handleUpload}>
              <input
                id="receipt-upload"
                type="file"
                accept="image/*"
                onChange={(event) => chooseFile(event.target.files?.[0])}
                style={{ display: 'none' }}
              />
              <label
                className={`ownly-drop${dragging ? ' is-dragging' : ''}`}
                htmlFor="receipt-upload"
                onDragOver={(event) => { event.preventDefault(); setDragging(true); }}
                onDragLeave={() => setDragging(false)}
                onDrop={(event) => {
                  event.preventDefault();
                  setDragging(false);
                  chooseFile(event.dataTransfer.files?.[0]);
                }}
              >
                <span className="ownly-upload-icon"><Icon name="upload" size={22} /></span>
                <span className="ownly-drop-title">{file ? file.name : 'Drop your receipt here'}</span>
                <span className="ownly-drop-copy">{file ? 'Ready when you are' : 'or browse a photo from your device'}</span>
                <span className="ownly-browse">Choose a photo</span>
              </label>
              <button className="ownly-button" type="submit" disabled={loading}>
                <Icon name="sparkle" size={17} />
                {loading ? 'Reading your receipt…' : 'Scan receipt'}
              </button>
            </form>
            <p className="ownly-privacy"><Icon name="lock" /> Your receipt is only used to create your vault entry.</p>
          </div>

          <div className="ownly-card ownly-preview-card">
            <div className="ownly-card-heading">
              <div><h2>Your receipt</h2><p>A little preview before it goes into your vault.</p></div>
              <span className="ownly-step">PREVIEW</span>
            </div>
            <div className="ownly-preview">
              {previewUrl ? (
                <img src={previewUrl} alt={`Preview of ${file?.name || 'uploaded receipt'}`} />
              ) : (
                <div className="ownly-placeholder">
                  <span className="ownly-placeholder-icon"><Icon name="receipt" size={24} /></span>
                  <strong>Your receipt will appear here</strong>
                  <span>Choose a photo to get started</span>
                </div>
              )}
            </div>
            <div className="ownly-preview-caption">
              <span className="ownly-file-name">{file ? file.name : 'No receipt selected yet'}</span>
              {file && <span className="ownly-ready"><Icon name="check" size={13} /> Ready to scan</span>}
            </div>
          </div>

          {error && <div className="ownly-error" role="alert"><Icon name="info" size={17} />{error}</div>}

          {data && (
            <div className="ownly-card ownly-result">
              <div className="ownly-result-title">
                <div><h2>Your details, ready to review</h2><p style={{ margin: '5px 0 0', color: '#85877c', fontSize: 12 }}>Make any little edits before saving.</p></div>
                <span className={`ownly-confidence${data.data.needs_human_review ? ' low' : ''}`}>
                  {data.data.needs_human_review ? 'A quick review, please' : `${Math.round((data.data.confidence_score || 0) * 100)}% confident`}
                </span>
              </div>

              {data.data.needs_human_review && (
                <div className="ownly-alert"><Icon name="info" size={17} />A few details may need your eye. Check the fields below before saving.</div>
              )}

              <div className="ownly-fields">
                {fields.map((field) => (
                  <label className="ownly-field" key={field.name}>
                    {field.label}
                    <input
                      type={field.type || 'text'}
                      name={field.name}
                      value={formData[field.name]}
                      onChange={handleFieldChange}
                      placeholder={field.placeholder}
                      inputMode={field.inputMode}
                    />
                  </label>
                ))}
                <label className="ownly-field">
                  Warranty period
                  <select value={warrantyDuration} onChange={(event) => setWarrantyDuration(event.target.value)}>
                    <option value="">No warranty</option>
                    {Array.from({ length: 12 }, (_, index) => index + 1).map((months) => (
                      <option key={`${months}-months`} value={`${months} month${months === 1 ? '' : 's'}`}>
                        {months} month{months === 1 ? '' : 's'}
                      </option>
                    ))}
                    {Array.from({ length: 12 }, (_, index) => index + 1).map((weeks) => (
                      <option key={`${weeks}-weeks`} value={`${weeks} week${weeks === 1 ? '' : 's'}`}>
                        {weeks} week{weeks === 1 ? '' : 's'}
                      </option>
                    ))}
                    {Array.from({ length: 10 }, (_, index) => index + 1).map((years) => (
                      <option key={`${years}-years`} value={`${years} year${years === 1 ? '' : 's'}`}>
                        {years} year{years === 1 ? '' : 's'}
                      </option>
                    ))}
                  </select>
                </label>
                {warrantyDuration && (
                  <>
                    <label className="ownly-field">
                      Reminder email (your account)
                      <input
                        type="email"
                        value={user.email}
                        autoComplete="email"
                        readOnly
                      />
                    </label>
                    <button className="ownly-button ownly-button-secondary" type="button" onClick={handleTestEmail} disabled={emailTestBusy}>
                      {emailTestBusy ? 'Sending test email…' : 'Send a test email'}
                    </button>
                    {emailTestStatus && (
                      <p role="status" style={{ margin: '8px 0 0', color: emailTestStatus.startsWith('Test email sent') ? '#52634d' : '#9b4b3f', fontSize: 12 }}>
                        {emailTestStatus}
                      </p>
                    )}
                  </>
                )}
              </div>
              <p style={{ margin: '13px 0 0', color: '#85877c', fontSize: 11, lineHeight: 1.6 }}>
                {warrantyDuration
                  ? `We’ll calculate the ${warrantyDuration} warranty and email you 7 days before it expires.`
                  : 'No warranty is selected. Choose a duration only if the product has a warranty.'}
              </p>

              {data.raw_text && (
                <>
                  <button className="ownly-raw-toggle" type="button" onClick={() => setShowRawText((show) => !show)}>
                    {showRawText ? 'Hide receipt text −' : 'See the text read from your receipt +'}
                  </button>
                  {showRawText && <pre className="ownly-raw-text">{data.raw_text}</pre>}
                </>
              )}

              <button className="ownly-button ownly-button-secondary" type="button" onClick={handleSaveToVault} disabled={saving}>
                <Icon name="lock" size={17} />
                {saving ? 'Saving to your vault…' : 'Save to my vault'}
              </button>
              {saveStatus && (
                <>
                  <div className="ownly-success" role="status">
                    <Icon name="check" size={17} />
                    {saveStatus}{savedWarranty?.warranty_expiry && ` Warranty ends ${new Date(`${savedWarranty.warranty_expiry}T00:00:00`).toLocaleDateString()}.`}
                  </div>
                  {warrantyDuration && !savedWarranty?.reminder_scheduled && (
                    <div className="ownly-alert" role="status" style={{ marginTop: 12, marginBottom: 0 }}>
                      <Icon name="info" size={17} />
                      Add SMTP email settings to the backend before reminders can be delivered. See <code>.env.example</code>.
                    </div>
                  )}
                </>
              )}
            </div>
          )}
        </section>
        <section className="ownly-card ownly-vault" aria-label="Your saved items">
          <div className="ownly-card-heading">
            <div><h2>Your digital vault</h2><p>Items saved to your account.</p></div>
            <span className="ownly-step">{savedItems.length} SAVED</span>
          </div>
          {savedItems.length ? (
            <div className="ownly-vault-list">
              {savedItems.map((item) => (
                <article className="ownly-vault-item" key={item.id}>
                  <strong>{[item.product_brand, item.product_name].filter(Boolean).join(' · ')}</strong>
                  <p>
                    {[item.purchase_date, item.total_amount != null ? `₹${item.total_amount}` : null,
                      item.customer_care ? `Customer care: ${item.customer_care}` : null,
                      item.warranty_email ? `Reminder: ${item.warranty_email}` : null]
                      .filter(Boolean).join(' · ')}
                  </p>
                </article>
              ))}
            </div>
          ) : (
            <p style={{ margin: 0, color: '#85877c', fontSize: 12 }}>Your saved purchases will appear here.</p>
          )}
        </section>
        </>
        )}

        <p className="ownly-footer">Made for the things you want to keep.</p>
      </div>
    </main>
  );
}
