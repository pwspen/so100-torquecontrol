// Joint dashboard: each follower joint is a circle coloured by |load| relative
// to its torque limit, ringed by its peak over the last 30 s. Click a joint for
// its load history and full register readout. A joint the load limiter is
// holding back from the leader gets an orange label.

/**
 * @typedef {{ load?: number, current?: number, temperature?: number,
 *   voltage?: number, velocity?: number, status?: number, alarms?: string[],
 *   position?: number | null, goal?: number | null, target?: number | null,
 *   limited?: boolean, torque_limit?: number,
 *   max_torque_limit?: number, protection_current?: number,
 *   overload_torque?: number, max_temperature?: number }} Joint
 * @typedef {{ t: number, hz: number, errors: number,
 *   joints: Record<string, Joint> }} Snapshot
 */

const SVG = "http://www.w3.org/2000/svg";
const RADIUS = 42;
const LABEL_GAP = RADIUS + 16;
const PEAK_RADIUS = RADIUS + 8;
const HISTORY_SECONDS = 30;
const LIMITED = "#f90";
// Schematic side view, not forward kinematics.
// Each joint: centre and which side its label goes, away from the links.
/** @type {Record<string, [number, number, string]>} */
const LAYOUT = {
	shoulder_pan: [300, 420, "right"],
	shoulder_lift: [300, 300, "right"],
	elbow_flex: [210, 170, "left"],
	wrist_flex: [380, 100, "above"],
	wrist_roll: [490, 160, "right"],
	gripper: [540, 270, "below"],
};
/** @type {Record<string, [number, number, string]>} */
const LABEL = {
	right: [LABEL_GAP, 5, "start"],
	left: [-LABEL_GAP, 5, "end"],
	above: [0, -LABEL_GAP + 6, "middle"],
	below: [0, LABEL_GAP + 6, "middle"],
};
const VIRIDIS = [
	[68, 1, 84],
	[72, 40, 120],
	[62, 74, 137],
	[49, 104, 142],
	[38, 130, 142],
	[31, 158, 137],
	[53, 183, 121],
	[110, 206, 88],
	[181, 222, 43],
	[253, 231, 37],
];

document.head.insertAdjacentHTML(
	"beforeend",
	`<style>
  body { margin: 0; display: flex; gap: 24px; padding: 24px; background: #111;
         color: #ddd; font: 14px system-ui, sans-serif; }
  svg { flex: 1 1 640px; max-width: 760px; }
  aside { flex: 0 0 340px; }
  h1 { font-size: 18px; margin: 0 0 4px; }
  .meta { color: #888; margin-bottom: 16px; }
  .stale { color: #e66; }
  table { width: 100%; border-collapse: collapse; }
  td { padding: 4px 0; border-bottom: 1px solid #222; }
  td:last-child { text-align: right; font-variant-numeric: tabular-nums; }
  .alarm { color: #f55; font-weight: 600; }
  .limited { color: #f90; font-weight: 600; }
  .joint { cursor: pointer; }
  .joint text { pointer-events: none; font-variant-numeric: tabular-nums; }
  canvas { width: 340px; height: 110px; background: #181818; margin-bottom: 4px; }
  .caption { color: #888; font-size: 12px; margin-bottom: 12px; }
</style>`,
);

