// Follower dashboard: the 3D view from Rerun on the left, and on the right the
// arm as a chain of servos from base to gripper. Each servo shows how hard it is
// pushing; click one for its load history and readings.

/**
 * @typedef {{ load?: number, current?: number, temperature?: number,
 *   voltage?: number, velocity?: number, status?: number, alarms?: string[],
 *   position?: number | null, goal?: number | null, target?: number | null,
 *   limited?: boolean, torque_limit?: number,
 *   max_torque_limit?: number, protection_current?: number,
 *   overload_torque?: number, max_temperature?: number }} Joint
 * @typedef {{ t: number, hz: number, errors: number,
 *   joints: Record<string, Joint> }} Snapshot
 * @typedef {{ row: HTMLElement, dot: HTMLElement, value: HTMLElement,
 *   fill: HTMLElement, peak: HTMLElement, note: HTMLElement }} Row
 */

const HISTORY_SECONDS = 30;
// Same stops as viewer.py, so the 3D servos match: idle, working, at limit.
/** @type {[number, number[]][]} */
const STOPS = [
	[0, [90, 90, 90]],
	[0.5, [240, 180, 40]],
	[1, [230, 50, 50]],
];
const HELD = "#f90";
const ALARM = "#f55";

document.head.insertAdjacentHTML(
	"beforeend",
	`<style>
  body { margin: 0; height: 100vh; display: flex; background: #111; color: #ddd;
         font: 14px system-ui, sans-serif; }
  main { flex: 1; display: flex; }
  main iframe { flex: 1; border: 0; }
  main p { margin: auto; color: #777; }
  aside { flex: 0 0 380px; overflow-y: auto; padding: 20px; box-sizing: border-box;
          border-left: 1px solid #222; }
  h1 { font-size: 18px; margin: 0 0 4px; }
  .status { color: #888; margin-bottom: 16px; }
  .status b { color: #5c5; }
  .status b.off { color: ${ALARM}; }
  .explain { color: #999; font-size: 13px; line-height: 1.4; margin-bottom: 6px; }
  .scale { height: 8px; border-radius: 4px; margin-bottom: 4px; }
  .ticks { display: flex; justify-content: space-between; color: #777;
           font-size: 11px; margin-bottom: 18px; }
  .servo { position: relative; padding: 0 0 14px 28px; cursor: pointer; }
  .servo::before { content: ""; position: absolute; left: 8px; top: 18px;
                   bottom: -2px; width: 2px; background: #333; }
  .servo:last-child::before { display: none; }
  .dot { position: absolute; left: 0; top: 3px; width: 14px; height: 14px;
         border-radius: 50%; border: 2px solid #111; }
  .servo.selected .dot { border-color: #fff; }
  .line { display: flex; justify-content: space-between; margin-bottom: 4px; }
  .value { font-weight: 600; font-variant-numeric: tabular-nums; }
  .bar { position: relative; height: 6px; background: #222; border-radius: 3px; }
  .fill { height: 100%; border-radius: 3px; }
  .peak { position: absolute; top: -3px; width: 2px; height: 12px; background: #ccc; }
  .note { font-size: 12px; color: #888; margin-top: 3px; min-height: 15px; }
  .details { padding: 10px 0 4px; cursor: default; }
  canvas { width: 100%; height: 90px; background: #181818; border-radius: 4px; }
  .caption { color: #777; font-size: 12px; margin: 2px 0 10px; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  td { padding: 3px 0; border-bottom: 1px solid #1e1e1e; }
  td:last-child { text-align: right; font-variant-numeric: tabular-nums; }
</style>`,
);

/** @param {number} fraction */
function loadColor(fraction) {
	const x = Math.min(1, Math.max(0, fraction));
	for (let i = 1; i < STOPS.length; i++) {
		const [a, low] = STOPS[i - 1];
		const [b, high] = STOPS[i];
		if (x <= b) {
			const f = (x - a) / (b - a);
			const rgb = low.map((c, k) => Math.round(c + (high[k] - c) * f));
			return `rgb(${rgb.join(",")})`;
		}
	}
	return `rgb(${STOPS[STOPS.length - 1][1].join(",")})`;
}

// Effective torque limit in % of max torque: the lower of the live and EEPROM limits.
/** @param {Joint} joint */
function torqueLimit(joint) {
	const limits = [joint.torque_limit ?? 0, joint.max_torque_limit ?? 0].filter(
		(v) => v > 0,
	);
	return limits.length ? Math.min(...limits) : 100;
}

