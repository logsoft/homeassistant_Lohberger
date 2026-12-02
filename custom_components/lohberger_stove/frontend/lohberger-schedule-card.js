// Weekly heating schedule card for the Lohberger Pellet Stove integration: one row per weekday, 0–24 h across.

const WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
const TICKS = [0, 3, 6, 9, 12, 15, 18, 21, 24];

const minutes = (text) => {
  const match = /^(\d{1,2}):(\d{2})/.exec(text || "");
  return match ? Number(match[1]) * 60 + Number(match[2]) : null;
};

const percent = (value) => `${((value / 1440) * 100).toFixed(3)}%`;

const hours = (total) => {
  const h = Math.floor(total / 60);
  const m = total % 60;
  return m ? `${h}:${String(m).padStart(2, "0")} h` : `${h} h`;
};

const escape = (text) =>
  String(text).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

const STYLE = `
  :host {
    --lbg-on: #22c55e;
    --lbg-on-deep: #15803d;
    --lbg-glow: rgba(34, 197, 94, 0.45);
    --lbg-track: color-mix(in srgb, var(--primary-text-color) 6%, transparent);
    --lbg-grid: color-mix(in srgb, var(--primary-text-color) 10%, transparent);
    --lbg-muted: var(--secondary-text-color);
    --lbg-now: var(--error-color, #ef4444);
  }
  ha-card { padding: 16px 16px 12px; overflow: hidden; }
  .head { display: flex; align-items: center; gap: 12px; margin-bottom: 14px; }
  .badge {
    width: 40px; height: 40px; border-radius: 12px; flex: none;
    display: grid; place-items: center; color: #fff;
    background: linear-gradient(135deg, #4ade80, var(--lbg-on-deep));
    box-shadow: 0 4px 14px var(--lbg-glow);
  }
  .badge ha-icon { --mdc-icon-size: 22px; }
  .title { font-size: 1.15em; font-weight: 600; line-height: 1.2; }
  .sub { color: var(--lbg-muted); font-size: 0.85em; margin-top: 2px; }
  .grid { display: grid; grid-template-columns: 2.6em 1fr 3.6em; column-gap: 10px; row-gap: 7px; align-items: center; }
  .day { font-size: 0.85em; font-weight: 500; color: var(--lbg-muted); text-transform: capitalize; }
  .day.today { color: var(--primary-text-color); font-weight: 700; }
  .total { font-size: 0.78em; color: var(--lbg-muted); text-align: right; font-variant-numeric: tabular-nums; }
  .total.today { color: var(--primary-text-color); font-weight: 600; }
  .track { position: relative; height: 26px; border-radius: 8px; background: var(--lbg-track); }
  .track.today { box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--lbg-on) 45%, transparent); }
  .line { position: absolute; top: 0; bottom: 0; width: 1px; background: var(--lbg-grid); }
  .bar {
    position: absolute; top: 3px; bottom: 3px; min-width: 4px; border-radius: 6px; cursor: pointer;
    background: linear-gradient(180deg, #4ade80, var(--lbg-on) 55%, var(--lbg-on-deep));
    box-shadow: 0 2px 8px var(--lbg-glow), inset 0 1px 0 rgba(255, 255, 255, 0.35);
    display: flex; align-items: center; justify-content: center; overflow: hidden;
    color: #fff; font-size: 0.7em; font-weight: 600; letter-spacing: 0.02em; white-space: nowrap;
    text-shadow: 0 1px 2px rgba(0, 0, 0, 0.35);
    transition: transform 0.15s ease, filter 0.15s ease;
    transform-origin: left center;
    container-type: inline-size;
  }
  .bar:hover { transform: scaleY(1.12); filter: brightness(1.08); z-index: 2; }
  .bar.pending {
    background: repeating-linear-gradient(135deg, var(--lbg-on) 0 6px, var(--lbg-on-deep) 6px 12px);
    opacity: 0.8;
  }
  .animate .bar { animation: grow 0.5s ease-out both; }
  .bar span { padding: 0 6px; }
  @container (max-width: 76px) { .bar span { display: none; } }
  .now { position: absolute; top: -3px; bottom: -3px; width: 2px; margin-left: -1px; background: var(--lbg-now); z-index: 3; border-radius: 1px; }
  .now::before {
    content: ""; position: absolute; top: -4px; left: -3px; width: 8px; height: 8px; border-radius: 50%;
    background: var(--lbg-now); box-shadow: 0 0 0 3px color-mix(in srgb, var(--lbg-now) 25%, transparent);
  }
  .axis { position: relative; height: 1.3em; font-size: 0.72em; color: var(--lbg-muted); font-variant-numeric: tabular-nums; }
  .axis span { position: absolute; transform: translateX(-50%); }
  .axis span:first-child { transform: none; }
  .axis span:last-child { transform: translateX(-100%); }
  .legend { display: flex; gap: 16px; justify-content: flex-end; margin-top: 10px; font-size: 0.75em; color: var(--lbg-muted); }
  .legend i { display: inline-block; width: 12px; height: 8px; border-radius: 3px; margin-right: 5px; vertical-align: middle; }
  .legend .on { background: var(--lbg-on); }
  .legend .pend { background: repeating-linear-gradient(135deg, var(--lbg-on) 0 3px, var(--lbg-on-deep) 3px 6px); }
  .legend .nowk { background: var(--lbg-now); width: 2px; height: 10px; }
  @keyframes grow { from { transform: scaleX(0); opacity: 0; } to { transform: scaleX(1); opacity: 1; } }
  @media (prefers-reduced-motion: reduce) { .animate .bar { animation: none; } .bar { transition: none; } }
`;

