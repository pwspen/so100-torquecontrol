// Follower dashboard: the 3D view (viewer.js) on the left, and on the right the
// arm as a chain of servos from base to gripper. Each servo shows how hard it is
// pushing; click one for its load history and readings. Buttons start, stop and
// restart the control loop process, see supervisor.md.

import { createViewer } from "./viewer.js";

/**
 * @typedef {{ load?: number, current?: number, temperature?: number,
 *   voltage?: number, velocity?: number, status?: number, alarms?: string[],
 *   position?: number | null, goal?: number | null, target?: number | null,
 *   limited?: boolean, torque_limit?: number,
 *   max_torque_limit?: number, protection_current?: number,
 *   overload_torque?: number, max_temperature?: number }} Joint
 * @typedef {{ t: number, hz: number, errors: number,
 *   joints: Record<string, Joint>, settings?: Settings,
 *   pose?: Record<string, number> }} Snapshot
 * @typedef {{ state: "stopped" | "starting" | "running" | "stopping" | "crashed",
 *   pid: number | null, exit_code: number | null, log?: string[] }} Process
 * @typedef {Partial<Snapshot> & { process?: Process }} Message
 * @typedef {{ fps: number, load_limit: number,
 *   grip_limit: number | null, stall_time: number }} Settings
 * @typedef {{ row: HTMLElement, dot: HTMLElement, value: HTMLElement,
 *   fill: HTMLElement, peak: HTMLElement, limit: HTMLElement,
 *   note: HTMLElement }} Row
 */