/** @param {number} fraction */
function viridis(fraction) {
	const x = Math.min(1, Math.max(0, fraction)) * (VIRIDIS.length - 1);
	const i = Math.min(Math.floor(x), VIRIDIS.length - 2);
	const f = x - i;
	const rgb = VIRIDIS[i].map((c, k) =>
		Math.round(c + (VIRIDIS[i + 1][k] - c) * f),
	);
	return `rgb(${rgb.join(",")})`;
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

/**
 * @param {string} tag
 * @param {Record<string, string | number>} attrs
 * @param {Element | null} parent
 */
function node(tag, attrs = {}, parent = null) {
	const el = document.createElementNS(SVG, tag);
	for (const [key, value] of Object.entries(attrs))
		el.setAttribute(key, String(value));
	if (parent) parent.appendChild(el);
	return el;
}

const svg = node("svg", { viewBox: "0 0 640 520" });
document.body.appendChild(svg);
const aside = document.createElement("aside");
document.body.appendChild(aside);
aside.innerHTML =
	"<div id=head></div><canvas width=680 height=220></canvas><div class=caption></div><div id=body></div>";
const panelHead = /** @type {HTMLElement} */ (aside.querySelector("#head"));
const panelBody = /** @type {HTMLElement} */ (aside.querySelector("#body"));
const caption = /** @type {HTMLElement} */ (aside.querySelector(".caption"));
const sparkline = /** @type {HTMLCanvasElement} */ (
	aside.querySelector("canvas")
);

function drawArm() {
	const names = Object.keys(LAYOUT);
	node(
		"rect",
		{ x: 240, y: 480, width: 120, height: 20, rx: 4, fill: "#333" },
		svg,
	);
	node(
		"line",
		{ x1: 300, y1: 480, x2: 300, y2: 420, stroke: "#555", "stroke-width": 10 },
		svg,
	);
	for (let i = 1; i < names.length; i++) {
		const [x1, y1] = LAYOUT[names[i - 1]];
		const [x2, y2] = LAYOUT[names[i]];
		node(
			"line",
			{
				x1,
				y1,
				x2,
				y2,
				stroke: "#555",
				"stroke-width": 10,
				"stroke-linecap": "round",
			},
			svg,
		);
	}
	/** @type {Record<string, { circle: SVGElement, value: SVGElement, peak: SVGElement, peakText: SVGElement, label: SVGElement }>} */
	const views = {};
	for (const name of names) {
		const [cx, cy] = LAYOUT[name];
		const g = node("g", { class: "joint" }, svg);
		g.addEventListener("click", () => {
			selected = name;
			render();
		});
		// Peak ring: arc length and colour show the 30 s peak usage.
		const peak = node(
			"circle",
			{
				cx,
				cy,
				r: PEAK_RADIUS,
				fill: "none",
				"stroke-width": 6,
				transform: `rotate(-90 ${cx} ${cy})`,
			},
			g,
		);
		const circle = node(
			"circle",
			{ cx, cy, r: RADIUS, stroke: "#111", "stroke-width": 4 },
			g,
		);
		const value = node(
			"text",
			{
				x: cx,
				y: cy + 6,
				"text-anchor": "middle",
				"font-size": 18,
				"font-weight": 600,
			},
			g,
		);
		const peakText = node(
			"text",
			{ x: cx, y: cy + 24, "text-anchor": "middle", "font-size": 11 },
			g,
		);
		const [dx, dy, anchor] = LABEL[LAYOUT[name][2]];
		const label = node(
			"text",
			{
				x: cx + dx,
				y: cy + dy,
				"text-anchor": anchor,
				fill: "#aaa",
				"font-size": 13,
			},
			g,
		);
		label.textContent = name;
		views[name] = { circle, value, peak, peakText, label };
	}
	drawColorbar();
	return views;
}

function drawColorbar() {
	const defs = node("defs", {}, svg);
	const gradient = node("linearGradient", { id: "viridis" }, defs);
	VIRIDIS.forEach((_, i) => {
		const f = i / (VIRIDIS.length - 1);
		node("stop", { offset: `${f * 100}%`, "stop-color": viridis(f) }, gradient);
	});
	node(
		"rect",
		{ x: 20, y: 20, width: 160, height: 12, fill: "url(#viridis)" },
		svg,
	);
	/** @type {[number, string, string][]} */
	const ticks = [
		[20, "0%", "start"],
		[180, "100% of torque limit", "end"],
	];
	for (const [x, text, anchor] of ticks) {
		node(
			"text",
			{ x, y: 48, fill: "#888", "font-size": 11, "text-anchor": anchor },
			svg,
		).textContent = text;
	}
}

const views = drawArm();
/** @type {Snapshot | null} */
let snapshot = null;
let selected = "shoulder_lift";
let lastMessage = 0;
/** @type {Record<string, { t: number, load: number, usage: number }[]>} */
const loadHistory = {};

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
	return Math.max(
		0,
		...(loadHistory[name] ?? []).map((sample) => sample.usage),
	);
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
	ctx.strokeStyle = "#444";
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
		ctx.strokeStyle = viridis(samples[i].usage);
		ctx.beginPath();
		ctx.moveTo(x(samples[i - 1].t), y(samples[i - 1].load));
		ctx.lineTo(x(samples[i].t), y(samples[i].load));
		ctx.stroke();
	}
	caption.textContent = `Load, last ${HISTORY_SECONDS} s · peak ${Math.round(peakUsage(name) * 100)}% of limit · dashed: ±limit`;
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

