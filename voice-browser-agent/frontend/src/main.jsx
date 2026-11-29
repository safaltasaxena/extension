/**
 * React entry point for the Voice Browser Agent side panel.
 * Mounts the App component into the #root div.
 */
import React from 'react';
import { createRoot } from 'react-dom/client';
import App from './App.jsx';
import './index.css';

const root = createRoot(document.getElementById('root'));
root.render(<App />);
