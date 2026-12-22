// Raspberry Pi Card 2.2.0-beta.1
// Temporary stub while the full UI-only bundle is uploaded.
// Install v2.1.9 from HACS main release until this file is replaced.
const CARD_VERSION = '2.2.0-beta.1-stub';
console.warn('[raspberry-pi-card] stub loaded — full 2.2.0-beta.1 JS not yet on this branch');
class RaspberryPiCard extends HTMLElement {
  setConfig() {}
  set hass() {}
  getCardSize() { return 1; }
}
customElements.define('raspberry-pi-card', RaspberryPiCard);
window.customCards = window.customCards || [];
window.customCards.push({ type: 'raspberry-pi-card', name: 'Raspberry Pi Card (beta stub)', description: 'Stub — replace dist/raspberry-pi-card.js with full beta build' });
