// 3D view of the follower: a three.js scene built from /model.json (the SO-100
// URDF, parsed by viewer.py), posed and tinted from each snapshot. Shows only the
// latest pose, so there's no history to replay. See viewer.md.

/**
 * @typedef {{ mesh: string, color: number[], xyz: number[], rpy: number[] }} Visual
 * @typedef {{ name: string, type: string, parent: string, child: string,
 *   xyz: number[], rpy: number[], axis: number[] }} UrdfJoint
 * @typedef {{ root: string, links: Record<string, Visual[]>,
 *   joints: UrdfJoint[] }} Model
 * @typedef {{ update: (pose: Record<string, number>,
 *   tints: Record<string, string>) => void }} Viewer
 */

// Variables, so the type checker doesn't look for three.js: the dashboard serves
// it from the download cache.
const THREE_URL = "/three/three.module.js";
const STL_URL = "/three/addons/STLLoader.js";
const CONTROLS_URL = "/three/addons/OrbitControls.js";
// Of everything but the servos, so their load colour always shows through.
// The sliders over the view change it and the parts' colour, kept per browser.
const OPACITY = 0.5;
const LOOK_KEY = "viewer.look";

/**
 * Build the arm in `container`, or return null if the dashboard has no model.
 * @param {HTMLElement} container
 * @returns {Promise<Viewer | null>}
 */
export async function createViewer(container) {
	const response = await fetch("/model.json");
	if (!response.ok) return null;
	const model = /** @type {Model} */ (await response.json());
	const THREE = await import(THREE_URL);
	const { STLLoader } = await import(STL_URL);
	const { OrbitControls } = await import(CONTROLS_URL);

	const renderer = new THREE.WebGLRenderer({ antialias: true });
	renderer.setPixelRatio(window.devicePixelRatio);
	container.replaceChildren(renderer.domElement);
	const scene = new THREE.Scene();
	scene.background = new THREE.Color(0x111111);
	scene.add(new THREE.HemisphereLight(0xffffff, 0x333333, 2));
	const sun = new THREE.DirectionalLight(0xffffff, 2);
	sun.position.set(1, 2, 1.5);
	scene.add(sun);
	scene.add(new THREE.GridHelper(1, 20, 0x444444, 0x222222));
	const camera = new THREE.PerspectiveCamera(40, 1, 0.01, 10);
	const controls = new OrbitControls(camera, renderer.domElement);

	// URDF is Z up, three.js Y up.
	const robot = new THREE.Group();
	robot.rotation.x = -Math.PI / 2;
	scene.add(robot);
	const loader = new STLLoader();
	/** @type {Record<string, any>} */
	const links = {};
	/** @type {Record<string, any>} the material of the last visual, by link */
	const servos = {};
	/** @type {any[]} */
	const materials = [];
	await Promise.all(
		Object.entries(model.links).map(async ([name, visuals]) => {
			const link = new THREE.Group();
			links[name] = link;
			for (const visual of visuals) {
				const material = new THREE.MeshStandardMaterial({ roughness: 0.6 });
				material.color.setRGB(...visual.color, THREE.SRGBColorSpace);
				materials.push(material);
				const mesh = new THREE.Mesh(
					await loader.loadAsync(`/model/${visual.mesh}`),
					material,
				);
				place(THREE, mesh, visual.xyz, visual.rpy);
				link.add(mesh);
				servos[name] = material;
			}
		}),
	);
	robot.add(links[model.root]);
	// Each joint is a fixed frame in its parent link and, inside it, a group
	// turned about the joint's axis that holds the child link.
	/** @type {Record<string, { turn: any, axis: any }>} */
	const joints = {};
	/** @type {Record<string, any>} the servo that drives each joint */
	const tinted = {};
	for (const joint of model.joints) {
		const frame = new THREE.Group();
		place(THREE, frame, joint.xyz, joint.rpy);
		const turn = new THREE.Group();
		frame.add(turn);
		turn.add(links[joint.child]);
		links[joint.parent].add(frame);
		if (joint.type === "fixed") continue;
		joints[joint.name] = {
			turn,
			axis: new THREE.Vector3(...joint.axis).normalize(),
		};
		tinted[joint.name] = servos[joint.parent];
	}
	const opaque = new Set(Object.values(tinted));
	const parts = materials.filter((material) => !opaque.has(material));

	// Fixed, in metres, so the whole reach of the arm stays in view.
	controls.target.set(0, 0.15, 0);
	camera.position.set(0.6, 0.5, 0.7);
	controls.update();

	let queued = false;
	const draw = () => {
		if (queued) return;
		queued = true;
		requestAnimationFrame(() => {
			queued = false;
			renderer.render(scene, camera);
		});
	};
	controls.addEventListener("change", draw);
	new ResizeObserver(() => {
		const { clientWidth: width, clientHeight: height } = container;
		renderer.setSize(width, height);
		camera.aspect = width / Math.max(1, height);
		camera.updateProjectionMatrix();
		draw();
	}).observe(container);

	/** @param {number} opacity */
	const setOpacity = (opacity) => {
		for (const material of parts) {
			material.opacity = opacity;
			material.transparent = opacity < 1;
			// So see-through parts never hide a servo behind them.
			material.depthWrite = opacity >= 1;
			material.needsUpdate = true;
		}
		draw();
	};
	/** @param {string} color */
	const setColor = (color) => {
		for (const material of parts) material.color.set(color);
		draw();
	};
	/** @type {{ opacity?: number, color?: string }} */
	const look = JSON.parse(localStorage.getItem(LOOK_KEY) ?? "{}");
	const panel = document.createElement("form");
	panel.className = "look";
	panel.innerHTML = `<label>Parts<input name=opacity type=range min=0 max=1
	  step=0.05 title="Opacity of everything but the servos"></label>
	  <input name=color type=color title="Colour of everything but the servos">`;
	container.appendChild(panel);
	const opacity = /** @type {HTMLInputElement} */ (
		panel.elements.namedItem("opacity")
	);
	const color = /** @type {HTMLInputElement} */ (
		panel.elements.namedItem("color")
	);
	opacity.value = String(look.opacity ?? OPACITY);
	color.value = look.color ?? `#${parts[0].color.getHexString()}`;
	panel.addEventListener("input", () => {
		setOpacity(Number(opacity.value));
		setColor(color.value);
		localStorage.setItem(
			LOOK_KEY,
			JSON.stringify({ opacity: Number(opacity.value), color: color.value }),
		);
	});
	setOpacity(Number(opacity.value));
	setColor(color.value);

	return {
		update(pose, tints) {
			for (const [name, angle] of Object.entries(pose))
				joints[name]?.turn.quaternion.setFromAxisAngle(
					joints[name].axis,
					angle,
				);
			for (const [name, color] of Object.entries(tints))
				tinted[name]?.color.set(color);
			draw();
		},
	};
}

/**
 * Set a URDF origin: xyz, then roll-pitch-yaw about the fixed axes.
 * @param {any} THREE
 * @param {any} object
 * @param {number[]} xyz
 * @param {number[]} rpy
 */
function place(THREE, object, xyz, rpy) {
	object.position.set(...xyz);
	object.rotation.copy(new THREE.Euler(...rpy, "ZYX"));
}
