import React from 'react';
import { createRoot } from 'react-dom/client';
import ReceiptScanner from '../ReceiptScanner.jsx';

createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <ReceiptScanner />
  </React.StrictMode>,
);