// Fraction of the joint's torque limit currently in use.
/** @param {Joint} joint */
function usage(joint) {
	return Math.abs(joint.load ?? 0) / torqueLimit(joint);
}

/** @param {string} name */
function title(name) {
	const words = name.replaceAll("_", " ");
	return words[0].toUpperCase() + words.slice(1);
}

/**
 * @param {number | null | undefined} value
 * @param {string} unit
 */
function fmt(value, unit = "", digits = 1) {
	return typeof value === "number" && Number.isFinite(value)
		? `${value.toFixed(digits)}${unit}`
		: "–";
}

/** @param {number} fraction */
const percent = (fraction) => `${Math.round(fraction * 100)}%`;

const viewer = document.body.dataset.viewer;
document.body.innerHTML = `
<main>${viewer ? `<iframe src="${viewer}"></iframe>` : "<p>3D view is off</p>"}</main>
<aside>
  <h1>SO-100 follower</h1>
  <div class=status></div>
  <div class=explain>Each dot is a servo, from the base up to the gripper. The bar
    is how hard it's pushing, as a share of its torque limit; the white tick is
    its peak over the last ${HISTORY_SECONDS} s. Same colours on the 3D arm.</div>
  <div class=scale></div>
  <div class=ticks><span>idle</span><span>working</span><span>at limit</span></div>
  <div id=servos></div>
</aside>`;
const statusLine = /** @type {HTMLElement} */ (
	document.querySelector(".status")
);
const servos = /** @type {HTMLElement} */ (document.querySelector("#servos"));
/** @type {HTMLElement} */ (document.querySelector(".scale")).style.background =
	`linear-gradient(to right, ${[0, 0.25, 0.5, 0.75, 1].map(loadColor).join(", ")})`;

const details = document.createElement("div");
details.className = "details";
details.innerHTML =
	"<canvas width=680 height=180></canvas><div class=caption></div><table></table>";
const sparkline = /** @type {HTMLCanvasElement} */ (
	details.querySelector("canvas")
);
const caption = /** @type {HTMLElement} */ (details.querySelector(".caption"));
const table = /** @type {HTMLElement} */ (details.querySelector("table"));
details.addEventListener("click", (event) => event.stopPropagation());

/** @type {Snapshot | null} */
let snapshot = null;
/** @type {string | null} */
let selected = null;
let lastMessage = 0;
/** @type {Record<string, Row>} */
const rows = {};
/** @type {Record<string, { t: number, load: number, usage: number }[]>} */
const loadHistory = {};

/** @param {string} name */
function addRow(name) {
	const row = document.createElement("div");
	row.className = "servo";
	row.innerHTML = `<div class=dot></div>
    <div class=line><span>${title(name)}</span><span class=value></span></div>
    <div class=bar><div class=fill></div><div class=peak></div></div>
    <div class=note></div>`;
	row.addEventListener("click", () => {
		selected = selected === name ? null : name;
		render();
	});
	servos.appendChild(row);
	/** @param {string} selector */
	const part = (selector) =>
		/** @type {HTMLElement} */ (row.querySelector(selector));
	rows[name] = {
		row,
		dot: part(".dot"),
		value: part(".value"),
		fill: part(".fill"),
		peak: part(".peak"),
		note: part(".note"),
	};
}

/** @param {Snapshot} snapshot */
function record(snapshot) {
	for (const [name, joint] of Object.entries(snapshot.joints)) {
		loadHistory[name] ??= [];
		const samples = loadHistory[name];
		samples.push({ t: snapshot.t, load: joint.load ?? 0, usage: usage(joint) });
		while (samples[0].t < snapshot.t - HISTORY_SECONDS) samples.shift();
	}
}

/** @param {string} name */
function peakUsage(name) {
	return Math.max(0, ...(loadHistory[name] ?? []).map((s) => s.usage));
}

/**
 * Why a servo needs attention, in words.
 * @param {string} name
 * @param {Joint} joint
 */
function note(name, joint) {
	const unit = name === "gripper" ? "%" : "°";
	if (joint.alarms?.length)
		return `<span style="color:${ALARM}">Alarm: ${joint.alarms.join(", ")}</span>`;
	if (joint.limited) {
		const gap = (joint.target ?? Number.NaN) - (joint.goal ?? Number.NaN);
		return `<span style="color:${HELD}">Held ${fmt(Math.abs(gap), unit)} short of the leader to stay under the load limit</span>`;
	}
	return "";
}

// Signed load over the last 30 s, segments coloured by usage, with the
// torque limit as dashed lines.
/**
 * @param {string} name
 * @param {Joint} joint
 */