const HISTORY_SECONDS = 30;
// Load colours, also used for the 3D servos: idle, working, at limit.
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
  main { min-width: 0; overflow: hidden; position: relative; }
  .look { position: absolute; top: 12px; left: 12px; display: flex; gap: 10px;
          align-items: center; padding: 6px 10px; background: #000a;
          border-radius: 4px; color: #aaa; font-size: 13px; }
  .look label { display: flex; align-items: center; gap: 8px; margin: 0; }
  .look input[type=range] { width: 120px; margin: 0; padding: 0; }
  .look input[type=color] { width: 28px; height: 22px; padding: 0; border: 0;
                            background: none; cursor: pointer; }
  main p { margin: auto; color: #777; }
  aside { flex: 0 0 380px; overflow-y: auto; padding: 20px; box-sizing: border-box;
          border-left: 1px solid #222; }
  h1 { font-size: 18px; margin: 0 0 4px; }
  .status { color: #888; margin-bottom: 16px; }
  .status b { color: #5c5; }
  .status b.off { color: ${ALARM}; }
  .controls { margin-bottom: 12px; }
  .controls button { margin-right: 6px; }
  button:disabled { opacity: 0.4; cursor: default; }
  .log { margin: 0 0 16px; padding: 8px; max-height: 240px; overflow: auto;
         background: #181818; border-radius: 4px; color: #aaa; font-size: 12px;
         white-space: pre-wrap; }
  .log:empty { display: none; }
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
  .peak, .limit { position: absolute; top: -3px; width: 2px; height: 12px;
                  background: #ccc; }
  .limit { background: ${HELD}; }
  h2 { font-size: 15px; margin: 24px 0 10px; }
  label { display: block; margin-bottom: 12px; }
  label input { width: 64px; margin: 0 4px 0 8px; background: #1b1b1b; color: #ddd;
                border: 1px solid #333; border-radius: 4px; padding: 3px 6px; }
  label small { display: block; color: #888; font-size: 12px; margin-top: 3px; }
  button { background: #2a5bd7; color: #fff; border: 0; border-radius: 4px;
           padding: 6px 16px; font: inherit; cursor: pointer; }
  .saved { margin-left: 10px; font-size: 13px; color: #888; }
  .note { font-size: 12px; color: #888; margin-top: 3px; min-height: 15px; }
  .details { padding: 10px 0 4px; cursor: default; }
  .details canvas { width: 100%; height: 90px; background: #181818; border-radius: 4px; }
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

document.body.innerHTML = `
<main><p>Loading 3D view…</p></main>
<aside>
  <h1>SO-100 follower</h1>
  <div class=status></div>
  <div class=controls>
    <button data-action=start>Start</button><button data-action=stop>Stop</button><button
      data-action=restart title="Stop, then start again with the latest code">Restart</button>
  </div>
  <pre class=log></pre>
  <div class=explain>Each dot is a servo, from the base up to the gripper. The bar
    is how hard it's pushing, as a share of its torque limit; the white tick is
    its peak over the last ${HISTORY_SECONDS} s, and the <span style="color:${HELD}">orange
    tick</span> the load limit, where it stops following the leader. Same colours
    on the 3D arm.</div>
  <div class=scale></div>
  <div class=ticks><span>idle</span><span>working</span><span>at limit</span></div>
  <div id=servos></div>
  <h2>Settings</h2>
  <form>
    <label>Control loop rate<input name=fps type=number min=1 max=200 step=1>Hz
      <small>How many times a second the follower is sent the leader's position.</small></label>
    <label>Load limit<input name=load_limit type=number min=0 max=100 step=1>%
      <small>A joint stops following the leader before it pushes harder than this
        share of its torque limit, so the servo doesn't overload. 0 turns this off.</small></label>
    <label>Grip limit<input name=grip_limit type=number min=0 max=100 step=1
        placeholder=same>%
      <small>The gripper's own load limit, i.e. how hard it squeezes. Empty uses
        the load limit.</small></label>
    <label>Stall time<input name=stall_time type=number min=0 max=2 step=0.05>s
      <small>How long a joint may push over its limit without moving before it's
        held. Fast free moves never count.</small></label>
    <button>Update</button><span class=saved></span>
  </form>
  <div class=explain>Changes apply on the next control cycle and are kept across
    Restart, until main.py exits; the command line sets the starting values.</div>
</aside>`;
const statusLine = /** @type {HTMLElement} */ (
	document.querySelector(".status")
);
const main = /** @type {HTMLElement} */ (document.querySelector("main"));
const log = /** @type {HTMLElement} */ (document.querySelector(".log"));
/** @type {NodeListOf<HTMLButtonElement>} */
const buttons = document.querySelectorAll(".controls button");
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
/** @type {Process | null} null while main.py can't be reached */
let process = null;
/** @type {import("./viewer.js").Viewer | null} */
let viewer = null;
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
    <div class=bar><div class=fill></div><div class=limit></div><div class=peak></div></div>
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
		limit: part(".limit"),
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
	const state = process?.state;
	const live = state === "running" && Date.now() - lastMessage < 1500;
	const errors = snapshot?.errors
		? ` · ${snapshot.errors} failed servo reads`
		: "";
	/** @type {Record<string, string>} */
	const words = {
		starting: "control loop starting…",
		running: "no data from the control loop",
		stopping: "control loop stopping…",
		stopped: "control loop stopped",
		crashed: `control loop crashed (exit code ${process?.exit_code})`,
	};
	statusLine.innerHTML = live
		? `<b>●</b> live · ${fmt(snapshot?.hz, " Hz")} control loop${errors}`
		: `<b class=off>●</b> ${state ? words[state] : "can't reach main.py, is it running?"}`;
	/** @type {Record<string, boolean>} */
	const enabled = {
		start: state === "stopped" || state === "crashed",
		stop: state === "starting" || state === "running",
		restart: !!state && state !== "stopping",
	};
	for (const button of buttons)
		button.disabled = !enabled[button.dataset.action ?? ""];
	// Last readings, not current ones.
	servos.style.opacity = live ? "" : "0.5";
	main.style.opacity = live ? "" : "0.5";
}

// The process's output, while it isn't running normally.
function renderLog() {
	const lines = process?.log ?? [];
	const scrolled = log.scrollTop + log.clientHeight >= log.scrollHeight - 4;
	log.textContent = lines.join("\n");
	if (scrolled) log.scrollTop = log.scrollHeight;
}

function renderViewer() {
	if (!viewer || !snapshot?.pose) return;
	/** @type {Record<string, string>} */
	const tints = {};
	// In 5 % steps, so a slowly drifting load doesn't recolour every update.
	for (const [name, joint] of Object.entries(snapshot.joints))
		tints[name] = loadColor(Math.round(usage(joint) * 20) / 20);
	viewer.update(snapshot.pose, tints);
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
		const limit = loadLimit(name);
		view.limit.style.display = limit ? "" : "none";
		view.limit.style.left = `calc(${limit}% - 1px)`;
		view.limit.title = `load limit ${limit}%`;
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

// Load limit in % for a joint from the current settings, 0 if off.
/** @param {string} name */
function loadLimit(name) {
	const settings = snapshot?.settings;
	if (!settings) return 0;
	if (name === "gripper" && settings.grip_limit !== null)
		return settings.grip_limit;
	return settings.load_limit;
}

const form = /** @type {HTMLFormElement} */ (document.querySelector("form"));
const saved = /** @type {HTMLElement} */ (document.querySelector(".saved"));
// While the person is editing, incoming snapshots don't overwrite the form.
let editing = false;

/** @param {string} name */
const input = (name) =>
	/** @type {HTMLInputElement} */ (form.elements.namedItem(name));

function fillForm() {
	const settings = snapshot?.settings;
	if (editing || !settings) return;
	input("fps").value = String(settings.fps);
	input("load_limit").value = String(settings.load_limit);
	input("grip_limit").value =
		settings.grip_limit === null ? "" : String(settings.grip_limit);
	input("stall_time").value = String(settings.stall_time);
}

form.addEventListener("input", () => {
	editing = true;
	saved.style.color = "#888";
	saved.textContent = "not applied yet";
});
form.addEventListener("submit", async (event) => {
	event.preventDefault();
	const grip = input("grip_limit").value;
	const response = await fetch("/settings", {
		method: "POST",
		body: JSON.stringify({
			fps: Number(input("fps").value),
			load_limit: Number(input("load_limit").value),
			grip_limit: grip === "" ? null : Number(grip),
			stall_time: Number(input("stall_time").value),
		}),
	}).catch(() => null);
	const result = response ? await response.json() : { error: "no connection" };
	if (response?.ok) {
		editing = false;
		saved.style.color = "#5c5";
		saved.textContent = "applied";
	} else {
		saved.style.color = ALARM;
		saved.textContent = result.error;
	}
});

for (const button of buttons)
	button.addEventListener("click", async () => {
		for (const b of buttons) b.disabled = true;
		await fetch("/control", {
			method: "POST",
			body: JSON.stringify({ action: button.dataset.action }),
		}).catch(() => null);
		renderStatus(); // the stream brings the new state
	});

const events = new EventSource("/events");
events.onmessage = (/** @type {MessageEvent} */ event) => {
	const message = /** @type {Message} */ (JSON.parse(event.data));
	// A new process starts its own history.
	if (message.process?.pid !== process?.pid && message.process?.pid)
		for (const name of Object.keys(loadHistory)) delete loadHistory[name];
	process = message.process ?? null;
	if (message.joints) {
		snapshot = /** @type {Snapshot} */ (message);
		record(snapshot);
		lastMessage = Date.now();
		renderViewer();
	}
	render();
	renderLog();
	fillForm();
};
events.onerror = () => {
	process = null;
	renderStatus();
};
setInterval(renderStatus, 1000);
render();
createViewer(main)
	.then((created) => {
		viewer = created;
		if (!viewer) main.innerHTML = "<p>3D view is off</p>";
		renderViewer();
	})
	.catch((error) => {
		main.innerHTML = `<p>3D view failed: ${error}</p>`;
	});
