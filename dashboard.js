// Joint dashboard: each follower joint is a circle coloured by |load| relative
// to its torque limit. Click a joint for its full register readout.

/**
 * @typedef {{ load?: number, current?: number, temperature?: number,
 *   voltage?: number, velocity?: number, status?: number, alarms?: string[],
 *   position?: number | null, goal?: number | null, torque_limit?: number,
 *   max_torque_limit?: number, protection_current?: number,
 *   overload_torque?: number, max_temperature?: number }} Joint
 * @typedef {{ t: number, hz: number, errors: number,
 *   joints: Record<string, Joint> }} Snapshot
 */

const SVG = "http://www.w3.org/2000/svg";
const RADIUS = 42;
const LABEL_GAP = RADIUS + 12;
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
  .joint { cursor: pointer; }
  .joint text { pointer-events: none; font-variant-numeric: tabular-nums; }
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

// Fraction of the joint's effective torque limit currently in use.
/** @param {Joint} joint */
function usage(joint) {
	const limits = [joint.torque_limit ?? 0, joint.max_torque_limit ?? 0].filter(
		(v) => v > 0,
	);
	const limit = limits.length ? Math.min(...limits) : 100;
	return Math.abs(joint.load ?? 0) / limit;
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
	/** @type {Record<string, { circle: SVGElement, value: SVGElement }>} */
	const views = {};
	for (const name of names) {
		const [cx, cy] = LAYOUT[name];
		const g = node("g", { class: "joint" }, svg);
		g.addEventListener("click", () => {
			selected = name;
			render();
		});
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
		views[name] = { circle, value };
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
		["Goal", fmt(joint.goal, angle)],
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
	aside.innerHTML = `<h1>${selected}</h1><div class=meta>${meta}</div>${body}`;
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
	}
	renderPanel();
}

const events = new EventSource("/events");
events.onmessage = (event) => {
	snapshot = JSON.parse(event.data);
	lastMessage = Date.now();
	render();
};
setInterval(renderPanel, 1000);
render();
