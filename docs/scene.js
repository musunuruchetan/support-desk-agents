// The 3D relay on the project page. The page works without it: if WebGL or the library is
// missing, startScene() rejects and the text and controls carry on alone.
//
// World rules: blue figures are agents, the yellow figure is a person, and the baton is the work.

const PLACES = {
  customer: { at: [0, 6.2], color: 0xe9eff7, label: "Customer" },
  supervisor: { at: [0, 0], color: 0x5b94e0, label: "Supervisor" },
  orders: { at: [-6.1, 1.4], color: 0x5b94e0, label: "Orders" },
  policy: { at: [-4.4, -4.6], color: 0x5b94e0, label: "Policy" },
  refunds: { at: [1.4, -5.8], color: 0x5b94e0, label: "Refunds" },
  person: { at: [6.2, 2.2], color: 0xf2b705, label: "A person" },
};
const GATE = [4, -4.4];
const PAID = [6.7, -2.6];

// One view for each part of the page: where the camera stands and what it looks at.
const VIEWS = [
  { from: [0, 10.5, 20], to: [0, 0.6, -0.4] },
  { from: [13.2, 8.4, 2.6], to: [4.1, 0.5, -1.9] },
  { from: [-4.2, 7.6, 10], to: [3.3, 0.5, -1.9] },
];

