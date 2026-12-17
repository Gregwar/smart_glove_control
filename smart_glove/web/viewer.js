// 3D view of the smart glove: the hand follows the state sent by the server (/stream), live or replayed.
(function () {
  "use strict";
  const M = window.GLOVE_MODEL;
  const $ = (id) => document.getElementById(id);
  const FINGERS = ["index", "middle", "ring", "little"];
  const MAX_ANGLE = 80;          // degrees of the first finger joint when the finger reads 1 (fist)
  const MM_PER_G = 70;           // length of the accelerometer arrow

  // ---------- scene
  const renderer = new THREE.WebGLRenderer({ canvas: $("view"), antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xe9edee);
  const camera = new THREE.PerspectiveCamera(35, 1, 2, 10000);
  scene.add(new THREE.HemisphereLight(0xffffff, 0xb7c0c4, 0.95));
  const sun = new THREE.DirectionalLight(0xffffff, 0.65);
  sun.position.set(400, 900, 500);
  scene.add(sun);
  const fill = new THREE.DirectionalLight(0xffffff, 0.25);
  fill.position.set(-600, 300, -400);
  scene.add(fill);
  const world = new THREE.Group();
  world.rotation.x = -Math.PI / 2;               // the model is Z up, three.js is Y up
  scene.add(world);

  // ---------- model: a tree of nodes (the finger joints) holding the parts
  const nodes = {}, joints = [];
  for (const n of M.nodes) {
    const g = new THREE.Group();
    g.position.fromArray(n.o);
    (n.parent ? nodes[n.parent] : world).add(g);
    nodes[n.name] = g;
    if (n.joint) joints.push({ g, finger: n.joint, k: n.k, axis: new THREE.Vector3().fromArray(n.axis) });
  }
  const handParts = [];
  let imuChip = null;
  for (const p of M.parts) {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(Float32Array.from(p.v, (v) => v / 20), 3));
    geo.setIndex(p.i);
    geo.computeVertexNormals();
    const color = parseInt((M.materials[p.mat] || "#9aa1a7").slice(1), 16);
    const mesh = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color, roughness: 0.7, side: THREE.DoubleSide,
      polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 }));
    if (p.mat !== "skin") mesh.add(new THREE.LineSegments(new THREE.EdgesGeometry(geo, 28),
      new THREE.LineBasicMaterial({ color: 0x3a454b, transparent: true, opacity: 0.5 })));
    nodes[p.node].add(mesh);
    if (p.mat === "skin") handParts.push(mesh);
    if (p.id === "board_u3_chip") imuChip = mesh;
  }
  const base = nodes.base;

  // accelerometer arrow, starting on the IMU chip of the board
  world.updateMatrixWorld(true);
  const imuAt = imuChip ? base.worldToLocal(new THREE.Box3().setFromObject(imuChip).getCenter(new THREE.Vector3())) : new THREE.Vector3(0, 0, 20);
  imuAt.z += 4;
  const arrow = new THREE.ArrowHelper(new THREE.Vector3(0, 0, 1), imuAt, MM_PER_G, 0xc2185b, 9, 6);
  arrow.line.material.depthTest = false;
  arrow.cone.material.depthTest = false;
  arrow.renderOrder = 10;
  base.add(arrow);

  // floor grid under the hand, and the camera looking at the hand from the wrist side
  const box = new THREE.Box3().setFromObject(world);
  const center = box.getCenter(new THREE.Vector3()), radius = box.getSize(new THREE.Vector3()).length() / 2;
  const grid = new THREE.GridHelper(600, 12, 0xc2cbcf, 0xd3dadd);
  grid.position.y = box.min.y - 60;
  scene.add(grid);
  camera.position.set(center.x - radius * 2.0, center.y + radius * 1.8, center.z + radius * 1.6);
  const controls = new THREE.OrbitControls(camera, renderer.domElement);
  controls.target.copy(center);
  controls.enableDamping = true;
  controls.update();

  function setFinger(name, value) {
    const c = Math.min(Math.max(+value || 0, 0), 1);
    for (const j of joints) if (j.finger === name) j.g.quaternion.setFromAxisAngle(j.axis, (c * MAX_ANGLE * j.k * Math.PI) / 180);
  }

  function resize() {
    const w = window.innerWidth, h = window.innerHeight;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }
  window.addEventListener("resize", resize);
  resize();
  (function frame() {
    controls.update();
    renderer.render(scene, camera);
    requestAnimationFrame(frame);
  })();

  // ---------- panel
  const rows = {};
  for (const f of FINGERS) {
    const name = document.createElement("b"), bar = document.createElement("div"), fillBar = document.createElement("i");
    const value = document.createElement("span"), raw = document.createElement("span");
    name.textContent = f; bar.className = "bar"; bar.appendChild(fillBar);
    value.title = "calibrated: 0 flat, 1 fist"; raw.title = "raw ADC counts";
    for (const e of [name, bar, value, raw]) $("fingers").appendChild(e);
    rows[f] = { fill: fillBar, value, raw };
  }
  $("show-hand").addEventListener("change", (e) => handParts.forEach((m) => { m.visible = e.target.checked; }));
  $("show-arrow").addEventListener("change", (e) => { if (!e.target.checked) arrow.visible = false; });
  $("follow-imu").addEventListener("change", (e) => { if (!e.target.checked) base.quaternion.set(0, 0, 0, 1); });

  function command(name, query) {
    return fetch("/api/command/" + name + (query || ""), { method: "POST" }).then((r) => r.json())
      .then((j) => { if (j.message) $("note").textContent = j.message; })
      .catch(() => { $("note").textContent = "The server does not answer."; });
  }
  document.querySelectorAll("[data-cmd]").forEach((b) => b.addEventListener("click", () => command(b.dataset.cmd)));

  let replay = null, scrubbing = false;
  $("play").addEventListener("click", () => command(replay && replay.playing ? "pause" : "play"));
  $("scrub").addEventListener("input", () => {
    scrubbing = true;
    if (replay) command("seek", "?t=" + ($("scrub").value / 1000) * replay.duration);
  });
  $("scrub").addEventListener("change", () => { scrubbing = false; });

  fetch("/api/info").then((r) => r.json()).then((info) => {
    if (info.mode === "replay") {
      $("title").textContent = "Smart glove replay";
      $("replay-controls").hidden = false;
      $("footer").textContent = "Playing " + info.file + " in a loop.";
    } else {
      $("title").textContent = "Smart glove monitor";
      $("live-controls").hidden = false;
      $("footer").textContent = "Published on ZeroMQ: " + info.zmq + ", one message per reading of the glove (" + info.rate + " per second).";
    }
    document.title = $("title").textContent;
  });

  const fmt = (v, d) => (v < 0 ? "" : "+") + v.toFixed(d);
  function show(s) {
    const live = s.connected && s.rate > 0;
    $("dot").className = "dot" + (live || s.replay ? " live" : "");
    $("rate").textContent = live && !s.replay ? s.rate + " Hz" : "";
    $("msg").textContent = s.replay ? "" : s.message;
    $("dev-flex").className = "chip " + (s.devices.flex ? "ok" : "bad");
    $("dev-imu").className = "chip " + (s.devices.imu ? "ok" : "bad");
    if (!s.replay && !s.calibrated && !$("note").textContent)
      $("note").textContent = "Not calibrated: hold the hand flat and record it, then make a fist and record it.";
    for (const f of FINGERS) {
      const v = s.flex[f];
      rows[f].fill.style.width = Math.min(Math.max(v, 0), 1) * 100 + "%";
      rows[f].value.textContent = v.toFixed(2);
      rows[f].raw.textContent = s.flex_raw[f];
      setFinger(f, v);
    }
    ["x", "y", "z"].forEach((a, k) => {
      $("a" + a).textContent = fmt(s.accel[k], 2);
      $("g" + a).textContent = fmt(s.gyro[k], 0);
    });
    const q = s.quaternion;
    $("quat").textContent = "quaternion w x y z: " + q.map((v) => fmt(v, 3)).join(" ");
    if ($("follow-imu").checked) base.quaternion.set(q[1], q[2], q[3], q[0]).normalize();
    if ($("show-arrow").checked && s.devices.imu) {
      const a = new THREE.Vector3().fromArray(s.accel), len = a.length();
      arrow.visible = len > 0.01;
      if (arrow.visible) { arrow.setDirection(a.normalize()); arrow.setLength(len * MM_PER_G, Math.min(9, len * MM_PER_G * 0.5), 6); }
    } else arrow.visible = false;
    if (s.replay) {
      replay = s.replay;
      $("play").textContent = replay.playing ? "Pause" : "Play";
      $("clock").textContent = replay.position.toFixed(1) + " / " + replay.duration.toFixed(1) + " s";
      if (!scrubbing) $("scrub").value = Math.round((replay.position / replay.duration) * 1000);
    }
  }

  const events = new EventSource("/stream");
  events.onmessage = (e) => show(JSON.parse(e.data));
  events.onerror = () => {
    $("dot").className = "dot";
    $("msg").textContent = "The server does not answer: is it still running?";
  };
})();