/**
 * @param {string} name
 * @param {Joint} joint
 * @returns {[string, string][]}
 */
function rows(name, joint) {
	const angle = name === "gripper" ? "%" : "°";
	return [
		["Load", fmt(joint.load, " %")],
		["Torque usage", fmt(usage(joint) * 100, " %")],
		[
			"Torque limit",
			`${fmt(joint.torque_limit, " %", 0)} (max ${fmt(joint.max_torque_limit, " %", 0)})`,
		],
		["Overload torque", fmt(joint.overload_torque, " %", 0)],
		["Position", fmt(joint.position, angle)],
		["Leader target", fmt(joint.target, angle)],
		["Goal", fmt(joint.goal, angle)],
		[
			"Held back",
			joint.limited
				? `<span class=limited>${fmt((joint.target ?? NaN) - (joint.goal ?? NaN), angle)}</span>`
				: "–",
		],
		[
			"Tracking error",
			fmt((joint.goal ?? NaN) - (joint.position ?? NaN), angle),
		],
		["Velocity", fmt(joint.velocity, " steps/s", 0)],
		[
			"Current",
			`${fmt(joint.current, " mA", 0)} / ${fmt(joint.protection_current, " mA", 0)}`,
		],
		[
			"Temperature",
			`${fmt(joint.temperature, " °C", 0)} / ${fmt(joint.max_temperature, " °C", 0)}`,
		],
		["Voltage", fmt(joint.voltage, " V")],
	];
}

function renderPanel() {
	const stale = Date.now() - lastMessage > 1500;
	const meta = snapshot
		? `${fmt(snapshot.hz, " Hz")} · ${snapshot.errors} read errors${stale ? " · <span class=stale>no data</span>" : ""}`
		: "<span class=stale>waiting for data…</span>";
	const joint = snapshot?.joints[selected];
	let body = "";
	if (joint) {
		const alarms = joint.alarms?.length
			? `<p class=alarm>Alarm: ${joint.alarms.join(", ")}</p>`
			: "";
		body = `${alarms}<table>${rows(selected, joint)
			.map(([k, v]) => `<tr><td>${k}</td><td>${v}</td></tr>`)
			.join("")}</table>`;
	}
	panelHead.innerHTML = `<h1>${selected}</h1><div class=meta>${meta}</div>`;
	panelBody.innerHTML = body;
	if (joint) drawSparkline(selected, joint);
}

function render() {
	for (const [name, view] of Object.entries(views)) {
		const joint = snapshot?.joints[name];
		const fraction = joint ? usage(joint) : 0;
		view.circle.setAttribute("fill", joint ? viridis(fraction) : "#333");
		view.circle.setAttribute(
			"stroke",
			name === selected ? "#fff" : joint?.alarms?.length ? "#f33" : "#111",
		);
		view.value.setAttribute("fill", fraction > 0.6 ? "#111" : "#fff");
		view.value.textContent = joint ? `${Math.round(fraction * 100)}%` : "";
		const peak = Math.min(1, peakUsage(name));
		const circumference = 2 * Math.PI * PEAK_RADIUS;
		view.peak.setAttribute("stroke", viridis(peak));
		view.peak.setAttribute(
			"stroke-dasharray",
			`${peak * circumference} ${circumference}`,
		);
		view.peakText.setAttribute("fill", fraction > 0.6 ? "#111" : "#ccc");
		view.peakText.textContent = joint ? `peak ${Math.round(peak * 100)}%` : "";
		view.label.setAttribute("fill", joint?.limited ? LIMITED : "#aaa");
		view.label.textContent = joint?.limited ? `${name} · held` : name;
	}
	renderPanel();
}

const events = new EventSource("/events");
events.onmessage = (event) => {
	snapshot = /** @type {Snapshot} */ (JSON.parse(event.data));
	record(snapshot);
	lastMessage = Date.now();
	render();
};
setInterval(renderPanel, 1000);
render();