async function startScene({ canvas, labels, calm, onPick }) {
  const T = await import("https://cdn.jsdelivr.net/npm/three@0.180.0/build/three.module.min.js");
  const renderer = new T.WebGLRenderer({ canvas, antialias: true });
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = T.PCFSoftShadowMap;

  const SKY = 0x143d73;
  const scene = new T.Scene();
  scene.background = new T.Color(SKY);
  scene.fog = new T.Fog(SKY, 24, 44);
  const world = new T.Group();
  scene.add(world);
  const camera = new T.PerspectiveCamera(34, 1, 0.1, 80);

  const fill = new T.HemisphereLight(0xdfeaff, 0x1d4f91, 1.7);
  const sun = new T.DirectionalLight(0xffffff, 2.6);
  sun.position.set(-7, 14, 9);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  Object.assign(sun.shadow.camera, { left: -13, right: 13, top: 13, bottom: -13, near: 1, far: 40 });
  sun.shadow.bias = -0.0004;
  sun.shadow.normalBias = 0.03;
  scene.add(fill, sun);

  const paint = (color, more) => new T.MeshStandardMaterial({ color, roughness: 0.55, ...more });
  function solid(geometry, material, [x, y, z] = [0, 0, 0], parent = world) {
    const mesh = new T.Mesh(geometry, material);
    mesh.position.set(x, y, z);
    mesh.castShadow = mesh.receiveShadow = true;
    parent.add(mesh);
    return mesh;
  }

  // The ground is a running track: a field, lanes and white lane lines.
  const flat = (geometry, color, y) => {
    const mesh = solid(geometry, paint(color, { roughness: 0.95 }), [0, y, 0]);
    mesh.rotation.x = -Math.PI / 2;
    mesh.castShadow = false;
    return mesh;
  };
  flat(new T.CircleGeometry(60, 48), SKY, -0.06);
  flat(new T.CircleGeometry(12.4, 96), 0x2a68b5, -0.03);
  flat(new T.CircleGeometry(8.6, 96), 0x1d4f91, 0);
  for (const r of [8.6, 9.85, 11.1, 12.35]) flat(new T.RingGeometry(r, r + 0.07, 128), 0xe9eff7, 0.012);
  for (const a of [0.35, 0.47]) {
    const line = flat(new T.PlaneGeometry(3.8, 0.09), 0xe9eff7, 0.014);
    line.rotation.z = a;
    line.position.set(Math.cos(a) * 10.5, 0.014, -Math.sin(a) * 10.5);
  }

  // Painted paths show who may pass work to whom.
  function path(a, b, color = 0x3f79c4) {
    const [dx, dz] = [b[0] - a[0], b[1] - a[1]];
    const mesh = flat(new T.PlaneGeometry(Math.hypot(dx, dz), 0.22), color, 0.008);
    mesh.position.set((a[0] + b[0]) / 2, 0.008, (a[1] + b[1]) / 2);
    mesh.rotation.z = Math.atan2(-dz, dx);
  }
  const S = PLACES.supervisor.at;
  for (const name of ["customer", "orders", "policy", "refunds", "person"]) path(S, PLACES[name].at);
  path(PLACES.refunds.at, GATE);
  path(GATE, PAID);
  path(GATE, PLACES.person.at, 0xb98f12);

  // The figures. A turned body, a head, and one arm held out for the baton.
  const profile = [[0, 0], [0.5, 0], [0.52, 0.08], [0.36, 0.5], [0.3, 0.95], [0.4, 1.28], [0.34, 1.46], [0.12, 1.54], [0, 1.55]];
  const body = new T.LatheGeometry(profile.map(([x, y]) => new T.Vector2(x, y)), 40);
  const head = new T.SphereGeometry(0.31, 32, 24);
  const arm = new T.CapsuleGeometry(0.1, 0.5, 6, 16);
  const stand = new T.CylinderGeometry(0.92, 1, 0.3, 48);
  const figures = {};
  for (const [name, { at, color, label }] of Object.entries(PLACES)) {
    const figure = new T.Group();
    figure.position.set(at[0], 0, at[1]);
    world.add(figure);
    const skin = paint(color);
    const base = paint(name === "person" ? 0x8a6900 : name === "customer" ? 0x8ea2ba : 0x17407a, { emissive: color, emissiveIntensity: 0 });
    solid(stand, base, [0, 0.15, 0], figure);
    const person = new T.Group();
    person.position.y = 0.3;
    figure.add(person);
    solid(body, skin, [0, 0, 0], person);
    solid(head, skin, [0, 1.84, 0], person);
    const reach = solid(arm, skin, [0.5, 1.22, 0.16], person);
    reach.rotation.set(0.25, 0, -1.25);

    const tag = document.createElement("button");
    tag.type = "button";
    tag.textContent = label;
    tag.className = name === "person" ? "yellow" : "";
    tag.onclick = () => onPick(name);
    labels.append(tag);
    figures[name] = { figure, person, base, tag, glow: 0, hop: 0 };
  }

  // The gate stands for the refund rules. Its arm lifts only when the rules allow a refund.
  const gate = new T.Group();
  gate.position.set(GATE[0], 0, GATE[1]);
  gate.rotation.y = Math.atan2(GATE[0] - PAID[0], GATE[1] - PAID[1]); // across the path
  world.add(gate);
  const post = new T.CylinderGeometry(0.11, 0.14, 1.5, 20);
  solid(post, paint(0xe9eff7), [-0.95, 0.75, 0], gate);
  solid(post, paint(0xe9eff7), [0.95, 0.75, 0], gate);
  const boom = new T.Group();
  boom.position.set(-0.95, 1.25, 0);
  gate.add(boom);
  for (let i = 0; i < 6; i++) solid(new T.BoxGeometry(0.345, 0.16, 0.12), paint(i % 2 ? 0xe9eff7 : 0xc8402f), [0.18 + i * 0.345, 0, 0.12], boom);

  solid(new T.CylinderGeometry(0.85, 0.92, 0.18, 48), paint(0x0f2c55), [PAID[0], 0.09, PAID[1]]);
  const coins = [0, 1].map((i) => {
    const coin = solid(new T.CylinderGeometry(0.42, 0.42, 0.13, 40), paint(0xf4f7fb, { roughness: 0.3, metalness: 0.25, transparent: true }), [PAID[0], 0.25 + i * 0.15, PAID[1]]);
    coin.visible = false;
    return coin;
  });

  // The batons. A second one appears while two agents work at the same time.
  const batons = ["a", "b"].map((id) => {
    const group = new T.Group();
    world.add(group);
    const skin = paint(0xffffff, { roughness: 0.35, emissive: 0x9cc4ff, emissiveIntensity: 0.25 });
    solid(new T.CapsuleGeometry(0.13, 0.75, 8, 24), skin, [0, 0, 0], group);
    const band = new T.CylinderGeometry(0.136, 0.136, 0.13, 24);
    solid(band, paint(0x1d4f91), [0, 0.2, 0], group);
    solid(band, paint(0xf2b705), [0, -0.2, 0], group);
    group.visible = id === "a";
    return { group, at: "customer", flight: null };
  });

  const v = (x, y, z) => new T.Vector3(x, y, z);
  function hand(place) {
    if (place === "gate") return v(GATE[0] - 0.62, 1.15, GATE[1] - 0.42);
    if (place === "paid") return v(PAID[0], 1.15, PAID[1]);
    if (place === "floor") return v(3.3, 0.14, -0.9);
    const [x, z] = PLACES[place].at;
    return v(x + 0.86, 1.72, z + 0.26);
  }

  let settle = 0; // keeps drawing for a moment after a change, for visitors who prefer less motion
  const state = { gate: 0, light: 1, view: 0, spin: 0, turn: 0 };
  const now = { gate: 0, light: 1, view: 0, spin: 0, turn: 0 };

  function arrive(baton, place) {
    const at = figures[place];
    if (at) at.glow = at.hop = 1;
    baton.group.position.copy(hand(place));
    baton.flight = null;
  }

  function pass(place, which = 0, seconds = 0.65) {
    const baton = batons[which];
    if (which === 1 && !baton.group.visible) {
      baton.group.visible = true;
      baton.group.position.copy(hand("supervisor"));
    }
    baton.at = place;
    settle = 1;
    if (calm.matches) return arrive(baton, place);
    const from = baton.group.position.clone();
    const to = hand(place);
    const lift = place === "floor" ? 0.2 : 0.9 + from.distanceTo(to) * 0.16;
    const middle = from.clone().lerp(to, 0.5).setY(Math.max(from.y, to.y) + lift);
    baton.flight = { curve: new T.QuadraticBezierCurve3(from, middle, to), t: 0, seconds, place };
  }

  const api = {
    pass,
    place: (place) => arrive(batons[0], (batons[0].at = place)),
    second: (visible) => { batons[1].group.visible = visible; batons[1].flight = null; settle = 1; },
    work: (place) => { figures[place].glow = figures[place].hop = 1; settle = 1; },
    gate: (open) => { state.gate = open ? 1 : 0; settle = 1; },
    coins: (paid, refused) => {
      coins[0].visible = paid;
      coins[1].visible = refused;
      coins[1].material.opacity = 0.3;
      settle = 1;
    },
    light: (on) => { state.light = on ? 1 : 0.22; settle = 1; },
    view: (n) => {
      if (Math.round(n) !== Math.round(state.view)) state.turn = 0;
      state.view = n;
      settle = 1;
    },
  };

  // Drag to turn the scene. Vertical swipes still scroll the page.
  let drag = null;
  canvas.addEventListener("pointerdown", (e) => {
    drag = { x: e.clientX, turn: state.turn };
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener("pointermove", (e) => {
    if (drag) state.turn = Math.max(-0.9, Math.min(0.9, drag.turn + (e.clientX - drag.x) * 0.005));
    else if (e.pointerType === "mouse" && !calm.matches) state.spin = (e.clientX / innerWidth - 0.5) * 0.12;
    settle = 1;
  });
  for (const type of ["pointerup", "pointercancel"]) canvas.addEventListener(type, () => (drag = null));

  let width = 0, height = 0;
  function resize() {
    width = canvas.clientWidth;
    height = canvas.clientHeight;
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    // On wide screens the text is on the left, so the scene sits to the right of it.
    if (width > 860) camera.setViewOffset(width, height, -Math.min(270, width * 0.19), 0, width, height);
    else camera.clearViewOffset();
    camera.updateProjectionMatrix();
    settle = 1;
  }
  new ResizeObserver(resize).observe(canvas);
  resize();

  const mix = (a, b, t) => a + (b - a) * t;
  const point = v(0, 0, 0);
  function aim() {
    const i = Math.min(VIEWS.length - 2, Math.max(0, Math.floor(now.view)));
    const t = Math.min(1, Math.max(0, now.view - i));
    const [a, b] = [VIEWS[i], VIEWS[i + 1]];
    const to = a.to.map((n, k) => mix(n, b.to[k], t));
    const from = a.from.map((n, k) => mix(n, b.from[k], t));
    const free = width > 860 ? (width - 500) / height : camera.aspect;
    const back = Math.max(1, 1.36 / free);
    camera.position.set(...from.map((n, k) => to[k] + (n - to[k]) * back));
    scene.fog.near = 24 * back;
    scene.fog.far = 44 * back;
    camera.lookAt(...to);
  }

  function drawLabels() {
    const edge = width > 860 ? 500 : 0;
    for (const { figure, tag } of Object.values(figures)) {
      point.set(0, 2.75, 0).applyMatrix4(figure.matrixWorld).project(camera);
      const x = (point.x + 1) * width / 2;
      const y = (1 - point.y) * height / 2;
      const half = tag.offsetWidth / 2;
      const shown = point.z < 1 && x - half > edge && x + half < width && y > 90 && y < height - 40;
      tag.style.transform = `translate(${x - half}px, ${y - 32}px)`;
      tag.style.visibility = shown ? "visible" : "hidden";
    }
  }

  let last = performance.now();
  let seen = true;
  new IntersectionObserver((e) => (seen = e[0].isIntersecting)).observe(canvas);

  function frame(time) {
    requestAnimationFrame(frame);
    const dt = Math.min(0.05, (time - last) / 1000);
    last = time;
    if (!seen || document.hidden || canvas.dataset.covered) return;
    if (calm.matches && settle <= 0) return;
    settle -= dt;
    const ease = calm.matches ? 1 : 1 - Math.exp(-6 * dt);
    for (const key of Object.keys(now)) now[key] = mix(now[key], state[key], ease);

    world.rotation.y = now.turn + now.spin;
    boom.rotation.z = now.gate * 1.25;
    sun.intensity = 2.6 * now.light;
    fill.intensity = 1.7 * now.light;
    for (const f of Object.values(figures)) {
      f.hop = calm.matches ? 0 : Math.max(0, f.hop - dt * 2.4);
      const held = batons.some((b) => b.group.visible && !b.flight && PLACES[b.at] === PLACES[f.tag.dataset.name]);
      f.glow = mix(f.glow, held ? 0.75 : 0, ease * 0.5);
      f.base.emissiveIntensity = f.glow * now.light;
      f.person.position.y = 0.3 + Math.sin(f.hop * Math.PI) * 0.22;
    }
    batons.forEach((baton) => {
      const { group, flight } = baton;
      if (flight) {
        flight.t = Math.min(1, flight.t + dt / flight.seconds);
        const t = flight.t * flight.t * (3 - 2 * flight.t);
        flight.curve.getPoint(t, group.position);
        group.rotation.set(0.35, 0, -0.35 + t * Math.PI * 2);
        if (flight.t === 1) arrive(baton, flight.place);
      } else group.rotation.set(baton.at === "floor" ? 0.2 : 0.35, 0, baton.at === "floor" ? 1.5 : -0.35);
    });
    aim();
    renderer.render(scene, camera);
    drawLabels();
  }
  for (const [name, f] of Object.entries(figures)) f.tag.dataset.name = name;
  api.place("customer");
  now.view = state.view;
  requestAnimationFrame(frame);
  return api;
}
