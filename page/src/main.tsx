import {StrictMode} from 'react';
import {createRoot} from 'react-dom/client';
import {App} from './App';
import './page.css';

const root = document.getElementById('root');
if (root === null) {
  throw new Error('the page has nowhere to be drawn');
}
createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