class LohbergerScheduleCard extends HTMLElement {
  setConfig(config) {
    this._config = { title: "Heating schedule", ...config };
    this._signature = null;
    if (this._hass) this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  connectedCallback() {
    this._timer = setInterval(() => {
      this._signature = null;
      this._render();
    }, 60000);
  }

  disconnectedCallback() {
    clearInterval(this._timer);
  }

  getCardSize() {
    return 5;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  static getStubConfig() {
    return {};
  }

  _slotEntities() {
    if (this._config.entities) return this._config.entities;
    return Object.values(this._hass.entities || {})
      .filter((e) => e.platform === "lohberger_stove" && e.translation_key === "schedule_slot")
      .map((e) => e.entity_id)
      .sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
  }

  _slots() {
    return this._slotEntities()
      .map((entityId, index) => ({ entityId, index, state: this._hass.states[entityId] }))
      .filter(({ state }) => state && !["off", "unavailable", "unknown"].includes(state.state))
      .map(({ entityId, index, state }) => ({
        entityId,
        number: index + 1,
        start: minutes(state.attributes.start),
        end: minutes(state.attributes.end),
        weekdays: state.attributes.weekdays || [],
        pending: Boolean(state.attributes.pending_write),
        label: `${state.attributes.start}–${state.attributes.end}`,
      }))
      .filter((slot) => slot.start !== null && slot.end !== null && slot.end > slot.start);
  }

  _render() {
    if (!this._hass || !this._config) return;
    const slots = this._slots();
    const now = new Date();
    const today = WEEKDAYS[(now.getDay() + 6) % 7];
    const signature = JSON.stringify([slots, today, this._config]);
    if (signature === this._signature) return;
    this._signature = signature;
    const slotsKey = JSON.stringify(slots);
    const animate = slotsKey !== this._slotsKey;
    this._slotsKey = slotsKey;

    const language = this._hass.locale?.language || this._hass.language || navigator.language;
    const dayName = new Intl.DateTimeFormat(language, { weekday: "short" });
    const monday = new Date(2024, 0, 1);
    const nowMinutes = now.getHours() * 60 + now.getMinutes();

    let weekTotal = 0;
    const rows = WEEKDAYS.map((day, i) => {
      const bars = slots.filter((slot) => slot.weekdays.includes(day));
      const covered = new Array(1440).fill(false);
      bars.forEach((slot) => covered.fill(true, slot.start, slot.end));
      const total = covered.filter(Boolean).length;
      weekTotal += total;
      const isToday = day === today;
      const label = dayName.format(new Date(monday.getTime() + i * 86400000));
      const lines = TICKS.slice(1, -1).map((t) => `<div class="line" style="left:${percent(t * 60)}"></div>`).join("");
      const barHtml = bars
        .map(
          (slot, n) => `
          <div class="bar${slot.pending ? " pending" : ""}" data-entity="${escape(slot.entityId)}"
               style="left:${percent(slot.start)};width:${percent(slot.end - slot.start)};animation-delay:${(i * 40 + n * 60)}ms"
               title="Slot ${slot.number}: ${escape(slot.label)}${slot.pending ? " (waiting for the stove)" : ""}">
            <span>${escape(slot.label)}</span>
          </div>`,
        )
        .join("");
      const nowHtml = isToday ? `<div class="now" style="left:${percent(nowMinutes)}" title="Now"></div>` : "";
      return `
        <div class="day${isToday ? " today" : ""}">${escape(label)}</div>
        <div class="track${isToday ? " today" : ""}">${lines}${barHtml}${nowHtml}</div>
        <div class="total${isToday ? " today" : ""}">${total ? hours(total) : "–"}</div>`;
    }).join("");

    const axis = TICKS.map((t) => `<span style="left:${percent(t * 60)}">${String(t).padStart(2, "0")}</span>`).join("");
    const subtitle = slots.length
      ? `${slots.length} active slot${slots.length === 1 ? "" : "s"} · ${hours(weekTotal)} per week`
      : "No active slots";

    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `
      <style>${STYLE}</style>
      <ha-card>
        <div class="head">
          <div class="badge"><ha-icon icon="mdi:fire"></ha-icon></div>
          <div>
            <div class="title">${escape(this._config.title)}</div>
            <div class="sub">${subtitle}</div>
          </div>
        </div>
        <div class="grid${animate ? " animate" : ""}">
          ${rows}
          <div></div><div class="axis">${axis}</div><div></div>
        </div>
        <div class="legend">
          <span><i class="on"></i>Heating</span>
          <span><i class="pend"></i>Waiting for the stove</span>
          <span><i class="nowk"></i>Now</span>
        </div>
      </ha-card>`;

    this.shadowRoot.querySelectorAll(".bar").forEach((bar) =>
      bar.addEventListener("click", () =>
        this.dispatchEvent(
          new CustomEvent("hass-more-info", { detail: { entityId: bar.dataset.entity }, bubbles: true, composed: true }),
        ),
      ),
    );
  }
}

if (!customElements.get("lohberger-schedule-card")) {
  customElements.define("lohberger-schedule-card", LohbergerScheduleCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "lohberger-schedule-card",
    name: "Lohberger heating schedule",
    description: "The stove's weekly heating schedule: one row per day, 0–24 h.",
    preview: true,
  });
}