function drawSparkline(name, joint) {
	const ctx = /** @type {CanvasRenderingContext2D} */ (
		sparkline.getContext("2d")
	);
	const { width, height } = sparkline;
	ctx.clearRect(0, 0, width, height);
	const samples = loadHistory[name] ?? [];
	const limit = torqueLimit(joint);
	const scale = Math.max(limit, ...samples.map((s) => Math.abs(s.load))) * 1.1;
	const end = samples.at(-1)?.t ?? 0;
	/** @param {number} t */
	const x = (t) => width - ((end - t) / HISTORY_SECONDS) * width;
	/** @param {number} load */
	const y = (load) => height / 2 - (load / scale) * (height / 2);
	ctx.lineWidth = 2;
	ctx.strokeStyle = "#555";
	ctx.setLineDash([6, 6]);
	for (const level of [limit, -limit]) {
		ctx.beginPath();
		ctx.moveTo(0, y(level));
		ctx.lineTo(width, y(level));
		ctx.stroke();
	}
	ctx.setLineDash([]);
	ctx.strokeStyle = "#333";
	ctx.beginPath();
	ctx.moveTo(0, y(0));
	ctx.lineTo(width, y(0));
	ctx.stroke();
	ctx.lineWidth = 3;
	for (let i = 1; i < samples.length; i++) {
		ctx.strokeStyle = loadColor(samples[i].usage);
		ctx.beginPath();
		ctx.moveTo(x(samples[i - 1].t), y(samples[i - 1].load));
		ctx.lineTo(x(samples[i].t), y(samples[i].load));
		ctx.stroke();
	}
	caption.textContent = `Load over the last ${HISTORY_SECONDS} s, up is one direction and down the other. Dashed: torque limit.`;
}

/**
 * @param {string} name
 * @param {Joint} joint
 * @returns {[string, string][]}
 */
function readings(name, joint) {
	const unit = name === "gripper" ? "% open" : "°";
	return [
		["Leader is at", fmt(joint.target, unit)],
		["Sent to servo", fmt(joint.goal, unit)],
		["Servo is at", fmt(joint.position, unit)],
		["Load", `${fmt(joint.load, "%")} of max torque`],
		["Torque limit", `${fmt(torqueLimit(joint), "%", 0)} of max torque`],
		[
			"Current",
			`${fmt(joint.current, " mA", 0)} (cuts out at ${fmt(joint.protection_current, " mA", 0)})`,
		],
		[
			"Temperature",
			`${fmt(joint.temperature, " °C", 0)} (cuts out at ${fmt(joint.max_temperature, " °C", 0)})`,
		],
		["Voltage", fmt(joint.voltage, " V")],
		["Speed", fmt(joint.velocity, " steps/s", 0)],
	];
}

function renderStatus() {
	const live = Date.now() - lastMessage < 1500;
	const errors = snapshot?.errors
		? ` · ${snapshot.errors} failed servo reads`
		: "";
	statusLine.innerHTML = live
		? `<b>●</b> live · ${fmt(snapshot?.hz, " Hz")} control loop${errors}`
		: `<b class=off>●</b> ${snapshot ? "no data, is teleop still running?" : "waiting for data…"}`;
}

function render() {
	for (const [name, joint] of Object.entries(snapshot?.joints ?? {})) {
		if (!rows[name]) addRow(name);
		const view = rows[name];
		const used = usage(joint);
		const color = loadColor(used);
		view.row.classList.toggle("selected", name === selected);
		view.dot.style.background = color;
		view.value.textContent = percent(used);
		view.fill.style.width = `${Math.min(1, used) * 100}%`;
		view.fill.style.background = color;
		view.peak.style.left = `calc(${Math.min(1, peakUsage(name)) * 100}% - 1px)`;
		view.peak.title = `peak ${percent(peakUsage(name))} in the last ${HISTORY_SECONDS} s`;
		view.note.innerHTML = note(name, joint);
	}
	const joint = selected ? snapshot?.joints[selected] : null;
	if (selected && joint) {
		rows[selected].row.appendChild(details);
		drawSparkline(selected, joint);
		table.innerHTML = readings(selected, joint)
			.map(([k, v]) => `<tr><td>${k}</td><td>${v}</td></tr>`)
			.join("");
	} else details.remove();
	renderStatus();
}

const events = new EventSource("/events");
events.onmessage = (event) => {
	snapshot = /** @type {Snapshot} */ (JSON.parse(event.data));
	record(snapshot);
	lastMessage = Date.now();
	render();
};
setInterval(renderStatus, 1000);
render();
